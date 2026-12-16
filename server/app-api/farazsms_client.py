import json
import os
import urllib.request

API_URL = os.environ.get("FARAZSMS_API_URL", "https://api.iranpayamak.com/ws/v1/sms/pattern").strip()
API_KEY = os.environ.get("FARAZSMS_API_KEY", "").strip()
PATTERN_CODE = os.environ.get("FARAZSMS_PATTERN_CODE", "").strip()
PATTERN_REGISTER = os.environ.get("FARAZSMS_PATTERN_REGISTER", "").strip()
PATTERN_PASSWORD = os.environ.get("FARAZSMS_PATTERN_PASSWORD", "").strip()
PATTERN_TRANSFER = os.environ.get("FARAZSMS_PATTERN_TRANSFER", "").strip()
LINE_NUMBER = os.environ.get("FARAZSMS_LINE_NUMBER", "90008361").strip() or "90008361"
NUMBER_FORMAT = os.environ.get("FARAZSMS_NUMBER_FORMAT", "english").strip() or "english"
OTP_VARIABLE = os.environ.get("FARAZSMS_OTP_VARIABLE", "code").strip() or "code"
MODE = os.environ.get("FARAZSMS_MODE", "mock").strip().lower()


def _pattern_for(purpose):
    purpose = str(purpose or "register").strip().lower()
    specific = {
        "register": PATTERN_REGISTER,
        "password": PATTERN_PASSWORD,
        "transfer": PATTERN_TRANSFER,
    }.get(purpose, "")
    return specific or PATTERN_CODE


def is_mock(pattern=None):
    pattern = PATTERN_CODE if pattern is None else pattern
    if MODE in ("mock", "test", "dev", "debug"):
        return True
    if os.environ.get("DISABLE_SMS", "").strip().lower() in ("1", "true", "yes", "on"):
        return True
    return not API_KEY or not pattern or "REPLACE_WITH" in API_KEY or "REPLACE_WITH" in pattern


def send_otp(phone, code, purpose="register"):
    pattern = _pattern_for(purpose)
    if is_mock(pattern):
        return {"sent": True, "mock": True}

    payload = {
        "code": pattern,
        "recipient": phone,
        "attributes": {OTP_VARIABLE: str(code)},
        "line_number": LINE_NUMBER,
        "number_format": NUMBER_FORMAT,
    }
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Api-Key": API_KEY,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "BazarBan/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = response.read().decode("utf-8", "replace")
        data = json.loads(body)
        if str(data.get("status", "")).lower() != "success":
            return {"sent": False, "mock": False}
        return {"sent": True, "mock": False}
    except Exception:
        return {"sent": False, "mock": False}
