# راهنمای سرور بازاربان

راهنمای جامع و مرجع سمت سرور. راهنمای اپلیکیشن در `../README.md` (ریشه پروژه) قرار دارد.

> آخرین بروزرسانی: ۲۰۲۶-۰۹-۱۲

---

## ۱. نمای کلی

معماری یکپارچه — **یک سرویس Python** روی VPS همه چیز را می‌پوشاند: بازار، کریپتو، فارکس، بورس، ارزهای جهانی، VIP، سیگنال، تحلیل هوشمند.

```
App (Kotlin) ── HTTP port 9000 ──► server.py ── SQLite bazarban.db
                                    └── OmniRoute AI gateway (local loopback)
                                    └── 7 updater (systemd timers)
Admin Panel (port 5353) ──► panel.py ──► same bazarban.db
Telegram bot (approve/reject) ──► notify_bot.py ──► /vip/bot/*
```

## ۲. پوشه‌ها (VPS deployment path: `/opt/bazarbanai/`)

| پوشه | نقش |
|---|---|
| `app-api/` | سرور یکپارچه + اپدیترها + اسکیمای دیتابیس |
| `panel/` | پنل مدیریت (پورت 5353) |
| `bot/` | ربات Telegram (تأیید/رد VIP) |
| `vip-api/` | فایل `plans.json` (فقط داده؛ منطق همه داخل server.py) |
| `data/` | `bazarban.db` |
| `venv/` | مفسر Python سرویس‌ها (`/opt/bazarbanai/venv/bin/python3`) |

## ۳. سرویس‌های systemd

همه unitها `ExecStart=/opt/bazarbanai/venv/bin/python3 ...` دارند. **VPS کانتینری است — نباید `User=root` داشته باشد.**

### app-api.service (پورت 9000)
envها: `VIP_DATA_DIR`, `TELEGRAM_BOT_TOKEN`, `VIP_ADMIN_IDS`, `BOT_API_SECRET`

### bazarban-panel.service (پورت 5353)
envها: `PANEL_PORT=5353`, `PANEL_DB=/opt/bazarbanai/data/bazarban.db`, `ADMIN_USERNAME=<admin>`, `ADMIN_PASSWORD=<redacted>`, `SESSION_SECRET=<redacted>`, `BOT_API_SECRET=<redacted>`
نمونه مقادیر در `panel.py` هم به‌عنوان fallback وجود دارد.

### notify-bot.service
envها: `VIP_API_BASE=http://localhost:9000`, `TELEGRAM_BOT_TOKEN`, `VIP_BOT_API_SECRET` (= همان `BOT_API_SECRET` سرور)

### omniroute.service (گیت‌وی AI، loopback :20128)
`ExecStart=/usr/bin/omniroute serve --no-open --port <port>`؛ envها: `OMNIROUTE_NO_BROWSER=1`, `OMNIROUTE_SERVER_HOST=127.0.0.1`, `OMNIROUTE_BASE_URL=http://127.0.0.1:<port>`, `OMNIROUTE_MEMORY_MB=768`, `NODE_ENV=production`؛ `Restart=always`. (فایل: `server/systemd/omniroute.service`؛ نصب: `npm install -g omniroute` — نسخه نصب‌شده `3.8.50`). **مهم**: `REQUIRE_API_KEY` از unit دیده نمی‌شود — باید به‌صورت DB override در `/root/.omniroute/storage.sqlite` درج شود (نگاه کنید به ۸).

## ۴. اپدیترها (تایمرها — همه OnCalendar + RandomizedDelay حداکثر چند ده ثانیه به‌هم نریزند با 3x-ui)

| فایل | تایمر | زمان‌بندی |
|---|---|---|
| `updater_market.py` | هر دقیقه | `*:*:00` |
| `updater_crypto.py` | هر ۵ دقیقه | `*:00:00` |
| `updater_forex.py` | هر ۵ دقیقه | `*:00:00` |
| `updater_persian_price_crypto.py` | هر ۵ دقیقه | `*:00:00` |
| `updater_stock.py` | هر ۵ دقیقه (ساعات کاری بورس؛ BrsApi) | `*:00:00` |
| `updater_currency.py` | هر ۱ ساعت (exchangerate-api) | `*:00:00` |
| `updater_smart.py` | هر ۳۰ دقیقه (OmniRoute از طریق گیت‌وی محلی) | `*:00:00`+`*:30:00` |

منابع داده: TGJU (بازار ایران)، Binance اصلی + CoinGecko پشتیبان (کریپتو)، صرافیهای ایرانی (Wallex، تومان کریپتو)، Yahoo اصلی + Twelve Data پشتیبان + CDN آخرین راه (فارکس)، BrsApi (بورس تهران)، exchangerate-api (ارز جهانی).

## ۵. دیتابیس (SQLite: `/opt/bazarbanai/data/bazarban.db`)

اسکیما: `app-api/db_schema.py` (`init_db()`). جداول:

| جدول | نقش |
|---|---|
| `iran_market` | بازار ایران (tgju) |
| `crypto` | قیمت‌ها کریپتو (BTC/ETH/...) |
| `crypto_market` | جزئیات بازار کریپتو |
| `forex` | جفت‌ارزهای فارکس |
| `signal` | سیگنال‌ها (هسته تاریخچه؛ ستون‌ها: `signalId, activatedAt, emergencyAt, tp1HitAt, closedAt, closedPrice, resultPnl, timeframe, marketPrice, leverage, profitTarget*`) |
| `stock` | بورس تهران |
| `currency` | ارزهای جهانی |
| `smart_analysis` | خروجی تحلیل هوشمند (`sentimentScore, sentimentLabel, positionJson`) |
| `sync_meta` | متاداده سینک |
| `vip_used` | کاربران VIP فعال (واقعی) + سابقه هر دستگاه (`code`,`device_id`,`name`,`phone`,`expires_at`) |
| `vip_pending` | درخواست‌های خرید در جریان |
| `vip_codes`, `vip_plans`, `vip_config`, `vip_messages` | داده‌های پیکربندی VIP |

کلاینت اندروید فقط یک `.db` دانلود می‌کند و اتمیک (`os.rename`) در Room ایمپورت می‌کند.

## ۶. اندپوینت‌ها

### داده
| مسیر | توضیح |
|---|---|
| `GET /health` | سلامت |
| `GET /prices` | بازار ایران (TGJU) |
| `GET /crypto` | قیمت کریپتو (Binance/CoinGecko) |
| `GET /prices/crypto` | کریپتو تومان (صرافیهای ایرانی) |
| `GET /forex` | فارکس |
| `GET /stock` | بورس تهران |
| `GET /currency` | ارزهای جهانی |

### سیگنال/تحلیل
| مسیر | توضیح |
|---|---|
| `GET /signals` | همه سیگنال‌ها (فعال + سابقه) |
| `GET /signals/crypto` | سیگنال کریپتو |
| `GET /signals/forex` | سیگنال فارکس |
| `GET /signals/smart` | تحلیل هوشمند |
| `GET /signals/history` | تاریخچه تحلیلی |

### VIP
| مسیر | متد | توضیح |
|---|---|---|
| `GET /vip_status?device_id=` | GET | وضعیت + pending |
| `GET /vip_verify` | GET | بازبینی توکن (ضد مود) |
| `GET /vip/plans` | GET | پلن‌ها + کارت |
| `POST /vip/purchase/request` | POST | شروع خرید → کارت/مبلغ/ref (+ در صورت سابقه `renew`/`prev_name`/`prev_phone`) |
| `POST /vip/purchase/register` | POST | ثبت شناسه واریز → awaiting_confirm |
| `POST /vip/bot/approve` | POST | تأیید ادمین (Bearer) |
| `POST /vip/bot/reject` | POST | رد ادمین (Bearer) |

> همه endpointهای سیگنال بدون device_id فعال VIP → **403**.

## ۷. موتور سیگنال (هسته)

- فایل اصلی: `app-api/server.py` (تحلیل در `analyze()`)
- فایل AI: `app-api/signal_ai.py` — مشورت async با OmniRoute + fallback فوری به سیگنال الگوریتمی در اولین فراخوانی؛ تصمیم AI ۱۰ دقیقه کش می‌شود

### استراتژی
فیلترهای هم‌سو: EMA20/50، MACD(12/26/9)، RSI(14)، باند بولینگر(20,2)، ADX(14)، حجم (جهش > ۱.۳×میانگین). منتشر وقتی اطمینان ≥ ۷۰٪ (کریپتو حداقل ۶ از ۸، فارکس ۵ از ۶).

### محاسبه ورود/هدف
- ریسک = `1.5 × ATR` (پیش‌فرض؛ اگر ATR نبود ≈ ۱٪ آخرین قیمت)
- `entry_price` = `last_close ± 0.15×risk` (کمی خارج از قیمت لحظه‌ای — ورود باید محقق شود)
- `stop_loss` = entry ∓ ریسک؛ `target1` = entry ± `1.5×risk`؛ `target2` = entry ± `2.0×risk`
- لوریج کریپتو پلکانی بر اساس نوسان (spot 1 / futures 5 / 10 / 25)؛ فارکس `500x`
- `expires_at` (PENDING) = ۲۴ ساعت بعد از صدور (`SIGNAL_ENTRY_WINDOW_MS`)

### چرخه عمر (Entry Model — بدون «فیل»/CANCELLED)
وضعیت‌های مجاز: `PENDING`, `ACTIVE`, `EMERGENCY`, `TP1_HIT`, `TP2_HIT`, `SL_HIT`, `BREAK_EVEN`, `MARKET_CLOSE`, `EXPIRED`.

1. سیگنال با `status="PENDING"` صادر می‌شود؛ `expires_at` = +۲۴ ساعت (`SIGNAL_ENTRY_WINDOW_MS`).
2. `_check_entry_hit()`: BUY وقتی `price ≥ entry`، SELL وقتی `price ≤ entry` → ترقی `PENDING → ACTIVE` (تا `+14d emergency` و `+30d expires`).
3. `_update_signal_status()`: پیشبرد چرخه بر اساس قیمت + وضعیت انقضا؛ بسته‌ها به `_completed_signals` منتقل می‌شوند (سقف ۲۰۰).
4. در PENDING (قبل از ورود): مهلت ۲۴ساعته تمام → EXPIRED؛ قیمت قبل از ورود به حد ضرر برسد → EXPIRED؛ analyse جهت مخالف با اطمینان < ۶۰ → EXPIRED (همه بعد از پایان مهلت ورود).
5. ACTIVE → بعد از ۱۴ روز بدون TP/SL، `EMERGENCY` (اضطراری): TP1 → `TP1_HIT` باز، برگشت به entry → `BREAK_EVEN` (۰٪)، SL → `SL_HIT`.
6. `TP1_HIT` (باز): TP2 → `TP2_HIT` بسته (سود قفل‌شده)، برگشت به entry → بسته با سود TP1. SL بعد از TP1 به entry انتقال یافته (`stop_loss = entry`).
7. پایان مهلت ۳۰ روزه → `MARKET_CLOSE` (تسویه با قیمت بازار؛ اگر TP1_HIT بود با سود TP1). بستن حین PENDING بدون ورود → `EXPIRED` (نه معامله؛ `closed_price=0`, `result_pnl=0`).
8. `_stamp_signal`: PENDING + صفر-سازی `activated_at/emergency_at/tp1_hit_at/closed_at/closed_price/result_pnl`؛ رفرنس `_last_signal_by_symbol` ساخته می‌شود.
9. `_restore_signal_state()` در استارت: بازها (ACTIVE/PENDING/EMERGENCY/TP1_HIT با closedAt=0) → `_active_signals` (بازسازی emergency/expires از activated_at؛ SL=entry برای TP1_HIT باز)؛ بسته‌ها → `_completed_signals`؛ همچنین `_last_signal_by_symbol` ساخته می‌شود → سوابق پس از ریاستارت حفظ می‌شوند.
10. `_save_signals_to_db`: INSERT OR REPLACE با id=`symbol-type-timestamp` و status واقعی (شامل PENDING)؛ ردیف‌های منقضی ACTIVE/PENDING/EMERGENCY → EXPIRED در هر save؛ CANCELLED به EXPIRED نگاشت (یک ردیف per نماد).

### جلوگیری از سیگنال تکراری (critical)
- چک **قبل از صدور** در `_can_emit_new_signal()`: تا وقتی سیگنالی برای نماد PENDING/ACTIVE است، سیگنال جدید از همان نماد رد می‌شود.
- پس از بسته شدن، سیگنال جدید فقط وقتی مجاز است که **یکی** از این دو برقرار باشد (OR، نه AND): حداقل `min_hours_between` گذشته (کریپتو ۲ ساعت، فارکس ۱ ساعت) **یا** حداقل `min_price_change_pct` اختلاف entry (کریپتو ۳٪، فارکس ۱٪) نسبت به آخرین سیگنال صادرشده (`_last_signal_by_symbol`).
- دلیل بازگشتی: `PENDING_AWAIT_ENTRY`, `PREVIOUS_STILL_ACTIVE`, `DUPLICATE_SUPPRESSED`, `PRICE_OR_TIME_OK`, `FIRST_SIGNAL`.

نمادها: ۱۵ کریپتو (BTC,ETH,BNB,XRP,SOL,DOGE,ADA,AVAX,DOT,LINK,LTC,SHIB,SUI,UNI,NEAR)؛ ۱۶ جفت فارکس (EUR/USD…USD/KRW).

## ۸. تحلیل هوشمند (سمارت)

- فایل: `app-api/updater_smart.py` — **OmniRoute** (گیت‌وی loopback)؛ Mistral حذف شد (۴۲۹ می‌داد)
- گیت‌وی: `http://127.0.0.1:20128` (فقط روی همان سرور؛ سرویس `omniroute.service`: `ExecStart=/usr/bin/omniroute serve --no-open --port <port>`, `OMNIROUTE_MEMORY_MB=768`)
- مدل‌ها: `oc/big-pickle` (اصلی) → fallback `opencode/mimo-v2.5-free` — در env `OMNIROUTE_MODELS` (=`OMNIROUTE_MODEL` تنها اگر مدل‌ها خالی باشد؛ در updater_smart prefill نیست)
- **هیچ fallback الگوریتمی ندارد**: اگر OmniRoute جواب ندهد، آپدیتر لاگ می‌کند و برمی‌گردد؛ endpoint خطا می‌دهد (برخلاف سیگنال‌های کریپتو/فارکس که fallback الگوریتمی دارند)
- محیط `OMNIROUTE_ENABLED=1`، `OMNIROUTE_API_BASE=http://127.0.0.1:20128` (در server.py مقدار پیش‌فرض؛ در updater_smart پیش‌فرض `http://127.0.0.1:20128`)

### envهای OmniRoute (سرور)
unit `app-api-smart-updater.service` از `EnvironmentFile=-/opt/bazarbanai/app-api/.env` می‌خواند (اختیاری — اگر موجود نباشد skip می‌شود). سرویس `app-api.service` هم envهای OmniRoute را از خود unit می‌گیرد. مقادیر توصیه‌شده:

```bash
# /opt/bazarbanai/app-api/.env
OMNIROUTE_API_BASE=http://127.0.0.1:20128
OMNIROUTE_ENABLED=1
OMNIROUTE_MODEL=oc/big-pickle
OMNIROUTE_MODELS=oc/big-pickle,opencode/mimo-v2.5-free
OMNIROUTE_API_KEY=
```

### Auth گیت‌وی (فیکس ۲۰۲۶-۰۹-۱۲)
چت بدون کلید (`/v1/chat/completions`) باید anonymous کار کند. `REQUIRE_API_KEY=false` در unit/systemd EFFECT ندارد چون worker واقعی env والد را نمی‌بیند (فایل `/root/.omniroute/.env` فقط برای آن لود می‌شود و DB تازه هیچ ردیف feature_flags ندارد). راه‌حل: DB override (اولویت DB > env > default در `isRequireApiKeyEnabled()`):

```sql
-- روی VPS (sqlite3 /root/.omniroute/storage.sqlite)
INSERT INTO key_value (namespace,key,value) VALUES ('feature_flags','REQUIRE_API_KEY','false');
-- سپس: systemctl restart omniroute.service
```

- مدیریت دشبورد: password `CHANGEME` (INITIAL_PASSWORD)؛ ورود: `POST /api/auth/login {"password":"CHANGEME"}` → کوکی `auth_token`.
- `/v1/models` به session/Bearer نیاز دارد (dashboard model catalog)؛ `/v1/chat/completions` anonymous ۲۰۰ می‌دهد. تأیید: `curl -d '{"model":"oc/big-pickle","messages":[{"role":"user","content":"Say OK"}]}' http://127.0.0.1:20128/v1/chat/completions`

### پرامپت و داده
- پرامپت در `build_smart_prompt`: ۱۰ دارایی (شامل WTI+Brent نفت) + زمان/وضعیت بازار؛ دو track مستقل تقویم (بازار ایران: شنبه-چهارشنبه باز/پنجشنبه‌جمعه تعطیل؛ بازرگانی جهانی: دوشنبه-جمعه/شنبه‌جمعه تعطیل) — محاسبه با weekday، هرگز ادغام نمی‌شوند
- `smart_snapshots.json`: آخرین ۵ اسنپ‌شات برای تداوم زمینه
- اخبار روزانه: `fetch_daily_news()` از RSS دنیای‌اقتصاد/ایرنا/مهر + جستجوی Google News؛ ≥ ۱۶ عنوان deduped؛ امتیاز احساسات `score_sentiment` و پوزیشن `calc_position_suggestion` پیش از پرامپت محاسبه و در خروجی backfill می‌شوند
- خروجی: `OVERVIEW` + تحلیل per-asset با `sentimentScore/sentimentLabel/positionJson` (ستون‌های DB، مهاجرت ALTER در db_schema)

## ۹. VIP سرور + ربات

- جریان: اپ `request` → سرور کد pending + ref می‌سازد → کاربر واریز + `register` → سرور اعلان به ادمین (env تلگرام) → ربات دکمه تأیید/رد → ادمین approve/reject → کد به `vip_used` منتقل → اپ از `vip_status` تشخیص می‌دهد
- `vip_used.device_id` تنها کاربر فعال VIP (در تست: `e2651ab5...` — با کد `RESTORE-360` و ۳۶۰ روز فعال شده؛ فرمت `expires_at` در DB **ثانیه** است نه میلی‌ثانیه)
- پلن‌ها در `vip-api/plans.json`: ۱/۳/۶/۱۲ ماه (۳۰/۹۰/۱۸۰/۳۶۰ روز) — قیمت‌ها: ۴۹۰/۹۹۰/۱۴۹۰/۲۴۹۰ هزار تومان
- کارت: `5022 2910 8393 1442` — محمدجواد احمدی طغرالجردی
- ربات: `bot/notify_bot.py` فقط callbacks را می‌گیرد؛ اعلان ابتدایی از سمت سرور ارسال می‌شود
- مهاجرت JSON → DB: اول‌باری که `vip_codes.json` خالی باشد، به جداول جدید منتقل می‌شود (اینقدر قدیمی که عملاً استفاده نمی‌شود)

## ۱۰. پنل مدیریت (پورت 5353)

- فایل: `panel/panel.py` (استاندارد کتابخانه فقط)
- لاگین: `mja89` / `Ma13701372` (از env؛ fallback در کد)
- بخش‌ها: `/dashboard` (کاربران فعال/کل/در انتظار/سیگنال‌های فعال/سودده/ضررده + آخرین هشدار)، `/users` (مدیریت device/expiry/delete)، `/purchases`, `/signals` (وضعیت فارسی + badge: در انتظار ورود/فعال/سودده/ضررده/منقضی + آمار ۵‌گانه)، `/smart`, `/plans`, `/messages`
- امنیت: کوکی session با HMAC؛ پنل HTTP است — اگر از خارج باز شود باید HTTPS بگذاری

## ۱۱. نصب/استقرار

```bash
# دیپلوی کامل (از سیستم خودت اجرا کن)
sh server/deploy-server.sh

# یا دستی:
scp server/app-api/*.py root@HOST:/opt/bazarbanai/app-api/
scp server/panel/*.py root@HOST:/opt/bazarbanai/panel/
scp server/bot/notify_bot.py root@HOST:/opt/bazarbanai/bot/
scp server/systemd/* root@HOST:/etc/systemd/system/
systemctl daemon-reload && systemctl restart app-api notify-bot bazarban-panel

# بار اول:
python3 db_schema.py  # ساخت جداول
ufw allow 9000/tcp    # فایروال
```

### نصب OmniRoute (تحلیل هوشمند — گیت‌وی loopback :20128)
⚠️ سرور عادی = ۱ هسته/۱–۲GB رم: `npm install -g omniroute` ترجیحاً پس از افزودن swap (`fallocate -l 4G /swapfile && mkswap && swapon`) و فقط روی همان سرور در tmux اجرا شود؛ واگرا با OOM روی SSH قفل می‌کرد.

```bash
# ۱) پیش‌نیاز: Node.js 22+ (nodesource) + npm + swap تشویقی (سرور کوچک: fallocate -l 4G /swapfile && mkswap && swapon)
# ۲) نصب جهانی (روی ۱ هسته/۲GB حدود ۶ دقیقه؛ در پس‌زمینه اجرا شود)
npm install -g omniroute
# ۳) سرویس
cp server/systemd/omniroute.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now omniroute
# ۴) فیکس auth — anonymous برای /v1/chat/completions (قبل از این، 401 می‌دهد)
sqlite3 /root/.omniroute/storage.sqlite "INSERT INTO key_value (namespace,key,value) VALUES ('feature_flags','REQUIRE_API_KEY','false');"
systemctl restart omniroute.service
# ۵) تأیید: (چت anonymous، بدون کلید؛ /v1/models session می‌خواهد)
curl -s -X POST http://127.0.0.1:20128/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"oc/big-pickle","messages":[{"role":"user","content":"فقط سلام بگو"}]}' | head
# ۶) اطمینان از اجرای smart-updater: OMNIROUTE_MODELS در /opt/bazarbanai/app-api/.env (EnvironmentFile unit)
```

فایل‌های مرجع unit و ریست: `server/systemd/omniroute.service`، `server/README.md`، اسکریپت‌های `/tmp/uzsysd/` و `/tmp/reset_omniroute.sh`.

نکته دیپلوی قبلی: پورت‌های 9002/9003/9004 و `signal-api`/`vip-api` قدیمی ادغام‌شده‌اند؛ فقط پورت 9000 یکپارچه باقی مانده. VPS جدید: `109.248.162.22` (hostname `nex229896561-6446132`).

## ۱۲. بکاپ و عیب‌یابی

```bash
tar -czvf /root/bazarbanai-backup.tar.gz /opt/bazarbanai
systemctl list-timers | grep app-api          # تایمرها
journalctl -u app-api -f                      # لاگ اصلی
tail -f  /opt/bazarbanai/app-api/logs/*.log   # لاگ اپدیترها
journalctl -u omniroute -f                    # لاگ گیت‌وی OmniRoute
ss -tlnp | grep -E "python|node"              # پورت‌ها (9000/5353/20128)
```

اتصال اپ→سرور: BASE_URL در `Constants.kt` اپ (سمت کلاینت) — اگر خطای اتصال دیدی اول سرور/شبکه/پورت را چک کن.