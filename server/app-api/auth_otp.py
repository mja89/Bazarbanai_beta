import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import uuid

import db_schema
import farazsms_client

AUTH_SECRET = (
    os.environ.get("AUTH_SECRET")
    or os.environ.get("VIP_SECRET")
    or os.environ.get("BOT_API_SECRET")
    or uuid.uuid4().hex
)
OTP_LENGTH = 4
OTP_TTL_SECONDS = 300
OTP_RESEND_SECONDS = 120
OTP_MAX_ATTEMPTS = 5
VERIFY_TOKEN_TTL_SECONDS = 600
PBKDF2_ROUNDS = 120000

_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_ARABIC_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")


def _db():
    conn = db_schema.get_db()
    conn.row_factory = db_schema.sqlite3.Row
    return conn


def normalize_phone(phone):
    value = str(phone or "").strip().translate(_ARABIC_DIGITS)
    value = re.sub(r"[\s\-()]", "", value)
    if value.startswith("+98"):
        value = "0" + value[3:]
    elif value.startswith("0098"):
        value = "0" + value[4:]
    elif value.startswith("98") and len(value) == 12:
        value = "0" + value[2:]
    if not re.fullmatch(r"09\d{9}", value):
        return ""
    return value


def _hash_code(code):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", str(code).encode(), salt, PBKDF2_ROUNDS)
    return salt.hex() + "$" + digest.hex()


def _check_code(code, stored):
    try:
        salt_hex, digest_hex = str(stored or "").split("$", 1)
        salt = bytes.fromhex(salt_hex)
        expected = hashlib.pbkdf2_hmac("sha256", str(code).encode(), salt, PBKDF2_ROUNDS).hex()
        return hmac.compare_digest(expected, digest_hex)
    except (ValueError, TypeError):
        return False


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", str(password).encode(), salt, PBKDF2_ROUNDS)
    return "pbkdf2_sha256$%d$%s$%s" % (PBKDF2_ROUNDS, salt.hex(), digest.hex())


def check_password(password, stored):
    try:
        algorithm, rounds, salt_hex, digest_hex = str(stored or "").split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = hashlib.pbkdf2_hmac(
            "sha256", str(password).encode(), salt, int(rounds)
        ).hex()
        return hmac.compare_digest(expected, digest_hex)
    except (ValueError, TypeError):
        return False


def _b64(data):
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(data):
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _make_verify_token(phone, purpose="register"):
    payload = json.dumps(
        {
            "phone": phone,
            "purpose": purpose,
            "exp": int(time.time()) + VERIFY_TOKEN_TTL_SECONDS,
        },
        separators=(",", ":"),
    ).encode("utf-8")
    encoded = _b64(payload)
    sig = hmac.new(AUTH_SECRET.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return encoded + "." + sig


def validate_verify_token(token, expected_purpose=None):
    try:
        encoded, sig = str(token or "").split(".", 1)
        expected = hmac.new(AUTH_SECRET.encode(), encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return ""
        payload = json.loads(_unb64(encoded))
        if int(payload.get("exp", 0)) < int(time.time()):
            return ""
        purpose = str(payload.get("purpose", "register"))
        if expected_purpose and purpose != expected_purpose:
            return ""
        return normalize_phone(payload.get("phone", ""))
    except (ValueError, TypeError, json.JSONDecodeError):
        return ""


def request_otp(phone, purpose="register"):
    phone = normalize_phone(phone)
    purpose = str(purpose or "register").strip().lower() or "register"
    if not phone:
        return {"success": False, "message": "شماره همراه معتبر نیست"}
    if purpose == "register":
        conn = _db()
        try:
            existing = _registered_user_row(conn, phone)
        finally:
            conn.close()
        if existing is not None:
            return {
                "success": False,
                "code": "USER_EXISTS",
                "message": "این شماره قبلاً ثبت نام کرده است؛ از ورود استفاده کنید",
            }
    now = int(time.time())
    conn = _db()
    try:
        row = conn.execute(
            "SELECT expires_at, last_sent_at FROM otp_codes WHERE phone = ?", (phone,)
        ).fetchone()
        if row and now - int(row["last_sent_at"] or 0) < OTP_RESEND_SECONDS:
            retry_after = max(1, OTP_RESEND_SECONDS - (now - int(row["last_sent_at"] or 0)))
            return {
                "success": False,
                "message": "برای درخواست مجدد کد باید ۲ دقیقه صبر کنید",
                "retry_after": retry_after,
            }
        code = ("%%0%dd" % OTP_LENGTH) % secrets.randbelow(10 ** OTP_LENGTH)
        conn.execute(
            """INSERT INTO otp_codes (phone, code_hash, expires_at, attempts, last_sent_at, created_at)
               VALUES (?, ?, ?, 0, ?, ?)
               ON CONFLICT(phone) DO UPDATE SET
                   code_hash = excluded.code_hash,
                   expires_at = excluded.expires_at,
                   attempts = 0,
                   last_sent_at = excluded.last_sent_at,
                   created_at = excluded.created_at""",
            (phone, _hash_code(code), now + OTP_TTL_SECONDS, now, now),
        )
        conn.commit()
    finally:
        conn.close()

    result = farazsms_client.send_otp(phone, code, purpose)
    if not result.get("sent"):
        conn = _db()
        try:
            conn.execute("DELETE FROM otp_codes WHERE phone = ?", (phone,))
            conn.commit()
        finally:
            conn.close()
        return {"success": False, "message": "ارسال کد تایید ناموفق بود؛ لطفاً دوباره تلاش کنید"}

    response = {
        "success": True,
        "message": "کد تایید ارسال شد",
        "mock": bool(result.get("mock")),
        "retry_after": OTP_RESEND_SECONDS,
    }
    if result.get("mock"):
        response["dev_code"] = code
    return response


def verify_otp(phone, code, purpose="register"):
    phone = normalize_phone(phone)
    code = str(code or "").strip().translate(_ARABIC_DIGITS)
    if not phone or not code:
        return {"success": False, "message": "شماره یا کد تایید ناقص است"}
    if len(code) != OTP_LENGTH or not code.isdigit():
        return {"success": False, "message": "کد تایید باید ۴ رقم باشد"}
    conn = _db()
    try:
        row = conn.execute(
            "SELECT code_hash, expires_at, attempts FROM otp_codes WHERE phone = ?", (phone,)
        ).fetchone()
        if row is None:
            return {"success": False, "message": "کد تایید یافت نشد؛ دوباره درخواست کنید"}
        if int(row["expires_at"] or 0) < int(time.time()):
            conn.execute("DELETE FROM otp_codes WHERE phone = ?", (phone,))
            conn.commit()
            return {"success": False, "message": "کد تایید منقضی شد؛ دوباره درخواست کنید"}
        if int(row["attempts"] or 0) >= OTP_MAX_ATTEMPTS:
            conn.execute("DELETE FROM otp_codes WHERE phone = ?", (phone,))
            conn.commit()
            return {"success": False, "message": "تعداد تلاشها بیش از حد مجاز است؛ دوباره درخواست کنید"}
        if not _check_code(code, row["code_hash"]):
            conn.execute(
                "UPDATE otp_codes SET attempts = attempts + 1 WHERE phone = ?", (phone,)
            )
            conn.commit()
            return {"success": False, "message": "کد تایید اشتباه است"}
        conn.execute("DELETE FROM otp_codes WHERE phone = ?", (phone,))
        conn.commit()
    finally:
        conn.close()
    return {
        "success": True,
        "message": "شماره همراه تایید شد",
        "verify_token": _make_verify_token(phone, purpose),
    }


def _new_user_code(conn):
    for _ in range(12):
        code = "%08d" % secrets.randbelow(100000000)
        if conn.execute("SELECT 1 FROM users WHERE code = ?", (code,)).fetchone() is None:
            return code
    return uuid.uuid4().hex[:8].upper()


def _row_to_profile(row):
    if row is None:
        return {
            "registered": False,
            "phone": "",
            "full_name": "",
            "email": "",
            "subscribed": False,
            "subscription_type": "",
            "expires_at": None,
            "days_left": None,
            "recovery_code": "",
        }
    expires_at = row["expires_at"]
    now = int(time.time())
    subscribed = False
    days_left = None
    if expires_at is None:
        subscribed = True
    else:
        try:
            expires_at = int(expires_at)
            subscribed = expires_at > now
            days_left = max(0, (expires_at - now + 86399) // 86400)
        except (TypeError, ValueError):
            expires_at = None
            subscribed = True
    return {
        "registered": bool(row["phone_verified"] or row["password_hash"]),
        "phone": row["phone"] or "",
        "full_name": row["full_name"] or "",
        "email": row["email"] or "",
        "subscribed": subscribed,
        "subscription_type": row["subscription_type"] or row["plan"] or "",
        "expires_at": expires_at,
        "days_left": days_left,
        "recovery_code": row["code"] or "",
    }


def get_user_by_device(device_id):
    device_id = str(device_id or "").strip()
    if not device_id:
        return _row_to_profile(None)
    conn = _db()
    try:
        row = conn.execute(
            """SELECT * FROM users WHERE device_id = ?
               ORDER BY CASE WHEN expires_at IS NULL THEN 1 ELSE 0 END DESC, expires_at DESC
               LIMIT 1""",
            (device_id,),
        ).fetchone()
        return _row_to_profile(row)
    finally:
        conn.close()


def get_user_by_phone(phone):
    phone = normalize_phone(phone)
    if not phone:
        return _row_to_profile(None)
    conn = _db()
    try:
        row = conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
        return _row_to_profile(row)
    finally:
        conn.close()


def login_user(phone, password, device_id=""):
    phone = normalize_phone(phone)
    device_id = str(device_id or "").strip()
    if not phone or not password:
        return {"success": False, "message": "شماره همراه و رمز عبور را وارد کنید"}
    conn = _db()
    try:
        row = conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
        if row is None or not check_password(password, row["password_hash"]):
            return {"success": False, "message": "شماره همراه یا رمز عبور اشتباه است"}
        if device_id and row["device_id"] and row["device_id"] != device_id:
            return {
                "success": False,
                "code": "DEVICE_MISMATCH",
                "message": "شناسه دستگاه با شناسه ثبت شده مطابقت ندارد",
            }
        if device_id:
            other = conn.execute(
                "SELECT phone FROM users WHERE device_id = ? AND phone <> ?",
                (device_id, phone),
            ).fetchone()
            if other is not None:
                return {"success": False, "message": "این دستگاه به حساب دیگری متصل است"}
            conn.execute(
                "UPDATE users SET device_id = ?, updated_at = ? WHERE phone = ?",
                (device_id, int(time.time()), phone),
            )
        else:
            conn.execute(
                "UPDATE users SET updated_at = ? WHERE phone = ?",
                (int(time.time()), phone),
            )
        conn.commit()
        profile = _row_to_profile(
            conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
        )
    finally:
        conn.close()
    return {"success": True, "message": "ورود با موفقیت انجام شد", "user": profile}


def logout_device(device_id):
    device_id = str(device_id or "").strip()
    if not device_id:
        return {"success": False, "message": "شناسه دستگاه معتبر نیست"}
    conn = _db()
    try:
        conn.execute(
            "UPDATE users SET device_id = NULL, updated_at = ? WHERE device_id = ?",
            (int(time.time()), device_id),
        )
        conn.commit()
    finally:
        conn.close()
    return {"success": True, "message": "خروج از حساب انجام شد"}


def register_user(verify_token, full_name, email, password, device_id=""):
    phone = validate_verify_token(verify_token, "register")
    if not phone:
        return {"success": False, "message": "کد تایید معتبر نیست یا منقضی شده است"}
    full_name = str(full_name or "").strip()
    email = str(email or "").strip().lower() or None
    password = str(password or "")
    device_id = str(device_id or "").strip()

    if not full_name:
        return {"success": False, "message": "نام و نام خانوادگی را وارد کنید"}
    if len(password) < 8:
        return {"success": False, "message": "رمز عبور باید حداقل ۸ کاراکتر باشد"}
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return {"success": False, "message": "ایمیل معتبر نیست"}

    conn = _db()
    try:
        existing_device = conn.execute(
            "SELECT phone FROM users WHERE device_id = ? AND phone IS NOT ?",
            (device_id, phone),
        ).fetchone() if device_id else None
        if existing_device is not None:
            return {"success": False, "message": "این دستگاه قبلاً با شماره دیگری ثبت شده است"}
        if email:
            email_owner = conn.execute(
                "SELECT phone FROM users WHERE lower(email) = ? AND phone IS NOT ?",
                (email, phone),
            ).fetchone()
            if email_owner is not None:
                return {"success": False, "message": "این ایمیل قبلاً با شماره دیگری ثبت شده است"}
        row = conn.execute(
            "SELECT code, password_hash FROM users WHERE phone = ?", (phone,)
        ).fetchone()
        if row is not None and row["password_hash"]:
            return {"success": False, "message": "این شماره قبلاً ثبت نام کرده است؛ از ورود استفاده کنید"}
        password_hash = hash_password(password)
        now = int(time.time())
        if row is None:
            code = _new_user_code(conn)
            conn.execute(
                """INSERT INTO users
                   (code, device_id, full_name, email, phone, password_hash,
                    status, phone_verified, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'active', 1, ?, ?)""",
                (code, device_id or None, full_name, email, phone, password_hash, now, now),
            )
        else:
            code = row["code"] or _new_user_code(conn)
            conn.execute(
                """UPDATE users SET
                   device_id = COALESCE(?, device_id),
                   full_name = ?, email = ?, password_hash = ?,
                   phone_verified = 1, updated_at = ?
                   WHERE phone = ?""",
                (device_id or None, full_name, email, password_hash, now, phone),
            )
        conn.commit()
        profile = _row_to_profile(
            conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
        )
    finally:
        conn.close()
    return {"success": True, "message": "ثبت نام با موفقیت انجام شد", "user": profile}


def _registered_user_row(conn, phone):
    return conn.execute(
        """SELECT * FROM users
           WHERE phone = ? AND password_hash IS NOT NULL AND password_hash <> ''""",
        (phone,),
    ).fetchone()


def request_recovery(phone, purpose):
    phone = normalize_phone(phone)
    purpose = str(purpose or "").strip()
    if not phone:
        return {"success": False, "message": "شماره همراه معتبر نیست"}
    if purpose not in ("transfer", "password"):
        return {"success": False, "message": "درخواست نامعتبر است"}
    conn = _db()
    try:
        row = _registered_user_row(conn, phone)
    finally:
        conn.close()
    if row is None:
        return {"success": False, "message": "حساب کاربری با این شماره یافت نشد"}
    return request_otp(phone, purpose)


def verify_recovery(phone, code, purpose):
    phone = normalize_phone(phone)
    purpose = str(purpose or "").strip()
    if purpose not in ("transfer", "password"):
        return {"success": False, "message": "درخواست نامعتبر است"}
    return verify_otp(phone, code, purpose)


def transfer_device(phone, token, device_id):
    phone = normalize_phone(phone)
    token_phone = validate_verify_token(token, "transfer")
    device_id = str(device_id or "").strip()
    if not phone or not device_id:
        return {"success": False, "message": "شماره یا شناسه دستگاه معتبر نیست"}
    if not token_phone or token_phone != phone:
        return {"success": False, "message": "کد تایید معتبر نیست یا منقضی شده است"}
    conn = _db()
    try:
        row = _registered_user_row(conn, phone)
        if row is None:
            return {"success": False, "message": "حساب کاربری با این شماره یافت نشد"}
        other = conn.execute(
            "SELECT phone FROM users WHERE device_id = ? AND phone <> ?",
            (device_id, phone),
        ).fetchone()
        if other is not None:
            return {"success": False, "message": "این دستگاه به حساب دیگری متصل است"}
        if row["device_id"] and row["device_id"] != device_id:
            conn.execute(
                "UPDATE users SET device_id = NULL, updated_at = ? WHERE phone = ?",
                (int(time.time()), phone),
            )
        now = int(time.time())
        transfer_count = int(row["transfer_count"] or 0) + 1
        conn.execute(
            """UPDATE users SET
               device_id = ?, transfer_count = ?, last_transfer_at = ?, updated_at = ?
               WHERE phone = ?""",
            (device_id, transfer_count, now, now, phone),
        )
        conn.commit()
        profile = _row_to_profile(
            conn.execute("SELECT * FROM users WHERE phone = ?", (phone,)).fetchone()
        )
    finally:
        conn.close()
    return {"success": True, "message": "اشتراک به دستگاه جدید منتقل شد", "user": profile}


def update_profile(device_id, full_name, email):
    device_id = str(device_id or "").strip()
    full_name = str(full_name or "").strip()
    email = str(email or "").strip().lower()
    if not device_id:
        return {"success": False, "message": "شناسه دستگاه معتبر نیست"}
    if not full_name:
        return {"success": False, "message": "نام و نام خانوادگی را وارد کنید"}
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return {"success": False, "message": "ایمیل معتبر نیست"}
    conn = _db()
    try:
        row = conn.execute(
            """SELECT * FROM users WHERE device_id = ?
               ORDER BY CASE WHEN expires_at IS NULL THEN 1 ELSE 0 END DESC, expires_at DESC
               LIMIT 1""",
            (device_id,),
        ).fetchone()
        if row is None:
            return {"success": False, "message": "حساب کاربری با این دستگاه یافت نشد"}
        conn.execute(
            "UPDATE users SET full_name = ?, email = ?, updated_at = ? WHERE phone = ?",
            (full_name, email or None, int(time.time()), row["phone"]),
        )
        conn.commit()
        profile = _row_to_profile(
            conn.execute("SELECT * FROM users WHERE phone = ?", (row["phone"],)).fetchone()
        )
    finally:
        conn.close()
    return {"success": True, "message": "اطلاعات پروفایل ذخیره شد", "user": profile}


def reset_password(phone, token, new_password):
    phone = normalize_phone(phone)
    token_phone = validate_verify_token(token, "password")
    new_password = str(new_password or "")
    if not token_phone or token_phone != phone:
        return {"success": False, "message": "کد تایید معتبر نیست یا منقضی شده است"}
    if len(new_password) < 8:
        return {"success": False, "message": "رمز عبور باید حداقل ۸ کاراکتر باشد"}
    conn = _db()
    try:
        row = _registered_user_row(conn, phone)
        if row is None:
            return {"success": False, "message": "حساب کاربری با این شماره یافت نشد"}
        conn.execute(
            "UPDATE users SET password_hash = ?, updated_at = ? WHERE phone = ?",
            (hash_password(new_password), int(time.time()), phone),
        )
        conn.commit()
    finally:
        conn.close()
    return {"success": True, "message": "رمز عبور با موفقیت تغییر یافت"}
