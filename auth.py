import datetime
import hashlib
import hmac
import secrets
from typing import Optional
import os
from dotenv import load_dotenv
load_dotenv()
from fastapi import Header, HTTPException, status

from config import AUTH_SECRET, RUNNER_TOKEN_TTL_HOURS, TZ
from database import db_transaction, get_db_connection
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")

def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt_hex = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_hex.encode("utf-8"), 120_000).hex()
    return f"{salt_hex}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, expected_digest = stored_hash.split("$", 1)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_hex.encode("utf-8"), 120_000).hex()
    return hmac.compare_digest(candidate, expected_digest)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(f"{AUTH_SECRET}:{raw_token}".encode("utf-8")).hexdigest()


def register_runner(runner_name: str, runner_phone: str, password: str) -> dict:
    clean_phone = runner_phone.strip()
    clean_name = runner_name.strip()
    runner_id = f"RUN-{secrets.token_hex(4).upper()}"
    pw_hash = hash_password(password)
    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO runners (runner_id, runner_name, runner_phone, password_hash, account_status)
                VALUES (%s, %s, %s, %s, 'ACTIVE')
                RETURNING runner_id, runner_name, runner_phone, account_status, created_at
                """,
                (runner_id, clean_name, clean_phone, pw_hash),
            )
            row = cur.fetchone()
    return {
        "runner_id": row["runner_id"],
        "runner_name": row["runner_name"],
        "runner_phone": row["runner_phone"],
        "account_status": row["account_status"],
        "created_at": row["created_at"].isoformat(),
    }


def authenticate_runner(runner_phone: str, password: str) -> Optional[dict]:
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM runners WHERE runner_phone = %s",
                (runner_phone.strip(),),
            )
            row = cur.fetchone()
    if not row or not verify_password(password, row["password_hash"]):
        return None
    if row["account_status"] != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Runner account is not active")

    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_token(raw_token)
    expires_at = datetime.datetime.now(TZ) + datetime.timedelta(hours=RUNNER_TOKEN_TTL_HOURS)

    with db_transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE runners
                SET auth_token_hash = %s, token_expires_at = %s
                WHERE runner_id = %s
                """,
                (token_hash, expires_at, row["runner_id"]),
            )
    return {
        "access_token": raw_token,
        "token_type": "bearer",
        "expires_at": expires_at.isoformat(),
        "runner": {
            "runner_id": row["runner_id"],
            "runner_name": row["runner_name"],
            "runner_phone": row["runner_phone"],
            "account_status": row["account_status"],
        },
    }


def get_current_runner(authorization: Optional[str] = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing or invalid Bearer token")
    raw_token = authorization.split(" ", 1)[1].strip()
    token_hash = _hash_token(raw_token)
    now = datetime.datetime.now(TZ)

    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT runner_id, runner_name, runner_phone, account_status, token_expires_at
                FROM runners
                WHERE auth_token_hash = %s
                """,
                (token_hash,),
            )
            row = cur.fetchone()

    if not row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid runner token")
    if row["token_expires_at"] is None or row["token_expires_at"] <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Runner token expired")
    if row["account_status"] != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Runner account is not active")

    return {
        "runner_id": row["runner_id"],
        "runner_name": row["runner_name"],
        "runner_phone": row["runner_phone"],
        "account_status": row["account_status"],
    }


def assert_runner_owns_booking(booking: dict, runner_id: str) -> None:
    if booking.get("runner_id") != runner_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not assigned to this booking",
        )

import time
from fastapi import Header, HTTPException, status
from config import ADMIN_PASSWORD, ADMIN_USERNAME, AUTH_SECRET, RUNNER_TOKEN_TTL_HOURS

# Signed stateless admin token helper (or swap for a DB table if you want server-side revocation)
def _sign_admin_token(username: str, exp_ts: int) -> str:
    payload = f"admin:{username}:{exp_ts}"
    sig = hmac.new(AUTH_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def authenticate_admin(username: str, password: str) -> Optional[dict]:
    if not ADMIN_PASSWORD:
        return None
    user_ok = hmac.compare_digest(username.strip(), (ADMIN_USERNAME or "").strip())
    pass_ok = hmac.compare_digest(password, ADMIN_PASSWORD)
    if not (user_ok and pass_ok):
        return None

    now_dt = datetime.datetime.now(TZ)
    exp_dt = now_dt + datetime.timedelta(hours=RUNNER_TOKEN_TTL_HOURS)
    exp_ts = int(exp_dt.timestamp())
    token = _sign_admin_token(username.strip(), exp_ts)
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_at": exp_dt.isoformat(),
    }


def get_current_admin(authorization: Optional[str] = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing admin Bearer token")
    raw_token = authorization.split(" ", 1)[1].strip()
    try:
        payload, sig = raw_token.rsplit(".", 1)
        role, username, exp_str = payload.split(":", 2)
        exp_ts = int(exp_str)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid admin token")

    expected_sig = hmac.new(AUTH_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if role != "admin" or not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid admin token")
    if int(time.time()) >= exp_ts:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Admin token expired")

    return {"role": "admin", "username": username}

def assert_booking_viewer_authorized(
    booking: dict,
    runner: Optional[dict],
    customer_whatsapp: Optional[str],
) -> str:
    """
    Validates that either the assigned runner OR the owning customer is accessing the booking.
    Returns 'runner' or 'customer', or raises 401/403.
    """
    if runner and booking.get("runner_id") == runner.get("runner_id"):
        return "runner"
    normalized_customer = (customer_whatsapp or "").strip().lstrip("+")
    if normalized_customer and booking.get("customer_whatsapp") == normalized_customer:
        return "customer"
    if not runner and not normalized_customer:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Provide a valid runner Bearer token or authorized customer_whatsapp identifier",
        )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Not authorized to access this booking's data",
    )