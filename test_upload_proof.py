import mimetypes
import os
from pathlib import Path
import sys
import uuid

from dotenv import load_dotenv
import httpx

load_dotenv()

# --- Specify your image path and booking ref here ---
IMAGE_PATH = r"C:\Users\User_\Downloads\Gemini_Generated_Image_vtxqchvtxqchvtxq.png"
BOOKING_REF = "TSK-000001"
# ---------------------------------------------------

SUPABASE_URL = (os.getenv("SUPABASE_URL") or "").rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
BUCKET = os.getenv("SUPABASE_MEDIA_BUCKET", "proxy-dot-task-media")

ALLOWED_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


def upload_proof_image(image_path: str, booking_ref: str) -> str:
    if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env")

    path = Path(image_path)
    if not path.is_file():
        raise FileNotFoundError(f"Image not found: {path}")

    ext = path.suffix.lower()
    mime_type = ALLOWED_TYPES.get(ext) or mimetypes.guess_type(path.name)[0]
    if mime_type not in ALLOWED_TYPES.values():
        raise ValueError(f"Unsupported image type for file: {path.name}")

    image_bytes = path.read_bytes()
    object_path = f"bookings/{booking_ref.strip().upper()}/MED-{uuid.uuid4().hex[:8]}{ext}"
    upload_url = f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{object_path}"

    headers = {
        "Authorization": f"Bearer {SUPABASE_SERVICE_ROLE_KEY}",
        "apikey": SUPABASE_SERVICE_ROLE_KEY,
        "Content-Type": mime_type,
        "x-upsert": "false",
    }

    with httpx.Client(timeout=30.0) as client:
        resp = client.post(upload_url, headers=headers, content=image_bytes)
        resp.raise_for_status()

    return object_path


if __name__ == "__main__":
    try:
        saved_path = upload_proof_image(IMAGE_PATH, BOOKING_REF)
        print(f"Uploaded successfully to '{BUCKET}': {saved_path}")
    except Exception as exc:
        print(f"Upload failed: {exc}", file=sys.stderr)
        sys.exit(1)