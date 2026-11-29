import asyncio
from contextlib import asynccontextmanager
import hashlib
import hmac
import json
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from auth import (
    assert_booking_viewer_authorized,
    assert_runner_owns_booking,
    authenticate_admin,
    authenticate_runner,
    get_current_admin,
    get_current_runner,
    register_runner,
)
from config import (
    APP_SECRET,
    CORS_ORIGINS,
    VERIFY_TOKEN,
    WHATSAPP_ACCEPT_TEMPLATE,
    WHATSAPP_COMPLETE_TEMPLATE,
    WHATSAPP_TEMPLATE_LANG,
    log_startup_config,
)
from database import (
    cancel_booking,
    close_db_pool,
    complete_booking_by_runner,
    get_booking,
    get_latest_location,
    get_location_history,
    init_db_pool,
    insert_location,
    insert_media_record,
    list_admin_bookings,
    list_admin_runners,
    list_available_bookings,
    list_customer_bookings,
    list_media_records,
    list_runner_bookings,
    mark_webhook_event_seen,
    record_notification_result,
    update_runner_account_status,
)
from flows import handle_button, process_and_reply, process_location_reply
from media_storage import (
    MediaStorageError,
    MediaValidationError,
    build_safe_storage_path,
    create_signed_media_url,
    generate_media_id,
    upload_media_to_supabase,
    validate_media_upload,
)
from storage import accept_booking_by_runner
import whatsapp_client

log_startup_config()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db_pool()
    try:
        yield
    finally:
        close_db_pool()


origins = [
    "https://proxy-dot-frontend.diahook-virtual.workers.dev",
    "http://localhost:8788",
]

app = FastAPI(title="Proxy Dot Backend API", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

_bg: set[asyncio.Task] = set()


# --- Pydantic Schemas ---

class RunnerRegisterPayload(BaseModel):
    runner_name: str = Field(..., min_length=2, max_length=100)
    runner_phone: str = Field(..., min_length=8, max_length=20)
    password: str = Field(..., min_length=6, max_length=128)


class RunnerLoginPayload(BaseModel):
    runner_phone: str = Field(..., min_length=8, max_length=20)
    password: str = Field(..., min_length=6, max_length=128)


class LocationSubmitPayload(BaseModel):
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    accuracy: Optional[float] = Field(default=None, ge=0.0)
    timestamp: Optional[str] = None


class CancelBookingPayload(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=240)
    customer_whatsapp: Optional[str] = Field(default=None, max_length=24)


class AdminLoginPayload(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=128)


class RunnerStatusUpdatePayload(BaseModel):
    account_status: str = Field(..., pattern="^(ACTIVE|SUSPENDED|INACTIVE)$")


# --- Auth & WhatsApp Notification Helpers ---

def _is_valid_admin_request(request: Request) -> bool:
    auth_header = request.headers.get("authorization") if request else None
    if not auth_header or not auth_header.lower().startswith("bearer "):
        return False
    token = auth_header.split(" ", 1)[1].strip()
    if not token:
        return False
    try:
        admin = get_current_admin(auth_header)
        return bool(admin)
    except Exception:
        try:
            admin = get_current_admin(token)
            return bool(admin)
        except Exception:
            return False


async def _send_whatsapp_with_optional_template(
    recipient: str,
    body_text: str,
    template_name: Optional[str],
    template_params: list[str],
) -> tuple[bool, Optional[str]]:
    """
    Reuses existing whatsapp_client functions. If a Meta template name is configured
    and send_template exists, uses it; otherwise sends free-form text via send_text.
    """
    try:
        if template_name and hasattr(whatsapp_client, "send_template"):
            ok = await whatsapp_client.send_template(
                recipient,
                template_name,
                language_code=WHATSAPP_TEMPLATE_LANG,
                body_params=template_params,
            )
            if ok:
                return True, None
        sent = await whatsapp_client.send_text(recipient, body_text)
        if sent is False:
            return False, "WhatsApp Cloud API returned non-success status"
        return True, None
    except Exception as ex:
        return False, str(ex)


async def _notify_customer_on_accept(booking: dict) -> None:
    ref = booking["ref"]
    customer = booking["customer_whatsapp"]
    runner_name = booking.get("runner_name") or "Assigned Runner"
    runner_contact = booking.get("runner_contact") or "Available on dashboard"

    # Prevent duplicate WhatsApp notifications if already SENT
    if booking.get("notifications", {}).get("accept_status") == "SENT":
        print(f"[notify] accept notification already SENT for {ref}, skipping duplicate")
        return
    task_type = (booking.get("parsed_request") or {}).get("category", "General")

    message = ("Your Proxy Dot task has been accepted!\n"
        f"Task ID: {ref}\n"
        f"Task Type: {task_type}\n\n"
        f"Runner: {runner_name}\n"
        f"Contact: {runner_contact}\n"
        "You can contact your assigned runner directly for coordination.\n"
        "To cancel any task : cancel task_id\n"
        "Proxy Dot — Your Personal Proxy."
    )
    ok, err = await _send_whatsapp_with_optional_template(
        recipient=customer,
        body_text=message,
        template_name=WHATSAPP_ACCEPT_TEMPLATE,
        template_params=[ref, runner_name, runner_contact],
    )
    if ok:
        record_notification_result(ref, "accept", "SENT", None)
        print(f"[notify] accept WhatsApp sent for {ref}")
    else:
        record_notification_result(ref, "accept", "FAILED", err)
        print(f"[notify] accept WhatsApp failed for {ref}: {err}")


async def _notify_customer_on_complete(booking: dict) -> None:
    ref = booking["ref"]
    customer = booking["customer_whatsapp"]
    runner_name = booking.get("runner_name") or "Assigned Runner"

    if booking.get("notifications", {}).get("complete_status") == "SENT":
        print(f"[notify] complete notification already SENT for {ref}, skipping duplicate")
        return

    body_text = (
        f"Your Proxy Dot task ({ref}) has been completed!\n"
        f"Runner: {runner_name}\n"
        "Tap below to view any uploaded proof and task details on your dashboard."
    )
    track_url = "https://proxy-dot-frontend.diahook-virtual.workers.dev/#track"

    ok, err = False, None
    try:
        if WHATSAPP_COMPLETE_TEMPLATE and hasattr(whatsapp_client, "send_template"):
            ok = bool(
                await whatsapp_client.send_template(
                    customer,
                    WHATSAPP_COMPLETE_TEMPLATE,
                    language_code=WHATSAPP_TEMPLATE_LANG,
                    body_params=[ref, runner_name],
                )
            )
            if not ok:
                err = "WhatsApp Cloud API returned non-success status for template"
        elif hasattr(whatsapp_client, "send_cta_url"):
            ok = bool(
                await whatsapp_client.send_cta_url(
                    to=customer,
                    body=body_text,
                    button_text="View Proof & Task",
                    url=track_url,
                    footer="Proxy Dot — Your Personal Proxy",
                )
            )
            if not ok:
                err = "WhatsApp Cloud API returned non-success status for CTA URL"
        else:
            fallback_msg = (
                f"{body_text}\n\n"
                f"{track_url}\n\n"
                "Proxy Dot — Your Personal Proxy."
            )
            sent = await whatsapp_client.send_text(customer, fallback_msg)
            ok = sent is not False
            if not ok:
                err = "WhatsApp Cloud API returned non-success status"
    except Exception as ex:
        ok, err = False, str(ex)

    if ok:
        record_notification_result(ref, "complete", "SENT", None)
        print(f"[notify] complete WhatsApp sent for {ref}")
    else:
        record_notification_result(ref, "complete", "FAILED", err)
        print(f"[notify] complete WhatsApp failed for {ref}: {err}")
# --- Health & Auth Endpoints ---

@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.post("/runners/register", status_code=status.HTTP_201_CREATED)
async def runner_register(payload: RunnerRegisterPayload):
    try:
        runner = register_runner(payload.runner_name, payload.runner_phone, payload.password)
        return {"status": "ok", "runner": runner}
    except Exception as ex:
        if "unique" in str(ex).lower() or "duplicate" in str(ex).lower():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Runner phone already registered")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to register runner")


@app.post("/runners/login")
async def runner_login(payload: RunnerLoginPayload):
    auth_data = authenticate_runner(payload.runner_phone, payload.password)
    if not auth_data:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid runner phone or password")
    return auth_data


# --- Admin Endpoints ---

@app.post("/admin/login")
async def admin_login(payload: AdminLoginPayload):
    auth_data = authenticate_admin(payload.username, payload.password)
    if not auth_data:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid admin credentials")
    return auth_data


@app.get("/admin/runners")
async def admin_list_runners(_admin: dict = Depends(get_current_admin)):
    return {"runners": list_admin_runners()}


@app.get("/admin/bookings")
async def admin_list_bookings(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    category_filter: Optional[str] = Query(default=None, alias="category"),
    _admin: dict = Depends(get_current_admin),
):
    return {"bookings": list_admin_bookings(status_filter=status_filter, category_filter=category_filter)}


@app.patch("/admin/runners/{runner_id}/status")
async def admin_update_runner_status(
    runner_id: str,
    payload: RunnerStatusUpdatePayload,
    _admin: dict = Depends(get_current_admin),
):
    updated = update_runner_account_status(runner_id.strip().upper(), payload.account_status)
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Runner {runner_id} not found")
    return {"status": "ok", "runner": updated}


# --- Booking & Task Endpoints ---

@app.get("/bookings/available")
async def get_available_bookings(_runner: dict = Depends(get_current_runner)):
    return {"bookings": list_available_bookings()}


@app.get("/bookings/my-tasks")
async def get_my_runner_tasks(runner: dict = Depends(get_current_runner)):
    return {"bookings": list_runner_bookings(runner["runner_id"])}


@app.get("/bookings/customer/{customer_whatsapp}")
async def get_customer_booking_history(customer_whatsapp: str):
    clean_phone = customer_whatsapp.strip().lstrip("+")
    if not clean_phone:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid customer identifier")
    return {"bookings": list_customer_bookings(clean_phone)}


@app.get("/bookings/{ref}")
async def get_booking_detail(
    ref: str,
    customer_whatsapp: Optional[str] = Query(default=None),
    authorization: Optional[str] = Query(default=None),  # ignored; header used below
    request: Request = None,
):
    clean_ref = ref.strip().upper()
    booking = get_booking(clean_ref)
    if not booking:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Booking {clean_ref} not found")

    runner: Optional[dict] = None
    auth_header = request.headers.get("authorization") if request else None
    if auth_header:
        runner = get_current_runner(auth_header)

    assert_booking_viewer_authorized(booking, runner=runner, customer_whatsapp=customer_whatsapp)
    return {"booking": booking}


@app.post("/bookings/{ref}/accept")
async def runner_accept_booking(ref: str, runner: dict = Depends(get_current_runner)):
    clean_ref = ref.strip().upper()
    outcome, booking = await accept_booking_by_runner(clean_ref, runner)

    if outcome == "NOT_FOUND" or not booking:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Booking {clean_ref} not found")
    if outcome == "CONFLICT":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Booking {clean_ref} is not available (current status: {booking['status']})",
        )

    # Send WhatsApp notification only after successful DB assignment
    await _notify_customer_on_accept(booking)
    refreshed = get_booking(clean_ref) or booking
    return {"status": "ok", "acceptance_state": outcome, "booking": refreshed}


@app.post("/bookings/{ref}/complete")
async def runner_complete_booking(ref: str, runner: dict = Depends(get_current_runner)):
    clean_ref = ref.strip().upper()
    outcome, booking = complete_booking_by_runner(clean_ref, runner["runner_id"])

    if outcome == "NOT_FOUND" or not booking:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Booking {clean_ref} not found")
    if outcome == "FORBIDDEN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the assigned runner can complete this task")
    if outcome == "INVALID_STATE":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot complete booking in status {booking['status']}",
        )

    await _notify_customer_on_complete(booking)
    refreshed = get_booking(clean_ref) or booking
    return {"status": "ok", "completion_state": outcome, "booking": refreshed}


@app.post("/bookings/{ref}/cancel")
async def cancel_booking_endpoint(
    ref: str,
    payload: CancelBookingPayload,
    runner: dict = Depends(get_current_runner),
):
    clean_ref = ref.strip().upper()
    outcome, booking = cancel_booking(
        clean_ref,
        reason=payload.reason,
        actor_runner_id=runner["runner_id"],
    )
    if outcome == "NOT_FOUND" or not booking:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Booking {clean_ref} not found")
    if outcome == "FORBIDDEN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the assigned runner can cancel this booking")
    if outcome == "INVALID_STATE":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Cannot cancel booking in status {booking['status']}")

    return {"status": "ok", "cancellation_state": outcome, "booking": booking}


# --- Foreground GPS Location Endpoints ---

@app.post("/bookings/{ref}/location", status_code=status.HTTP_201_CREATED)
async def submit_runner_location(
    ref: str,
    payload: LocationSubmitPayload,
    runner: dict = Depends(get_current_runner),
):
    clean_ref = ref.strip().upper()
    booking = get_booking(clean_ref)
    if not booking:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Booking {clean_ref} not found")

    assert_runner_owns_booking(booking, runner["runner_id"])

    if booking["status"] in ("COMPLETED", "CANCELLED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Location tracking stopped because booking is {booking['status']}",
        )
    if booking["status"] != "ACCEPTED" and booking["status"] != "IN_PROGRESS":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Runner must accept the booking before submitting location updates",
        )

    loc_record = insert_location(
        booking_ref=clean_ref,
        runner_id=runner["runner_id"],
        latitude=payload.latitude,
        longitude=payload.longitude,
        accuracy=payload.accuracy,
    )
    return {"status": "ok", "tracking_mode": "foreground_only", "location": loc_record}


@app.get("/bookings/{ref}/location")
async def read_latest_runner_location(
    ref: str,
    request: Request,
    customer_whatsapp: Optional[str] = Query(default=None),
):
    clean_ref = ref.strip().upper()
    booking = get_booking(clean_ref)
    if not booking:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Booking {clean_ref} not found")

    runner = get_current_runner(request.headers.get("authorization")) if request.headers.get("authorization") else None
    assert_booking_viewer_authorized(booking, runner=runner, customer_whatsapp=customer_whatsapp)

    latest = get_latest_location(clean_ref)
    return {
        "booking_ref": clean_ref,
        "booking_status": booking["status"],
        "tracking_active": booking["status"] in ("ACCEPTED", "IN_PROGRESS"),
        "location": latest,
    }


@app.get("/bookings/{ref}/location/history")
async def read_runner_location_history(
    ref: str,
    request: Request,
    customer_whatsapp: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
):
    clean_ref = ref.strip().upper()
    booking = get_booking(clean_ref)
    if not booking:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Booking {clean_ref} not found")

    if not _is_valid_admin_request(request):
        runner = (
            get_current_runner(request.headers.get("authorization"))
            if request.headers.get("authorization")
            else None
        )
        assert_booking_viewer_authorized(
            booking, runner=runner, customer_whatsapp=customer_whatsapp
        )

    return {
        "booking_ref": clean_ref,
        "history": get_location_history(clean_ref, limit=limit),
    }


# --- Media Upload & Retrieval Endpoints (Private Supabase Storage + Signed URLs) ---

@app.post("/bookings/{ref}/media", status_code=status.HTTP_201_CREATED)
async def upload_booking_media(
    ref: str,
    file: UploadFile = File(...),
    description: Optional[str] = Form(default=None),
    runner: dict = Depends(get_current_runner),
):
    clean_ref = ref.strip().upper()
    booking = get_booking(clean_ref)
    if not booking:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Booking {clean_ref} not found")

    assert_runner_owns_booking(booking, runner["runner_id"])

    if booking["status"] not in ("ACCEPTED", "IN_PROGRESS", "COMPLETED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot upload media while booking status is {booking['status']}",
        )

    raw_bytes = await file.read()
    try:
        media_type, mime_type, ext = validate_media_upload(file.content_type, raw_bytes)
    except MediaValidationError as ex:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ex))

    media_id = generate_media_id()
    storage_path = build_safe_storage_path(clean_ref, media_id, ext)

    try:
        await upload_media_to_supabase(storage_path, raw_bytes, mime_type)
    except MediaStorageError as ex:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(ex))

    record = insert_media_record(
        media_id=media_id,
        booking_ref=clean_ref,
        runner_id=runner["runner_id"],
        storage_path=storage_path,
        media_type=media_type,
        mime_type=mime_type,
        file_size_bytes=len(raw_bytes),
        description=(description or "").strip()[:240] or None,
    )
    signed_url = await create_signed_media_url(storage_path)
    return {"status": "ok", "media": {**record, "signed_url": signed_url}}


@app.get("/bookings/{ref}/media")
async def list_booking_media(
    ref: str,
    request: Request,
    customer_whatsapp: Optional[str] = Query(default=None),
):
    clean_ref = ref.strip().upper()
    booking = get_booking(clean_ref)
    if not booking:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Booking {clean_ref} not found")

    if not _is_valid_admin_request(request):
        runner = (
            get_current_runner(request.headers.get("authorization"))
            if request.headers.get("authorization")
            else None
        )
        assert_booking_viewer_authorized(
            booking, runner=runner, customer_whatsapp=customer_whatsapp
        )

    records = list_media_records(clean_ref)
    enriched = []
    for rec in records:
        signed_url = await create_signed_media_url(rec["storage_path"])
        enriched.append({**rec, "signed_url": signed_url})
    return {"booking_ref": clean_ref, "media": enriched}


# --- WhatsApp Webhook Endpoints (Preserved) ---

@app.get("/webhook")
async def verify_webhook(
    hub_mode: str = Query(None, alias="hub.mode"),
    hub_challenge: str = Query(None, alias="hub.challenge"),
    hub_verify_token: str = Query(None, alias="hub.verify_token"),
):
    if hub_mode == "subscribe" and hub_verify_token == VERIFY_TOKEN:
        return PlainTextResponse(hub_challenge, status_code=200)
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Verification token mismatch")


@app.post("/webhook")
async def receive_webhook(request: Request):
    raw = await request.body()
    if APP_SECRET:
        expected = "sha256=" + hmac.new(APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, request.headers.get("x-hub-signature-256", "")):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Bad signature")
    try:
        body = json.loads(raw)
    except json.JSONDecodeError:
        return {"status": "invalid_json"}

    for entry in body.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []):
                msg_id = msg.get("id")
                sender, mtype = msg.get("from"), msg.get("type")
                if not mark_webhook_event_seen(msg_id, sender, mtype):
                    continue

                if mtype == "text":
                    coro = process_and_reply(sender, msg["text"]["body"].strip())
                elif mtype == "location":
                    coro = process_location_reply(sender, msg.get("location", {}))
                elif mtype == "interactive":
                    coro = handle_button(sender, msg["interactive"].get("button_reply", {}).get("id", ""))
                else:
                    coro = whatsapp_client.send_text(
                        sender,
                        "Kripya apni request text mein likhein ya location ke liye 📎 *Location Pin* bhejein 🙏",
                    )

                task = asyncio.create_task(coro)
                _bg.add(task)
                task.add_done_callback(_bg.discard)
    return {"status": "success"}
