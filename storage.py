from typing import Optional

from database import atomic_accept_booking, insert_booking


async def save_new_booking(ref: str, customer: str, parsed: dict, quote: dict) -> dict:
    return insert_booking(ref=ref, customer=customer, parsed=parsed, quote=quote)


async def accept_booking_by_runner(ref: str, runner: dict) -> tuple[str, Optional[dict]]:
    return atomic_accept_booking(ref=ref, runner=runner)