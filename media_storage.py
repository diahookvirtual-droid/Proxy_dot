import secrets
from typing import Optional

import httpx

from config import (
    MAX_MEDIA_BYTES,
    SIGNED_URL_TTL_SECONDS,
    SUPABASE_MEDIA_BUCKET,
    SUPABASE_SERVICE_ROLE_KEY,
    SUPABASE_URL,
)

ALLOWED_MIME_TO_META = {
    "image/jpeg": ("photo", "jpg"),
    "image/jpg": ("photo", "jpg"),
    "image/png": ("photo", "png"),
    "image/webp": ("photo", "webp"),
    "video/mp4": ("video", "mp4"),
    "video/quicktime": ("video", "mov"),
}


class MediaValidationError(ValueError):
    pass


class MediaStorageError(RuntimeError):
    pass


def validate_media_upload(content_type: Optional[str], data: bytes) -> tuple[str, str, str]:
    normalized_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized_mime not in ALLOWED_MIME_TO_META:
        raise MediaValidationError(
            f"Unsupported media type '{normalized_mime}'. Allowed: JPEG, PNG, WebP, MP4, MOV"
        )
    if not data:
        raise MediaValidationError("Uploaded file is empty")
    if len(data) > MAX_MEDIA_BYTES:
        raise MediaValidationError(f"File exceeds maximum allowed size of {MAX_MEDIA_BYTES} bytes")

    media_type, ext = ALLOWED_MIME_TO_META[normalized_mime]
    canonical_mime = "image/jpeg" if normalized_mime == "image/jpg" else normalized_mime
    return media_type, canonical_mime, ext


def build_safe_storage_path(booking_ref: str, media_id: str, ext: str) -> str:
    safe_ref = "".join(ch for ch in booking_ref.upper() if ch.isalnum() or ch in ("-", "_"))
    safe_id = "".join(ch for ch in media_id if ch.isalnum() or ch in ("-", "_"))
    return f"bookings/{safe_ref}/{safe_id}.{ext}"


async def upload_media_to_supabase(storage_path: str, data: bytes, mime_type: str) -> str:
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        raise MediaStorageError("Supabase Storage credentials are not configured")

    url = f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_MEDIA_BUCKET}/{storage_path}"
    headers = {
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Content-Type": mime_type,
        "x-upsert": "false",
    }
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, headers=headers, content=data)
    if resp.status_code not in (200, 201):
        raise MediaStorageError(f"Supabase upload failed ({resp.status_code}): {resp.text[:250]}")
    return storage_path


async def create_signed_media_url(storage_path: str, expires_in: int = SIGNED_URL_TTL_SECONDS) -> Optional[str]:
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        return None
    url = f"{SUPABASE_URL}/storage/v1/object/sign/{SUPABASE_MEDIA_BUCKET}/{storage_path}"
    headers = {
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(url, headers=headers, json={"expiresIn": expires_in})
    if resp.status_code != 200:
        print(f"[media] failed to sign URL for {storage_path}: {resp.status_code}")
        return None
    payload = resp.json()
    signed_rel = payload.get("signedURL") or payload.get("signedUrl")
    if not signed_rel:
        return None
    if signed_rel.startswith("http"):
        return signed_rel
    if not signed_rel.startswith("/storage/v1"):
        return f"{SUPABASE_URL}/storage/v1{signed_rel}"
    return f"{SUPABASE_URL}{signed_rel}"


def generate_media_id() -> str:
    return f"MED-{secrets.token_hex(4).upper()}"