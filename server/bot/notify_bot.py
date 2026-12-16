#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ربات تلگرام تأیید پرداخت VIP بازاربان
=====================================
فقط callback های دکمه‌های تأیید/رد را از تلگرام می‌گیرد و به اندپوینت‌های
/vip/bot/approve و /vip/bot/reject روی سرور متصل می‌کند.
اعلان خود پرداخت به ادمین از سمت سرور می‌شود (sendMessage مستقیم).

متغیرهای محیطی:
    TELEGRAM_BOT_TOKEN   توکن ربات
    VIP_API_BASE         آدرس سرور (پیش‌فرض: http://localhost:9000)
    VIP_BOT_API_SECRET   راز مشترک (باید برابر BOT_API_SECRET سرور باشد)
"""
import os
import sys
import logging
import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("vip_bot")

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "8645951671:AAE4SW_Q2RNJgLNsA_ZR1ZLR_WK9DRBUATY")
API_BASE = os.environ.get("VIP_API_BASE", "http://localhost:9000").rstrip("/")
SECRET = os.environ.get("VIP_BOT_API_SECRET", "bazarban-bot-secret-2026")

if not TOKEN:
    log.error("TELEGRAM_BOT_TOKEN تنظیم نشده است")
    sys.exit(1)


def server_call(path, json_body):
    url = f"{API_BASE}{path}"
    try:
        r = requests.post(url, json=json_body, headers={"Authorization": f"Bearer {SECRET}"}, timeout=15)
        return r.json()
    except Exception as e:
        log.error("خطا در تماس با سرور %s: %s", path, e)
        return {"success": False, "message": "خطای ارتباط با سرور"}


def _handle(data, reply, edit):
    try:
        action, ref = data.split(":", 1)
    except ValueError:
        reply("دستور نامعتبر")
        return
    if action == "app" or action == "tra":
        result = server_call("/vip/bot/approve", {"ref": ref})
        msg = (
            f"تأیید شد" + (f" — تا {result.get('days')} روز فعال است" if result.get('days') else "")
            if result.get("success")
            else f"خطا: {result.get('message', 'نامشخص')}"
        )
        edit(msg)
        reply(msg)
    elif action == "rej" or action == "trr":
        result = server_call("/vip/bot/reject", {"ref": ref})
        msg = "رد شد" if result.get("success") else f"خطا: {result.get('message', 'نامشخص')}"
        edit(msg)
        reply(msg)


def main():
    try:
        import telegram  # noqa
        from telegram.ext import Updater, CallbackQueryHandler
        major = int(telegram.__version__.split(".")[0])
    except Exception as e:
        log.error("python-telegram-bot نصب نیست: %s", e)
        sys.exit(1)

    if major >= 20:
        from telegram.ext import ApplicationBuilder

        async def on_callback(update, context):
            query = update.callback_query
            await query.answer()

            def reply(t):
                return query.message.reply_text(t)

            async def edit(t):
                await query.edit_message_text(t)

            data = query.data or ""
            try:
                action, ref = data.split(":", 1)
            except ValueError:
                await query.message.reply_text("دستور نامعتبر")
                return
            if action == "app" or action == "tra":
                result = server_call("/vip/bot/approve", {"ref": ref})
                msg = (
                    ("تأیید شد" + (f" — تا {result.get('days')} روز فعال است" if result.get('days') else ""))
                    if result.get("success")
                    else f"خطا: {result.get('message', 'نامشخص')}"
                )
                await query.edit_message_text(msg)
            elif action == "rej" or action == "trr":
                result = server_call("/vip/bot/reject", {"ref": ref})
                msg = "رد شد" if result.get("success") else f"خطا: {result.get('message', 'نامشخص')}"
                await query.edit_message_text(msg)

        app = ApplicationBuilder().token(TOKEN).build()
        app.add_handler(CallbackQueryHandler(on_callback))
        log.info("ربات تلگرام v20 در حال اجرا...")
        app.run_polling()
    else:
        updater = Updater(token=TOKEN)
        dp = updater.dispatcher

        def on_callback(update, context):
            query = update.callback_query
            data = query.data or ""
            try:
                action, ref = data.split(":", 1)
            except ValueError:
                query.message.reply_text("دستور نامعتبر")
                return
            if action == "app" or action == "tra":
                result = server_call("/vip/bot/approve", {"ref": ref})
                msg = (
                    ("تأیید شد" + (f" — تا {result.get('days')} روز فعال است" if result.get('days') else ""))
                    if result.get("success")
                    else f"خطا: {result.get('message', 'نامشخص')}"
                )
                query.edit_message_text(text=msg)
            elif action == "rej" or action == "trr":
                result = server_call("/vip/bot/reject", {"ref": ref})
                msg = "رد شد" if result.get("success") else f"خطا: {result.get('message', 'نامشخص')}"
                query.edit_message_text(text=msg)

        dp.add_handler(CallbackQueryHandler(on_callback))
        log.info("ربات تلگرام v13 در حال اجرا...")
        updater.start_polling()
        updater.idle()


if __name__ == "__main__":
    main()
