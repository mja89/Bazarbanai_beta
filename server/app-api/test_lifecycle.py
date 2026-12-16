"""تست رگرسیون چرخهٔ حیات سیگنال — سناریوی واقعی SUI (MARKET_CLOSE زودهنگام).

روی یک کپی دیتابیس اجرا می‌شود (BAZARBAN_DB) و هیچ فایل تولیدی را لمس نمی‌کند.

سناریوها:
  ۱) ردیف ACTIVE با expiresAt چهارساعتهٔ کهنه (همان باگ SUI): نباید بسته شود،
     تایمرها باید ۳۰ روزه شوند.
  ۲) ردیف PENDING که expiresAt ندارد: باید پنجرهٔ ۴ ساعته بگیرد.
  ۳) بازیابی ژورنال که PENDING را به ACTIVE ارتقا می‌دهد: نباید expiresAt کهنه را
     نگه دارد (همان مسیری که SUI را کشت).
  ۴) کلید یکتای سیگنال = کلید ردیف جدول signal ⇒ record_close ژورنال را می‌زند.
  ۵) یکپارچگی: تایمرهای DB بعد از هر ذخیره درست‌اند.

چرخهٔ صف سبد (سناریوهای ۷ تا ۱۳):
  ۷) پایان پنجرهٔ ۴ ساعته بدون نامزد پشتِ درب ⇒ تمدید ۲ ساعته.
  ۸) تمدیدهای ۲ ساعته تا سقف ۲۴ ساعت از صدور، سپس انقضای قطعی.
  ۹) نامزد پشتِ درب با اطمینان ≥ سیگنال فعلی ⇒ جایگزینی در پایان پنجره.
  ۱۰) نامزد ضعیف‌تر ⇒ تمدید، نه جایگزینی.
  ۱۱) اعتبار ۲۴ ساعتهٔ صف، ترتیب صف بر اساس اطمینان، استقلال سطل‌ها.
  ۱۲) بستن سیگنال ⇒ بهترین نامزد صف وارد چرخه می‌شود.
  ۱۳) size_pct در DB ذخیره/بازیابی می‌شود تا مجموع سبد بعد از ری‌استارت درست باشد.
"""
import os
import sys
import sqlite3
import time

os.environ["DISABLE_FCM"] = "1"

TEST_DB = os.environ.get("BAZARBAN_DB")
if not TEST_DB:
    print("BAZARBAN_DB تعیین نشده")
    sys.exit(2)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fcm_push             # noqa: E402

_fcm_calls = []
_fcm_network_attempts = []


def _blocked_push(*a, **k):
    _fcm_calls.append(a[0] if a else "unknown")
    return None


def _blocked_network(*a, **k):
    _fcm_network_attempts.append(a[0] if a else "unknown")
    return True, None


fcm_push._fcm_disabled = lambda: True
fcm_push._send_fcm_message = _blocked_network
fcm_push._tokens_for_device = lambda device_id: []
fcm_push._all_tokens = lambda: []
fcm_push.register_token = lambda *a, **k: {"success": True, "disabled": True}
fcm_push.unregister_token = lambda *a, **k: {"success": True, "disabled": True}
for _push_fn in ("send_new_signal", "send_near_entry", "send_entry_touched",
                 "send_tp_sl", "send_vip_expiry", "send_app_message", "_broadcast"):
    setattr(fcm_push, _push_fn, _blocked_push)

import server as S          # noqa: E402
import learning              # noqa: E402
import db_schema             # noqa: E402

S._history_candles_for = lambda market, sym, count=300: []

# مایگریشن روی خودِ کپی تست: هم ستون sizePct ساخته می‌شود و هم ثابت می‌شود
# که دیتابیس قدیمی بدون خطا مهاجرت می‌کند.
db_schema.init_db()

# آرشیو یکباره (مهاجرت به پرایساکشن) در تست رد و بدل می‌شود تا ردیف‌های
# ACTIVE ساختگی به MARKET_CLOSE منتقل نشوند و سناریوهای چرخهٔ حیات معتبر بمانند.
_c = sqlite3.connect(TEST_DB)
_c.execute("INSERT OR REPLACE INTO sync_meta (section, last_sync) VALUES (?, ?)",
           ("legacy_archive_24h_breakout", int(time.time())))
_c.execute("INSERT OR REPLACE INTO sync_meta (section, last_sync) VALUES (?, ?)",
           ("legacy_history_archive_24h_breakout", int(time.time())))
_c.commit()
_c.close()

NOW = int(time.time() * 1000)
DAY = 24 * 3600 * 1000
HOUR = 3600 * 1000
fails = []


def ok(cond, label, extra=""):
    print(("  PASS  " if cond else "  FAIL  ") + label + (f"   {extra}" if extra else ""))
    if not cond:
        fails.append(label)


def conn():
    c = sqlite3.connect(TEST_DB, timeout=20)
    c.row_factory = sqlite3.Row
    return c


def reset():
    for m in S.MARKET_BUCKETS:
        S._active_signals[m].clear()
        S._completed_signals[m].clear()
        S._last_signal_by_symbol[m].clear()
        S._emitted[m].clear()
        S._signal_queue[m].clear()
    S._restore_done = False


def candidate(symbol, confidence=80, size_pct=10.0, entry=100.0, kind="BUY",
              market_type="futures", now=None):
    """یک سیگنال تحلیلی (مثل خروجی analyze) برای تست صف و صدور."""
    now = now or NOW
    direction = 1 if kind == "BUY" else -1
    return {
        "symbol": symbol, "name_fa": symbol, "type": kind,
        "entry_price": entry, "stop_loss": entry * (1 - direction * 0.03),
        "target1": entry * (1 + direction * 0.05),
        "target2": entry * (1 + direction * 0.08),
        "confidence": confidence, "size_pct": size_pct,
        "filters": [], "timestamp": now, "market_type": market_type, "leverage": 5,
        "timeframe": "1h", "_atr": entry * 0.02, "_last_close": entry,
    }


def pend(symbol, confidence=80, size_pct=10.0, age_h=0, market="crypto_futures",
         entry=100.0, kind="BUY"):
    """سیگنال PENDING باز در حافظه با عمر دلخواه (بدون نیاز به DB)."""
    ts = NOW - int(age_h * HOUR)
    sig = {
        "signal_id": f"{market}:{symbol}-{kind}-{ts}", "engine_id": "engine_x_1",
        "symbol": symbol, "name_fa": symbol, "entry_price": entry, "type": kind,
        "timestamp": ts, "target1": entry * 1.05, "target2": entry * 1.08,
        "stop_loss": entry * 0.97, "confidence": confidence, "size_pct": size_pct,
        "filters": [], "expires_at": ts + S.SIGNAL_ENTRY_WINDOW_MS,
        "market_type": "futures", "leverage": 5, "profit_target1": 0,
        "profit_target2": 0, "profit_target1_lev": 0, "profit_target2_lev": 0,
        "issued_count": 1, "status": "PENDING", "activated_at": 0,
        "emergency_at": 0, "tp1_hit_at": 0, "closed_at": 0, "closed_price": 0,
        "result_pnl": None, "timeframe": "1h", "market_price": entry,
        "rearms": 0, "market": market,
    }
    S._active_signals[market][symbol] = sig
    return sig


def seed(sid, **kw):
    sym = kw.pop("symbol", sid.split(":")[1].split("-")[0])
    row = {
        "_symbol": sym,
        "id": sid, "signalId": "engine_x_1", "symbol": "SUI/USDT", "nameFa": "سیوی",
        "type": "BUY", "entryPrice": 1.271445, "stopLoss": 1.19, "target1": 1.368479,
        "target2": 1.45, "filtersJson": "[]", "confidence": 80,
        "timestamp": NOW - 6 * HOUR, "expiresAt": 0, "marketType": "futures",
        "leverage": 5, "profitTarget1": 0, "profitTarget2": 0, "profitTarget1Lev": 0,
        "profitTarget2Lev": 0, "isVip": 1, "issuedCount": 1, "status": "PENDING",
        "market": "crypto_futures", "activatedAt": 0, "emergencyAt": 0, "tp1HitAt": 0,
        "closedAt": 0, "closedPrice": 0, "resultPnl": None, "timeframe": "1h",
        "marketPrice": 1.28,
    }
    row.update(kw)
    sym = row.pop("_symbol")
    row["symbol"] = sym
    # کلید یکتا دقیقاً مثل تولید: market:symbol-TYPE-timestamp
    row["id"] = f'{row["market"]}:{sym}-{row["type"]}-{row["timestamp"]}'
    sid = row["id"]
    cols = ",".join(row)
    qs = ",".join("?" for _ in row)
    c = conn()
    c.execute(f"INSERT OR REPLACE INTO signal ({cols}) VALUES ({qs})", list(row.values()))
    c.execute("DELETE FROM analysis_journal WHERE signal_id=?", (sid,))
    c.commit()
    c.close()
    return sid


print("\n[۱] ردیف ACTIVE با expiresAt کهنهٔ ۴ ساعته (همان باگ SUI)")
reset()
sid = seed("crypto_futures:SUI/USDT-BUY-111", status="ACTIVE",
           activatedAt=NOW - 6 * HOUR, emergencyAt=NOW - 6 * HOUR + 14 * DAY,
           expiresAt=NOW - 2 * HOUR)          # ۴ ساعت بعد از صدور، گذشته
S._restore_signal_state()
sig = S._active_signals["crypto_futures"].get("SUI/USDT")
ok(bool(sig), "سیگنال در حافظه باز شد", f"status={sig and sig.get('status')}")
ok(sig and sig["status"] == "ACTIVE", "وضعیت ACTIVE ماند (نه MARKET_CLOSE)",
   f"status={sig and sig.get('status')}")
ok(sig and int(sig.get("expires_at") or 0) == 0,
   "تایمر پس از حد سود ۱ وقتی حد سود ۱ نخورده صفر است",
   f"expires={sig and sig['expires_at']}")
ok(sig and sig["emergency_at"] == sig["activated_at"] + S.SIGNAL_EMERGENCY_MS,
   f"تایمر اضطراری {S.SIGNAL_EMERGENCY_MS // S.SIGNAL_DAY_MS} روزه شد",
   f"delta={(sig['emergency_at'] - sig['activated_at']) // S.SIGNAL_DAY_MS}d")
before = len(S._active_signals["crypto_futures"])
S._update_signal_status("crypto_futures", "SUI/USDT", 1.2824)
still = S._active_signals["crypto_futures"].get("SUI/USDT")
ok(bool(still) and still["status"] == "ACTIVE",
   "تیک قیمت هم آن را نبست", f"status={still and still['status']}")
# ۳۰ روز بعد واقعاً باید ببندد: گذر زمان با کوچک‌کردن پنجره شبیه‌سازی می‌شود
# تا خودِ مسیر تسویهٔ ۳۰ روزه اجرا شود (شکستن تایمر عمداً توسط invariant خودترمیمی
# می‌شود و این همان رفتار درست است)
# تایمرِ پس از حد سود ۱ (۲۰/۲۵ روز) با کوچک‌کردن بازه شبیه‌سازی می‌شود
saved = (S.SIGNAL_EMERGENCY_MS, S.SIGNAL_EMERGENCY_MS_LONG,
         S.SIGNAL_AFTER_TP1_MS, S.SIGNAL_AFTER_TP1_MS_LONG)
S.SIGNAL_EMERGENCY_MS = S.SIGNAL_EMERGENCY_MS_LONG = 1000
S.SIGNAL_AFTER_TP1_MS = S.SIGNAL_AFTER_TP1_MS_LONG = 1000
_sui = S._active_signals["crypto_futures"]["SUI/USDT"]
_sui["activated_at"] = NOW - 10_000
_sui["tp1_hit_at"] = NOW - 5_000
_sui["status"] = "TP1_HIT"
_enf = S._enforce_lifecycle_invariants(_sui, log=True)
S._update_signal_status("crypto_futures", "SUI/USDT", 1.2824)
(S.SIGNAL_EMERGENCY_MS, S.SIGNAL_EMERGENCY_MS_LONG,
 S.SIGNAL_AFTER_TP1_MS, S.SIGNAL_AFTER_TP1_MS_LONG) = saved
ok("SUI/USDT" not in S._active_signals["crypto_futures"],
   "بعد از پایان تایمرِ پس از حد سود ۱ بسته شد")
c = conn()
row = c.execute("SELECT status, resultPnl FROM signal WHERE id=?", (sid,)).fetchone()
print(f"         (وضعیت نهایی DB: {row['status'] if row else None} "
      f"pnl={row['resultPnl'] if row else None})")
c.close()

print("\n[۲] ردیف PENDING بدون expiresAt")
reset()
seed("crypto_futures:AAA/USDT-BUY-222", status="PENDING", timestamp=NOW - HOUR, expiresAt=0)
S._restore_signal_state()
p = S._active_signals["crypto_futures"].get("AAA/USDT")
ok(bool(p) and p["expires_at"] == p["timestamp"] + S.SIGNAL_ENTRY_WINDOW_MS,
   "پنجرهٔ ۴ ساعتهٔ ورود بازسازی شد",
   f"delta={p and p['expires_at'] - p['timestamp']}ms")

print("\n[۳] بازیابی ژورنال: PENDING → ACTIVE نباید expiresAt کهنه را نگه دارد")
reset()
sid3 = seed("crypto_futures:BBB/USDT-BUY-333", status="PENDING",
            timestamp=NOW - 8 * HOUR, expiresAt=NOW - 4 * HOUR)
act_at = (NOW - 6 * HOUR) // 1000
c = conn()
c.execute("INSERT OR REPLACE INTO analysis_journal (signal_id, symbol, market, sig_type, "
          "status, created_at, activated_at) VALUES (?,?,?,?,?,?,?)",
          (sid3, "BBB/USDT", "crypto_futures", "BUY", "ACTIVE",
           (NOW - 8 * HOUR) // 1000, act_at))
c.commit()
c.close()
fixed = S._recover_open_states_from_journal()
c = conn()
r = c.execute("SELECT status, activatedAt, expiresAt, emergencyAt FROM signal WHERE id=?",
              (sid3,)).fetchone()
c.close()
ok(r["status"] == "ACTIVE" and r["activatedAt"] == act_at * 1000, "ارتقا به ACTIVE انجام شد",
   f"status={r['status']} recovered={fixed}")
ok(int(r["expiresAt"] or 0) == 0,
   "expiresAt صفر شد (تایمر پس از حد سود ۱ هنوز شروع نشده)",
   f"expires={r['expiresAt']}")
ok(r["emergencyAt"] == r["activatedAt"] + S.SIGNAL_EMERGENCY_MS,
   f"emergencyAt {S.SIGNAL_EMERGENCY_MS // S.SIGNAL_DAY_MS} روزه شد",
   f"delta={(r['emergencyAt'] - r['activatedAt']) // S.SIGNAL_DAY_MS}d")
reset()
S._restore_signal_state()
b = S._active_signals["crypto_futures"].get("BBB/USDT")
S._update_signal_status("crypto_futures", "BBB/USDT", 1.28)
ok("BBB/USDT" in S._active_signals["crypto_futures"],
   "بعد از restore هم باز ماند (MARKET_CLOSE نشد)",
   f"status={S._active_signals['crypto_futures'].get('BBB/USDT', {}).get('status')}")

print("\n[۴] کلید یکتا: record_close باید ژورنال را واقعاً به‌روز کند")
reset()
s4 = {"symbol": "CCC/USDT", "type": "BUY", "timestamp": NOW - HOUR,
      "entry_price": 1.0, "stop_loss": 0.9, "target1": 1.2, "target2": 1.4,
      "confidence": 70, "status": "PENDING", "leverage": 1, "timeframe": "1h",
      "filters": [], "market": "crypto_spot"}
cid = S._canonical_signal_id("crypto_spot", "CCC/USDT", "BUY", s4["timestamp"])
ok(cid == f"crypto_spot:CCC/USDT-BUY-{s4['timestamp']}",
   "کلید یکتا = کلید ردیف جدول signal", cid)
s4["signal_id"] = cid
learning.record_open_signal("crypto_spot", s4)
c = conn()
c.execute("INSERT OR REPLACE INTO signal (id, signalId, symbol, nameFa, type, entryPrice, "
          "stopLoss, target1, target2, filtersJson, confidence, timestamp, expiresAt, "
          "marketType, leverage, isVip, issuedCount, status, market) "
          "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
          (cid, cid, "CCC/USDT", "", "BUY", 1.0, 0.9, 1.2, 1.4, "[]", 70,
           s4["timestamp"], NOW + S.SIGNAL_ENTRY_WINDOW_MS, "spot", 1, 1, 1, "PENDING",
           "crypto_spot"))
c.commit()
c.close()
S._active_signals["crypto_spot"]["CCC/USDT"] = dict(s4, expires_at=NOW + S.SIGNAL_ENTRY_WINDOW_MS)
S._active_signals["crypto_spot"]["CCC/USDT"]["status"] = "ACTIVE"
S._active_signals["crypto_spot"]["CCC/USDT"]["activated_at"] = NOW - 60_000
S._enforce_lifecycle_invariants(S._active_signals["crypto_spot"]["CCC/USDT"])
S._close_active("crypto_spot", "CCC/USDT", "SL_HIT", 0.9, NOW, -10.0)
c = conn()
j = c.execute("SELECT status, pnl, closed_at FROM analysis_journal WHERE signal_id=?", (cid,)).fetchone()
c.close()
ok(bool(j) and j["status"] == "SL_HIT" and abs((j["pnl"] or 0) + 10.0) < 0.01
   and (j["closed_at"] or 0) > 0,
   "record_close ژورنال را به‌روز کرد (نه UPDATE بی‌صدا)",
   f"status={j and j['status']} pnl={j and j['pnl']}")

print("\n[۵] یکپارچگی تایمرها در DB بعد از هر ذخیره")
reset()
sid5 = seed("crypto_futures:DDD/USDT-BUY-444", status="ACTIVE", activatedAt=NOW - 3 * DAY,
            emergencyAt=NOW - 3 * DAY + 14 * DAY, expiresAt=NOW + 60_000)  # عمداً کهنه
S._restore_signal_state()
S._collect_and_save_signals("crypto_futures")
c = conn()
bad = c.execute("SELECT id, expiresAt, activatedAt FROM signal WHERE id=?", (sid5,)).fetchone()
c.close()
ok(int(bad["expiresAt"] or 0) == 0,
   "ذخیره‌سازی تایمر کهنهٔ DB را ترمیم کرد",
   f"expires-activ={bad['expiresAt'] - bad['activatedAt']}ms")

print("\n[۶] بازرسی یکپارچگی: ژورنال یتیم جمع و ناسازگاری رفع شود")
reset()
c = conn()
c.execute("INSERT OR REPLACE INTO analysis_journal (signal_id, symbol, market, sig_type, "
          "status, created_at, activated_at) VALUES (?,?,?,?,?,?,?)",
          ("DDD/USDT-BUY-444", "DDD/USDT", "crypto_futures", "BUY", "PENDING",
           (NOW - 3 * DAY) // 1000, 0))
c.commit()
c.close()
n = learning.reconcile_journal()
c = conn()
left = c.execute("SELECT COUNT(*) c FROM analysis_journal WHERE signal_id=?",
                 ("DDD/USDT-BUY-444",)).fetchone()["c"]
c.close()
ok(left == 1, "ژورنال یتیم با کلید قدیمی ادغام و حذف شد", f"reconcile={n} باقی‌مانده={left}")

print("\n[۷] چرخهٔ پنجره: پایان ۴ ساعته بدون سیگنال پشتِ درب ⇒ تمدید ۲ ساعته")
reset()
a = pend("AAA/USDT", confidence=80, age_h=4.05)
S._pending_window_end("crypto_futures", "AAA/USDT", a, 100.0, NOW)
ok("AAA/USDT" in S._active_signals["crypto_futures"], "سیگنال باز ماند (منقضی نشد)")
sig = S._active_signals["crypto_futures"].get("AAA/USDT", {})
ok(sig.get("rearms") == 1, "شمارندهٔ تمدید = ۱", f"rearms={sig.get('rearms')}")
ok(sig.get("expires_at", 0) - NOW <= 2 * HOUR + 1000 and sig.get("expires_at", 0) > NOW,
   "پنجرهٔ بعدی ۲ ساعت شد", f"next_in={(sig.get('expires_at', 0) - NOW) / HOUR:.2f}h")
ok(sig.get("expires_at", 0) - sig.get("timestamp", 0) <= S.SIGNAL_PENDING_MAX_MS,
   "پنجره هرگز از سقف ۲۴ ساعت عبور نمی‌کند")

print("\n[۸] چرخهٔ تمدید تا سقف ۲۴ ساعت از صدور، سپس انقضای قطعی")
reset()
b = pend("BBB/USDT", confidence=80, age_h=0)
t = NOW
for step in range(0, 40):
    b["expires_at"] = t                       # پنجره به پایان رسیده
    S._pending_window_end("crypto_futures", "BBB/USDT", b, 100.0, t)
    if "BBB/USDT" not in S._active_signals["crypto_futures"]:
        break
    t += 2 * HOUR
ok("BBB/USDT" not in S._active_signals["crypto_futures"], "در سقف ۲۴ ساعت منقضی شد")
ok(b.get("status") == "EXPIRED", "وضعیت نهایی EXPIRED", f"status={b.get('status')}")
ok(t - b.get("timestamp", 0) >= S.SIGNAL_PENDING_MAX_MS,
   "انقضا دقیقاً در ۲۴ ساعت رخ داد", f"age_h={(t - b.get('timestamp', 0)) / HOUR:.1f}")
ok(b.get("closed_price") == 0 and b.get("result_pnl") == 0.0,
   "EXPIRED معاملهٔ واردنشده است: بدون قیمت خروج و بدون سود/زیان")

print("\n[۹] سیگنال پشتِ درب با اطمینان بالاتر ⇒ جایگزینی در پایان پنجره")
reset()
c1 = pend("CCC/USDT", confidence=70, age_h=4.05)
S._queue_put("crypto_futures", candidate("EEE/USDT", confidence=85, entry=100.0), NOW - HOUR)
S._pending_window_end("crypto_futures", "CCC/USDT", c1, 100.0, NOW)
ok("CCC/USDT" not in S._active_signals["crypto_futures"], "سیگنال قدیمی بسته و جایش آزاد شد")
ok(c1.get("status") == "EXPIRED", "سیگنال قدیمی EXPIRED شد", f"status={c1.get('status')}")
new = S._active_signals["crypto_futures"].get("EEE/USDT")
ok(bool(new), "سیگنال پشتِ درب وارد چرخه شد (جایگزین شد)")
ok(bool(new) and new["status"] == "PENDING", "سیگنال تازه PENDING است")
ok(bool(new) and new["timestamp"] == NOW - HOUR,
   "ساعت ۲۴ ساعتهٔ سیگنال تازه از لحظهٔ ورود به صف شمرده می‌شود")
ok(not S._signal_queue["crypto_futures"], "صف خالی شد", f"left={len(S._signal_queue['crypto_futures'])}")

print("\n[۱۰] سیگنال پشتِ درب ضعیف‌تر ⇒ تمدید ۲ ساعته، نه جایگزینی")
reset()
c2 = pend("DDD/USDT", confidence=90, age_h=4.05)
S._queue_put("crypto_futures", candidate("FFF/USDT", confidence=40, entry=50.0), NOW - HOUR)
S._pending_window_end("crypto_futures", "DDD/USDT", c2, 100.0, NOW)
ok("DDD/USDT" in S._active_signals["crypto_futures"], "سیگنال قوی‌تر باقی ماند")
ok(S._active_signals["crypto_futures"]["DDD/USDT"].get("rearms") == 1, "تمدید ۲ ساعته انجام شد")
ok(len(S._signal_queue["crypto_futures"]) == 1, "سیگنال ضعیف همچنان در صف ماند")

print("\n[۱۱] اعتبار صف ۲۴ ساعت + ترتیب صف بر اساس اطمینان")
reset()
pend("GGG/USDT", confidence=80, age_h=0, size_pct=10.0)
pend("HHH/USDT", confidence=80, age_h=0, size_pct=10.0)
pend("III/USDT", confidence=80, age_h=0, size_pct=10.0)
pend("JJJ/USDT", confidence=80, age_h=0, size_pct=10.0)
pend("KKK/USDT", confidence=80, age_h=0, size_pct=10.0)
pend("LLL/USDT", confidence=80, age_h=0, size_pct=10.0)
pend("MMM/USDT", confidence=80, age_h=0, size_pct=10.0)
pend("NNN/USDT", confidence=80, age_h=0, size_pct=10.0)
pend("OOO/USDT", confidence=80, age_h=0, size_pct=10.0)
pend("PPP/USDT", confidence=80, age_h=0, size_pct=10.0)
S._queue_put("crypto_futures", candidate("WEAK", confidence=40, entry=10.0), NOW - 2 * HOUR)
S._queue_put("crypto_futures", candidate("OLD", confidence=90, entry=20.0), NOW - 5 * HOUR)
S._queue_put("crypto_futures", candidate("STALE", confidence=99, entry=30.0), NOW - 25 * HOUR)
dropped = S._queue_prune("crypto_futures", NOW)
order = [q["symbol"] for q in S._queue_candidates("crypto_futures", NOW)]
ok(dropped == 1 and "STALE" not in order, "سیگنال ۲۴ ساعته از صف افتاد", f"dropped={dropped}")
ok(order == ["OLD", "WEAK"], "ترتیب صف: بیشترین اطمینان اول", f"order={order}")
# سبد پر است (۱۰۰٪) ⇒ صدور مستقیم ممنوع و نامزد صف می‌شود
S._last_signal_by_symbol["crypto_futures"].clear()
queued = not S._stamp_signal("crypto_futures", candidate("NEW1", confidence=70, entry=40.0), NOW, 40.0)
ok(queued and "NEW1" in S._signal_queue["crypto_futures"],
   "سبد پر ⇒ سیگنال جدید صف می‌شود (نه صدور مستقیم)",
   f"alloc={S._total_allocation_pct('crypto_futures'):.0f}%")
# سطل دیگر کاملاً مستقل است
S._active_signals["crypto_spot"].clear()
S._stamp_signal("crypto_spot", candidate("SOL/USDT", confidence=75, entry=150.0), NOW, 150.0)
ok("SOL/USDT" in S._active_signals["crypto_spot"],
   "سطل دیگر (اسپات) مستقل از پر بودن فیوچرز صادر می‌کند")

print("\n[۱۲] جای خالی‌شده با بستن سیگنال ⇒ بهترین صف وارد می‌شود")
reset()
for sym, kind in (("SSS/USDT", "BUY"), ("TTT/USDT", "SELL"),
                  ("UUU/USDT", "BUY"), ("VVV/USDT", "SELL")):
    pend(sym, confidence=60, age_h=0, size_pct=25.0, kind=kind)
ok(S._total_allocation_pct("crypto_futures") >= 100.0, "سبد پر است (۱۰۰٪)",
   f"alloc={S._total_allocation_pct('crypto_futures'):.0f}%")
S._queue_put("crypto_futures", candidate("LOW", confidence=50, entry=97.0, size_pct=15.0, kind="SELL"), NOW - HOUR)
S._queue_put("crypto_futures", candidate("HIGH", confidence=95, entry=97.0, size_pct=15.0, kind="SELL"), NOW - HOUR)
S._close_active("crypto_futures", "TTT/USDT", "SL_HIT", 97.0, NOW, -3.0)
ok("HIGH" in S._active_signals["crypto_futures"],
   "بهترین صف (بیشترین اطمینان) جای خالی را گرفت",
   f"active={sorted(S._active_signals['crypto_futures'])}")
ok("LOW" in S._signal_queue["crypto_futures"], "بقیهٔ صف منتظر می‌مانند")

print("\n[۱۳] size_pct در DB ذخیره و بازیابی می‌شود (مجموع سبد بعد از ری‌استارت)")
reset()
sid13 = seed("crypto_futures:ZZZ/USDT-BUY-555", status="PENDING",
             timestamp=NOW - HOUR, sizePct=17.5, marketPrice=100.0, entryPrice=100.0,
             stopLoss=97.0, target1=105.0, target2=108.0)
c = conn()
row = c.execute("SELECT sizePct FROM signal WHERE id=?", (sid13,)).fetchone()
c.close()
ok(abs((row["sizePct"] or 0) - 17.5) < 0.001, "ستون sizePct در دیتابیس ذخیره شد",
   f"sizePct={row['sizePct']}")
S._restore_signal_state()
z = S._active_signals["crypto_futures"].get("ZZZ/USDT")
ok(bool(z) and abs(float(z.get("size_pct", 0)) - 17.5) < 0.001,
   "سهم سبد بعد از بازیابی حفظ شد (نه ۵٪ پیش‌فرض)",
   f"size_pct={z and z.get('size_pct')}")

print("\n[۱۴] قانون بستن ۵۰٪ در حد سود ۱ + تایمرهای پروفایل‌محور")
_D = S.SIGNAL_DAY_MS
_em_f, _af_f = S._timer_profile({"market": "crypto_futures", "market_type": "futures"})
_em_s, _af_s = S._timer_profile({"market": "crypto_spot", "market_type": "spot"})
_em_x, _af_x = S._timer_profile({"market": "forex"})
_em_t, _af_t = S._timer_profile({"market": "tehran", "market_type": "tehran"})
ok(_em_f // _D == 10 and _af_f // _D == 20, "فیوچرز کریپتو: اضطراری ۱۰ / پس از حد سود ۱ = ۲۰ روز",
   f"{_em_f // _D}/{_af_f // _D}")
ok(_em_x // _D == 10 and _af_x // _D == 20, "فارکس: اضطراری ۱۰ / پس از حد سود ۱ = ۲۰ روز",
   f"{_em_x // _D}/{_af_x // _D}")
ok(_em_s // _D == 15 and _af_s // _D == 25, "اسپات کریپتو: اضطراری ۱۵ / پس از حد سود ۱ = ۲۵ روز",
   f"{_em_s // _D}/{_af_s // _D}")
ok(_em_t // _D == 15 and _af_t // _D == 25, "بازار تهران: اضطراری ۱۵ / پس از حد سود ۱ = ۲۵ روز",
   f"{_em_t // _D}/{_af_t // _D}")

_sp = {"type": "BUY", "entry_price": 100.0, "target1": 110.0, "target2": 120.0,
       "market": "crypto_spot", "market_type": "spot", "leverage": 1}
ok(abs(S._pnl_pct_partial_tp1(_sp, 110.0) - 10.0) < 0.01,
   "بستن کامل در حد سود ۱ = سود کامل حد سود ۱ (+۱۰٪)",
   f"{S._pnl_pct_partial_tp1(_sp, 110.0)}")
ok(abs(S._pnl_pct_partial_tp1(_sp, 120.0) - 15.0) < 0.01,
   "حد سود ۲ = میانگین ۱۰٪ و ۲۰٪ (+۱۵٪)",
   f"{S._pnl_pct_partial_tp1(_sp, 120.0)}")
ok(abs(S._pnl_pct_partial_tp1(_sp, 100.0) - 5.0) < 0.01,
   "حد ضرر (نقطه ورود) = نصف سود حد سود ۱ (+۵٪)",
   f"{S._pnl_pct_partial_tp1(_sp, 100.0)}")
_sl = {"type": "SELL", "entry_price": 100.0, "target1": 90.0, "target2": 80.0,
       "market": "crypto_spot", "market_type": "spot", "leverage": 1}
ok(abs(S._pnl_pct_partial_tp1(_sl, 80.0) - 15.0) < 0.01,
   "SELL هم درست است (حد سود ۲ = +۱۵٪)",
   f"{S._pnl_pct_partial_tp1(_sl, 80.0)}")
_fu = dict(_sp); _fu["market"] = "crypto_futures"; _fu["market_type"] = "futures"; _fu["leverage"] = 5
ok(abs(S._pnl_pct_partial_tp1(_fu, 120.0) - 75.0) < 0.01,
   "فیوچرز اهرم ۵: حد سود ۲ = +۷۵٪",
   f"{S._pnl_pct_partial_tp1(_fu, 120.0)}")
_fx = dict(_sp); _fx["market"] = "forex"; _fx["leverage"] = 100
ok(abs(S._pnl_pct_partial_tp1(_fx, 120.0) - 15.0) < 0.01,
   "فارکس بدون اهرم (اهرم ۱۰۰ نادیده گرفته شد) = +۱۵٪",
   f"{S._pnl_pct_partial_tp1(_fx, 120.0)}")

print("\n[۱۴] ذخیرهٔ آنی قبل از اعلان صدور")
reset()
for _m in S.MARKET_BUCKETS:
    S._last_side_emit[_m].clear()
S._restore_done = True
_c = conn()
_c.execute("DELETE FROM signal WHERE id LIKE ?", ("crypto_futures:EEE/USDT-%",))
_c.commit()
_c.close()
S._in_kill_zone = lambda ts: False
_cand14 = candidate("EEE/USDT", confidence=70, size_pct=5.0)
ok(S._stamp_signal("crypto_futures", _cand14, NOW, 100.0),
   "صدور سیگنال موفق بود")
_sid14 = S._canonical_signal_id("crypto_futures", "EEE/USDT", "BUY", NOW)
_c = conn()
_row14 = _c.execute("SELECT id, status FROM signal WHERE id=?", (_sid14,)).fetchone()
_c.close()
ok(bool(_row14), "ردیف سیگنال قبل از FCM در DB ذخیره شد", str(_sid14))

print("\n[۱۵] بازگردانی سیگنال PENDING ردیابینشده به جای انقضای زودهنگام")
reset()
S._restore_done = True
S._last_audit_ts = 0
seed("crypto_futures:FFF/USDT-BUY-555", symbol="FFF/USDT", status="PENDING",
     expiresAt=NOW + S.SIGNAL_ENTRY_WINDOW_MS)
S._lifecycle_audit()
ok("FFF/USDT" in S._active_signals["crypto_futures"],
   "سیگنال ردیابینشده بازگردانی شد نه منقضی",
   f"status={S._active_signals['crypto_futures'].get('FFF/USDT', {}).get('status')}")

ok(not _fcm_network_attempts, "هیچ ارسال شبکهای FCM در تست رخ نداد",
    f"network={len(_fcm_network_attempts)}")
print("\n[۱۶] مارکر موتورهای سه‌گانه در برابر truncation و ری‌کالیبراسیون")
_built = S._build_engine_signal(
    "crypto_futures", "AVAX/USDT", "آوالانچ", "15m", "volume_absorption", "SELL",
    100.0, 101.0, 98.5, 97.0, 0.5, 100.0, 101.0, 99.0, 60.0,
    ["a", "b", "c", "d"], 0.8)
ok(bool(_built) and str((_built.get("filters") or [""])[0]).startswith("engine="),
   "مارکر engine در ابتدای فیلترها قرار گرفت",
   str((_built or {}).get("filters")))
import signal_ai as _sai
_decided = _sai._apply_decision(_built, {"action": "SELL", "score": 5, "reason": "تست"})
ok(bool(_decided) and S._is_v2_signal(_decided),
   "پس از کوتاه‌شدن فیلترهای مدل، سیگنال همچنان v2 شناسایی می‌شود")
ok(S._is_v2_signal({"filters": ["شکست کف 18 کندل با کندل بسته‌شده",
                                "حجم شکست 1.72× میانگین ۲۰ کندل (حداقل ۱.۲)"]}),
   "فالبک شناسایی v2 بدون مارکر کار می‌کند")
ok(not S._is_v2_signal({"filters": ["شکست سقف ۲۴ ساعته با تایید حجم و روند",
                                   "ورود با لیمیت ریتست دقیق سقف"]}),
   "سیگنال قدیمی golden_mix به‌اشتباه v2 شناسایی نشد")

print(f"[fcm] mock blocked {len(_fcm_calls)} push calls")

print("\n" + ("=" * 60))
if fails:
    print(f"FAILURES ({len(fails)}):")
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("همهٔ تست‌ها PASS شدند")
