# AGENTS.md — قواعد کار با پروژهٔ بازاربان هوشمند

> مرجع سریع و جاری پروژه `README.md` است. این فایل قواعد عملیاتی، دامها و دستورهایی را که دستیار باید رعایت کند خلاصه میکند. منبع نهایی، کد مستقر و فایلهای داخل مخزن است؛ `server/README.md` قدیمی است و نباید بهعنوان مرجع قطعی استفاده شود.

## ۱. قواعد کلی

- پاسخها، توضیحات و مستندات فارسیاند؛ مگر درخواست صریح کاربر، ایموجی چاپ نشود.
- بدون کامنت در کد مگر کاربر درخواست کند.
- در اپ از pull-to-refresh استفاده نمیشود؛ صفحات از Room میخوانند.
- همهٔ زمانها در UI به وقت تهران با آفست ثابت UTC+3:30اند. `PersianDateUtils.TEHRAN` یک `SimpleTimeZone` ثابت است؛ از `TimeZone.getTimeZone("Asia/Tehran")` و `SimpleDateFormat`/`Calendar` بدون منطقهٔ زمانی استفاده نکن.
- قیمت تهران به تومان است (دادهٔ خام TGJU ÷ ۱۰؛ نوسان قبل از ذخیره به همان مقیاس نرمال میشود)؛ اونس و نفت به دلار.
- منبع اصلی بازار تهران و کریپتو `navasan_updater.py` است؛ TGJU و والکس فقط فالبک یکساعتهاند و سرویسهایشان Maskاند. آیتم `ton` نوسان بهعنوان `GRAM` با نام «گرام» ذخیره میشود.
- کلید داخلی بازار تهران `TEHRAN_*` است (مثل `TEHRAN_price_aed`) و نباید تغییر کند؛ فقط نام نمایشی (`USD/IRT`, `AED/IRT`, `SEK/IRT`, …) در `signal` و ژورنال ذخیره میشود.
- وضعیت `CANCELLED` منسوخ است؛ انقضا = `EXPIRED`.
- اپ در مرحلهٔ TESTING است. با هر تغییر اپ، `versionCode` و `versionName` را +۱ کنید (فعلی 82 / 1.25.56) تا کاربر اعلام انتشار کند.
- هیچ سری (رمز، توکن، کلید خصوصی، شماره کارت) نباید وارد مستندات، لاگ یا کد شود. (این نسخه عمومی sanitize شده است.)

## ۲. ساختار و مسیرها

- سرور API و موتور سیگنال: `server/app-api/server.py`.
- آپدیترها: `server/app-api/updater_*.py`؛ تحلیل: `updater_smart.py`؛ یادگیری: `learning.py`؛ FCM: `fcm_push.py`.
- پنل: `server/panel/panel.py`؛ ربات: `server/bot/notify_bot.py`.
- DB اصلی: `/opt/bazarbanai/data/bazarban.db`؛ تنها متغیر جایگزینی مسیر DB، `BAZARBAN_DB` است.
- مسیر استقرار: `/opt/bazarbanai/app-api/` و `/opt/bazarbanai/panel/`.
- APK: `app/build/outputs/apk/release/app-release.apk`.
- بکاپ اخیر منتقلشده به لوکال: `server_backup/bazarban_backup_archive_20261122.tar.gz`.

## ۳. استقرار سرور

هر تغییر داخل `server/` باید بلافاصله مستقر شود:

1. بکاپ بگیر: `<file>.bak-YYYYMMDD`.
2. فایل را کپی کن، مثلاً:
   `sshpass -f serversshkey/<redacted> scp -q <file> root@<IP>:/opt/bazarbanai/app-api/`
3. بررسی نحو فقط روی سرور:
   `/opt/bazarbanai/venv/bin/python -m py_compile <file>`
4. ریستارت سرویس مربوطه: `systemctl restart app-api.service`.
5. تست سلامت: `curl http://127.0.0.1:9000/health` و `curl http://api.example.com:9000/health`.

نکات مهم:

- اسکریپتها: `serversshkey/newvps_connect.sh` پیشفرض `SERVER_IP_REDACTED`، `serversshkey/oldvps_connect.sh` پیشفرض `SERVER_IP_REDACTED`؛ `BAZARBAN_VPS_IP` مقصد را override میکند. نامگذاری گیجکننده است، قبل از کار IP را چک کن.
- scp مستقیم بین دو سرور کار نمیکند؛ فایل را از لوکال عبور بده.
- `systemctl enable` بدون `--now` تایمرها را تا ریبوت فعال نمیکند. بررسی واقعی: `systemctl is-active <timer>` یا `list-timers` بدون `--all`.
- هیچ تغییری در `ufw`, `3x-ui`, `xray` و پنل `5353` نده.
- سرویسها: `app-api.service`, `notify-bot.service`, `bazarban-panel.service`, `omniroute.service` و تایمرهای `app-api-*`.
- `omniroute.service` فقط loopback پورت 20128 است؛ gateway توسط تمام ماژولها با همان آدرس صدا زده میشود.

## ۴. تستها و ایمنسازی FCM

### ۴.۱ قانون FCM

`server/app-api/fcm_push.py` دارای `_fcm_disabled()` است و وقتی:

- `DISABLE_FCM` برابر `1/true/yes/on` باشد،
- `BAZARBAN_DB` داخل `/tmp/` باشد،
- یا نام اسکریپت با `test_` / `backtest` شروع شود،

تمام ارسالها، ثبت توکن و broadcast را متوقف میکند. تستها و بکتستها قبل از `import server` مقدار `DISABLE_FCM=1` را تنظیم و توابع `fcm_push` را Mock میکنند. هدف: `network=0` و عدم ارسال نوتیفیکیشن واقعی به دستگاهها حین تست.

### ۴.۲ دستور تست lifecycle

```bash
mkdir -p /tmp/bbtest
/opt/bazarbanai/venv/bin/python -c 'import sqlite3; s=sqlite3.connect("/opt/bazarbanai/data/bazarban.db"); d=sqlite3.connect("/tmp/bbtest/test.db"); s.backup(d); d.close(); s.close()'
BAZARBAN_DB=/tmp/bbtest/test.db DISABLE_FCM=1 /opt/bazarbanai/venv/bin/python /opt/bazarbanai/app-api/test_lifecycle.py
```

- بدون `BAZARBAN_DB`، تست به DB تولیدی مینویسد؛ ممنوع.
- تستها را داخل `/opt/bazarbanai/app-api/` کپی و حذف نکن ( قبلاً سه فایل مهم پاک شدند)؛ فقط در `/tmp` اجرا شوند.
- خروجی سالم: تمام تستها PASS و `mock blocked ... push calls` و `network=0`.
- `test_lifecycle.py` کندل زنده را با `S._history_candles_for = lambda ...: []` جدا میکند تا تستها deterministic باشند.

## ۵. موتور سیگنال — حقایق جاری

- سطلهای فعال: `crypto_futures`, `forex`, `tehran`. `crypto_spot` غیرفعال است ولی سوابق بستهاش نمایش داده میشود.
- ۳۰ نماد مجاز کریپتو در `SIGNAL_ALLOWED_SYMBOLS` تعریفاند.
- تایمفریمها: کریپتو/فارکس `15m`, `1h`, `4h`؛ تهران `1h`, `4h`, `1d`.
- کریپتو و فارکس: سه موتور `breakout_retest`, `volume_absorption`, `squeeze_order_block` اجرا و بهترین نامزد با `_quality` و رتبهٔ تایمفریم برنده میشود.
- تهران: استراتژی `golden_mix_1` در `analyze()`؛ شکست ۲۴ کندل، EMA، حجم، ریتست دقیق، SL میان رنج، TP1=1.5R و TP2=3R.
- فارکس بدون اهرم و PnL بر حسب پیپ است؛ کریپتای فیوچرز اهرم ۲–۵ و Tehran/Spot بدون اهرم.
- `SIGNAL_ENTRY_WINDOW_MS=2h`, `SIGNAL_REARM_WINDOW_MS=2h`, `SIGNAL_PENDING_MAX_MS=24h`.
- اضطراری: ۱۰ روز (فیوچرز/فارکس) یا ۱۵ روز (اسپات/تهران) از ورود.
- بعد TP1: ۲۰ روز (فیوچرز/فارکس) یا ۲۵ روز (اسپات/تهران) از `tp1HitAt`.
- TP1 یعنی بستن ۵۰٪ حجم، انتقال SL به ورود و ادامهٔ ۵۰٪ باقی. نتیجه:
  `result = ((T1 + X) / (2 × E)) - 1`.
- یک سیگنال واردشده (activatedAt>0) هرگز `EXPIRED` نمیشود؛ فقط TP/SL/BREAK_EVEN/MARKET_CLOSE/TP1_HIT میشود.
- Commonly used statuses بسته: `TP2_HIT`, `SL_HIT`, `BREAK_EVEN`, `MARKET_CLOSE`, `TP1_HIT`, `EXPIRED`.
- حذف فقط برای `PENDING` واردنشده با `closedAt` قدیمیتر از ۹۰ روز است.
- ترد پایش ۶۰ ثانیهای از سه کندل ۱m برای high/low بهره میبرد تا لمس TP/SL با wick ثبت شود.
- `_can_emit_new_signal` ترتیب درست دارد: `PORTFOLIO_FULL` → `CLUSTER_LOCK_30M` → correlation/same-side → فاصلهٔ زمانی/قیمتی.
- `_promote_from_queue` نامزد صف را فقط بعد از موفقیت `_stamp_signal` حذف میکند (`pop` قبل از موفقیت ممنوع).

## ۶. lifecycle و DB

- جدول `signal` ستونهای camelCase دارد (`activatedAt`, `emergencyAt`, `tp1HitAt`, `closedAt`, `closedPrice`, `resultPnl`, `resultPips`)؛ جدول `analysis_journal` snake_case (`closed_at`, `pnl`, `signal_id` UNIQUE). کوئری fold/sync را بر اساس همین ستونها بنویس.
- `except Exception` بیصدا در مسیر ترمیم/تطبیق lifecycle ممنوع است؛ حداقل یک چاپ بگیرد.
- `_canonical_signal_id(market, symbol, type, ts)` تنها کلید معتبر برای نوشتن ژورنال است (`signalId` موتور را به جای آن ننویس).
- `_enforce_lifecycle_invariants()` در tick/restore/save تایمرها را درست میکند؛ `_close_active` قبل از اتمام عمر مجاز، `REFUSE_CLOSE` میدهد.
- `_save_signals_to_db_inner` حتماً `conn.row_factory = sqlite3.Row` بگیرد وگرنه ذخیرهٔ کل سیگنالها متوقف میشود.
- سوابق اپ از DB خوانده میشوند (`_signals_from_db`)، نه فقط از حافظه.
- `_settle_price()` قیمتهای ثبتشده را به سطوح کارت (SL/TP1/TP2/قیمت خروج واقعی) تبدیل میکند، نه price نوسانی کندل.

## ۷. تحلیل هوشمند و AI

- `updater_smart.py` تحلیلها را در `smart_analysis` ذخیره میکند؛ sentiment و position بخشی از خروجیاند.
- قالب خروجی توسط کد تحمیل میشود: `_canonical_asset`, `_ensure_main_assets`, `_enforce_overview_template`.
- متن فارسی با `_normalize_persian_text()` نیمفاصله میگیرد؛ ارقام و جداکنندهها فارسی و حداکثر ۲ رقم اعشارند.
- `_normalize_chars` الگوی `۲۶.۴۵۷.۰۰۰`را به جداکنندهٔ هزارگان `٬` تبدیل میکند تا `_round_decimals` قیمت تومانی را خراب نکند.
- OmniRoute: مدل اول `kiro/deepseek-3.2`؛ فالبک پویا از `provider_models.json` و کاتالوگ زندهٔ providerهاست. zenmux حذف شده است. مدل خطادار ۲۰ دقیقه کنار میماند؛ وضعیت در `omniroute_fallback.json`.
- درسهای پنل در `chat_lessons` ذخیره میشوند. تا تأیید مدیر `status='pending'`اند و وارد پرامپت نمیشوند؛ فقط `active` تزریق میشود.
- پرامپتها در `server/prompts/` با `dump_prompts.py` روی کپی DB قابل رندر مجدداند.
- تحلیل کهنه (>۳۵ دقیقه) در اپ با هشدار نارنجی نشان داده میشود؛ علت معمول خرابی زنجیرهٔ OmniRoute است.

## ۸. همگامسازی اپ و Room

- `syncAll` و `syncSignals` هر دو `syncLock` میگیرند؛ `SignalAlertWorker` در foreground برمیگردد و در background فقط `syncSignals` میزند.
- وقتی `fullSyncActive` باشد، سینک دستی با `awaitIdle()` صبر میکند، پیام «در حال اجراست» نمیدهد.
- `DatabaseImporter.importFromServer` و `importStockFromServer` تکتراکنشیاند.
- `/download/db` gzip+ETag (~20KB)، `/download/stock` جدا (~181KB)؛ ETag بورس فقط از محتوای جدول `stock` ساخته میشود.
- `SyncProgress` بایتهای واقعی را میشمارد؛ نوار بعد از ۴۰ ثانیه به هدر صفحه منتقل میشود و با شروع مجدد سینک ریست نمیشود.
- `VipStatusApi` علاوه بر active بودن، `name/phone/recovery_code/days_left` را هم میخواند و `GlobalSyncManager.applyVipStatus` در `VipManager` مینویسد.

## ۹. VIP، پیام و FCM

- جدولهای VIP زمانها را به ثانیه ذخیره میکنند؛ کد بازیابی ۸ رقمی است.
-Device_id تکراری نباید دو کاربر بسازد؛ تمدید، اطلاعات قبلی را پیشپر میکند ولی تغییرات کاربر محترم است.
- `/signals/{market}` بدون device_id معتبر VIP ⇒ 403.
- صندوق پیام: `app_messages`, `message_replies`؛ `created_at` ثانیه؛ endpointها `/messages`, `/messages/reply`, `/admin/send_message`.
- انواع FCM: `new_signal`, `near_entry`, `entry_touched`, `tp_sl`, `vip_expiry`, `message`.
- deviceهای بدون Play Services از WorkManager ۱۵ دقیقهای استفاده میکنند.

## ۱۰. پنل مدیریت

- هر تغییر JS در `render_signals()` یا `render_chat()` باید با `node --check` روی سرور (Node 22) تأیید شود؛ یک escape اشتباه کل صفحه را میکُشد.
- `do_POST` بدنه را فقط یکبار میخواند (`_body_text()` کششده)؛ خواندن دوباره رشته را block میکند.
- حذف آخرین جلسهٔ چت نباید جلسهٔ خالی جدید بسازد؛ `chat_session_resolve(0)` بعد از حذف ممنوع است.
- مودال جزئیات سیگنال از ایندکس پایدار `enumerate` استفاده میکند، نه `hash()`.
- شمارش `%s` و آرگومانها در رندرHTML حتماً برابر باشد (یکبار ستون اهرم جا افتاد و صفحه کرش کرد).

## ۱۱. پاکسازی و فضای سرور

- ۱۳۵ بکاپ کد قدیمی و بکاپ DB قدیمی حذف شدند؛ فضای آزاد حدود 3.3GB / 82%.
- DB اصلی، سرویسها، `ufw`, `3x-ui`, `xray` دستنخوردهاند.
- `app/build/` عمداً نگه داشته شده است؛ APK امضا‌شده همان مسیر معتبر است.
- `work/firebase-service-account.json` را حذف نکن.
- repo هنوز commit اولیه ندارد؛ حذفها برگشتپذیر git نیستند، با احتیاط عمل کن.

## ۱۲. دانش منسوخ — تکرار نکن

- «فقط crypto_futures» ← اشتباه؛ فعلاً `crypto_futures`, `forex`, `tehran` فعالاند.
- «ورود 0.5×risk / 0.15×risk» ← منسوخ؛ ورود ریتست دقیق است.
- «TP1 یعنی خارج کردن اصل سرمایه» ← منسوخ؛ قانون ۵۰٪ حجم است.
- «تایمر ۱۴/۳۰ روز» ← منسوخ؛ ۱۰/۱۵ و ۲۰/۲۵ روز است.
- «فارکس ۱:۵۰۰» ← منسوخ؛ فارکس بدون اهرم و بر حسب پیپ است.
- «نسخه 33/1.25.7» ← منسوخ؛ 82/1.25.56 است.

همهٔ موارد بالا در `README.md` بهصورت قواعد جاری خلاصه شدهاند.
