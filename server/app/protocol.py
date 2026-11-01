"""Protocol envelope + per-type payload validation (SS4-SS6). Unknown fields ignored."""
from __future__ import annotations

import re
import uuid
from datetime import datetime

PROTOCOL_VERSION = "1.0"
KNOWN_TYPES = {
    "hello",
    "hello_ack",
    "report",
    "event",
    "ack",
    "query",
    "query_result",
    "status",
    "error",
    "sms_send",
    "sms_result",
    "photo_capture",
    "photo_result",
}
ERROR_CODES = {
    "INVALID_JSON",
    "INVALID_PAYLOAD",
    "UNSUPPORTED_VERSION",
    "DEVICE_BUSY",
    "CAMERA_UNAVAILABLE",
    "VLM_FAILURE",
    "QUERY_EXPIRED",
    "QUERY_TIMEOUT",
    "DEVICE_OFFLINE",
    "INTERNAL_ERROR",
}
DEVICE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
EVENT_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
SMS_ERRORS = {
    "SMS_PERMISSION_DENIED": "failed", "SMS_SIM_UNAVAILABLE": "failed",
    "SMS_POLICY_DENIED": "failed", "SMS_BUSY": "failed", "SMS_SEND_FAILED": "failed",
    "SMS_EXPIRED": "expired", "SMS_STATUS_UNKNOWN": "unknown",
}
PHOTO_ERRORS = {
    "PHOTO_SHARING_DISABLED", "DEVICE_BUSY", "CAMERA_UNAVAILABLE", "PHOTO_EXPIRED",
    "PHOTO_TOO_LARGE", "PHOTO_FORMAT_UNSUPPORTED", "PHOTO_INVALID_IMAGE", "PHOTO_HASH_MISMATCH",
    "PHOTO_UPLOAD_CONFLICT", "PHOTO_UPLOAD_FAILED", "PHOTO_REQUEST_CLOSED", "PHOTO_CONTENT_GONE",
    "DEVICE_OFFLINE", "INTERNAL_ERROR",
    "PHOTO_NOT_SUPPORTED", "PHOTO_RATE_LIMITED", "PHOTO_ACK_TIMEOUT", "PHOTO_TIMEOUT",
    "PHOTO_NOT_READY", "SERVER_RESTARTED", "INVALID_PAYLOAD",
    "PHOTO_RESOLUTION_EXCEEDED", "PHOTO_METADATA_FORBIDDEN", "PHOTO_TRAILING_DATA", "PHOTO_EMPTY_IMAGE",
    "PHOTO_LENGTH_REQUIRED", "PHOTO_LENGTH_INVALID", "PHOTO_LENGTH_MISMATCH",
    "PHOTO_CAPTURE_TIME_INVALID", "PHOTO_HASH_INVALID", "PHOTO_UPLOAD_TIMEOUT",
    "PHOTO_CONTENT_TYPE_INVALID",
}


def sms_uuid(value: object) -> bool:
    """Strict UUIDv4 for the opt-in SMS extension, without changing legacy queries."""
    try:
        return isinstance(value, str) and uuid.UUID(value).version == 4
    except (ValueError, AttributeError):
        return False


def _is_uuid(v: object) -> bool:
    try:
        uuid.UUID(str(v), version=4)
        return True
    except (ValueError, AttributeError):
        return False


def _has_tz(ts: str) -> bool:
    try:
        s = ts.replace("Z", "+00:00") if ts.endswith("Z") else ts
        return datetime.fromisoformat(s).tzinfo is not None
    except (ValueError, AttributeError):
        return False


def _len_ok(s: object, lo: int, hi: int) -> bool:
    return isinstance(s, str) and lo <= len(s) <= hi


def validate_envelope(msg: dict, url_device_id: str) -> str | None:
    """Returns error_code or None if envelope is valid."""
    for f in ("protocol_version", "type", "message_id", "device_id", "timestamp", "payload"):
        if f not in msg:
            return "INVALID_PAYLOAD"
    if "request_id" not in msg:
        return "INVALID_PAYLOAD"
    if msg["protocol_version"] != PROTOCOL_VERSION:
        return "UNSUPPORTED_VERSION"
    if not isinstance(msg["type"], str) or msg["type"] not in KNOWN_TYPES:
        return "INVALID_PAYLOAD"
    if not _is_uuid(msg["message_id"]):
        return "INVALID_PAYLOAD"
    if not isinstance(msg["device_id"], str) or not DEVICE_ID_RE.match(msg["device_id"]):
        return "INVALID_PAYLOAD"
    if msg["device_id"] != url_device_id:
        return "INVALID_PAYLOAD"
    if not isinstance(msg["timestamp"], str) or not _has_tz(msg["timestamp"]):
        return "INVALID_PAYLOAD"
    rid = msg["request_id"]
    if msg["type"] in ("sms_send", "sms_result", "photo_capture", "photo_result"):
        if not sms_uuid(rid) or not sms_uuid(msg["message_id"]):
            return "INVALID_PAYLOAD"
    elif msg["type"] in ("query", "query_result"):
        if not _is_uuid(rid):
            return "INVALID_PAYLOAD"
    elif rid is not None and not _is_uuid(rid):
        return "INVALID_PAYLOAD"
    if not isinstance(msg["payload"], dict):
        return "INVALID_PAYLOAD"
    return None


def validate_payload(type_: str, payload: dict) -> str | None:
    """Keep the existing protocol code; diagnostics never include received values."""
    return "INVALID_PAYLOAD" if payload_validation_issue(type_, payload) is not None else None


def payload_validation_issue(type_: str, payload: dict) -> str | None:
    """First invalid field and expected rule, safe for device errors/server logs."""
    if type_ == "hello":
        if not _len_ok(payload.get("app_version"), 1, 64):
            return "hello.app_version must be a string of 1..64 characters"
        caps = payload.get("capabilities", [])
        if not isinstance(caps, list) or not all(isinstance(c, str) for c in caps):
            return "hello.capabilities must be an array of strings"
        return None
    if type_ == "report":
        if not _len_ok(payload.get("text"), 1, 4000):
            return "report.text must be a string of 1..4000 characters"
        if payload.get("analysis_kind") != "periodic":
            return "report.analysis_kind must be periodic"
        if not isinstance(payload.get("capture_timestamp"), str) or not _has_tz(
            payload["capture_timestamp"]
        ):
            return "report.capture_timestamp must be an ISO 8601 string with timezone"
        im = payload.get("inference_ms")
        if not isinstance(im, int) or isinstance(im, bool) or im < 0:
            return "report.inference_ms must be an integer >= 0"
        return None
    if type_ == "event":
        if not isinstance(payload.get("event_code"), str) or not EVENT_CODE_RE.match(
            payload["event_code"]
        ):
            return "event.event_code must match [a-z][a-z0-9_]{0,63}"
        if payload.get("severity") not in ("info", "warning", "critical"):
            return "event.severity must be info, warning or critical"
        if not _len_ok(payload.get("text"), 1, 4000):
            return "event.text must be a string of 1..4000 characters"
        if not isinstance(payload.get("capture_timestamp"), str) or not _has_tz(
            payload["capture_timestamp"]
        ):
            return "event.capture_timestamp must be an ISO 8601 string with timezone"
        return None
    if type_ == "status":
        bp = payload.get("battery_percent")
        if bp is not None and (not isinstance(bp, int) or isinstance(bp, bool) or not 0 <= bp <= 100):
            return "status.battery_percent must be an integer 0..100 or null"
        ch = payload.get("charging")
        if ch is not None and not isinstance(ch, bool):
            return "status.charging must be a boolean or null"
        if payload.get("camera_state") not in ("ready", "unavailable"):
            return "status.camera_state must be ready or unavailable"
        if payload.get("vlm_state") not in ("idle", "busy", "error"):
            return "status.vlm_state must be idle, busy or error"
        return None
    if type_ == "ack":
        if not _is_uuid(payload.get("ack_message_id")):
            return "ack.ack_message_id must be a UUID"
        if payload.get("status") not in ("accepted", "duplicate"):
            return "ack.status must be accepted or duplicate"
        return None
    if type_ == "query_result":
        st = payload.get("status")
        if st == "success":
            if not _len_ok(payload.get("answer"), 1, 4000):
                return "query_result.answer must be a string of 1..4000 characters"
            if not isinstance(payload.get("capture_timestamp"), str) or not _has_tz(
                payload["capture_timestamp"]
            ):
                return "query_result.capture_timestamp must be an ISO 8601 string with timezone"
            im = payload.get("inference_ms")
            if not isinstance(im, int) or isinstance(im, bool) or im < 0:
                return "query_result.inference_ms must be an integer >= 0"
            return None
        if st == "error":
            if payload.get("error_code") not in ERROR_CODES:
                return "query_result.error_code must be a protocol error code"
            if not _len_ok(payload.get("error_message"), 1, 2000):
                return "query_result.error_message must be a string of 1..2000 characters"
            return None
        return "query_result.status must be success or error"
    if type_ == "error":
        if not isinstance(payload.get("error_code"), str) or payload["error_code"] not in ERROR_CODES:
            return "error.error_code must be a protocol error code"
        if not _len_ok(payload.get("error_message"), 1, 2000):
            return "error.error_message must be a string of 1..2000 characters"
        return None
    if type_ == "photo_result":
        if payload.get("status") == "error":
            code = payload.get("error_code")
            if not isinstance(code, str) or code not in PHOTO_ERRORS:
                return "photo_result.error_code must be a photo error code"
            if not _len_ok(payload.get("error_message"), 1, 500):
                return "photo_result.error_message must be a string of 1..500 characters"
        elif payload.get("status") == "success":
            if not isinstance(payload.get("capture_timestamp"), str) or not _has_tz(payload["capture_timestamp"]):
                return "photo_result.capture_timestamp must include timezone"
            length = payload.get("byte_length")
            if type(length) is not int or not 1 <= length <= 2097152:
                return "photo_result.byte_length must be an integer of 1..2097152"
            if not isinstance(payload.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", payload["sha256"]):
                return "photo_result.sha256 must be lowercase SHA256 hex"
        else:
            return "photo_result.status must be success or error"
        return None
    if type_ == "sms_result":
        if not sms_uuid(payload.get("command_message_id")):
            return "sms_result.command_message_id must be UUIDv4"
        status = payload.get("status")
        if status not in ("sent", "failed", "expired", "unknown"):
            return "sms_result.status must be sent, failed, expired or unknown"
        if not isinstance(payload.get("processed_at"), str) or not _has_tz(payload["processed_at"]):
            return "sms_result.processed_at must include timezone"
        if status != "sent":
            code = payload.get("error_code")
            if not isinstance(code, str) or SMS_ERRORS.get(code) != status:
                return "sms_result.error_code must match status"
            if not _len_ok(payload.get("error_message"), 1, 200):
                return "sms_result.error_message must be a string of 1..200 characters"
        return None
    return None  # hello_ack / query built by server; not accepted from device


def now_iso() -> str:
    from datetime import timezone

    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    return str(uuid.uuid4())


def build_hello_ack(
    device_id: str, query_timeout_sec: int, max_bytes: int, heartbeat_interval_sec: int = 30,
) -> dict:
    return {
        "protocol_version": PROTOCOL_VERSION,
        "type": "hello_ack",
        "message_id": _new_id(),
        "device_id": device_id,
        "timestamp": now_iso(),
        "request_id": None,
        "payload": {
            "heartbeat_interval_sec": heartbeat_interval_sec,
            "query_timeout_sec": query_timeout_sec,
            "max_message_bytes": max_bytes,
        },
    }


def build_ack(device_id: str, request_id: str | None, ack_id: str, status: str) -> dict:
    return {
        "protocol_version": PROTOCOL_VERSION,
        "type": "ack",
        "message_id": _new_id(),
        "device_id": device_id,
        "timestamp": now_iso(),
        "request_id": request_id,
        "payload": {"ack_message_id": ack_id, "status": status},
    }


def build_error(
    device_id: str, code: str, message: str, related: str | None, request_id: str | None = None
) -> dict:
    return {
        "protocol_version": PROTOCOL_VERSION,
        "type": "error",
        "message_id": _new_id(),
        "device_id": device_id,
        "timestamp": now_iso(),
        "request_id": request_id,
        "payload": {
            "error_code": code,
            "error_message": message,
            "related_message_id": related,
        },
    }


def build_query(
    device_id: str, request_id: str, prompt: str, timeout_sec: int, expires_at: str
) -> dict:
    return {
        "protocol_version": PROTOCOL_VERSION,
        "type": "query",
        "message_id": _new_id(),
        "device_id": device_id,
        "timestamp": now_iso(),
        "request_id": request_id,
        "payload": {
            "prompt": prompt,
            "capture_mode": "fresh_frame",
            "timeout_sec": timeout_sec,
            "expires_at": expires_at,
        },
    }
