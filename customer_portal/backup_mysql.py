"""Dump MySQL (or copy SQLite) before a live code update. Never overwrites the live DB."""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

PORTAL_DIR = Path(__file__).resolve().parent
REPO_DIR = PORTAL_DIR.parent
BACKUP_DIR = PORTAL_DIR / "mysql_backups"
KEEP = 14


def _load_env() -> None:
    load_dotenv(PORTAL_DIR / ".env")
    load_dotenv(REPO_DIR / ".env")


def _find_mysqldump():
    which = shutil.which("mysqldump")
    if which:
        return which
    for drive in ("C:", "D:", "E:", "F:", "G:", "H:"):
        mysql_root = Path(f"{drive}/laragon/bin/mysql")
        if not mysql_root.exists():
            mysql_root = Path(f"{drive}/xampp/mysql/bin")
            tool = mysql_root / "mysqldump.exe"
            if tool.exists():
                return str(tool)
            continue
        versions = sorted(mysql_root.glob("mysql-*"), reverse=True)
        for version in versions:
            tool = version / "bin" / "mysqldump.exe"
            if tool.exists():
                return str(tool)
    return None


def _prune(backup_dir: Path) -> None:
    files = sorted(backup_dir.glob("*.sql"), key=lambda p: p.stat().st_mtime, reverse=True)
    files += sorted(backup_dir.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[KEEP:]:
        try:
            old.unlink()
        except OSError:
            pass


def _backup_sqlite() -> Path:
    src = REPO_DIR / "fbr_invoices.db"
    if not src.exists():
        src = REPO_DIR / "fbr_invoice_uploader.db"
    if not src.exists():
        raise SystemExit("No MySQL settings and no SQLite database file found. Backup skipped? Aborting.")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = BACKUP_DIR / f"sqlite_{stamp}.db"
    shutil.copy2(src, dest)
    return dest


def _backup_mysql() -> Path:
    host = os.getenv("DB_SERVER", "localhost").strip() or "localhost"
    port = os.getenv("DB_PORT", "3306").strip() or "3306"
    user = os.getenv("DB_USER", "root").strip() or "root"
    password = os.getenv("DB_PASSWORD", "")
    name = os.getenv("DB_NAME", "fbr_invoice_uploader").strip() or "fbr_invoice_uploader"

    dump = _find_mysqldump()
    if not dump:
        raise SystemExit(
            "mysqldump not found. Install Laragon/XAMPP MySQL or add mysqldump to PATH, then try again."
        )

    try:
        socket.create_connection((host, int(port)), 5).close()
    except OSError as exc:
        raise SystemExit(f"Cannot reach MySQL at {host}:{port}. Start MySQL, then try again. ({exc})") from exc

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = BACKUP_DIR / f"{name}_{stamp}.sql"
    cmd = [
        dump,
        "-h",
        host,
        "-P",
        str(port),
        "-u",
        user,
        "--skip-add-locks",
        "--single-transaction",
        "--routines",
        "--databases",
        name,
    ]
    env = os.environ.copy()
    if password:
        env["MYSQL_PWD"] = password
    with dest.open("wb") as out:
        result = subprocess.run(cmd, stdout=out, stderr=subprocess.PIPE, env=env, timeout=600)
    if result.returncode != 0:
        dest.unlink(missing_ok=True)
        err = (result.stderr or b"").decode("utf-8", errors="replace").strip()
        raise SystemExit(f"mysqldump failed: {err or result.returncode}")
    if dest.stat().st_size < 64:
        dest.unlink(missing_ok=True)
        raise SystemExit("mysqldump wrote an empty file. Backup aborted.")
    return dest


def main() -> int:
    _load_env()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if os.getenv("DB_SERVER", "").strip():
        path = _backup_mysql()
    else:
        path = _backup_sqlite()
    _prune(BACKUP_DIR)
    print(f"Backup saved: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
