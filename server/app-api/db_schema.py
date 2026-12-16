#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ساختار دیتابیس بازاربان
========================
ایجاد جداول SQLite برای ذخیره داده‌های بازار.

استفاده:
    from db_schema import init_db
    init_db()
"""
import sqlite3
import os

DB_DIR = "/opt/bazarbanai/data"
# مسیر DB با متغیر محیطی قابل جایگزینی است (همسان با server.py و learning.py)
# تا تست‌ها/بکاپ روی کپی دیتابیس اجرا شوند و هرگز به دیتابیس تولیدی دست نزنند.
# نبود متغیر = مسیر تولیدی دست‌نخورده
DB_PATH = (os.environ.get("BAZARBAN_DB") or os.environ.get("PANEL_DB")
           or os.environ.get("DB_PATH") or os.path.join(DB_DIR, "bazarban.db"))
if DB_PATH != os.path.join(DB_DIR, "bazarban.db"):
    DB_DIR = os.path.dirname(os.path.abspath(DB_PATH)) or DB_DIR


def get_db():
    """اتصال به دیتابیس"""
    os.makedirs(DB_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def init_db():
    """ایجاد همه جداول"""
    conn = get_db()
    c = conn.cursor()

    # بازار ایران (TGJU) — سازگار با Room
    c.execute("""
        CREATE TABLE IF NOT EXISTS iran_market (
            id TEXT PRIMARY KEY,
            name TEXT,
            icon TEXT,
            price REAL,
            changePercent REAL,
            updateTime TEXT
        )
    """)

    # مرجع قیمت بازار ایران (TGJU) — محاسبه درصد تغییر به‌صورت مستقل از سایت
    # در تعطیلات tgju مقدار dp را ۰/قدیمی می‌دهد؛ این جدول «بستن روز قبل» را
    # نگه می‌دارد تا درصد با (قیمت − بستن قبل) / بستن قبل محاسبه شود.
    c.execute("""
        CREATE TABLE IF NOT EXISTS market_ref (
            id TEXT PRIMARY KEY,
            prev_close REAL NOT NULL DEFAULT 0,
            last_price REAL NOT NULL DEFAULT 0,
            last_move_day INTEGER NOT NULL DEFAULT 0
        )
    """)

    # Snapshot قیمت‌های لحظه‌ای بازار تهران (هر ۵ دقیقه) برای ساخت کندل مجازی
    c.execute("""
        CREATE TABLE IF NOT EXISTS price_snapshot (
            symbol TEXT NOT NULL,
            ts INTEGER NOT NULL,
            price REAL NOT NULL,
            PRIMARY KEY (symbol, ts)
        )
    """)
    c.execute("CREATE INDEX IF NOT EXISTS idx_price_snapshot_symbol_ts ON price_snapshot(symbol, ts)")

    # تاریخچهٔ واقعی کندل بازار تهران (خروجی CHARTIX تیگرجو). برخلاف
    # price_snapshot که فقط از ۷ روز اخیر و با قیمت تنها ساخته می‌شود، این جدول
    # OHLC + حجم واقعی و تا سال‌ها سابقه دارد و منبع اصلی تحلیل و نمودار است.
    c.execute("""
        CREATE TABLE IF NOT EXISTS tehran_candle (
            symbol TEXT NOT NULL,
            tf TEXT NOT NULL,
            ts INTEGER NOT NULL,
            open REAL NOT NULL,
            high REAL NOT NULL,
            low REAL NOT NULL,
            close REAL NOT NULL,
            volume REAL NOT NULL DEFAULT 0,
            PRIMARY KEY (symbol, tf, ts)
        )
    """)
    c.execute("CREATE INDEX IF NOT EXISTS idx_tehran_candle ON tehran_candle(symbol, tf, ts)")

    # ارز دیجیتال (Binance/CoinGecko) — سازگار با Room
    c.execute("""
        CREATE TABLE IF NOT EXISTS crypto (
            id TEXT PRIMARY KEY,
            symbol TEXT,
            name TEXT,
            nameFa TEXT,
            price REAL,
            changePercent24h REAL,
            marketCap REAL,
            volume24h REAL,
            lastUpdate INTEGER
        )
    """)

    # قیمت تومانی کریپتو (Wallex) — سازگار با Room
    c.execute("""
        CREATE TABLE IF NOT EXISTS crypto_market (
            symbol TEXT PRIMARY KEY,
            name TEXT,
            nameEn TEXT,
            icon TEXT,
            type TEXT,
            priceToman REAL,
            priceUsd REAL,
            changeToman REAL,
            changeUsd REAL,
            volumeIrt REAL,
            updatedAt TEXT
        )
    """)

    # فارکس — سازگار با Room
    c.execute("""
        CREATE TABLE IF NOT EXISTS forex (
            pair TEXT PRIMARY KEY,
            nameFa TEXT,
            rate REAL,
            changePercent REAL,
            lastUpdate INTEGER
        )
    """)

    # سیگنال‌ها — سازگار با Room
    c.execute("""
        CREATE TABLE IF NOT EXISTS signal (
            id TEXT PRIMARY KEY,
            signalId TEXT,
            symbol TEXT,
            nameFa TEXT,
            type TEXT,
            entryPrice REAL,
            stopLoss REAL,
            target1 REAL,
            target2 REAL,
            filtersJson TEXT,
            confidence INTEGER,
            timestamp INTEGER,
            expiresAt INTEGER,
            marketType TEXT,
            leverage INTEGER,
            profitTarget1 REAL,
            profitTarget2 REAL,
            profitTarget1Lev REAL,
            profitTarget2Lev REAL,
            isVip INTEGER,
            issuedCount INTEGER,
            status TEXT,
            market TEXT,
            activatedAt INTEGER DEFAULT 0,
            enteredAt INTEGER DEFAULT 0,
            emergencyAt INTEGER DEFAULT 0,
            tp1HitAt INTEGER DEFAULT 0,
            closedAt INTEGER DEFAULT 0,
            closedPrice REAL DEFAULT 0,
            resultPnl REAL,
            resultPips REAL,
            timeframe TEXT DEFAULT '',
            marketPrice REAL DEFAULT 0,
            sizePct REAL DEFAULT 0
        )
    """)

    new_signal_cols = {
        "activatedAt": "INTEGER DEFAULT 0",
        "enteredAt": "INTEGER DEFAULT 0",
        "emergencyAt": "INTEGER DEFAULT 0",
        "tp1HitAt": "INTEGER DEFAULT 0",
        "closedAt": "INTEGER DEFAULT 0",
        "closedPrice": "REAL DEFAULT 0",
        "resultPnl": "REAL",
        "resultPips": "REAL",
        "timeframe": "TEXT DEFAULT ''",
        "marketPrice": "REAL DEFAULT 0",
        # سهم هر سیگنال از سبد همان سطل؛ پیش از این ستون، مجموع سبد بعد از
        # هر ری‌استارت اشتباه حساب می‌شد (همه ۵٪ فرض می‌شدند).
        "sizePct": "REAL DEFAULT 0",
    }
    existing_signal_cols = {r[1] for r in c.execute("PRAGMA table_info(signal)").fetchall()}
    was_missing = any(col not in existing_signal_cols for col in new_signal_cols)
    for col, decl in new_signal_cols.items():
        if col not in existing_signal_cols:
            c.execute(f"ALTER TABLE signal ADD COLUMN {col} {decl}")
    c.execute("UPDATE signal SET status='EXPIRED' WHERE status='CANCELLED'")
    # مایگریشن یکباره برای دیتابیس‌های قدیمی: سیگنال‌های بستهٔ قدیمی را به‌عنوان
    # بسته علامت‌گذاری کن (در غیر این صورت بعد از ری‌استارت به‌عنوان باز برمی‌گردند).
    if was_missing:
        c.execute(
            "UPDATE signal SET closedAt=timestamp WHERE status IN ('TP1_HIT','TP2_HIT','SL_HIT','EXPIRED') AND (closedAt IS NULL OR closedAt=0)"
        )
    c.execute("UPDATE signal SET enteredAt=activatedAt WHERE enteredAt=0 AND activatedAt>0")

    # بورس تهران (BrsApi) — سازگار با Room
    c.execute("""
        CREATE TABLE IF NOT EXISTS stock (
            symbol TEXT PRIMARY KEY,
            name TEXT,
            isin TEXT,
            id INTEGER,
            industry TEXT,
            industryId INTEGER,
            totalShares INTEGER,
            baseVolume INTEGER,
            marketValue INTEGER,
            eps REAL,
            pe REAL,
            minAllowed INTEGER,
            maxAllowed INTEGER,
            minPrice REAL,
            maxPrice REAL,
            yesterdayPrice REAL,
            firstPrice REAL,
            lastPrice REAL,
            lastPriceChange REAL,
            lastPriceChangePercent REAL,
            closePrice REAL,
            closePriceChange REAL,
            closePriceChangePercent REAL,
            tradeCount INTEGER,
            tradeVolume INTEGER,
            tradeValue INTEGER,
            buyIndividualCount INTEGER,
            buyInstitutionalCount INTEGER,
            sellIndividualCount INTEGER,
            sellInstitutionalCount INTEGER,
            buyIndividualVolume INTEGER,
            buyInstitutionalVolume INTEGER,
            sellIndividualVolume INTEGER,
            sellInstitutionalVolume INTEGER,
            buyRowsJson TEXT DEFAULT '[]',
            sellRowsJson TEXT DEFAULT '[]',
            time TEXT DEFAULT ''
        )
    """)

    # ارزهای جهانی (exchangerate-api) — سازگار با Room
    c.execute("""
        CREATE TABLE IF NOT EXISTS currency (
            code TEXT PRIMARY KEY,
            nameFa TEXT,
            rate REAL,
            changePercent REAL,
            lastUpdate INTEGER
        )
    """)

    # تحلیل هوشمند — سازگار با Room
    c.execute("""
        CREATE TABLE IF NOT EXISTS smart_analysis (
            uid INTEGER PRIMARY KEY AUTOINCREMENT,
            type TEXT,
            asset TEXT,
            title TEXT,
            reasonsJson TEXT,
            prediction TEXT,
            confidence INTEGER,
            updatedAt TEXT,
            sentimentScore REAL DEFAULT 0.0,
            sentimentLabel TEXT DEFAULT '',
            positionJson TEXT DEFAULT '{}'
        )
    """)

    smart_cols = {
        "sentimentScore": "REAL DEFAULT 0.0",
        "sentimentLabel": "TEXT DEFAULT ''",
        "positionJson": "TEXT DEFAULT '{}'",
    }
    existing_smart_cols = {r[1] for r in c.execute("PRAGMA table_info(smart_analysis)").fetchall()}
    for col, decl in smart_cols.items():
        if col not in existing_smart_cols:
            c.execute(f"ALTER TABLE smart_analysis ADD COLUMN {col} {decl}")

    # زمان آخرین بروزرسانی هر بخش
    c.execute("""
        CREATE TABLE IF NOT EXISTS sync_meta (
            section TEXT PRIMARY KEY,
            last_sync INTEGER
        )
    """)

    # ─────────── کاربران و اشتراک ───────────
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE,
            device_id TEXT,
            full_name TEXT,
            email TEXT,
            phone TEXT UNIQUE,
            password_hash TEXT,
            subscription_type TEXT,
            plan TEXT,
            days INTEGER,
            used_at TEXT,
            expires_at INTEGER,
            source TEXT DEFAULT '',
            ref TEXT DEFAULT '',
            status TEXT DEFAULT 'active',
            phone_verified INTEGER DEFAULT 0,
            deposit_card TEXT DEFAULT '',
            tracking TEXT DEFAULT '',
            reference TEXT DEFAULT '',
            created_at INTEGER,
            updated_at INTEGER,
            transfer_count INTEGER DEFAULT 0,
            last_transfer_at INTEGER
        )
    """)

    user_columns = {row[1] for row in c.execute("PRAGMA table_info(users)").fetchall()}
    if "transfer_count" not in user_columns:
        c.execute("ALTER TABLE users ADD COLUMN transfer_count INTEGER DEFAULT 0")
    if "last_transfer_at" not in user_columns:
        c.execute("ALTER TABLE users ADD COLUMN last_transfer_at INTEGER")

    c.execute("""
        CREATE TABLE IF NOT EXISTS otp_codes (
            phone TEXT PRIMARY KEY,
            code_hash TEXT NOT NULL,
            expires_at INTEGER NOT NULL,
            attempts INTEGER DEFAULT 0,
            last_sent_at INTEGER DEFAULT 0,
            created_at INTEGER NOT NULL
        )
    """)

    vip_kind = c.execute(
        "SELECT type FROM sqlite_master WHERE name = 'vip_used' AND type IN ('table', 'view')"
    ).fetchone()
    if vip_kind and vip_kind[0] == 'table':
        c.execute("""
            INSERT INTO users
                (code, device_id, full_name, phone, days, used_at, expires_at,
                 source, ref, deposit_card, tracking, reference, created_at, updated_at)
            SELECT
                v.code, v.device_id, NULLIF(v.name, ''), NULLIF(v.phone, ''),
                v.days, v.used_at, v.expires_at, v.source, v.ref,
                v.deposit_card, v.tracking, v.reference,
                CAST(strftime('%s', 'now') AS INTEGER), CAST(strftime('%s', 'now') AS INTEGER)
            FROM vip_used v
            WHERE NOT EXISTS (
                SELECT 1 FROM users u
                WHERE u.code = v.code OR (v.phone <> '' AND u.phone = v.phone)
            )
        """)
        c.execute("DROP TABLE vip_used")
        vip_kind = None
    if vip_kind and vip_kind[0] == 'view':
        c.execute("DROP VIEW IF EXISTS vip_used")
        vip_kind = None
    if vip_kind is None:
        c.execute("DROP VIEW IF EXISTS vip_used")
        c.execute("""
            CREATE VIEW vip_used AS
            SELECT
                code, device_id, days, used_at, expires_at, source, ref,
                COALESCE(full_name, '') AS name,
                COALESCE(phone, '') AS phone,
                COALESCE(deposit_card, '') AS deposit_card,
                COALESCE(tracking, '') AS tracking,
                COALESCE(reference, '') AS reference,
                COALESCE(transfer_count, 0) AS transfer_count,
                last_transfer_at
            FROM users
        """)
        c.execute("""
            CREATE TRIGGER IF NOT EXISTS vip_used_insert INSTEAD OF INSERT ON vip_used
            BEGIN
                INSERT INTO users
                    (code, device_id, days, used_at, expires_at, source, ref,
                     full_name, phone, deposit_card, tracking, reference, updated_at)
                VALUES
                    (NEW.code, NEW.device_id, NEW.days, NEW.used_at, NEW.expires_at,
                     NEW.source, NEW.ref, NULLIF(NEW.name, ''), NULLIF(NEW.phone, ''),
                     NEW.deposit_card, NEW.tracking, NEW.reference,
                     CAST(strftime('%s', 'now') AS INTEGER))
                ON CONFLICT(code) DO UPDATE SET
                    device_id = excluded.device_id,
                    days = excluded.days,
                    used_at = excluded.used_at,
                    expires_at = excluded.expires_at,
                    source = excluded.source,
                    ref = excluded.ref,
                    full_name = COALESCE(excluded.full_name, users.full_name),
                    phone = COALESCE(excluded.phone, users.phone),
                    deposit_card = excluded.deposit_card,
                    tracking = excluded.tracking,
                    reference = excluded.reference,
                    updated_at = excluded.updated_at;
            END
        """)
        c.execute("""
            CREATE TRIGGER IF NOT EXISTS vip_used_update INSTEAD OF UPDATE ON vip_used
            BEGIN
                UPDATE users SET
                    device_id = NEW.device_id,
                    days = NEW.days,
                    used_at = NEW.used_at,
                    expires_at = NEW.expires_at,
                    source = NEW.source,
                    ref = NEW.ref,
                    full_name = COALESCE(NULLIF(NEW.name, ''), users.full_name),
                    phone = COALESCE(NULLIF(NEW.phone, ''), users.phone),
                    deposit_card = NEW.deposit_card,
                    tracking = NEW.tracking,
                    reference = NEW.reference,
                    updated_at = CAST(strftime('%s', 'now') AS INTEGER)
                WHERE code = OLD.code;
            END
        """)
        c.execute("""
            CREATE TRIGGER IF NOT EXISTS vip_used_delete INSTEAD OF DELETE ON vip_used
            BEGIN
                UPDATE users SET
                    days = 0,
                    used_at = '',
                    expires_at = NULL,
                    source = '',
                    ref = '',
                    deposit_card = '',
                    tracking = '',
                    reference = '',
                    updated_at = CAST(strftime('%s', 'now') AS INTEGER)
                WHERE code = OLD.code;
            END
        """)

    # درخواست‌های خرید در جریان (pending + awaiting_confirm)
    c.execute("""
        CREATE TABLE IF NOT EXISTS vip_pending (
            ref TEXT PRIMARY KEY,
            code TEXT,
            device_id TEXT,
            plan TEXT,
            days INTEGER,
            amount INTEGER,
            status TEXT,
            deposit_id TEXT DEFAULT '',
            name TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            deposit_card TEXT DEFAULT '',
            tracking TEXT DEFAULT '',
            reference TEXT DEFAULT '',
            created_at TEXT,
            confirmed_at TEXT
        )
    """)

    # کدهای معتبر باقیمانده (سازگاری با سیستم قدیمی دستی)
    c.execute("""
        CREATE TABLE IF NOT EXISTS vip_codes (
            code TEXT PRIMARY KEY,
            days INTEGER
        )
    """)

    # پلن‌های VIP (قابل ویرایش لحظه‌ای از پنل مدیریت)
    c.execute("""
        CREATE TABLE IF NOT EXISTS vip_plans (
            plan TEXT PRIMARY KEY,
            label TEXT,
            days INTEGER,
            amount INTEGER,
            sort INTEGER DEFAULT 0
        )
    """)

    # تنظیمات VIP (شماره کارت و صاحب کارت)
    c.execute("""
        CREATE TABLE IF NOT EXISTS vip_config (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)

    # پیام‌های VIP (خرید + انتقال) برای پنل مدیریت
    c.execute("""
        CREATE TABLE IF NOT EXISTS vip_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ref TEXT,
            type TEXT,
            name TEXT DEFAULT '',
            phone TEXT DEFAULT '',
            recovery_code TEXT DEFAULT '',
            deposit_card TEXT DEFAULT '',
            tracking TEXT DEFAULT '',
            reference TEXT DEFAULT '',
            plan TEXT DEFAULT '',
            amount INTEGER DEFAULT 0,
            old_device_id TEXT DEFAULT '',
            new_device_id TEXT DEFAULT '',
            device_id TEXT DEFAULT '',
            status TEXT DEFAULT 'pending',
            created_at TEXT,
            resolved_at TEXT
        )
    """)

    # توکن‌های FCM دستگاه‌ها (برای ارسال نوتیفیکیشن آنی)
    c.execute("""
        CREATE TABLE IF NOT EXISTS fcm_tokens (
            token TEXT PRIMARY KEY,
            device_id TEXT,
            platform TEXT DEFAULT 'android',
            updated_at TEXT
        )
    """)

    # صندوق پیام کاربران (عمومی برای همه / خصوصی برای یک دستگاه)
    c.execute("""
        CREATE TABLE IF NOT EXISTS app_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scope TEXT NOT NULL,
            device_id TEXT DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            body TEXT NOT NULL DEFAULT '',
            created_at INTEGER DEFAULT 0,
            fcm_sent INTEGER DEFAULT 0
        )
    """)

    # پاسخ‌های کاربر به پیام‌های خصوصی
    c.execute("""
        CREATE TABLE IF NOT EXISTS message_replies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id INTEGER NOT NULL,
            device_id TEXT DEFAULT '',
            body TEXT NOT NULL DEFAULT '',
            created_at INTEGER DEFAULT 0
        )
    """)

    # گفتگوی پنل با مدل + حافظه بلندمدت بازخوردهای مدیر
    c.execute("""
        CREATE TABLE IF NOT EXISTS chat_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT DEFAULT '',
            created_at INTEGER DEFAULT 0,
            updated_at INTEGER DEFAULT 0
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at INTEGER DEFAULT 0
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS chat_lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lesson TEXT NOT NULL,
            active INTEGER DEFAULT 1,
            created_at INTEGER DEFAULT 0
        )
    """)
    _msg_cols = [r[1] for r in c.execute("PRAGMA table_info(chat_messages)")]
    if "session_id" not in _msg_cols:
        c.execute("ALTER TABLE chat_messages ADD COLUMN session_id INTEGER DEFAULT 0")

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print(f"Database created at {DB_PATH}")
