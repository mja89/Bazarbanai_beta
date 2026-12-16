#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
مرورگر یادگیری روزانهٔ بازاربان
================================
هر روز (تایمر systemd) این اسکریپت اجرا می‌شود و چهار کار می‌کند:

۱) همگام‌سازی ژورنال با جدول signal (سیگنال‌های بسته‌شده‌ای که ژورنال ندارند).
۲) مرور سیگنال‌های بسته‌شدهٔ بررسی‌نشده: به مدل دادهٔ واقعی (اسنپ‌شات اندیکاتورها،
   دلیل صدور، نوع خروج، سود/زیان) نشان داده می‌شود تا نمره بدهد
   (correct / partial / wrong) و در صورت وجود الگو، یک «درس» پیشنهاد دهد.
   درس‌های پیشنهادی با وضعیت pending ذخیره می‌شوند تا مدیر در پنل تأیید کند.
۳) ساخت خلاصهٔ روزانه (daily_digest): آمار عملکرد + روایت مدل + درس‌های پیشنهادی.
۴) بازنشستن درس‌های کهنه (بدون استفاده) و پاکسازی.

خروجی این فرایند در دو جا تزریق می‌شود:
  • پرامپت تحلیل هوشمند و مشورت سیگنال (journal_block / digest_block / manager_notes_block)
  • پرامپت دستیار چت پنل (performance_text)

اجرا:  python3 updater_learn.py            (یک‌بار کامل)
       python3 updater_learn.py --stats    (فقط آمار، بدون تماس با مدل)
"""
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import learning as L  # noqa: E402
from model_chain import DEFAULT_MODEL_CHAIN  # noqa: E402

ai-gateway_API_BASE = os.environ.get("ai-gateway_API_BASE", "http://127.0.0.1:PORT").strip().rstrip("/")
ai-gateway_API_KEY = os.environ.get("ai-gateway_API_KEY", "").strip()
ai-gateway_ENABLED = os.environ.get("ai-gateway_ENABLED", "1").strip() not in ("", "0", "false", "False", "no")
ai-gateway_MODELS = [m.strip() for m in os.environ.get("ai-gateway_MODELS", DEFAULT_MODEL_CHAIN).split(",") if m.strip()]
ai-gateway_TIMEOUT = int(os.environ.get("ai-gateway_TIMEOUT", "220"))
RETRY_GAP = int(os.environ.get("ai-gateway_RETRY_GAP", "5"))

REVIEW_LIMIT = int(os.environ.get("BAZARBAN_REVIEW_LIMIT", "6"))
JUNK_MARKERS = (
    "من دستیار", "من یک دستیار", "دستیار تحلیلی", "همچنین می", "امیدوارم کمک",
    "اگر سؤال", "در صورت تمایل", "my name", "i am an ai", "به‌عنوان یک هوش مصنوعی",
)
DIRECTIVE_MARKERS = ("همیشه", "هرگز", "نباید", "فقط", "ترجیح", "اجبار", "وظیفه", "قانون",
                     "باید", "حتما", "حتماً", "ممنوع", "پرهیز", "یادداشت")
GRADE_ALIASES = {
    "correct": "correct", "درست": "correct", "صحیح": "correct", "موفق": "correct",
    "partial": "partial", "نیمه": "partial", "نیمه‌درست": "partial", "نیمه درست": "partial",
    "نسبی": "partial", "تا حدی": "partial",
    "wrong": "wrong", "نادرست": "wrong", "غلط": "wrong", "اشتباه": "wrong",
}


def log(msg):
    print(f"[learn {datetime.now(TEHRAN).strftime('%H:%M:%S')}] {msg}", flush=True)


TEHRAN = timezone(timedelta(hours=3, minutes=30))


def omni(prompt, system="", max_tokens=700, temperature=0.2, task="learn"):
    """فراخوانی زنجیرهٔ مدل‌ها؛ مدل موفق + زمان + وضعیت برای گزارش ثبت می‌شود."""
    if not ai-gateway_ENABLED:
        return None, "ai-gateway_DISABLED", ""
    url = f"{ai-gateway_API_BASE}/v1/chat/completions"
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    last = ""
    for model in ai-gateway_MODELS:
        body = json.dumps({"model": model, "messages": msgs, "max_tokens": max_tokens,
                           "temperature": temperature}).encode("utf-8")
        t0 = time.time()
        try:
            req = urllib.request.Request(url, data=body, headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {ai-gateway_API_KEY}",
                "User-Agent": "BazarBan/learn/1.0",
            })
            with urllib.request.urlopen(req, timeout=ai-gateway_TIMEOUT) as r:
                data = json.loads(r.read().decode("utf-8"))
            text = (data["choices"][0]["message"].get("content") or "").strip()
            dt = time.time() - t0
            if not text:
                last = f"{model}: empty"
                L.save_usage(task, model, False, dt, "empty content")
                time.sleep(RETRY_GAP)
                continue
            L.save_usage(task, model, True, dt)
            return text, "", model
        except Exception as e:
            dt = time.time() - t0
            last = f"{model}: {type(e).__name__}"
            L.save_usage(task, model, False, dt, last)
            time.sleep(RETRY_GAP)
    return None, last, ""


def parse_json(text):
    if not text:
        return None
    try:
        start, end = text.index("{"), text.rindex("}")
        return json.loads(text[start:end + 1])
    except Exception:
        return None


def _fmt_num(x, nd=6):
    try:
        f = float(x)
        return round(f, nd) if abs(f) < 1e6 else f
    except Exception:
        return 0


def review_case_text(r, idx):
    feats = {}
    try:
        feats = json.loads(r.get("features") or "{}")
    except Exception:
        feats = {}
    fbits = []
    for k, label in (("rsi", "RSI"), ("adx", "ADX"), ("atr", "ATR"), ("macd", "MACD"),
                     ("macd_signal", "سیگنال مکدی"), ("ema20", "EMA20"), ("ema50", "EMA50"),
                     ("sma20", "SMA20"), ("close", "قیمت لحظهٔ صدور")):
        if feats.get(k) is not None:
            fbits.append(f"{label}={feats[k]}")
    d = datetime.fromtimestamp(r.get("closed_at") or r.get("created_at") or 0, TEHRAN)
    pnl = r.get("pnl")
    pnl_txt = f"{float(pnl):+.2f}٪" if pnl is not None else "—"
    return (
        f"### پروندهٔ شماره {idx} (شناسهٔ سیستمی: {r.get('id')})\n"
        f"- بازار: {L.MARKET_FA.get(r.get('market'), r.get('market'))} | نماد: {r.get('symbol')} ({r.get('name_fa')})\n"
        f"- جهت: {r.get('sig_type')} | اطمینان اعلامی: {r.get('confidence')}٪ | تایم‌فریم: {r.get('timeframe') or '—'}\n"
        f"- ورود: {_fmt_num(r.get('entry'))} | حد ضرر: {_fmt_num(r.get('stop_loss'))} | "
        f"هدف۱: {_fmt_num(r.get('tp1'))} | هدف۲: {_fmt_num(r.get('tp2'))}\n"
        f"- تاریخ صدور: {d.strftime('%Y-%m-%d %H:%M')} | تاریخ بستن: "
        f"{datetime.fromtimestamp(r['closed_at'], TEHRAN).strftime('%Y-%m-%d %H:%M') if r.get('closed_at') else '—'}\n"
        f"- اندیکاتورهای لحظهٔ صدور: {(' | '.join(fbits)) or 'ثبت نشده'}\n"
        f"- دلیل صدور: {r.get('rationale') or '—'}\n"
        f"- نتیجه: {L.STATUS_FA.get(r.get('status'), r.get('status'))} | سود/زیان: {pnl_txt}"
    )


def lesson_ok(text):
    t = " ".join(str(text or "").split())
    if len(t) < 25 or len(t) > 400:
        return False
    low = t.lower()
    if any(j in low for j in JUNK_MARKERS):
        return False
    if not any(d in t for d in DIRECTIVE_MARKERS):
        return False
    if "من " in t[:24] and "دستیار" in t[:40]:
        return False
    if not re.search(r"[\u0600-\u06FF]", t):
        return False
    return True


def review_pending(limit=REVIEW_LIMIT):
    """نمره‌دهی به سیگنال‌های بسته‌شدهٔ بررسی‌نشده + پیشنهاد درس دامنه‌ای."""
    pending = L.journal_pending(limit)
    if not pending:
        log("هیچ سیگنال بسته‌شدهٔ بررسی‌نشده‌ای نیست")
        return {"reviewed": 0, "lessons": 0}
    cases = "\n\n".join(review_case_text(r, i + 1) for i, r in enumerate(pending))
    st = L.stats_by_market(30)
    perf = L.performance_text(30)
    prompt = f"""تو یک مدیر ریسک و مربی معامله‌گر هستی. چند سیگنال واقعی که سیستم صادر کرده و حالا بسته شده‌اند را بررسی می‌کنی.

هدف: بفهمی کدام تحلیل‌ها درست بودند و کدام اشتباه، و از «الگوهای تکرارشونده» یک یا دو درس عملی برای تحلیل‌های آینده بیرون بکش.

آمار ۳۰ روز اخیر سیستم:
{perf}

معامله‌ها:
{cases}

قواعد سخت:
- برای هر معامله دقیقاً یک نمره بده: "correct" (تحلیل درست بود و هدف خورد)، "partial" (جهت درست بود ولی هدف نخورد یا بدتر از انتظار بسته شد)، "wrong" (جهت غلط بود و حد ضرر خورد).
- فقط وقتی درس پیشنهاد بده که در چند معاملهٔ این فهرست یا با توجه به آمار بالا «الگو» دیده می‌شود. یک مورد تکی را درس ننویس.
- درس باید یک جملهٔ دستوری فارسی باشد که در آینده قابل اجرا باشد (مثلاً «در بازار فارکس وقتی ADX زیر ۲۰ است سیگنال نده»)، نه تعریف یا نصیحت کلی.
- اگر الگوی واقعی وجود ندارد، lesson را null بگذار. هرگز چیزی از خودت نساز.
- دامنهٔ درس (scope) یکی از این‌ها باشد: global | tehran | crypto | forex.

مهم: به هر پرونده دقیقاً یک نمره بده و ترتیب «cases» باید همان ترتیب شماره‌های پرونده باشد.
فقط و فقط این JSON را برگردان:
{{
  "cases": [
    {{"n": 1, "grade": "correct|partial|wrong", "verdict": "یک جملهٔ کوتاه فارسی: چرا این نمره"}}
  ],
  "lessons": [
    {{"lesson": "متن درس فارسی یا null", "scope": "global|tehran|crypto|forex", "asset": "نماد یا خالی", "score": 60, "reason": "چرا این درس از داده بیرون آمد"}}
  ]
}}"""
    text, err, model = omni(prompt, system="تو مربی معامله‌گر و مدیر ریسک هستی. فقط JSON برگردان.",
                            max_tokens=1400, temperature=0.2, task="review")
    if not text:
        log(f"مرور ناموفق (مدل در دسترس نبود): {err}")
        return {"reviewed": 0, "lessons": 0, "error": err}
    obj = parse_json(text)
    if not isinstance(obj, dict):
        log(f"پاسخ مدل JSON معتبر نبود: {' '.join(text.split())[:200]}")
        return {"reviewed": 0, "lessons": 0, "error": "bad json"}

    by_id = {int(r["id"]): r for r in pending}
    cases = obj.get("cases") or []
    reviewed = 0
    for pos, c in enumerate(cases):
        if not isinstance(c, dict):
            continue
        row = None
        for key in ("n", "no", "ref", "index", "id"):
            try:
                v = int(c.get(key))
            except Exception:
                continue
            if 1 <= v <= len(pending):
                row = pending[v - 1]
                break
            if v in by_id:
                row = by_id[v]
                break
        if row is None and pos < len(pending):
            row = pending[pos]
        if row is None:
            continue
        grade = GRADE_ALIASES.get(str(c.get("grade") or "").strip().lower(), "partial")
        verdict = " ".join(str(c.get("verdict") or c.get("reason") or "").split())[:400]
        if not L._verdict_is_substantive(verdict):
            verdict = verdict or "ارزیابی مدل"
        L.save_review(int(row["id"]), grade, verdict, model=model)
        reviewed += 1

    lessons_added = 0
    for ls in (obj.get("lessons") or [])[:2]:
        text_ls = ls.get("lesson")
        if not text_ls or not lesson_ok(text_ls):
            continue
        scope = str(ls.get("scope") or "global").lower()
        if scope not in L.SCOPES:
            scope = "global"
        try:
            score = int(ls.get("score") or 65)
        except Exception:
            score = 65
        score = max(40, min(95, score))
        asset = str(ls.get("asset") or "")[:30]
        reason = " ".join(str(ls.get("reason") or "").split())[:200]
        lid = L.add_lesson(text_ls, scope=scope, asset=asset, source="journal",
                           score=score, status="pending",
                           note=f"پیشنهاد مرورگر یادگیری: {reason}" if reason else "پیشنهاد مرورگر یادگیری")
        if lid:
            lessons_added += 1
            log(f"درس پیشنهادی (منتظر تأیید): [{scope}] {text_ls[:90]}")
    log(f"مرور: {reviewed} سیگنال نمره گرفت، {lessons_added} درس پیشنهاد شد (مدل: {model})")
    return {"reviewed": reviewed, "lessons": lessons_added, "model": model}


def build_digest(day=None):
    """خلاصهٔ روزانه: آمار + روایت مدل + درس‌های فعال پیشنهادی."""
    day = day or L.tehran_day()
    sb = L.stats_by_market(30)
    perf = L.performance_text(30)
    latest = L.journal_list(8, only_closed=True)
    cal = L.calibration(None, 90)
    case_txt = "\n".join(
        f"- {r.get('symbol')} ({L.MARKET_FA.get(r.get('market'), r.get('market'))}) {r.get('sig_type')} → "
        f"{L.STATUS_FA.get(r.get('status'), r.get('status'))} "
        f"({('%+.2f٪' % float(r['pnl'])) if r.get('pnl') is not None else '—'}) "
        f"| ارزیابی: {L.GRADE_FA.get(r.get('grade') or 'pending', '—')}"
        for r in latest
    ) or "- (معاملهٔ بسته‌شده‌ای ثبت نشده)"
    cal_txt = " | ".join(f"اطمینان {c['range']}: {c['n']} معامله، {c['win_rate']}٪ موفق" for c in cal[:4]) or "—"
    prompt = f"""تو مدیر ریسک بازاربان هستی. برای {day} یک «گزارش یادگیری روزانه» می‌نویسی.

آمار ۳۰ روز اخیر:
{perf}

دقت واقعی به تفکیک اطمینان اعلامی: {cal_txt}

آخرین معامله‌های بسته‌شده:
{case_txt}

در ۵ تا ۸ جملهٔ فارسی و حرفه‌ای بنویس:
۱) کیفیت سیگنال‌های اخیر چطور بوده (با عدد)؛
۲) الگوی تکرارشوندهٔ برد/باخت چیست (مثلاً استاپ‌های پشت‌سرهم در یک بازار، یا هدف‌های نزدیک که هیچ‌وقت خورده نمی‌شوند)؛
۳) آیا «اطمینان اعلامی» مدل با نتیجهٔ واقعی هم‌خوان است؟ اگر نه، صریح بگو؛
۴) یک توصیهٔ اجرایی مشخص برای مدیر.

فقط و فقط JSON:
{{"text": "متن گزارش", "insights": ["نکتهٔ کلیدی ۱", "نکتهٔ کلیدی ۲"]}}"""
    text, err, model = omni(prompt, system="تو مدیر ریسک هستی. فقط JSON برگردان.",
                            max_tokens=900, temperature=0.25, task="digest")
    story = ""
    insights = []
    if text:
        obj = parse_json(text) or {}
        story = " ".join(str(obj.get("text") or "").split())[:2000]
        insights = [" ".join(str(x).split())[:200] for x in (obj.get("insights") or [])][:4]
    if not story:
        story = (f"گزارش خودکار: در ۳۰ روز اخیر {sb['all']['total']} معاملهٔ بسته با نرخ موفقیت "
                 f"{sb['all']['win_rate']}٪ و میانگین {sb['all']['avg_pnl']:+.2f}٪ ثبت شد "
                 f"(هدف۱ {sb['all']['tp1']}، هدف۲ {sb['all']['tp2']}، حد ضرر {sb['all']['sl']}). "
                 f"روایت مدل در این اجرا در دسترس نبود.")

    active, pend = L.lessons_count()
    row = {
        "day": day, "closed_count": int(sb["all"]["closed_total"] or 0),
        "win_count": int(sb["all"]["win"] or 0), "loss_count": int(sb["all"]["loss"] or 0),
        "win_rate": float(sb["all"]["win_rate"] or 0), "avg_pnl": float(sb["all"]["avg_pnl"] or 0),
        "total_pnl": float(sb["all"]["total_pnl"] or 0), "text": story,
        "lessons_json": json.dumps({"insights": insights, "active": active, "pending": pend},
                                   ensure_ascii=False),
        "model": model or "",
    }
    L.run_sql("DELETE FROM daily_digest WHERE day=?", (day,))
    L.run_sql(
        "INSERT INTO daily_digest (day, created_at, closed_count, win_count, loss_count, win_rate, "
        "avg_pnl, total_pnl, text, lessons_json, model, reviewed) VALUES (?,?,?,?,?,?,?,?,?,?,?,1)",
        (day, L.now_ts(), row["closed_count"], row["win_count"], row["loss_count"], row["win_rate"],
         row["avg_pnl"], row["total_pnl"], row["text"], row["lessons_json"], row["model"]),
    )
    log(f"خلاصهٔ {day} ثبت شد (موفقیت {row['win_rate']}٪، مدل: {row['model'] or '—'})")
    return row


def cleanup():
    L.run_sql("DELETE FROM model_usage WHERE ts < ?", (L.now_ts() - 30 * L.DAY_SECONDS,))
    L.run_sql("DELETE FROM analysis_journal WHERE created_at < ? AND grade='pending'",
              (L.now_ts() - 120 * L.DAY_SECONDS,))


def main():
    L.ensure_schema()
    if "--stats" in sys.argv:
        log(json.dumps(L.stats_by_market(30), ensure_ascii=False))
        return
    added = L.sync_from_signal_table()
    log(f"همگام‌سازی ژورنال: {added} ردیف")
    review_pending()
    build_digest()
    retired = L.retire_stale_lessons()
    log(f"درس‌های بازنشسته: {retired}")
    cleanup()
    a, p = L.lessons_count()
    log(f"درس‌های فعال: {a} | در انتظار تأیید: {p}")


if __name__ == "__main__":
    main()
