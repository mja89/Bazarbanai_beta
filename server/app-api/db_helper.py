#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ماژول کمکی دیتابیس بازاربان
=============================
توابع کمکی برای بروزرسانی اتمیک دیتابیس.

نکته مهم:
    هر آپدیتر اول داده‌ها را در یک دیتابیس موقت می‌نویسد
    و وقتی کامل شد، آن را با os.replace() جایگزین اصلی می‌کند.
    این کار اتمیک است و کلاینت هیچوقت فایل ناقص نمی‌گیرد.

استفاده:
    from db_helper import atomic_update, update_section
"""
import os
import sqlite3
from datetime import datetime

from db_schema import DB_PATH, DB_DIR, get_db, init_db


def atomic_update(writer_func):
    """
    بروزرسانی دیتابیس به شکل اتمیک (تراکنشی).

    به‌جای جایگزینی کل فایل با os.replace (که می‌توانست نوشتن همزمان
    سایر بخش‌ها مثل VIP را از بین ببرد)، مستقیماً روی دیتابیس اصلی با
    یک تراکنش SQLite نوشته می‌شود. WAL اجازه می‌دهد خواندن و نوشتن
    همزمان انجام شود.
    """
    # اگر دیتابیس اصلی وجود ندارد، اول بساز
    if not os.path.exists(DB_PATH):
        init_db()

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")

    try:
        # اجرای تابع نوشتن + ثبت زمان آخرین بروزرسانی
        writer_func(conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_section(section, writer_func):
    """
    بروزرسانی یک بخش خاص + ثبت زمان آخرین بروزرسانی.
    
    مثال:
        def write_market(conn):
            c = conn.cursor()
            c.execute("DELETE FROM iran_market")
            c.executemany("INSERT INTO iran_market VALUES (?,?,?,?,?,?)", data)
            conn.commit()
        
        update_section("iran_market", write_market)
    """
    def _write(conn):
        # اجرای تابع نوشتن کاربر
        writer_func(conn)
        
        # ثبت زمان آخرین بروزرسانی
        c = conn.cursor()
        now = int(datetime.utcnow().timestamp() * 1000)  # میلی‌ثانیه
        c.execute(
            "INSERT OR REPLACE INTO sync_meta (section, last_sync) VALUES (?, ?)",
            (section, now)
        )
        conn.commit()
    
    atomic_update(_write)


def read_table(table_name):
    """
    خواندن همه ردیف‌های یک جدول.
    
    مثال:
        data = read_table("iran_market")
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute(f"SELECT * FROM {table_name}")
    rows = [dict(row) for row in c.fetchall()]
    conn.close()
    return rows


def read_query(query, params=()):
    """
    اجرای یک query سفارشی.
    
    مثال:
        rows = read_query("SELECT * FROM crypto WHERE rank <= ?", (10,))
    """
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    c = conn.cursor()
    c.execute(query, params)
    rows = [dict(row) for row in c.fetchall()]
    conn.close()
    return rows


def get_last_sync(section):
    """
    دریافت زمان آخرین بروزرسانی یک بخش.
    
    مثال:
        ts = get_last_sync("iran_market")
    """
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT last_sync FROM sync_meta WHERE section = ?", (section,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else 0


def get_db_size():
    """دریافت حجم دیتابیس به بایت"""
    if os.path.exists(DB_PATH):
        return os.path.getsize(DB_PATH)
    return 0


if __name__ == "__main__":
    # تست
    init_db()
    print(f"DB: {DB_PATH}")
    print(f"Size: {get_db_size()} bytes")
    print("Tables:", ["iran_market", "crypto", "crypto_market", "forex", "signals", "smart_analysis", "sync_meta"])
