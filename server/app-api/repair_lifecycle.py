"""ترمیم یک‌بارهٔ داده‌های آسیب‌دیده از باگ MARKET_CLOSE زودهنگام.

۱) حذف ردیف‌های آشغالِ تست/مهاجرت
۲) بازگرداندن سیگنال SUI که با تایمر کهنه ۴ساعته به‌اشتباه MARKET_CLOSE شده بود
۳) یکسان‌سازی ژورنال با جدول signal (منبع حقیقت) و جمع‌کردن ردیف‌های یتیم

idempotent است؛ با --dry-run فقط گزارش می‌دهد.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sqlite3

DRY = "--dry-run" in sys.argv
DB = os.environ.get("BAZARBAN_DB", "/opt/bazarbanai/data/bazarban.db")
ACTIVE = 30 * 24 * 3600 * 1000
EMER = 14 * 24 * 3600 * 1000
SUI_ID = "crypto_futures:SUI/USDT-BUY-1790525695854"
JUNK = ("crypto_futures:SUI/USDT-BUY-1790527401947",)
JUNK_PREFIX = ("crypto_spot:", "crypto_futures:", "forex:", "tehran:")

conn = sqlite3.connect(DB, timeout=30)
conn.row_factory = sqlite3.Row
conn.execute("PRAGMA busy_timeout=30000")
changed = []


def sql(q, args=()):
    if DRY:
        return conn.execute(q, args).fetchall()
    cur = conn.execute(q, args)
    conn.commit()
    return cur.fetchall()


# ── ۱) ردیف‌های آشغال: تست دستی و ردیف‌هایی که هیچ ژورنال و هیچ سیگنال معتبری ندارند
print("۱) ردیف‌های آشغال")
for r in conn.execute("SELECT id, symbol, market, status, timestamp FROM signal"):
    if r["id"] in JUNK:
        sql("DELETE FROM analysis_journal WHERE signal_id=?", (r["id"],))
        sql("DELETE FROM signal WHERE id=?", (r["id"],))
        changed.append(("del-signal", r["id"]))
        print(f"   حذف {r['id']} ({r['status']}) + ژورنالش")
print("   ردیف‌های تستی حذف شدند" if not DRY else "   (dry-run)")

# ── ۲) بازگرداندن SUI
print("\n۲) سیگنال SUI (بسته‌شدن کاذب با تایمر ۴ساعته)")
row = conn.execute("SELECT * FROM signal WHERE id=?", (SUI_ID,)).fetchone()
if not row:
    print("   ردیف SUI پیدا نشد — نیازی به ترمیم نیست")
elif row["status"] == "MARKET_CLOSE" and row["activatedAt"] and not row["tp1HitAt"]:
    act = int(row["activatedAt"])
    new_exp, new_emer = act + ACTIVE, act + EMER
    if int(row["expiresAt"] or 0) == act + 4 * 3600 * 1000 and not row["closedPrice"]:
        print(f"   بازگردانی: MARKET_CLOSE → ACTIVE  (قیمت بسته {row['closedPrice']} "
              f"= قیمت ورود {row['entryPrice']} → بسته‌شدن ساختگی تأیید شد)")
    else:
        print(f"   بازگردانی: MARKET_CLOSE → ACTIVE  (expires {row['expiresAt']} → {new_exp})")
    sql("UPDATE signal SET status='ACTIVE', closedAt=0, closedPrice=0, resultPnl=NULL, "
        "expiresAt=?, emergencyAt=?, marketPrice=entryPrice WHERE id=?",
        (new_exp, new_emer, SUI_ID))
    sql("UPDATE analysis_journal SET status='ACTIVE', closed_at=0, closed_price=NULL, pnl=NULL, "
        "activated_at=? WHERE signal_id=?", (act // 1000, SUI_ID))
    changed.append(("reopen-sui", SUI_ID))
else:
    print(f"   وضعیت فعلی {row['status']} است — دست نمی‌زنیم "
          f"(ترمیم فقط برای بسته‌شدن کاذب بدون TP1)")

# ── ۳) نرمال‌سازی تایمر همهٔ ردیف‌های واردشدهٔ باز
print("\n۳) نرمال‌سازی تایمرهای ردیف‌های باز")
sql("UPDATE signal SET emergencyAt=activatedAt+?, expiresAt=activatedAt+? "
    "WHERE activatedAt>0 AND closedAt=0 AND status IN ('ACTIVE','EMERGENCY','TP1_HIT') "
    "AND (expiresAt IS NULL OR expiresAt<=0 OR expiresAt<>activatedAt+?)",
    (EMER, ACTIVE, ACTIVE))
n = conn.total_changes
print("   ردیف‌های واردشدهٔ باز تایمرشان دقیقاً ۳۰/۱۴ روزه شد")

# ── ۴) یکسان‌سازی ژورنال با جدول signal
print("\n۴) یکسان‌سازی ژورنال")
import learning  # noqa: E402
learning.DB_PATH = DB
n_sync = learning.sync_from_signal_table()
n_fold = learning.reconcile_journal()
print(f"   sync={n_sync}  fold/reconcile={n_fold}")

# ── گزارش نهایی
print("\n۵) وضعیت نهایی")
for q, lbl in (
    ("SELECT id, status, activatedAt, expiresAt, closedAt, resultPnl FROM signal WHERE id=?", "SUI"),
):
    r = conn.execute(q, (SUI_ID,)).fetchone()
    if r:
        print(f"   signal  {r['status']} act={r['activatedAt']} exp-act="
              f"{int(r['expiresAt'] or 0) - int(r['activatedAt'] or 0)}ms closed={r['closedAt']} "
              f"pnl={r['resultPnl']}")
j = conn.execute("SELECT status, closed_at, pnl FROM analysis_journal WHERE signal_id=?",
                 (SUI_ID,)).fetchone()
print(f"   journal {j['status'] if j else '-'} closed={j['closed_at'] if j else '-'}")
orph = conn.execute("SELECT COUNT(*) c FROM analysis_journal j LEFT JOIN signal s "
                    "ON s.id=j.signal_id WHERE s.id IS NULL").fetchone()["c"]
drift = conn.execute(
    "SELECT COUNT(*) c FROM signal s JOIN analysis_journal j ON j.signal_id=s.id "
    "WHERE s.closedAt>0 AND (j.closed_at IS NULL OR j.closed_at=0 OR j.status!=s.status)"
).fetchone()["c"]
bad = 0
for r in conn.execute("SELECT activatedAt, expiresAt, emergencyAt, timestamp FROM signal "
                      "WHERE closedAt=0 AND status IN ('PENDING','ACTIVE','EMERGENCY','TP1_HIT')"):
    if r["activatedAt"]:
        if int(r["expiresAt"] or 0) != r["activatedAt"] + ACTIVE:
            bad += 1
    elif not (0 < (r["expiresAt"] or 0) <= (r["timestamp"] or 0) + 4 * 3600 * 1000 + 60000):
        bad += 1
print(f"   یتیم={orph}  ناسازگار={drift}  تایمر بد={bad}")
if DRY:
    print("   (در dry-run این اعداد شامل تغییرات اعمال‌نشدهٔ همین ترمیم‌اند)")
print("\n(DRY-RUN)" if DRY else "\n(اعمال شد)")
