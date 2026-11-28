import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import BOOKINGS_FILE, TZ
from database import close_db_pool, db_transaction, init_db_pool, run_schema_migration


def _parse_ts(val: str | None) -> datetime.datetime:
    if not val:
        return datetime.datetime.now(TZ)
    dt = datetime.datetime.fromisoformat(val)
    if dt.tzinfo is None:
        return TZ.localize(dt)
    return dt


def migrate(json_path: Path = BOOKINGS_FILE) -> dict:
    if not json_path.exists():
        print(f"[migrate] {json_path} not found; nothing to migrate")
        return {"total": 0, "inserted": 0, "skipped_duplicates": 0}

    data = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("bookings.json must contain a JSON array")

    init_db_pool()
    run_schema_migration(str(ROOT / "migrations" / "001_init.sql"))

    inserted = 0
    skipped = 0

    with db_transaction() as conn:
        with conn.cursor() as cur:
            for item in data:
                ref = item["ref"]
                customer = str(item["customer_whatsapp"])
                status_val = item.get("status") or "PENDING_RUNNER"
                if status_val == "RUNNER_ACCEPTED":
                    status_val = "ACCEPTED"
                created_at = _parse_ts(item.get("created_at"))
                accepted_at = _parse_ts(item["accepted_at"]) if item.get("accepted_at") else None
                completed_at = _parse_ts(item["completed_at"]) if item.get("completed_at") else None
                parsed_req = item.get("parsed_request") or {}
                quote = item.get("quote") or {}
                runner_name = item.get("runner_name")

                cur.execute(
                    """
                    INSERT INTO bookings (
                        ref, customer_whatsapp, status, parsed_request, quote,
                        runner_name, created_at, accepted_at, completed_at
                    )
                    VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s)
                    ON CONFLICT (ref) DO NOTHING
                    RETURNING ref
                    """,
                    (
                        ref,
                        customer,
                        status_val,
                        json.dumps(parsed_req, ensure_ascii=False),
                        json.dumps(quote, ensure_ascii=False),
                        runner_name,
                        created_at,
                        accepted_at,
                        completed_at,
                    ),
                )
                if cur.fetchone():
                    inserted += 1
                else:
                    skipped += 1

    close_db_pool()
    summary = {"total": len(data), "inserted": inserted, "skipped_duplicates": skipped}
    print(f"[migrate] complete: {summary}")
    return summary


if __name__ == "__main__":
    migrate()