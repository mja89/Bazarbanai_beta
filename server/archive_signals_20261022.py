import json
import os
import sqlite3
import time

DB = os.environ.get("BAZARBAN_DB", "/opt/bazarbanai/data/bazarban.db")
BACKUP_DIR = os.environ.get("BAZARBAN_BACKUP_DIR", "/opt/bazarbanai/backup")
BACKUP_FILE = os.path.join(BACKUP_DIR, "bazarban-pre-signal-reset-20261022.db")
MANIFEST_FILE = os.path.join(BACKUP_DIR, "archive_manifest_20261022.json")
MARKETS = ["crypto_futures", "crypto_spot", "forex", "tehran"]
RECENT_ID = "recent_changes_20261022"
PREV_ID = "setup_previous_20261020"
NOW = int(time.time())


def q(name):
    return '"' + name.replace('"', '""') + '"'


def count(conn, table, where="", args=()):
    return conn.execute("SELECT COUNT(*) FROM %s %s" % (q(table), where), args).fetchone()[0]


def table_exists(conn, name):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def main():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    if os.path.exists(BACKUP_FILE):
        raise SystemExit("backup already exists: " + BACKUP_FILE)

    src = sqlite3.connect(DB)
    src.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    dst = sqlite3.connect(BACKUP_FILE)
    try:
        src.backup(dst)
    finally:
        dst.close()

    conn = sqlite3.connect(DB)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS archive_manifest (
               archive_id TEXT PRIMARY KEY,
               label TEXT NOT NULL,
               note TEXT,
               created_at INTEGER NOT NULL,
               tables_json TEXT NOT NULL,
               counts_json TEXT NOT NULL
           )"""
    )
    if conn.execute(
        "SELECT 1 FROM archive_manifest WHERE archive_id=?", (RECENT_ID,)
    ).fetchone():
        raise SystemExit("recent archive already recorded: " + RECENT_ID)

    prev_tables = [
        "signal_archive_crypto_futures",
        "signal_archive_crypto_spot",
        "signal_archive_forex",
        "signal_archive_tehran",
        "journal_archive_crypto_futures",
        "journal_archive_crypto_spot",
        "journal_archive_forex",
        "journal_archive_tehran",
        "daily_digest_archive",
    ]
    prev_counts = {}
    prev_archived = None
    for t in prev_tables:
        if not table_exists(conn, t):
            prev_counts[t] = None
            continue
        prev_counts[t] = count(conn, t)
        if "archived_at" in [r[1] for r in conn.execute("PRAGMA table_info(%s)" % q(t))]:
            row = conn.execute("SELECT MIN(archived_at) FROM %s" % q(t)).fetchone()
            if row and row[0]:
                prev_archived = row[0] if prev_archived is None else min(prev_archived, row[0])
    prev_manifest = {
        "archive_id": PREV_ID,
        "label": "آرشیو ستاپ قبلی — ۲۰۲۶-۱۰-۲۰",
        "note": "آرشیو موجود در جدول‌های *_archive_*؛ مربوط به ستاپ/دورهٔ قبل از تغییرات اخیر. دست‌نخورده باقی می‌ماند.",
        "created_at": prev_archived or NOW,
        "tables": prev_tables,
        "counts": prev_counts,
    }
    conn.execute(
        "INSERT OR REPLACE INTO archive_manifest(archive_id,label,note,created_at,tables_json,counts_json) VALUES (?,?,?,?,?,?)",
        (PREV_ID, prev_manifest["label"], prev_manifest["note"], prev_manifest["created_at"],
         json.dumps(prev_tables, ensure_ascii=False), json.dumps(prev_counts, ensure_ascii=False)),
    )

    new_tables = []
    new_counts = {}
    live_before = {
        "signal": count(conn, "signal"),
        "analysis_journal": count(conn, "analysis_journal"),
        "daily_digest": count(conn, "daily_digest"),
        "signal_gate_log": count(conn, "signal_gate_log"),
    }
    live_by_market = {}
    for market in MARKETS:
        live_by_market[market] = {
            "signal": count(conn, "signal", "WHERE market=?", (market,)),
            "analysis_journal": count(conn, "analysis_journal", "WHERE market=?", (market,)),
        }

    for market in MARKETS:
        stim = "signal_archive_%s_%s" % (RECENT_ID, market)
        jtim = "journal_archive_%s_%s" % (RECENT_ID, market)
        for tim in (stim, jtim):
            if table_exists(conn, tim):
                raise SystemExit("table already exists: " + tim)
        conn.execute(
            "CREATE TABLE %s AS SELECT *, ? AS archived_at FROM signal WHERE market=?"
            % q(stim), (NOW, market)
        )
        conn.execute(
            "CREATE TABLE %s AS SELECT *, ? AS archived_at FROM analysis_journal WHERE market=?"
            % q(jtim), (NOW, market)
        )
        new_tables.extend([stim, jtim])
        new_counts[stim] = count(conn, stim)
        new_counts[jtim] = count(conn, jtim)

    digest_table = "daily_digest_archive_" + RECENT_ID
    gate_table = "signal_gate_log_archive_" + RECENT_ID
    for tim in (digest_table, gate_table):
        if table_exists(conn, tim):
            raise SystemExit("table already exists: " + tim)
    conn.execute(
        "CREATE TABLE %s AS SELECT *, ? AS archived_at FROM daily_digest" % q(digest_table), (NOW,)
    )
    conn.execute(
        "CREATE TABLE %s AS SELECT *, ? AS archived_at FROM signal_gate_log" % q(gate_table), (NOW,)
    )
    new_tables.extend([digest_table, gate_table])
    new_counts[digest_table] = count(conn, digest_table)
    new_counts[gate_table] = count(conn, gate_table)

    conn.execute("DELETE FROM signal")
    conn.execute("DELETE FROM analysis_journal")
    conn.execute("DELETE FROM daily_digest")
    conn.execute("DELETE FROM signal_gate_log")

    new_note = (
        "آرشیو تغییرات اخیر — ۲۰۲۶-۱۰-۲۲؛ قبل از توقف سیگنال غیرفیوچرز و پاک‌سازی "
        "signal / analysis_journal / daily_digest / signal_gate_log"
    )
    conn.execute(
        "INSERT INTO archive_manifest(archive_id,label,note,created_at,tables_json,counts_json) VALUES (?,?,?,?,?,?)",
        (RECENT_ID, "آرشیو تغییرات اخیر — ۲۰۲۶-۱۰-۲۲", new_note, NOW,
         json.dumps(new_tables, ensure_ascii=False), json.dumps(new_counts, ensure_ascii=False)),
    )
    conn.commit()

    live_after = {
        "signal": count(conn, "signal"),
        "analysis_journal": count(conn, "analysis_journal"),
        "daily_digest": count(conn, "daily_digest"),
        "signal_gate_log": count(conn, "signal_gate_log"),
    }
    manifest = {
        "generated_at": NOW,
        "db": DB,
        "backup": BACKUP_FILE,
        "previous_archive": prev_manifest,
        "recent_archive": {
            "archive_id": RECENT_ID,
            "label": "آرشیو تغییرات اخیر — ۲۰۲۶-۱۰-۲۲",
            "note": new_note,
            "created_at": NOW,
            "tables": new_tables,
            "counts": new_counts,
            "live_before": live_before,
            "live_by_market_before": live_by_market,
            "live_after": live_after,
        },
    }
    with open(MANIFEST_FILE, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    conn.close()
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
