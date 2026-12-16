#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
لایهٔ یادگیری بازاربان
=======================
هدف: دستیار مدیر در طول زمان «واقعاً» بهتر شود. سه منبع یادگیری:

۱) ژورنال تحلیل (analysis_journal): هر سیگنال صادرشده با اسنپ‌شات اندیکاتورها و
   دلیلش ثبت می‌شود و وقتی بسته شد نتیجهٔ واقعی (TP/SL/تسویه) کنارش می‌نشیند.
   یک مرورگر (updater_learn.py) بعداً به مدل نشان می‌دهد چه شد و نمره می‌دهد.
۲) درس‌ها (chat_lessons): ترجیحات مدیر + درس‌های استخراج‌شده از ژورنال.
   وضعیت: pending (منتظر تأیید مدیر) / active (تزریق در پرامپت) / rejected / retired.
   هر درس دامنه دارد (global/tehran/crypto/forex)، امتیاز اهمیت، شمار دفعات استفاده
   و تاریخ آخرین استفاده؛ درس‌های بی‌استفاده پس از TTL بازنشسته می‌شوند.
۳) خلاصهٔ روزانه (daily_digest): آمار عملکرد روز + روایت مدل + درس‌های پیشنهادی.

این ماژول عمداً مدل‌مستقل است: همه‌چیز در SQLite است، پس با تعویض مدل
(یا مرگ یک provider) چیزی از بین نمی‌رود. هیچ وابستگی به OmniRoute ندارد؛
تابع‌های مدل‌خواه (مثل review/digest) یک callable به‌عنوان آرگومان می‌گیرند.
"""
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone

DB_PATH = os.environ.get("BAZARBAN_DB", "/opt/bazarbanai/data/bazarban.db")
TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))

DAY_SECONDS = 86400
LESSON_TTL_DAYS = int(os.environ.get("BAZARBAN_LESSON_TTL_DAYS", "45"))
LESSON_STALE_DAYS = int(os.environ.get("BAZARBAN_LESSON_STALE_DAYS", "20"))
MAX_LESSONS_IN_PROMPT = int(os.environ.get("BAZARBAN_MAX_LESSONS", "9"))
MAX_JOURNAL_IN_PROMPT = 6

MARKET_FA = {
    "crypto": "کریپتو", "crypto_spot": "کریپتو (اسپات)",
    "crypto_futures": "کریپتو (فیوچرز)", "forex": "فارکس", "tehran": "بازار تهران",
}
# سطل‌های کریپتو برای گزارش/درس/ژورنال زیر یک دامنهٔ «crypto» جمع می‌شوند
MARKET_SCOPE = {
    "crypto": "crypto", "crypto_spot": "crypto", "crypto_futures": "crypto",
    "forex": "forex", "tehran": "tehran",
}
MARKET_ALIASES = {
    "crypto": ("crypto", "crypto_spot", "crypto_futures"),
    "crypto_spot": ("crypto_spot",),
    "crypto_futures": ("crypto_futures",),
    "forex": ("forex",),
    "tehran": ("tehran",),
}


def _market_filter(market, args):
    """شرط SQL بازار با پشتیبانی از سطل‌های کریپتو (IN چند مقدار)."""
    keys = MARKET_ALIASES.get(market or "", (market,))
    if not keys:
        return ""
    args.extend(keys)
    return " AND market IN (%s)" % ",".join("?" for _ in keys)
GRADE_FA = {"correct": "درست", "partial": "نیمه‌درست", "wrong": "نادرست", "pending": "در انتظار"}
SCOPES = ("global", "tehran", "crypto", "forex")
STATUS_FA = {
    "TP1_HIT": "هدف اول", "TP2_HIT": "هدف دوم", "SL_HIT": "حد ضرر",
    "BREAK_EVEN": "سر به سر", "MARKET_CLOSE": "تسویه", "EXPIRED": "منقضی",
    "ACTIVE": "فعال", "PENDING": "در انتظار ورود", "EMERGENCY": "اضطراری",
}

_schema_ready = False


def _now_ms():
    return int(time.time() * 1000)


def now_ts():
    return int(time.time())


def tehran_day(ms=None):
    t = datetime.fromtimestamp((ms or _now_ms()) / 1000, TEHRAN_TZ)
    return t.strftime("%Y-%m-%d")


def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=20000")
    return conn


def ensure_schema():
    """ساخت/مهاجرت جداول یادگیری (idempotent)."""
    global _schema_ready
    if _schema_ready:
        return
    conn = db()
    try:
        _migrate(conn)
    finally:
        conn.close()
    _schema_ready = True


def _migrate(conn):
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS chat_lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lesson TEXT NOT NULL,
            active INTEGER DEFAULT 1,
            created_at INTEGER DEFAULT 0
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS analysis_journal (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            signal_id TEXT,
            symbol TEXT DEFAULT '',
            name_fa TEXT DEFAULT '',
            market TEXT DEFAULT '',
            sig_type TEXT DEFAULT '',
            confidence INTEGER DEFAULT 0,
            entry REAL DEFAULT 0,
            stop_loss REAL DEFAULT 0,
            tp1 REAL DEFAULT 0,
            tp2 REAL DEFAULT 0,
            timeframe TEXT DEFAULT '',
            leverage INTEGER DEFAULT 1,
            features TEXT DEFAULT '',
            rationale TEXT DEFAULT '',
            status TEXT DEFAULT 'PENDING',
            closed_price REAL,
            pnl REAL,
            created_at INTEGER DEFAULT 0,
            activated_at INTEGER DEFAULT 0,
            closed_at INTEGER DEFAULT 0,
            grade TEXT DEFAULT 'pending',
            verdict TEXT DEFAULT '',
            lesson_id INTEGER DEFAULT 0,
            review_model TEXT DEFAULT '',
            reviewed_at INTEGER DEFAULT 0,
            UNIQUE(signal_id)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS daily_digest (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day TEXT UNIQUE,
            created_at INTEGER DEFAULT 0,
            closed_count INTEGER DEFAULT 0,
            win_count INTEGER DEFAULT 0,
            loss_count INTEGER DEFAULT 0,
            win_rate REAL DEFAULT 0,
            avg_pnl REAL DEFAULT 0,
            total_pnl REAL DEFAULT 0,
            text TEXT DEFAULT '',
            lessons_json TEXT DEFAULT '',
            model TEXT DEFAULT '',
            reviewed INTEGER DEFAULT 0
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS model_usage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts INTEGER DEFAULT 0,
            task TEXT DEFAULT '',
            model TEXT DEFAULT '',
            ok INTEGER DEFAULT 0,
            seconds REAL DEFAULT 0,
            detail TEXT DEFAULT ''
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS chat_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id TEXT DEFAULT '',
            session_id INTEGER DEFAULT 0,
            rating INTEGER DEFAULT 0,
            ts INTEGER DEFAULT 0
        )
    """)
    for name, ddl in (
        ("status", "TEXT DEFAULT 'active'"),
        ("scope", "TEXT DEFAULT 'global'"),
        ("asset", "TEXT DEFAULT ''"),
        ("score", "INTEGER DEFAULT 60"),
        ("hits", "INTEGER DEFAULT 0"),
        ("last_used", "INTEGER DEFAULT 0"),
        ("source", "TEXT DEFAULT 'chat'"),
        ("superseded_by", "INTEGER DEFAULT 0"),
        ("note", "TEXT DEFAULT ''"),
    ):
        cols = [r[1] for r in c.execute("PRAGMA table_info(chat_lessons)")]
        if name not in cols:
            c.execute(f"ALTER TABLE chat_lessons ADD COLUMN {name} {ddl}")
    cols = [r[1] for r in c.execute("PRAGMA table_info(chat_lessons)")]
    if "status" in cols:
        c.execute("UPDATE chat_lessons SET status='active' WHERE status IS NULL OR status=''")
        c.execute("UPDATE chat_lessons SET status='rejected' WHERE active=0 AND status='active'")
    c.execute("CREATE INDEX IF NOT EXISTS ix_journal_market ON analysis_journal(market, closed_at)")
    c.execute("CREATE INDEX IF NOT EXISTS ix_journal_grade ON analysis_journal(grade, closed_at)")
    c.execute("CREATE INDEX IF NOT EXISTS ix_journal_symbol ON analysis_journal(symbol, closed_at)")
    c.execute("CREATE INDEX IF NOT EXISTS ix_lessons_status ON chat_lessons(status, score)")
    c.execute("CREATE INDEX IF NOT EXISTS ix_usage_ts ON model_usage(ts)")
    conn.commit()


def rows(sql, args=()):
    ensure_schema()
    conn = db()
    try:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


def one(sql, args=()):
    r = rows(sql, args)
    return r[0] if r else None


def run_sql(sql, args=()):
    ensure_schema()
    conn = db()
    try:
        cur = conn.execute(sql, args)
        conn.commit()
        return cur
    finally:
        conn.close()


# ───────────────────────── درس‌ها ─────────────────────────

def add_lesson(lesson, scope="global", asset="", source="chat", score=60,
               status="active", note=""):
    lesson = " ".join(str(lesson or "").split())
    if len(lesson) < 12:
        return 0
    if scope not in SCOPES:
        scope = "global"
    try:
        score = max(0, min(100, int(score)))
    except Exception:
        score = 60
    dup = one("SELECT id FROM chat_lessons WHERE lesson=?", (lesson,))
    if dup:
        return int(dup["id"])
    supersede = _find_contradiction(lesson, scope, asset)
    cur = run_sql(
        "INSERT INTO chat_lessons (lesson, active, created_at, status, scope, asset, score, source, note) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (lesson, 1 if status == "active" else 0, now_ts(), status, scope,
         str(asset or ""), score, source, str(note or "")),
    )
    new_id = int(cur.lastrowid)
    if supersede:
        run_sql("UPDATE chat_lessons SET status='retired', superseded_by=?, active=0 WHERE id=?",
                (new_id, int(supersede)))
    return new_id


def _find_contradiction(lesson, scope, asset):
    """تشخیص درس متناقض (کلیدواژهٔ مخالف + حرف نه) برای بازنشستن درس قبلی."""
    neg = re.search(r"(^|\s)(نه|نکن|نده|نباید|هرگز|بدون)\b", lesson)
    if not neg:
        return 0
    if re.search(r"هرگز|نباید", lesson):
        return 0
    keys = set(re.findall(r"[\u0600-\u06FF]{4,}", lesson))
    cand = rows(
        "SELECT id, lesson FROM chat_lessons WHERE status='active' AND scope=? AND id NOT IN "
        "(SELECT superseded_by FROM chat_lessons WHERE superseded_by>0) ORDER BY id DESC LIMIT 60",
        (scope,),
    )
    for r in cand:
        other = set(re.findall(r"[\u0600-\u06FF]{4,}", r["lesson"]))
        shared = keys & other
        if len(shared) >= 2 and re.search(r"(همیشه|حتما|حتماً|ترجیح)", r["lesson"]):
            return int(r["id"])
    return 0


def set_lesson_status(lesson_id, status, scope=None, score=None, note=None):
    if status not in ("active", "pending", "rejected", "retired"):
        return False
    sets = ["status=?", "active=?"]
    args = [status, 1 if status == "active" else 0]
    if scope is not None and scope in SCOPES:
        sets.append("scope=?")
        args.append(scope)
    if score is not None:
        sets.append("score=?")
        args.append(max(0, min(100, int(score))))
    if note is not None:
        sets.append("note=?")
        args.append(str(note))
    args.append(int(lesson_id))
    run_sql(f"UPDATE chat_lessons SET {', '.join(sets)} WHERE id=?", args)
    return True


def delete_lesson(lesson_id):
    run_sql("DELETE FROM chat_lessons WHERE id=?", (int(lesson_id),))


def lessons_list(status=None, limit=100):
    if status:
        return rows(
            "SELECT * FROM chat_lessons WHERE status=? ORDER BY score DESC, id DESC LIMIT ?",
            (status, int(limit)),
        )
    return rows("SELECT * FROM chat_lessons ORDER BY id DESC LIMIT ?", (int(limit),))


def active_lessons(market=None, limit=None):
    limit = limit or MAX_LESSONS_IN_PROMPT
    args = []
    sql = "SELECT * FROM chat_lessons WHERE status='active'"
    if market and market in SCOPES:
        sql += " AND (scope=? OR scope='global')"
        args.append(market)
    sql += " ORDER BY score DESC, hits DESC, id DESC LIMIT ?"
    args.append(int(limit))
    return rows(sql, args)


def mark_used(ids):
    ids = [int(i) for i in ids if i]
    if not ids:
        return
    try:
        run_sql(
            "UPDATE chat_lessons SET hits=hits+1, last_used=? WHERE id IN ({})".format(
                ",".join("?" * len(ids))),
            [now_ts()] + ids,
        )
    except Exception:
        pass


def retire_stale_lessons(ttl_days=None, stale_days=None):
    """درس‌هایی که مدیر تأیید نکرده یا مدت‌ها استفاده نشده‌اند بازنشسته می‌شوند."""
    ttl = (ttl_days or LESSON_TTL_DAYS) * DAY_SECONDS
    stale = (stale_days or LESSON_STALE_DAYS) * DAY_SECONDS
    now = now_ts()
    a = run_sql(
        "UPDATE chat_lessons SET status='retired', active=0 WHERE status='pending' AND created_at<?",
        (now - 7 * DAY_SECONDS,),
    )
    b = run_sql(
        "UPDATE chat_lessons SET status='retired', active=0 "
        "WHERE status='active' AND (last_used>0 AND last_used<?)",
        (now - ttl,),
    )
    c = run_sql(
        "UPDATE chat_lessons SET status='retired', active=0 "
        "WHERE status='active' AND hits=0 AND last_used=0 AND created_at<?",
        (now - stale,),
    )
    return (a.rowcount or 0) + (b.rowcount or 0) + (c.rowcount or 0)


def _lesson_line(it):
    scope = it.get("scope") or "global"
    tag = "همهٔ بازارها" if scope == "global" else f"بازار {MARKET_FA.get(scope, scope)}"
    if it.get("asset"):
        tag += f" — {it['asset']}"
    return f"- [{tag}] {it['lesson']}"


def manager_notes_block(market=None, limit=None):
    """بلوک درس‌های فعال برای تزریق در پرامپت سیگنال/تحلیل (سازگار با chat_memory)."""
    try:
        items = active_lessons(market, limit)
    except Exception:
        return ""
    if not items:
        return ""
    try:
        mark_used([it["id"] for it in items])
    except Exception:
        pass
    head = (
        "**درس‌های فعال مدیر (تأییدشده — در تحلیل‌ها و سیگنال‌ها الزامی است):**\n"
        if market or True else ""
    )
    return head + "\n".join(_lesson_line(it) for it in items)


# ───────────────────────── ژورنال تحلیل ─────────────────────────

def record_open_signal(market, sig):
    """ثبت سیگنال صادرشده در ژورنال (بدون نتیجه)."""
    sid = str(sig.get("signal_id") or "")
    if not sid:
        print(f"[learning] journal open MISSED: no signal_id market={market} "
              f"symbol={sig.get('symbol')!r}", flush=True)
        return 0
    try:
        features = sig.get("_snap") or {}
        rationale = " • ".join(str(f) for f in (sig.get("filters") or []))[:900]
        run_sql(
            "INSERT OR IGNORE INTO analysis_journal "
            "(signal_id, symbol, name_fa, market, sig_type, confidence, entry, stop_loss, tp1, tp2, "
            " timeframe, leverage, features, rationale, status, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sid, str(sig.get("symbol") or ""), str(sig.get("name_fa") or ""), market,
             str(sig.get("type") or ""), int(sig.get("confidence") or 0),
             float(sig.get("entry_price") or 0), float(sig.get("stop_loss") or 0),
             float(sig.get("target1") or 0), float(sig.get("target2") or 0),
             str(sig.get("timeframe") or ""), int(sig.get("leverage") or 1),
             json.dumps(features, ensure_ascii=False), rationale,
             str(sig.get("status") or "PENDING"), now_ts()),
        )
    except Exception as e:
        print(f"[learning] journal open failed for signal_id={sid!r}: {e!r}", flush=True)
        return 0
    return 1


def to_seconds(v):
    """زمان‌های ورودی میلی‌ثانیه‌ای (now_ms در موتور سیگنال) را به ثانیه تبدیل می‌کند."""
    try:
        v = int(v)
    except Exception:
        return now_ts()
    if v > 100_000_000_000:   # میلی‌ثانیه
        return v // 1000
    if v <= 0:
        return now_ts()
    return v


def record_activation(signal_id, activated_at=None):
    n = _update_journal(
        "UPDATE analysis_journal SET activated_at=?, status='ACTIVE' WHERE signal_id=?",
        (to_seconds(activated_at), str(signal_id)),
    )
    if not n:
        # سکوت در این‌جا یعنی lifecycle ژورنال هرگز به‌روز نمی‌شود و ژورنال
        # منبع حقیقتِ بازیابی وضعیت‌های باز می‌شود → ناسازگاری پنهان
        print(f"[learning] journal activation MISSED for signal_id={signal_id!r}", flush=True)
    return n


def record_close(signal_id, status, closed_price=None, pnl=None, closed_at=None):
    n = _update_journal(
        "UPDATE analysis_journal SET status=?, closed_price=?, pnl=?, closed_at=? WHERE signal_id=?",
        (str(status), None if closed_price in (None, 0) else float(closed_price),
         None if pnl is None else float(pnl), to_seconds(closed_at), str(signal_id)),
    )
    if not n:
        print(f"[learning] journal close MISSED for signal_id={signal_id!r} status={status}", flush=True)
    return n


def _update_journal(sql, args):
    """UPDATE ژورنال با تلاش مجدد؛ صفر یعنی کلید ناسازگار است و باید دیده شود."""
    last = None
    for i in range(3):
        try:
            cur = run_sql(sql, args)
            return cur.rowcount if cur is not None else 0
        except Exception as e:
            last = e
            if "locked" not in str(e).lower() and "busy" not in str(e).lower():
                break
            time.sleep(0.5 * (i + 1))
    print(f"[learning] journal write failed: {last}", flush=True)
    return 0


def _journal_key_suffix(signal_id):
    """بخش «SYMBOL-TYPE-TS» در انتهای هر شکل قدیمی کلید ژورنال.

    کلیدهای تاریخی سه شکل داشته‌اند: «crypto_3_1790525695» (کلید موتور)،
    «SUI/USDT-BUY-1790525695854» و «crypto_futures:SUI/USDT-BUY-1790525695854»
    (کلید ردیف جدول signal). همه باید به کلید یکتا برسند.
    """
    s = str(signal_id or "")
    if not s or ":" in s:
        return None
    parts = s.rsplit("-", 2)
    if len(parts) == 3 and parts[1] in ("BUY", "SELL") and parts[2].isdigit():
        return f"{parts[0]}-{parts[1]}-{parts[2]}"
    return None


def reconcile_journal(limit=400):
    """هم‌راستا کردن ژورنال با جدول signal (منبع حقیقت) + جمع‌کردن ردیف‌های یتیم.

    برمی‌گرداند: تعداد ردیف‌های اصلاح‌شده یا حذف‌شده.
    """
    fixed = sync_from_signal_table(limit=limit)
    folded = 0
    try:
        orphans = rows(
            "SELECT j.id, j.signal_id, j.market, j.symbol, j.sig_type, j.status, j.pnl, "
            "j.closed_at, j.created_at, j.activated_at FROM analysis_journal j "
            "LEFT JOIN signal s ON s.id = j.signal_id "
            "WHERE s.id IS NULL ORDER BY j.id DESC LIMIT 300"
        )
    except Exception as e:
        print(f"[learning] reconcile orphans query failed: {e}")
        return fixed
    for o in orphans:
        canonical = None
        suffix = _journal_key_suffix(o.get("signal_id"))
        if suffix:
            try:
                # شرط market را نمی‌گذاریم: ژورنال‌های قدیمی نام سطل پیش از
                # تفکیک اسپات/فیوچرز (crypto) را دارند و با آن پیدا نمی‌شدند.
                # توجه: در جدول signal ستون pnl نیست؛ نامش resultPnl است
                canonical = one(
                    "SELECT id, status, resultPnl, closedAt, activatedAt FROM signal "
                    "WHERE id LIKE ? AND symbol=? ORDER BY timestamp DESC LIMIT 1",
                    (f"%:{suffix}", o.get("symbol") or ""),
                )
            except Exception:
                canonical = None
        if not canonical:
            # کلید موتوری («crypto_3_1790525695»): با نماد+نوع+زمان صدور تطبیق می‌دهیم
            # (created_at ژورنال ثانیهٔ گرد‌شده است ⇒ تلورانس ±۲ ثانیه).
            # نوع سیگنال در جدول signal ستون ندارد و در خودِ کلید ردیف است.
            ts_ms = int(o.get("created_at") or 0) * 1000
            if ts_ms > 2_000_000_000:
                try:
                    canonical = one(
                        "SELECT id, status, resultPnl, closedAt, activatedAt FROM signal "
                        "WHERE symbol=? AND id LIKE ? "
                        "AND timestamp BETWEEN ? AND ? ORDER BY ABS(timestamp-?) LIMIT 1",
                        (o.get("symbol") or "", f"%-{o.get('sig_type') or ''}-%",
                         ts_ms - 2000, ts_ms + 2000, ts_ms),
                    )
                except Exception:
                    canonical = None
        if not canonical:
            continue
        # این ردیف یتیم همان سیگنال است با کلیدی قدیمی؛ به ردیف یکتا ادغام و
        # سپس حذف می‌شود (تا «دو ژورنال برای یک سیگنال» دوباره ساخته نشود)
        try:
            keep_status = canonical.get("status") or ""
            add_status = o.get("status") or ""
            if _journal_status_rank(add_status) > _journal_status_rank(keep_status):
                keep_status = add_status
            closed_at = max(int(canonical.get("closedAt") or 0), int(o.get("closed_at") or 0))
            activated_at = max(int(canonical.get("activatedAt") or 0), int(o.get("activated_at") or 0))
            pnl = canonical.get("resultPnl")
            if pnl is None:
                pnl = o.get("pnl")
            run_sql(
                "UPDATE analysis_journal SET status=?, pnl=?, closed_at=?, activated_at=? WHERE signal_id=?",
                (keep_status, pnl, closed_at, activated_at, str(canonical["id"])),
            )
            run_sql("DELETE FROM analysis_journal WHERE id=?", (int(o["id"]),))
            folded += 1
        except Exception as e:
            print(f"[learning] fold orphan {o.get('signal_id')!r} failed: {e}")
    if folded:
        print(f"[learning] journal reconcile: {fixed} synced, {folded} orphans folded", flush=True)
    return int(fixed or 0) + folded


def _journal_status_rank(status):
    return {"PENDING": 1, "ACTIVE": 2, "TP1_HIT": 3, "EMERGENCY": 4,
            "BREAK_EVEN": 5, "TP2_HIT": 5, "SL_HIT": 5, "MARKET_CLOSE": 5}.get(
        str(status or "").upper(), 0)


def sync_from_signal_table(limit=400):
    """همگام‌سازی ژورنال با جدول signal (پوشش ری‌استارت‌ها و تاریخچهٔ موجود)."""
    try:
        sigs = rows(
            "SELECT id, symbol, nameFa, type, entryPrice, stopLoss, target1, target2, confidence, "
            "status, market, timestamp, activatedAt, closedAt, closedPrice, resultPnl, filtersJson, "
            "timeframe, leverage FROM signal ORDER BY timestamp DESC LIMIT ?",
            (int(limit),),
        )
    except Exception as e:
        print(f"[learning] signal table read failed: {e!r}", flush=True)
        return 0
    added = 0
    for s in sigs:
        if not s.get("id"):
            continue
        existing = one("SELECT id, pnl, status FROM analysis_journal WHERE signal_id=?", (s["id"],))
        features = {}
        try:
            features = json.loads(s.get("filtersJson") or "{}")
            if not isinstance(features, dict):
                features = {"filters": features}
        except Exception:
            features = {"filters": s.get("filtersJson")}
        rationale = " • ".join(features.get("filters") or [])[:900]
        pnl = s.get("resultPnl")
        if existing:
            # جدول signal منبع حقیقت است: هر تغییر وضعیت/سود/زمان بسته‌شدن باید
            # در ژورنال هم منعکس شود (وگرنه آمار با جدول اصلی ناسازگار می‌شود).
            changed = False
            new_closed = to_seconds(s.get("closedAt")) if s.get("closedAt") else 0
            if s.get("closedAt"):
                if ((existing.get("status") or "") != (s.get("status") or "")
                        or (existing.get("pnl") or 0) != (pnl or 0)
                        or not existing.get("closed_at")
                        or (existing.get("closed_at") or 0) != new_closed):
                    run_sql("UPDATE analysis_journal SET status=?, closed_price=?, pnl=?, "
                            "closed_at=?, activated_at=COALESCE(NULLIF(?,0), activated_at) WHERE id=?",
                            (s.get("status"), s.get("closedPrice"), pnl, new_closed,
                             to_seconds(s.get("activatedAt")) if s.get("activatedAt") else 0,
                             int(existing["id"])))
                    changed = True
            else:
                # سیگنال در جدول باز است ولی ژورنال آن را بسته نشان می‌دهد
                # (بسته‌شدنِ از دست رفته) → باید بازگشانی شود
                if _journal_status_rank(existing.get("status")) > 3:
                    run_sql("UPDATE analysis_journal SET status=?, closed_at=0, closed_price=NULL, "
                            "pnl=NULL, activated_at=COALESCE(NULLIF(?,0), activated_at) WHERE id=?",
                            (s.get("status") or "PENDING",
                             to_seconds(s.get("activatedAt")) if s.get("activatedAt") else 0,
                             int(existing["id"])))
                    changed = True
                elif not (existing.get("activated_at") or 0) and s.get("activatedAt"):
                    run_sql("UPDATE analysis_journal SET activated_at=?, status='ACTIVE' WHERE id=?",
                            (to_seconds(s.get("activatedAt")), int(existing["id"])))
                    changed = True
            if changed:
                added += 1
            continue
        run_sql(
            "INSERT OR IGNORE INTO analysis_journal "
            "(signal_id, symbol, name_fa, market, sig_type, confidence, entry, stop_loss, tp1, tp2, "
            " timeframe, leverage, features, rationale, status, closed_price, pnl, created_at, "
            " activated_at, closed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (s["id"], s.get("symbol") or "", s.get("nameFa") or "", s.get("market") or "",
             s.get("type") or "", int(s.get("confidence") or 0), s.get("entryPrice") or 0,
             s.get("stopLoss") or 0, s.get("target1") or 0, s.get("target2") or 0,
             s.get("timeframe") or "", int(s.get("leverage") or 1),
             json.dumps({}, ensure_ascii=False), rationale, s.get("status") or "",
             s.get("closedPrice"), pnl, int((s.get("timestamp") or 0) / 1000),
             int((s.get("activatedAt") or 0) / 1000), int((s.get("closedAt") or 0) / 1000)),
        )
        added += 1
    return added


def journal_list(limit=50, market=None, grade=None, only_closed=False):
    sql = "SELECT * FROM analysis_journal WHERE 1=1"
    args = []
    if market:
        sql += _market_filter(market, args)
    if grade:
        sql += " AND grade=?"
        args.append(grade)
    if only_closed:
        sql += " AND closed_at>0"
    sql += " ORDER BY COALESCE(NULLIF(closed_at,0), created_at) DESC, id DESC LIMIT ?"
    args.append(int(limit))
    return rows(sql, args)


def journal_pending(limit=6):
    return rows(
        "SELECT * FROM analysis_journal WHERE grade='pending' AND closed_at>0 "
        "AND status NOT IN ('EXPIRED') ORDER BY closed_at ASC LIMIT ?",
        (int(limit),),
    )


def save_review(journal_id, grade, verdict, model="", lesson_id=0):
    if grade not in GRADE_FA:
        grade = "pending"
    run_sql(
        "UPDATE analysis_journal SET grade=?, verdict=?, review_model=?, reviewed_at=?, lesson_id=? WHERE id=?",
        (grade, str(verdict or "")[:600], str(model or ""), now_ts(), int(lesson_id or 0), int(journal_id)),
    )


# ───────────────────────── آمار ─────────────────────────

WIN_STATUS = ("TP1_HIT", "TP2_HIT")
LOSS_STATUS = ("SL_HIT",)
FLAT_STATUS = ("BREAK_EVEN", "MARKET_CLOSE", "EXPIRED")


def _is_win(r):
    pnl = r.get("pnl")
    if pnl is not None:
        try:
            return float(pnl) > 0
        except Exception:
            pass
    return (r.get("status") or "") in WIN_STATUS


def _is_loss(r):
    pnl = r.get("pnl")
    if pnl is not None:
        try:
            return float(pnl) < 0
        except Exception:
            pass
    return (r.get("status") or "") in LOSS_STATUS


def stats(market=None, days=30):
    args = []
    sql = "SELECT * FROM analysis_journal WHERE closed_at>0"
    if market:
        sql += _market_filter(market, args)
    if days:
        sql += " AND closed_at>=?"
        args.append(now_ts() - int(days) * DAY_SECONDS)
    items = rows(sql, args)
    # سیگنال منقضی‌شده هرگز وارد معامله نشده → در نرخ موفقیت معامله‌ها نیست
    expired = [r for r in items if (r.get("status") or "") == "EXPIRED"]
    trades = [r for r in items if (r.get("status") or "") != "EXPIRED"]
    out = _agg(trades)
    out["expired"] = len(expired)
    out["closed_total"] = len(items)
    return out


def _agg(items):
    total = len(items)
    win = sum(1 for r in items if _is_win(r))
    loss = sum(1 for r in items if _is_loss(r))
    pnls = []
    for r in items:
        try:
            if r.get("pnl") is not None:
                pnls.append(float(r["pnl"]))
        except Exception:
            pass
    tp2 = sum(1 for r in items if r.get("status") == "TP2_HIT")
    tp1 = sum(1 for r in items if r.get("status") == "TP1_HIT")
    sl = sum(1 for r in items if r.get("status") == "SL_HIT")
    graded = [r for r in items if (r.get("grade") or "pending") != "pending"]
    correct = sum(1 for r in graded if r["grade"] == "correct")
    return {
        "total": total, "win": win, "loss": loss, "flat": total - win - loss,
        "win_rate": round(win * 100.0 / total, 1) if total else 0.0,
        "avg_pnl": round(sum(pnls) / len(pnls), 3) if pnls else 0.0,
        "total_pnl": round(sum(pnls), 3) if pnls else 0.0,
        "tp1": tp1, "tp2": tp2, "sl": sl,
        "graded": len(graded),
        "grade_accuracy": round(correct * 100.0 / len(graded), 1) if graded else 0.0,
    }


def stats_by_market(days=30):
    out = {}
    for m in ("crypto", "forex", "tehran"):
        out[m] = stats(m, days)
    out["crypto_spot"] = stats("crypto_spot", days)
    out["crypto_futures"] = stats("crypto_futures", days)
    out["all"] = stats(None, days)
    return out


def calibration(market=None, days=90):
    """دقت واقعی مدل به تفکیک بازهٔ اطمینان اعلامی."""
    args = []
    sql = "SELECT * FROM analysis_journal WHERE closed_at>0 AND status NOT IN ('EXPIRED')"
    if market:
        sql += _market_filter(market, args)
    if days:
        sql += " AND closed_at>=?"
        args.append(now_ts() - int(days) * DAY_SECONDS)
    buckets = {}
    for r in rows(sql, args):
        c = int(r.get("confidence") or 0)
        if c <= 0:
            continue
        b = min(95, (c // 10) * 10)
        bkt = buckets.setdefault(b, {"n": 0, "win": 0, "pnl": []})
        bkt["n"] += 1
        if _is_win(r):
            bkt["win"] += 1
        try:
            if r.get("pnl") is not None:
                bkt["pnl"].append(float(r["pnl"]))
        except Exception:
            pass
    out = []
    for b in sorted(buckets.keys(), reverse=True):
        v = buckets[b]
        out.append({
            "range": f"{b}–{b + 9}٪",
            "n": v["n"],
            "win_rate": round(v["win"] * 100.0 / v["n"], 1) if v["n"] else 0.0,
            "avg_pnl": round(sum(v["pnl"]) / len(v["pnl"]), 3) if v["pnl"] else 0.0,
        })
    return out


def symbol_history(market, symbol, limit=6):
    """سابقهٔ یک نماد؛ برای کریپتو هر دو سطل اسپات/فیوچرز (همان حرکت قیمت) با هم دیده می‌شوند."""
    args = []
    sql = "SELECT * FROM analysis_journal WHERE 1=1" + _market_filter(market, args)
    sql += " AND (symbol=? OR symbol LIKE ?) ORDER BY COALESCE(NULLIF(closed_at,0), created_at) DESC LIMIT ?"
    args.extend([symbol, f"%{symbol}%", int(limit)])
    return rows(sql, args)


def adjust_confidence(market, symbol, confidence, lookback=6):
    """کاهش اطمینان اگر سابقهٔ اخیر این نماد پر از استاپ بوده (داده‌محور، نه حدسی)."""
    hist = symbol_history(market, symbol, lookback)
    closed = [r for r in hist if r.get("closed_at")]
    if len(closed) < 3:
        return int(confidence), ""
    sl = sum(1 for r in closed if (r.get("status") == "SL_HIT") or (r.get("pnl") is not None and float(r["pnl"]) < 0))
    if sl >= 3 and sl * 2 >= len(closed):
        note = f"سابقهٔ اخیر این نماد: {sl} زیان از {len(closed)} معاملهٔ بسته — اطمینان کاهش یافت"
        return max(30, int(confidence) - 15), note
    return int(confidence), ""


# ───────────────────────── بلوک‌های پرامپت ─────────────────────────

def _pct(x):
    try:
        return f"{float(x):+.2f}٪"
    except Exception:
        return "—"


def journal_block(market=None, symbol=None, limit=MAX_JOURNAL_IN_PROMPT):
    try:
        if symbol and market:
            items = symbol_history(market, symbol, limit)
        else:
            items = journal_list(limit * 2, market=market, only_closed=True)
            items = items[:limit]
    except Exception:
        return ""
    if not items:
        return ""
    st = _agg(items)
    lines = [
        f"سابقهٔ نتایج اخیر ({st['total']} سیگنال بسته): نرخ موفقیت {st['win_rate']}٪ | "
        f"میانگین سود/زیان {st['avg_pnl']:+.2f}٪ | هدف۱ {st['tp1']} | هدف۲ {st['tp2']} | حد ضرر {st['sl']}"
    ]
    for r in items:
        # ژورنال زمان‌ها را به ثانیه ذخیره می‌کند ولی برخی مسیرها میلی‌ثانیه
        # می‌نویسند ⇒ با to_seconds یکدست می‌شود (وگرنه «year 58733 out of range»).
        d = datetime.fromtimestamp(
            to_seconds(r.get("closed_at") or r.get("created_at") or 0), TEHRAN_TZ)
        g = GRADE_FA.get(r.get("grade") or "pending", "—")
        v = " ".join(str(r.get("verdict") or "").split())[:110]
        lines.append(
            f"• {d.strftime('%m/%d')} {r.get('symbol')} {r.get('sig_type')} "
            f"(اطمینان {r.get('confidence')}٪) → {STATUS_FA.get(r.get('status'), r.get('status'))} "
            f"{_pct(r.get('pnl'))} | ارزیابی: {g}" + (f" — {v}" if v else "")
        )
    return "\n".join(lines)


def digest_block(limit=2):
    try:
        items = rows("SELECT * FROM daily_digest ORDER BY day DESC LIMIT ?", (int(limit),))
    except Exception:
        return ""
    if not items:
        return ""
    out = []
    for d in items:
        out.append(
            f"خلاصهٔ {d['day']}: {d['closed_count']} سیگنال بسته | نرخ موفقیت {d['win_rate'] or 0}٪ | "
            f"میانگین {d['avg_pnl'] or 0:+.2f}٪"
        )
        if d.get("text"):
            out.append(" ".join(str(d["text"]).split())[:400])
    return "\n".join(out)


def lessons_count():
    r = one("SELECT COUNT(*) c FROM chat_lessons WHERE status='active'")
    p = one("SELECT COUNT(*) c FROM chat_lessons WHERE status='pending'")
    return (int(r["c"]) if r else 0, int(p["c"]) if p else 0)


def performance_text(days=30):
    """متن آمادهٔ آمار عملکرد برای پرامپت چت (پاسخ به سؤال «چند درصد موفق بودیم؟»)."""
    sb = stats_by_market(days)
    a = sb["all"]
    if not a["total"]:
        return "هنوز سیگنال بسته‌شده‌ای در ژورنال ثبت نشده است."
    lines = [
        f"در {days} روز گذشته {a['total']} سیگنال بسته شده: {a['win']} موفق ({a['win_rate']}٪)، "
        f"{a['loss']} زیان، {a['flat']} خنثی؛ میانگین سود/زیان هر معامله {a['avg_pnl']:+.2f}٪ و "
        f"مجموع {a['total_pnl']:+.2f}٪.",
    ]
    for m in ("crypto", "forex", "tehran"):
        v = sb[m]
        if v["total"]:
            lines.append(
                f"- {MARKET_FA[m]}: {v['total']} معامله | نرخ موفقیت {v['win_rate']}٪ | "
                f"میانگین {v['avg_pnl']:+.2f}٪ | حد ضرر {v['sl']} مورد"
            )
    cal = calibration(None, days)
    if cal:
        lines.append(
            "دقت واقعی به تفکیک اطمینان اعلامی: "
            + " | ".join(f"{c['range']}: {c['n']} معامله، {c['win_rate']}٪ موفق" for c in cal[:4])
        )
    return "\n".join(lines)


def _verdict_is_substantive(verdict):
    v = " ".join(str(verdict or "").split())
    return len(v) >= 15


def save_usage(task, model, ok, seconds, detail=""):
    try:
        run_sql(
            "INSERT INTO model_usage (ts, task, model, ok, seconds, detail) VALUES (?,?,?,?,?,?)",
            (now_ts(), str(task or ""), str(model or ""), 1 if ok else 0,
             round(float(seconds or 0), 2), str(detail or "")[:200]),
        )
    except Exception:
        pass


def usage_stats(limit=20):
    return rows(
        "SELECT task, model, COUNT(*) n, SUM(ok) ok, ROUND(AVG(seconds),1) avg_s "
        "FROM model_usage GROUP BY task, model ORDER BY n DESC LIMIT ?",
        (int(limit),),
    )


def recent_usage(limit=15):
    return rows("SELECT * FROM model_usage ORDER BY id DESC LIMIT ?", (int(limit),))


def record_feedback(message_id, session_id, rating):
    try:
        run_sql(
            "INSERT INTO chat_feedback (message_id, session_id, rating, ts) VALUES (?,?,?,?)",
            (str(message_id or ""), int(session_id or 0), int(rating), now_ts()),
        )
        return True
    except Exception:
        return False


def feedback_stats():
    r = one("SELECT COUNT(*) n, SUM(CASE WHEN rating>0 THEN 1 ELSE 0 END) up, "
            "SUM(CASE WHEN rating<0 THEN 1 ELSE 0 END) down FROM chat_feedback")
    if not r or not r.get("n"):
        return {"n": 0, "up": 0, "down": 0, "score": 0}
    up, down = int(r["up"] or 0), int(r["down"] or 0)
    return {"n": int(r["n"]), "up": up, "down": down,
            "score": round((up - down) * 100.0 / int(r["n"]), 1)}
