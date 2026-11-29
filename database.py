from contextlib import contextmanager
import datetime
import json
from pathlib import Path
from typing import Any, Optional

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from config import DATABASE_URL, TZ

_pool: Optional[ConnectionPool] = None


class DatabaseUnavailableError(RuntimeError):
    """Raised when the PostgreSQL pool is unavailable or unreachable."""


def init_db_pool() -> Optional[ConnectionPool]:
    global _pool
    if not DATABASE_URL:
        print("[db] DATABASE_URL is not configured")
        return None
    if _pool is not None:
        return _pool
    try:
        _pool = ConnectionPool(
            conninfo=DATABASE_URL,
            min_size=1,
            max_size=10,
            max_idle=60,
            timeout=10.0,
            kwargs={"autocommit": False, "row_factory": dict_row},
        )
        _pool.open(wait=True)
        print("[db] PostgreSQL connection pool initialized")
        return _pool
    except Exception as ex:
        print(f"[db] failed to initialize pool: {ex}")
        _pool = None
        return None


def close_db_pool() -> None:
    global _pool
    if _pool is not None:
        try:
            _pool.close()
            print("[db] PostgreSQL connection pool closed")
        except Exception as ex:
            print(f"[db] error closing pool: {ex}")
        finally:
            _pool = None


@contextmanager
def get_db_connection():
    pool = _pool or init_db_pool()
    if pool is None:
        raise DatabaseUnavailableError("PostgreSQL connection pool is unavailable")
    try:
        with pool.connection() as conn:
            yield conn
    except psycopg.Error as ex:
        print(f"[db] connection/query error: {ex}")
        raise DatabaseUnavailableError("Database operation failed") from ex


@contextmanager
def db_transaction():
    with get_db_connection() as conn:
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def run_schema_migration(sql_path: str = "migrations/001_init.sql") -> None:
    ddl = Path(sql_path).read_text(encoding="utf-8")
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
    print(f"[db] applied schema from {sql_path}")


def _serialize_booking(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "ref": row["ref"],
        "customer_whatsapp": row["customer_whatsapp"],
        "status": row["status"],
        "runner_id": row.get("assigned_runner_id"),
        "runner_name": row.get("runner_name"),
        "runner_contact": row.get("runner_contact"),
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        "accepted_at": row["accepted_at"].isoformat() if row.get("accepted_at") else None,
        "completed_at": row["completed_at"].isoformat() if row.get("completed_at") else None,
        "cancelled_at": row["cancelled_at"].isoformat() if row.get("cancelled_at") else None,
        "cancellation_reason": row.get("cancellation_reason"),
        "parsed_request": row["parsed_request"],
        "quote": row["quote"],
        "notifications": {
            "accept_status": row.get("accept_notification_status"),
            "accept_notified_at": row["accept_notified_at"].isoformat() if row.get("accept_notified_at") else None,
            "complete_status": row.get("complete_notification_status"),
            "complete_notified_at": row["complete_notified_at"].isoformat() if row.get("complete_notified_at") else None,
        },
    }


# --- Bookings ---

def insert_booking(ref: str, customer: str, parsed: dict, quote: dict, created_at: Optional[datetime.datetime] = None) -> dict:
    ts = created_at or datetime.datetime.now(TZ)
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO bookings (
                    ref, customer_whatsapp, status, parsed_request, quote, created_at
                )
                VALUES (%s, %s, 'PENDING_RUNNER', %s, %s, %s)
                ON CONFLICT (ref) DO NOTHING
                RETURNING *
                """,
                (ref, customer, Jsonb(parsed), Jsonb(quote), ts),
            )
            row = cur.fetchone()
            if not row:
                cur.execute("SELECT * FROM bookings WHERE ref = %s", (ref,))
                row = cur.fetchone()
    return _serialize_booking(row)


def get_booking(ref: str) -> Optional[dict]:
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM bookings WHERE ref = %s", (ref,))
            row = cur.fetchone()
    return _serialize_booking(row) if row else None


def list_available_bookings() -> list[dict]:
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ref, status, parsed_request, quote, created_at
                FROM bookings
                WHERE status = 'PENDING_RUNNER'
                ORDER BY created_at DESC
                """
            )
            rows = cur.fetchall()
    return [
        {
            "ref": r["ref"],
            "status": r["status"],
            "parsed_request": r["parsed_request"],
            "quote": r["quote"],
            "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
        }
        for r in rows
    ]


def list_runner_bookings(runner_id: str) -> list[dict]:
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM bookings
                WHERE assigned_runner_id = %s
                  AND status <> 'CANCELLED'
                ORDER BY COALESCE(accepted_at, created_at) DESC
                """,
                (runner_id,),
            )
            rows = cur.fetchall()
    return [_serialize_booking(r) for r in rows]


def list_customer_bookings(customer_whatsapp: str) -> list[dict]:
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM bookings
                WHERE customer_whatsapp = %s
                ORDER BY created_at DESC
                """,
                (customer_whatsapp,),
            )
            rows = cur.fetchall()
    return [_serialize_booking(r) for r in rows]


def atomic_accept_booking(ref: str, runner: dict[str, Any]) -> tuple[str, Optional[dict]]:
    """
    Atomically assigns an available booking to an authenticated active runner.
    Returns (outcome, booking_dict) where outcome is:
      - 'ACCEPTED' (newly assigned in this transaction)
      - 'ALREADY_ACCEPTED_BY_SELF' (idempotent retry by the same assigned runner)
      - 'CONFLICT' (already accepted/completed/cancelled by another runner or state)
      - 'NOT_FOUND'
    """
    now = datetime.datetime.now(TZ)
    runner_id = runner["runner_id"]
    runner_name = runner["runner_name"]
    runner_phone = runner["runner_phone"]

    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM bookings WHERE ref = %s FOR UPDATE", (ref,))
            booking = cur.fetchone()
            if not booking:
                return "NOT_FOUND", None

            if booking["status"] == "PENDING_RUNNER" and booking["assigned_runner_id"] is None:
                cur.execute(
                    """
                    UPDATE bookings
                    SET status = 'ACCEPTED',
                        assigned_runner_id = %s,
                        runner_name = %s,
                        runner_contact = %s,
                        accepted_at = %s
                    WHERE ref = %s AND status = 'PENDING_RUNNER' AND assigned_runner_id IS NULL
                    RETURNING *
                    """,
                    (runner_id, runner_name, runner_phone, now, ref),
                )
                updated = cur.fetchone()
                return "ACCEPTED", _serialize_booking(updated)

            if booking["assigned_runner_id"] == runner_id and booking["status"] in ("ACCEPTED", "IN_PROGRESS"):
                return "ALREADY_ACCEPTED_BY_SELF", _serialize_booking(booking)

            return "CONFLICT", _serialize_booking(booking)


def record_notification_result(
    ref: str,
    kind: str,  # 'accept' or 'complete'
    status_val: str,
    error_msg: Optional[str] = None,
) -> None:
    now = datetime.datetime.now(TZ)
    col_status = "accept_notification_status" if kind == "accept" else "complete_notification_status"
    col_err = "accept_notification_error" if kind == "accept" else "complete_notification_error"
    col_at = "accept_notified_at" if kind == "accept" else "complete_notified_at"
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE bookings
                SET {col_status} = %s,
                    {col_err} = %s,
                    {col_at} = CASE WHEN %s = 'SENT' THEN %s ELSE {col_at} END
                WHERE ref = %s
                """,
                (status_val, (error_msg or "")[:500] or None, status_val, now, ref),
            )


def complete_booking_by_runner(ref: str, runner_id: str) -> tuple[str, Optional[dict]]:
    now = datetime.datetime.now(TZ)
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM bookings WHERE ref = %s FOR UPDATE", (ref,))
            booking = cur.fetchone()
            if not booking:
                return "NOT_FOUND", None
            if booking["assigned_runner_id"] != runner_id:
                return "FORBIDDEN", _serialize_booking(booking)
            if booking["status"] == "COMPLETED":
                return "ALREADY_COMPLETED", _serialize_booking(booking)
            if booking["status"] not in ("ACCEPTED", "IN_PROGRESS"):
                return "INVALID_STATE", _serialize_booking(booking)

            cur.execute(
                """
                UPDATE bookings
                SET status = 'COMPLETED',
                    completed_at = %s
                WHERE ref = %s
                RETURNING *
                """,
                (now, ref),
            )
            updated = cur.fetchone()
            return "COMPLETED", _serialize_booking(updated)


def cancel_booking(ref: str, reason: Optional[str] = None, actor_runner_id: Optional[str] = None, actor_customer: Optional[str] = None) -> tuple[str, Optional[dict]]:
    now = datetime.datetime.now(TZ)
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM bookings WHERE ref = %s FOR UPDATE", (ref,))
            booking = cur.fetchone()
            if not booking:
                return "NOT_FOUND", None
            if actor_runner_id and booking["assigned_runner_id"] != actor_runner_id:
                return "FORBIDDEN", _serialize_booking(booking)
            if actor_customer and booking["customer_whatsapp"] != actor_customer:
                return "FORBIDDEN", _serialize_booking(booking)
            if booking["status"] == "CANCELLED":
                return "ALREADY_CANCELLED", _serialize_booking(booking)
            if booking["status"] == "COMPLETED":
                return "INVALID_STATE", _serialize_booking(booking)
            # Customer cancellation is allowed only before a runner is assigned.
            # The row lock above makes this check atomic against runner acceptance.
            if actor_customer and booking["assigned_runner_id"] is not None:
                return "RUNNER_ASSIGNED", _serialize_booking(booking)

            cur.execute(
                """
                UPDATE bookings
                SET status = 'CANCELLED',
                    cancelled_at = %s,
                    cancellation_reason = %s
                WHERE ref = %s
                RETURNING *
                """,
                (now, (reason or "")[:240] or None, ref),
            )
            updated = cur.fetchone()
            return "CANCELLED", _serialize_booking(updated)


# --- Location Tracking ---

def insert_location(
    booking_ref: str,
    runner_id: str,
    latitude: float,
    longitude: float,
    accuracy: Optional[float],
    recorded_at: Optional[datetime.datetime] = None,
) -> dict:
    ts = recorded_at or datetime.datetime.now(TZ)
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO location_tracking (booking_ref, runner_id, latitude, longitude, accuracy, recorded_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id, booking_ref, runner_id, latitude, longitude, accuracy, recorded_at
                """,
                (booking_ref, runner_id, latitude, longitude, accuracy, ts),
            )
            row = cur.fetchone()
    return {
        "id": row["id"],
        "booking_ref": row["booking_ref"],
        "runner_id": row["runner_id"],
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "accuracy": row["accuracy"],
        "timestamp": row["recorded_at"].isoformat(),
    }


def get_latest_location(booking_ref: str) -> Optional[dict]:
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, booking_ref, runner_id, latitude, longitude, accuracy, recorded_at
                FROM location_tracking
                WHERE booking_ref = %s
                ORDER BY recorded_at DESC, id DESC
                LIMIT 1
                """,
                (booking_ref,),
            )
            row = cur.fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "booking_ref": row["booking_ref"],
        "runner_id": row["runner_id"],
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "accuracy": row["accuracy"],
        "timestamp": row["recorded_at"].isoformat(),
    }


def get_location_history(booking_ref: str, limit: int = 100) -> list[dict]:
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, booking_ref, runner_id, latitude, longitude, accuracy, recorded_at
                FROM location_tracking
                WHERE booking_ref = %s
                ORDER BY recorded_at DESC, id DESC
                LIMIT %s
                """,
                (booking_ref, limit),
            )
            rows = cur.fetchall()
    return [
        {
            "id": r["id"],
            "booking_ref": r["booking_ref"],
            "runner_id": r["runner_id"],
            "latitude": r["latitude"],
            "longitude": r["longitude"],
            "accuracy": r["accuracy"],
            "timestamp": r["recorded_at"].isoformat(),
        }
        for r in rows
    ]


# --- Media Records ---

def insert_media_record(
    media_id: str,
    booking_ref: str,
    runner_id: str,
    storage_path: str,
    media_type: str,
    mime_type: str,
    file_size_bytes: int,
    description: Optional[str] = None,
) -> dict:
    now = datetime.datetime.now(TZ)
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO media_records (
                    media_id, booking_ref, runner_id, storage_path,
                    media_type, mime_type, file_size_bytes, description, uploaded_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *
                """,
                (
                    media_id,
                    booking_ref,
                    runner_id,
                    storage_path,
                    media_type,
                    mime_type,
                    file_size_bytes,
                    description,
                    now,
                ),
            )
            row = cur.fetchone()
    return {
        "media_id": row["media_id"],
        "booking_ref": row["booking_ref"],
        "runner_id": row["runner_id"],
        "storage_path": row["storage_path"],
        "media_type": row["media_type"],
        "mime_type": row["mime_type"],
        "file_size_bytes": row["file_size_bytes"],
        "description": row["description"],
        "uploaded_at": row["uploaded_at"].isoformat(),
    }


def list_media_records(booking_ref: str) -> list[dict]:
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT * FROM media_records
                WHERE booking_ref = %s
                ORDER BY uploaded_at DESC
                """,
                (booking_ref,),
            )
            rows = cur.fetchall()
    return [
        {
            "media_id": r["media_id"],
            "booking_ref": r["booking_ref"],
            "runner_id": r["runner_id"],
            "storage_path": r["storage_path"],
            "media_type": r["media_type"],
            "mime_type": r["mime_type"],
            "file_size_bytes": r["file_size_bytes"],
            "description": r["description"],
            "uploaded_at": r["uploaded_at"].isoformat(),
        }
        for r in rows
    ]


# --- Persistent Workflow State (Drafts, Intake, Webhook Deduplication) ---

def save_draft(ref: str, customer: str, parsed: dict, quote: dict, ttl_seconds: int) -> None:
    now = datetime.datetime.now(TZ)
    expires_at = now + datetime.timedelta(seconds=ttl_seconds)
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO booking_drafts (ref, customer_whatsapp, parsed_request, quote, created_at, expires_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (ref) DO UPDATE
                SET customer_whatsapp = EXCLUDED.customer_whatsapp,
                    parsed_request = EXCLUDED.parsed_request,
                    quote = EXCLUDED.quote,
                    created_at = EXCLUDED.created_at,
                    expires_at = EXCLUDED.expires_at
                """,
                (ref, customer, Jsonb(parsed), Jsonb(quote), now, expires_at),
            )


def get_and_consume_draft(ref: str, customer: str, consume: bool = False) -> Optional[dict]:
    now = datetime.datetime.now(TZ)
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM booking_drafts WHERE expires_at <= %s", (now,))
            if consume:
                cur.execute(
                    """
                    DELETE FROM booking_drafts
                    WHERE ref = %s AND customer_whatsapp = %s AND expires_at > %s
                    RETURNING *
                    """,
                    (ref, customer, now),
                )
            else:
                cur.execute(
                    """
                    SELECT * FROM booking_drafts
                    WHERE ref = %s AND customer_whatsapp = %s AND expires_at > %s
                    """,
                    (ref, customer, now),
                )
            row = cur.fetchone()
    if not row:
        return None
    return {
        "ref": row["ref"],
        "customer": row["customer_whatsapp"],
        "parsed": row["parsed_request"],
        "quote": row["quote"],
        "created": row["created_at"].timestamp(),
    }


def delete_draft(ref: str) -> None:
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM booking_drafts WHERE ref = %s", (ref,))


def save_pending_intake(customer: str, parsed_dict: dict, missing_prompts: list[str], ttl_seconds: int) -> None:
    now = datetime.datetime.now(TZ)
    expires_at = now + datetime.timedelta(seconds=ttl_seconds)
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO pending_intake (customer_whatsapp, parsed_request, missing_prompts, created_at, expires_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (customer_whatsapp) DO UPDATE
                SET parsed_request = EXCLUDED.parsed_request,
                    missing_prompts = EXCLUDED.missing_prompts,
                    created_at = EXCLUDED.created_at,
                    expires_at = EXCLUDED.expires_at
                """,
                (customer, Jsonb(parsed_dict), Jsonb(missing_prompts), now, expires_at),
            )


def get_pending_intake(customer: str) -> Optional[dict]:
    now = datetime.datetime.now(TZ)
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM pending_intake WHERE expires_at <= %s", (now,))
            cur.execute(
                """
                SELECT * FROM pending_intake
                WHERE customer_whatsapp = %s AND expires_at > %s
                """,
                (customer, now),
            )
            row = cur.fetchone()
    if not row:
        return None
    return {
        "parsed_dict": row["parsed_request"],
        "missing": row["missing_prompts"] or [],
        "created": row["created_at"].timestamp(),
    }


def delete_pending_intake(customer: str) -> None:
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM pending_intake WHERE customer_whatsapp = %s", (customer,))


def mark_webhook_event_seen(message_id: Optional[str], sender: Optional[str], mtype: Optional[str]) -> bool:
    """Returns True if this message_id is newly recorded; False if already seen (duplicate)."""
    if not message_id:
        return True
    now = datetime.datetime.now(TZ)
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO processed_webhook_events (message_id, sender_whatsapp, message_type, seen_at)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (message_id) DO NOTHING
                RETURNING message_id
                """,
                (message_id, sender, mtype, now),
            )
            inserted = cur.fetchone()
    return inserted is not None







def list_admin_runners() -> list[dict]:
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    r.runner_id,
                    r.runner_name,
                    r.runner_phone,
                    r.account_status,
                    r.created_at,
                    COALESCE(comp.completed_count, 0) AS completed_tasks,
                    act.active_ref AS active_booking_ref,
                    loc.latitude AS lat,
                    loc.longitude AS lng,
                    loc.accuracy AS accuracy,
                    loc.recorded_at AS loc_at
                FROM runners r
                LEFT JOIN LATERAL (
                    SELECT COUNT(*)::int AS completed_count
                    FROM bookings b
                    WHERE b.assigned_runner_id = r.runner_id
                      AND b.status = 'COMPLETED'
                ) comp ON TRUE
                LEFT JOIN LATERAL (
                    SELECT b.ref AS active_ref
                    FROM bookings b
                    WHERE b.assigned_runner_id = r.runner_id
                      AND b.status IN ('ACCEPTED', 'IN_PROGRESS')
                    ORDER BY COALESCE(b.accepted_at, b.created_at) DESC
                    LIMIT 1
                ) act ON TRUE
                LEFT JOIN LATERAL (
                    SELECT lt.latitude, lt.longitude, lt.accuracy, lt.recorded_at
                    FROM location_tracking lt
                    WHERE lt.runner_id = r.runner_id
                    ORDER BY lt.recorded_at DESC, lt.id DESC
                    LIMIT 1
                ) loc ON TRUE
                ORDER BY r.created_at DESC
                """
            )
            rows = cur.fetchall()

    result = []
    for row in rows:
        latest_location = None
        if row.get("lat") is not None and row.get("lng") is not None:
            latest_location = {
                "latitude": row["lat"],
                "longitude": row["lng"],
                "accuracy": row["accuracy"],
                "timestamp": row["loc_at"].isoformat() if row.get("loc_at") else None,
            }
        result.append(
            {
                "runner_id": row["runner_id"],
                "runner_name": row["runner_name"],
                "runner_phone": row["runner_phone"],
                "account_status": row["account_status"],
                "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
                "completed_tasks": row["completed_tasks"],
                "active_booking_ref": row.get("active_ref"),
                "latest_location": latest_location,
            }
        )
    return result


def list_admin_bookings(
    status_filter: Optional[str] = None,
    category_filter: Optional[str] = None,
) -> list[dict]:
    conditions = []
    params: list[Any] = []

    if status_filter:
        conditions.append("status = %s")
        params.append(status_filter.strip().upper())
    if category_filter:
        conditions.append("parsed_request->>'category' = %s")
        params.append(category_filter.strip().upper())

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    sql = f"""
        SELECT *
        FROM bookings
        {where_sql}
        ORDER BY created_at DESC
    """

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    return [_serialize_booking(r) for r in rows]


def update_runner_account_status(runner_id: str, account_status: str) -> Optional[dict]:
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE runners
                SET account_status = %s
                WHERE runner_id = %s
                RETURNING runner_id, runner_name, runner_phone, account_status, created_at
                """,
                (account_status.strip().upper(), runner_id),
            )
            row = cur.fetchone()
    if not row:
        return None
    return {
        "runner_id": row["runner_id"],
        "runner_name": row["runner_name"],
        "runner_phone": row["runner_phone"],
        "account_status": row["account_status"],
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
    }