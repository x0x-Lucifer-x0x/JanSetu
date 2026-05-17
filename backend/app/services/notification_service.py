"""
notification_service.py
Sends SMS via Twilio free tier.
Falls back to console logging if Twilio keys not configured.
"""
import logging
from app.config import get_settings

settings = get_settings()
logger = logging.getLogger(__name__)


def send_sms(to_number: str, message: str) -> bool:
    """
    Send an SMS to a citizen.
    Returns True on success, False on failure.
    """
    # Normalise Indian numbers
    number = _normalise_number(to_number)
    if not number:
        logger.warning(f"Invalid phone number: {to_number}")
        return False

    if not all([settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN, settings.TWILIO_FROM_NUMBER]):
        # No Twilio configured — log only
        logger.info(f"[SMS MOCK] To: {number} | Message: {message}")
        return True

    try:
        from twilio.rest import Client
        client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        msg = client.messages.create(
            body=message,
            from_=settings.TWILIO_FROM_NUMBER,
            to=number,
        )
        logger.info(f"SMS sent to {number} — SID: {msg.sid}")
        return True
    except Exception as e:
        logger.error(f"SMS send failed to {number}: {e}")
        return False


def send_submission_sms(mobile: str, complaint_number: str, sla_label: str, citizen_name: str) -> bool:
    msg = (
        f"Dear {citizen_name}, your complaint {complaint_number} has been registered with "
        f"Surat Municipal Corporation. Expected resolution: {sla_label}. "
        f"Track at jansetu.smc.gov.in | Helpline: 155303"
    )
    return send_sms(mobile, msg[:160])


def send_assignment_sms(mobile: str, complaint_number: str, department: str) -> bool:
    msg = (
        f"Update on {complaint_number}: Your complaint has been assigned to "
        f"{department} for resolution. We will notify you once resolved. SMC JanSetu"
    )
    return send_sms(mobile, msg[:160])


def send_resolution_sms(mobile: str, complaint_number: str, citizen_name: str) -> bool:
    msg = (
        f"Dear {citizen_name}, your complaint {complaint_number} has been resolved by "
        f"Surat Municipal Corporation. Please confirm at jansetu.smc.gov.in or call 155303. SMC JanSetu"
    )
    return send_sms(mobile, msg[:160])


def send_sla_breach_sms(mobile: str, complaint_number: str) -> bool:
    msg = (
        f"Alert: Complaint {complaint_number} has exceeded its SLA deadline. "
        f"This has been escalated to the supervisor. We apologise for the delay. SMC JanSetu"
    )
    return send_sms(mobile, msg[:160])


def _normalise_number(number: str) -> str:
    """Convert 9876543210 or +919876543210 to E.164 format."""
    digits = "".join(filter(str.isdigit, number))
    if len(digits) == 10:
        return f"+91{digits}"
    elif len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    elif len(digits) == 13 and digits.startswith("091"):
        return f"+{digits[1:]}"
    return f"+{digits}" if digits else ""