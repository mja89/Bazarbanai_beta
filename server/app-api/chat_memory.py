#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
حافظه بلندمدت بازخوردهای مدیر
==============================
این ماژول یک لایهٔ نازک سازگاری است: منطق واقعی حافظه در learning.py است
(درس‌های تأییدشده + ژورنال نتایج + خلاصهٔ روزانه). برای اینکه هر فراخوانی
قدیمیِ manager_notes_block() بدون آرگومان هم درست کار کند، به لایهٔ جدید
 forwarding می‌شود.
"""
import learning


def get_lessons(limit=20, market=None):
    """لیست درس‌های فعال ذخیره‌شده از جدید به قدیم."""
    try:
        items = learning.active_lessons(market, limit)
        return [{"id": it["id"], "lesson": it["lesson"], "created_at": it["created_at"],
                 "scope": it.get("scope") or "global", "score": it.get("score") or 0,
                 "hits": it.get("hits") or 0, "source": it.get("source") or "chat"}
                for it in items]
    except Exception:
        return []


def manager_notes_block(market=None, limit=None):
    """بلوک متنی درس‌های فعال برای تزریق در پرامپت‌ها — خالی اگر درسی نباشد."""
    try:
        return learning.manager_notes_block(market, limit)
    except Exception:
        return ""
