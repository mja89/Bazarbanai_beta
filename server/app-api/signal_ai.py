#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ماژول سیگنال هوشمند ترکیبی
=============================
اندیکاتورها همچنان الگوریتمی محاسبه می‌شوند، اما صدور نهایی سیگنال
(برای سمبل‌هایی که امتیاز الگوریتمی از آستانه گذشته) با مشورت مدل
OmniRoute انجام می‌شود تا سوابق سیگنال‌های قبلی همان سمبل و قوانین
صدور (فاصله زمانی، درصد تغییر) نیز در تصمیم لحاظ شود.

این ماژول ناهمگام است: اولین بار سیگنال الگوریتمی بلافاصله صادر می‌شود
و در پس‌زمینه مشورت AI انجام و در کش ذخیره می‌شود تا در درخواست بعدی
جایگزین شود. اگر AI در دسترس نباشد، سیگنال الگوریتمی بدون تغییر می‌ماند.
"""
import json
import os
import threading
import time
import urllib.request
from datetime import datetime, timezone, timedelta

import learning
from chat_memory import manager_notes_block
from model_chain import DEFAULT_MODEL_CHAIN

DATA_DIR = "/opt/bazarbanai/app-api"

OMNIROUTE_API_BASE = os.environ.get("OMNIROUTE_API_BASE", "http://127.0.0.1:20128").strip().rstrip("/")
OMNIROUTE_API_KEY = os.environ.get("OMNIROUTE_API_KEY", "").strip()
OMNIROUTE_ENABLED = os.environ.get("OMNIROUTE_ENABLED", "1").strip() not in ("", "0", "false", "False", "no")
AI_MODELS = [m.strip() for m in os.environ.get("OMNIROUTE_MODELS", DEFAULT_MODEL_CHAIN).split(",") if m.strip()]

TEHRAN_TZ = timezone(timedelta(hours=3, minutes=30))

CACHE_TTL = 10 * 60
MAX_INFLIGHT = 3
_lock = threading.Lock()
_inflight = 0
_cache = {}


def _now_tehran_str(ms):
    try:
        t = datetime.fromtimestamp(ms / 1000, TEHRAN_TZ)
        return t.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return "?"


def _jdate(t):
    gy, gm, gd = t.year, t.month, t.day
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy if gm > 2 else gy - 1
    days = 355666 + (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100) + ((gy2 + 399) // 400) + gd + g_d_m[gm - 1]
    jy = -1595 + (33 * (days // 12053))
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + (days // 31)
        jd = 1 + (days % 31)
    else:
        jm = 7 + ((days - 186) // 30)
        jd = 1 + ((days - 186) % 30)
    return f"{jy}/{jm:02d}/{jd:02d}"


_MARKET_LABEL = {
    "crypto_spot": "کریپتو (اسپات)",
    "crypto_futures": "کریپتو (فیوچرز)",
    "crypto": "کریپتو",
    "forex": "فارکس",
    "tehran": "بازار تهران",
    "stock": "بورس تهران",
}

# تنها این وضعیت‌ها «معاملهٔ بسته‌شدهٔ واقعی» شمرده می‌شوند؛
# EXPIRED (هرگز وارد نشده) و PENDING/ACTIVE (هنوز باز) کاملاً حذف می‌شوند.
_CLOSED_OK = {"TP1_HIT", "TP2_HIT", "SL_HIT", "BREAK_EVEN", "MARKET_CLOSE"}
_WIN_OK = {"TP1_HIT", "TP2_HIT"}
_STATUS_FA = {
    "TP1_HIT": "هدف۱", "TP2_HIT": "هدف۲", "SL_HIT": "حدضرر",
    "BREAK_EVEN": "سربه‌سر", "MARKET_CLOSE": "بستن بازار",
}


def _num(x, nd=6):
    try:
        if x is None or x == "":
            return None
        return round(float(x), nd)
    except Exception:
        return None


def _sym_norm(x):
    return str(x or "").replace("USDT", "").replace("/", "").upper()


def _closed_only(signals):
    return [x for x in (signals or []) if (x.get("status") or "") in _CLOSED_OK]


def _market_stats(completed):
    closed = _closed_only(completed)
    n = len(closed)
    wins = sum(1 for x in closed if (x.get("status") or "") in _WIN_OK)
    return n, (round(wins * 100.0 / n, 1) if n else 0)


def _sym_last5(completed, symbol):
    want = _sym_norm(symbol)
    closed = [x for x in _closed_only(completed) if _sym_norm(x.get("symbol")) == want]
    closed.sort(key=lambda x: (x.get("closed_at") or x.get("timestamp") or 0), reverse=True)
    closed = closed[:5]
    if not closed:
        return "سابقه‌ای ثبت نشده"
    return "، ".join(_STATUS_FA.get(x.get("status"), x.get("status") or "?") for x in closed)


def _open_sig_text(active_signals, symbol):
    a = (active_signals or {}).get(symbol)
    if not a:
        return "ندارد"
    ts = _now_tehran_str(a.get("timestamp", 0))
    return (f"{a.get('type')} | ورود {_num(a.get('entry_price'))} | حد ضرر {_num(a.get('stop_loss'))} "
            f"| هدف۱ {_num(a.get('target1'))} | از {ts}")


def _ind_json(rsi, macd_dir, adx_v, atr_v, ema_s, ema_l, rvol, price, tf):
    if ema_s is not None and ema_l is not None:
        ema_trend = "صعودی" if ema_s > ema_l else ("نزولی" if ema_s < ema_l else "خنثی")
    else:
        ema_trend = "نامشخص"
    if macd_dir is None:
        macd_txt = "نامشخص"
    else:
        macd_txt = "هم‌راستا با روند" if macd_dir else "خلاف روند"
    ind = {
        "timeframe": tf,
        "close": _num(price),
        "ema20": _num(ema_s), "ema50": _num(ema_l), "ema_trend": ema_trend,
        "rsi14": _num(rsi, 2), "macd": macd_txt,
        "adx14": _num(adx_v, 2), "atr14": _num(atr_v), "rvol": _num(rvol, 2),
    }
    return json.dumps(ind, ensure_ascii=False)


_SYSTEM_TEXT = (
    "تو دستیار ارشد مدیریت ریسک بازاربان هستی. سه موتور استراتژی فعال است: "
    "(۱) شکست-ریتست: شکست سقف/کف lookback کندل با کندل بسته‌شده، روند EMA200 و "
    "حجم بیش از ۱.۲ برابر میانگین ۲۰ کندل، ورود لیمیت روی سطح شکسته؛ "
    "(۲) جذب حجم: حجم بیش از ۲ برابر میانگین ۲۰ کندل و سایه مخالف بیش از نیمی از "
    "کندل در سقف/کف ۱۵ کندل، ورود با اصلاح ۳۰٪ داخل سایه و استاپ پشت شدو؛ "
    "(۳) فشردگی-اردربلاک: BBW در کف ۳۰ کندل، کندل انفجاری بیش از ۱.۲ برابر ATR "
    "هم‌جهت EMA200 و ورود لیمیت به لبه اردربلاک منشأ. "
    "قواعد قطعی ریسک: حد ضرر حداکثر ۲.۲٪ از ورود، اهرم پویا، ممنوعیت صدور در "
    "۰۰:۰۰ تا ۰۴:۳۰ UTC و تایید کندل ۵ دقیقه‌ای پس از ریتست. "
    "پیش فرض تو HOLD است؛ فقط وقتی BUY/SELL بده که ساختار موتور و مدیریت معامله "
    "سالم باشد. فقط JSON برگردان."
)


def _build_messages(market, symbol, name_fa, current_price, s, rsi, macd_dir, adx_v,
                    atr_v, ema_s, ema_l, rvol, active_signals, completed_signals, htf_trend,
                    ctx=None):
    """پرامپت مدل بر پایه پرایساکشن شکست ۲۴ ساعته (بدون RSI/MACD/مووینگ)."""
    market_fa = _MARKET_LABEL.get(market, market)
    sym = s.get("symbol") or symbol
    tf = s.get("timeframe") or "1h"
    side = s.get("type") or ""
    entry = _num(s.get("entry_price"))
    sl = _num(s.get("stop_loss"))
    tp1 = _num(s.get("target1"))
    h24 = _num(s.get("_h24"))
    l24 = _num(s.get("_l24"))
    range_pct = _num(s.get("_range_pct"), 2)
    penetration = _num(s.get("_penetration_pct"), 2)
    eng = s.get("_engine") or s.get("engine") or ""
    eng_fa = {"breakout_retest": "شکست-ریتست",
              "volume_absorption": "جذب حجم",
              "squeeze_order_block": "فشردگی-اردربلاک"}.get(eng, "گلدن‌میکس ۱")
    params = s.get("_params") or {}
    engine_line = ("موتور: %s | lookback: %s کندل | wait_bars: %s | hold_bars: %s"
                   % (eng_fa, params.get("lookback", "-"),
                      params.get("wait_bars", "-"), params.get("hold_bars", "-"))
                   if s.get("strategy") == "multi_engine_v1" else "موتور: گلدن‌میکس ۱")
    m_n, m_wr = _market_stats(completed_signals)
    m_stat = "بدون سابقه" if not m_n else "%d معامله، برد %s٪" % (m_n, m_wr)
    sym_last5 = _sym_last5(completed_signals, sym)
    open_sig = _open_sig_text(active_signals, sym)
    try:
        sl_pct = round(abs(entry - sl) / entry * 100.0, 2) if (entry and sl) else 0
    except Exception:
        sl_pct = 0
    try:
        rr = round(abs(tp1 - entry) / abs(entry - sl), 2) if (
            entry and sl and tp1 and entry != sl) else "نامشخص"
    except Exception:
        rr = "نامشخص"
    h = datetime.now(timezone.utc).hour
    session = ("آسیا" if 0 <= h < 7 else "لندن" if h < 12 else
               "لندن/آمریکا" if h < 16 else "آمریکا" if h < 21 else "آسیا")
    ctx_parts = []
    if isinstance(ctx, dict):
        if ctx.get("btc_24h_pct") is not None:
            ctx_parts.append("بیتکوین ۲۴ساعته %+.2f٪" % ctx["btc_24h_pct"])
        if ctx.get("btc_corr") is not None:
            ctx_parts.append("همبستگی با بیتکوین %s" % ctx["btc_corr"])
    ctx_text = ("زمینه بازار: " + " | ".join(ctx_parts) + "\n") if ctx_parts else ""
    user_text = """نماد: {sym} | بازار: {market_fa} | تایم فریم: {tf} | قیمت فعلی: {price}

ساختار معامله ({engine_line}):
- سقف مرجع (Range High): {h24}
- کف مرجع (Range Low): {l24}
- جهت: {side} | قیمت ورود لیمیت: {entry} | درصد نفوذ/سایه: {penetration}٪
- حد ضرر: {sl} ({sl_pct}٪ فاصله — سقف مجاز ۲.۲٪)
- هدف ۱ (ریوارد ۱ به {rr}): {tp1}
- عرض مرجع: {range_pct}٪ از قیمت
- سشن معاملاتی فعلی: {session}
{ctx_text}
سابقه واقعی (EXPIRED حذف شده):
- این بازار: {m_stat}
- این نماد، ۵ نتیجه آخر: {sym_last5}
- سیگنال باز یا اخیر این نماد: {open_sig}

شروط کدمحور بررسی شده و همه خیر هستند:
روند EMA200 هم‌جهت (برای شکست و فشردگی)، حجم/جذب حجم مطابق موتور،
حد ضرر زیر ۲.۲٪، رنج بالای ۱۲٪ (نوسان هیجانی)، دو استاپ پشت سر هم،
نرخ برد بازار زیر ۳۰٪، نماد استیبل کوین، خارج از بازه ۰۰:۰۰-۰۴:۳۰ UTC.

حالا کیفیت ساختار همان موتور، فاصله ورود تا قیمت فعلی و مدیریت معامله
(استاپ و هدف اول ۱.۵R) را بسنج و اخبار مهم پیشرو را در نظر بگیر
(اگر به اخبار دسترسی نداری ادعای خبری نکن).
در reason علت تکنیکال تایید ساختار را به فارسی روان بنویس.

اگر failed_rule را پر کردی، action حتما HOLD است؛ حتی اگر score بالا باشد.
اگر دلیل رد در بندهای ۱ تا ۸ نمی گنجد، failed_rule را ۹ بگذار. فقط این JSON:
{{"action":"HOLD|BUY|SELL","score":0-6,"failed_rule":شماره شرط رد (۱ تا ۹) یا null,"reason":"حداکثر ۲۵ کلمه فارسی با عدد"}}""".format(
        sym=sym, market_fa=market_fa, tf=tf, price=_num(current_price),
        engine_line=engine_line,
        h24=h24, l24=l24, side=side, entry=entry, penetration=penetration,
        sl=sl, sl_pct=sl_pct, rr=rr, tp1=tp1, range_pct=range_pct,
        session=session, ctx_text=ctx_text, m_stat=m_stat, sym_last5=sym_last5,
        open_sig=open_sig)
    return _SYSTEM_TEXT, user_text


def _parse_ai_json(text):
    if not text:
        return None
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
    if t.endswith("```"):
        t = t[:-3]
    t = t.strip()
    try:
        return json.loads(t)
    except Exception:
        pass
    # همهٔ اشیای JSON متوازن را از آخری به اولی امتحان کن؛ آخرین پیش‌نویس
    # معمولاً پاسخ نهایی مدل استدلالی است.
    spans = []
    depth = 0
    start = -1
    for i, ch in enumerate(t):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start != -1:
                    spans.append((start, i))
    for a, b in reversed(spans):
        try:
            obj = json.loads(t[a:b + 1])
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return None


def _call_ai(system_text, user_text):
    """دو پیام جدا (system + user) به زنجیرهٔ مدل‌ها می‌فرستد.

    هدر Authorization فقط وقتی کلید تنظیم شده باشد فرستاده می‌شود؛ درگاه
    امنی‌روت با REQUIRE_API_KEY=false کلیدِ خالی را ۴۰۱ می‌کند.
    زنجیرهٔ مدل و سلامت‌سنجی از updater_smart گرفته می‌شود تا فالبک مشترک باشد.
    """
    if not OMNIROUTE_ENABLED:
        return None, None
    url = f"{OMNIROUTE_API_BASE}/v1/chat/completions"
    _mark_model_result = None
    try:
        from updater_smart import _build_model_chain, _mark_model_result as _mmr
        _mark_model_result = _mmr
        models = _build_model_chain()
    except Exception:
        models = list(AI_MODELS)
    for model in models:
        body = json.dumps({
            "model": model,
            "messages": [
                {"role": "system", "content": system_text},
                {"role": "user", "content": user_text},
            ],
            "temperature": 0.1,
            "max_tokens": 2048,
        }).encode("utf-8")
        headers = {"Content-Type": "application/json", "User-Agent": "BazarBan/1.0"}
        if OMNIROUTE_API_KEY:
            headers["Authorization"] = f"Bearer {OMNIROUTE_API_KEY}"
        try:
            req = urllib.request.Request(url, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=120) as r:
                resp = json.loads(r.read().decode("utf-8"))
            ch = (resp.get("choices") or [{}])[0]
            msg = ch.get("message") or {}
            text = (msg.get("content") or "").strip()
            # مدل‌های استدلالی گاهی پاسخ را در reasoning می‌گذارند و content را
            # خالی می‌گذارند؛ در این حالت از متن استدلال برای استخراج JSON
            # استفاده می‌کنیم (اگر JSON کامل نداشته باشد، HOLD می‌شود).
            if not text:
                text = (msg.get("reasoning") or "").strip()
            obj = _parse_ai_json(text)
            if obj is not None:
                if _mark_model_result:
                    try:
                        _mark_model_result(model, True)
                    except Exception:
                        pass
                return obj, model
            # پاسخ HTTP سالم ولی JSON نامعتبر ⇒ مدل بعدی را امتحان کن
            print(f"[signal_ai] invalid json from {model}: {text[:160]!r}", flush=True)
            continue
        except Exception as e:
            code = getattr(e, "code", None)
            if _mark_model_result:
                try:
                    _mark_model_result(model, False, code, str(e))
                except Exception:
                    pass
    return None, None


def _apply_decision(s, decision):
    """دروازهٔ نهایی: سیگنال فقط با action مدلِ هم‌جهت با موتور تأیید می‌شود.

    مدل دیگر entry/stop_loss/target/confidence/filters برنمی‌گرداند؛ هر مقدار
    عددی از مدل (اگر آمد) نادیده گرفته می‌شود و مقادیر محاسبهٔ موتور دست‌نخورده
    می‌مانند. اطمینان در کد ساخته می‌شود: 40 + 10×score (score ∈ ۰..۶).
    """
    if not decision or str(decision.get("action") or "").upper() not in ("BUY", "SELL"):
        return None
    # اگر مدل خودش شمارهٔ بند رد را پر کرده، یعنی یکی از شروط رد برقرار بوده؛
    # حتی اگر action را BUY/SELL گذاشته باشد، تأیید باطل است (fail-closed).
    fr = decision.get("failed_rule")
    if fr is not None and str(fr).strip().lower() not in ("", "0", "null", "none", "بدون"):
        return None
    if str(decision.get("action")).upper() != s.get("type"):
        return None
    try:
        score = int(decision.get("score") or 0)
    except Exception:
        score = 0
    score = max(0, min(6, score))
    out = dict(s)
    out["confidence"] = 40 + 10 * score
    reason = str(decision.get("reason") or "تأیید فیلتر ریسک")[:200]
    fired = list(s.get("filters") or [])
    out["filters"] = ([f"فیلتر ریسک: {reason}"] + fired)[:5]
    return out


_GATE_LOG_READY = False


def _ensure_gate_log():
    """جدول لاگ دروازهٔ ریسک (هر تصمیم مدل: تأیید/رد + دلیل).

    این جدول فقط برای سنجش است: کدام بند بیشترین رد را می‌دهد، نرخ تأیید، و
    بعداً نتیجهٔ سایه‌ایِ سیگنال‌های ردشده. روی مسیر صدور اثری ندارد.
    """
    global _GATE_LOG_READY
    if _GATE_LOG_READY:
        return
    learning.run_sql(
        "CREATE TABLE IF NOT EXISTS signal_gate_log ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, market TEXT, symbol TEXT, "
        "side TEXT, action TEXT, score INTEGER, failed_rule INTEGER, reason TEXT, "
        "model TEXT, entry REAL, stop_loss REAL, tp1 REAL, tp2 REAL, atr REAL, "
        "timeframe TEXT, htf_trend TEXT, ctx_json TEXT, outcome TEXT, outcome_pnl REAL, checked_at INTEGER)")
    cols = [r["name"] for r in learning.rows("PRAGMA table_info(signal_gate_log)")]
    if "ctx_json" not in cols:
        learning.run_sql("ALTER TABLE signal_gate_log ADD COLUMN ctx_json TEXT")
    learning.run_sql("CREATE INDEX IF NOT EXISTS ix_gate_ts ON signal_gate_log(ts)")
    _GATE_LOG_READY = True


def _log_gate(market, symbol, s, decision, model, htf_trend, atr_v, ctx=None):
    try:
        _ensure_gate_log()
        learning.run_sql(
            "INSERT INTO signal_gate_log (ts, market, symbol, side, action, score, "
            "failed_rule, reason, model, entry, stop_loss, tp1, tp2, atr, timeframe, htf_trend, "
            "ctx_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (int(time.time()), market, str(s.get("symbol") or symbol),
             str(s.get("type") or ""), str(decision.get("action") or "HOLD"),
             int(decision.get("score") or 0), decision.get("failed_rule"),
             str(decision.get("reason") or "")[:200], str(model or ""),
             float(s.get("entry_price") or 0), float(s.get("stop_loss") or 0),
             float(s.get("target1") or 0), float(s.get("target2") or 0),
             float(atr_v or 0), str(s.get("timeframe") or ""), str(htf_trend or ""),
             json.dumps(ctx or {}, ensure_ascii=False)))
    except Exception as e:
        print(f"[signal_ai] gate log error: {e}", flush=True)


def log_rule_hold(market, symbol, s, flag, reason, htf_trend, atr_v, ctx=None):
    """ثبت رد قطعیِ قواعد کد در لاگ دروازه (بدون فراخوانی مدل)."""
    decision = {"action": "HOLD", "score": 0, "failed_rule": flag,
                "reason": str(reason or "")[:200]}
    _log_gate(market, symbol, s, decision, "قواعد کد", htf_trend, atr_v, ctx=ctx)


# تصمیم تازه تا این مدت معتبر می‌ماند و در دوره‌های بعدیِ صدور هم استفاده
# می‌شود؛ اگر از _DECISION_REFRESH بگذرد، در پس‌زمینه تازه‌سازی می‌شود.
_DECISION_TTL = 45 * 60
_DECISION_REFRESH = 12 * 60
_pending = set()


def _run_worker(market, symbol, name_fa, current_price, s, rsi, macd_dir, adx_v,
                atr_v, ema_s, ema_l, rvol, active_signals, completed_signals, htf_trend,
                ctx=None):
    try:
        system_text, user_text = _build_messages(
            market, symbol, name_fa, current_price, s, rsi, macd_dir, adx_v,
            atr_v, ema_s, ema_l, rvol, active_signals, completed_signals, htf_trend,
            ctx=ctx)
        ai, used_model = _call_ai(system_text, user_text)
        if ai is None:
            ai = {"action": "HOLD", "score": 0, "failed_rule": None, "reason": "مدل در دسترس نبود"}
        action = str(ai.get("action") or "HOLD").upper()
        if action not in ("HOLD", "BUY", "SELL"):
            action = "HOLD"
        try:
            score = int(ai.get("score") or 0)
        except Exception:
            score = 0
        score = max(0, min(6, score))
        failed_rule = ai.get("failed_rule")
        # HOLD بدون بند (یا با بند صفر) قبلاً در گزارش «rule 0 / نامشخص»
        # می‌افتاد و از هشت بند رسمی قابل تفکیک نبود. بند ۹ یعنی «رد کیفی
        # مدل یا در دسترس نبودن مدل» تا آمار دروازه قابل فهم بماند.
        if action == "HOLD" and (
            failed_rule is None
            or str(failed_rule).strip().lower() in ("", "0", "null", "none", "بدون")
        ):
            failed_rule = 9
        decision = {
            "action": action, "score": score,
            "failed_rule": failed_rule,
            "reason": str(ai.get("reason") or "")[:200],
        }
        _log_gate(market, symbol, s, decision, used_model, htf_trend, atr_v, ctx=ctx)
        key = (market, s.get("symbol") or symbol)
        with _lock:
            _cache[key] = {"decision": decision, "side": s.get("type"),
                           "ts": time.time(), "price": current_price}
        if action in ("BUY", "SELL") and action == s.get("type"):
            print(f"[signal_ai] APPROVE {market} {s.get('symbol')} score={score} "
                  f"conf={40 + 10 * score}", flush=True)
        else:
            print(f"[signal_ai] HOLD {market} {s.get('symbol')} "
                  f"rule={decision['failed_rule']} reason={decision['reason'][:80]}", flush=True)
    except Exception as e:
        print(f"[signal_ai] worker error {market} {s.get('symbol')}: {e}", flush=True)


def _spawn(market, symbol, name_fa, current_price, s, rsi, macd_dir, adx_v,
          atr_v, ema_s, ema_l, rvol, active_signals, completed_signals, htf_trend,
          ctx=None):
    global _inflight
    key = (market, s.get("symbol") or symbol)
    with _lock:
        if key in _pending or _inflight >= MAX_INFLIGHT:
            return
        _pending.add(key)
        _inflight += 1

    def run():
        global _inflight
        try:
            _run_worker(market, symbol, name_fa, current_price, s, rsi, macd_dir, adx_v,
                        atr_v, ema_s, ema_l, rvol, active_signals, completed_signals, htf_trend,
                        ctx=ctx)
        finally:
            with _lock:
                _pending.discard(key)
                _inflight = max(0, _inflight - 1)

    threading.Thread(target=run, daemon=True).start()


def decide(market, symbol, name_fa, current_price, s, rsi, macd_dir, adx_v, atr_v,
           ema_s, ema_l, rvol, active_signals, completed_signals, htf_trend="نامشخص",
           ctx=None):
    """دروازهٔ فیلتر ریسک (غیرهمگام).

    - اگر تصمیم تازه‌ای برای همین نماد و همین جهت موجود باشد: یا سیگنالِ تأییدشده
      برمی‌گردد یا None (یعنی HOLD/منتشر نشود).
    - در غیر این صورت، یک کارگر در پس‌زمینه تصمیم می‌گیرد و همین حالا None
      برمی‌گردد (فقط با تأیید صریح مدل منتشر می‌شود؛ در نبود مدل ⇒ HOLD).
    """
    key = (market, s.get("symbol") or symbol)
    now = time.time()
    c = _cache.get(key)
    if c and c.get("side") == s.get("type") and (now - c.get("ts", 0)) < _DECISION_TTL:
        # تصمیم کهنه: اگر قیمت از زمان تصمیم بیش از ۰.۳×ATR جابه‌جا شده باشد،
        # تأیید قبلی برای این قیمت معتبر نیست؛ تازه‌سازی در پس‌زمینه و HOLD.
        if (c.get("price") and atr_v and
                abs(current_price - c["price"]) > 0.3 * atr_v):
            _spawn(market, symbol, name_fa, current_price, s, rsi, macd_dir, adx_v,
                   atr_v, ema_s, ema_l, rvol, active_signals, completed_signals, htf_trend,
                   ctx=ctx)
            return None
        if now - c.get("ts", 0) > _DECISION_REFRESH:
            _spawn(market, symbol, name_fa, current_price, s, rsi, macd_dir, adx_v,
                   atr_v, ema_s, ema_l, rvol, active_signals, completed_signals, htf_trend,
                   ctx=ctx)
        return _apply_decision(s, c.get("decision") or {})
    _spawn(market, symbol, name_fa, current_price, s, rsi, macd_dir, adx_v,
           atr_v, ema_s, ema_l, rvol, active_signals, completed_signals, htf_trend,
           ctx=ctx)
    return None


def clear_cache(market=None, symbol=None):
    with _lock:
        if market and symbol:
            _cache.pop((market, symbol), None)
        elif market:
            for k in list(_cache.keys()):
                if k[0] == market:
                    _cache.pop(k, None)
        else:
            _cache.clear()