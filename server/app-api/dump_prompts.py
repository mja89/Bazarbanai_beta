#!/usr/bin/env python3
"""رندر پرامپت‌های واقعی پروژه به فایل متنی (برای بازبینی/ویرایش).

هیچ مدلی صدا زده نمی‌شود و هیچ داده‌ای تغییر نمی‌کند: برای پرامپت‌هایی که
داخل حلقه ساخته می‌شوند (`review_pending`/`build_digest`) فقط تابع ارسال به مدل
با یک Stub جایگزین می‌شود تا متن پرامپپت ضبط شود.

اجرا:  BAZARBAN_DB=/tmp/x/copy.db python3 dump_prompts.py /tmp/prompts
"""
import json
import os
import sys

OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/prompts"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.makedirs(OUT, exist_ok=True)

written = []


def w(name, title, system, user, source):
    body = (f"═══ {title} ═══\n"
            f"منبع: {source}\n"
            + (f"system: {system}\n" if system else "")
            + f"user:\n{'-' * 60}\n{user}\n")
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)
    written.append((name, len(body)))


# ── ۱) تحلیل هوشمند بازار (updater_smart.build_prompt) ─────────────────────
from updater_smart import (build_prompt, collect_market_data, load_snapshots,  # noqa: E402
                           format_history, score_sentiment,
                           calc_position_suggestion, fetch_daily_news)

md = collect_market_data()
news_list = fetch_daily_news()
news_text = "\n".join(f"- {t}" for t in news_list)
sent = score_sentiment(news_list)
pos = {a: calc_position_suggestion(a, md, sent.get("assets", {}).get(a, {}).get("score", 0.0))
       for a in ["طلای ۱۸ عیار", "سکه بهار آزادی", "دلار به تومان", "تتر به تومان",
                 "نفت خام WTI", "نفت برنت Brent", "انس طلا", "بیت‌کوین", "اتریوم", "بورس تهران"]}
smart_prompt = build_prompt(md, format_history(load_snapshots()), news_text, sent, pos)
w("01_smart_analysis.txt", "تحلیل هوشمند بازار (تحلیل ۳۰سقلمی + JSON)",
  "", smart_prompt, "server/app-api/updater_smart.py :: build_prompt()")

# ── ۲) مشاور صدور سیگنال (signal_ai._build_messages) ──────────────────────
import signal_ai  # noqa: E402

sample = None
try:
    c = md.get("crypto_btc") or next((v for k, v in md.items() if k.startswith("crypto_")), None)
    if c:
        p = c["price_usd"]
        s = {"symbol": c.get("symbol", "BTC/USDT"), "type": "BUY", "confidence": 70,
             "entry_price": p * 1.001, "stop_loss": p * 0.985, "target1": p * 1.033,
             "target2": p * 1.05, "timeframe": "1h", "entry_mode": "pullback",
             "_h24": p * 0.999, "_l24": p * 0.976, "_range_pct": 2.3, "_penetration_pct": 4.1,
             "filters": ["شکست سقف ۲۴ ساعته (Breakout)", "ورود با سفارش لیمیت پولبک",
                         "هشدار: در صورت لمس هدف۱ قبل از ورود، سیگنال باطل است"]}
        system_text, user_text = signal_ai._build_messages(
            "crypto_futures", c.get("symbol", "BTC/USDT"), c.get("name", "بیتکوین"), p, s,
            58.0, True, 27.0, p * 0.02, p * 0.99, p * 0.97, 1.1, {}, [], "نامشخص")
        sample = f"### system\n{system_text}\n\n### user\n{user_text}"
except Exception as e:
    sample = f"[رندر ناموفق: {e}]"
w("02_signal_advisor.txt", "مشاور صدور سیگنال — فیلتر ریسک (کریپتو/فارکس/تهران)",
  "", sample or "[نمونه‌ای ساخته نشد]", "server/app-api/signal_ai.py :: _build_messages()")

# ── ۳) مرور معاملات + ۴) گزارش روزانه (updater_learn) ────────────────────
import updater_learn as UL  # noqa: E402

shots = []


def fake_omni(prompt, system="", **kw):
    shots.append({"prompt": prompt, "system": system, "task": kw.get("task", "")})
    if kw.get("task") == "review":
        return json.dumps({"cases": [], "lessons": []}), None, "STUB"
    return json.dumps({"overview": "STUB", "highlights": [], "lessons": []}), None, "STUB"


UL.omni = fake_omni
for fn, name, title, src in (
    (lambda: UL.review_pending(limit=3), "03_learn_review.txt",
     "مرور معاملات بسته‌شده و استخراج درس", "server/app-api/updater_learn.py :: review_pending()"),
    (lambda: UL.build_digest(), "04_learn_digest.txt",
     "گزارش یادگیری روزانه", "server/app-api/updater_learn.py :: build_digest()"),
):
    before = len(shots)
    try:
        fn()
    except Exception as e:
        print(f"  هشدار: {name} → {e}")
    if len(shots) > before:
        s = shots[-1]
        w(name, title, s["system"], s["prompt"], src)
    else:
        w(name, title, "", "[داده‌ای برای رندر نبود — ممکن است هیچ معاملهٔ بررسی‌نشده‌ای وجود نداشته باشد]", src)

# ── ۵) چت پنل مدیریت + ۶) استخراج درس (panel.py) ────────────────────────
sys.path.insert(0, "/opt/bazarbanai/panel")
try:
    import panel as P
    P.ensure_chat_tables()
    w("05_admin_chat.txt", "چت با مدل در پنل (دستیار دیتابیس + SQL)",
       "", P.chat_system_prompt(None, ""), "server/panel/panel.py :: chat_system_prompt()")
    chat_shot = []


    def fake_omni_chat(messages, **kw):
        chat_shot.append(messages)
        return ('{"lesson": null}', None)


    orig_chat = P.omni_chat
    P.omni_chat = fake_omni_chat
    try:
        P.extract_lesson("هرگز روی سیگنال‌های کم‌اعتماد سیگنال نده",
                         "متوجه شدم، از این به بعد اعتبارسنجی را سخت‌گیرانه‌تر می‌کنم.")
        if chat_shot:
            msgs = chat_shot[-1]
            sysmsg = next((m["content"] for m in msgs if m["role"] == "system"), "")
            usermsg = next((m["content"] for m in msgs if m["role"] == "user"), "")
            w("06_lesson_extraction.txt", "استخراج درس از گفتگوی پنل", sysmsg, usermsg,
              "server/panel/panel.py :: extract_lesson()")
        else:
            w("06_lesson_extraction.txt", "استخراج درس از گفتگوی پنل", "",
              "[ضبط نشد]", "server/panel/panel.py :: extract_lesson()")
    finally:
        P.omni_chat = orig_chat
except Exception as e:
    print(f"  هشدار پنل: {e}")
    for n, t in (("05_admin_chat.txt", "چت با مدل در پنل"),
                 ("06_lesson_extraction.txt", "استخراج درس از گفتگوی پنل")):
        w(n, t, "", f"[رندر ناموفق: {e}]", "server/panel/panel.py")

for n, sz in written:
    print(f"  {n}  {sz} chars")
print(f"مجموع {len(written)} پرامپت → {OUT}")
