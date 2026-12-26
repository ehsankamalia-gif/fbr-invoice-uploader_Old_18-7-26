"""Portal wrapper around the desktop professional backup service.

Backups created here use the same encrypted/zip format and folder as the
desktop Backup & Maintenance screen, so either app can restore them.
"""

from __future__ import annotations

import json
import logging
import string
import threading
import time
from datetime import datetime
from pathlib import Path

from app.core.config import settings as app_settings
from app.services.backup_service import backup_service

logger = logging.getLogger(__name__)

ALLOWED_SUFFIXES = {".enc", ".zip", ".sql"}
_job_lock = threading.Lock()
_job = {
    "busy": False,
    "action": "",
    "message": "",
    "error": "",
    "result": None,
    "started_at": "",
    "progress": 0,
    "progress_label": "",
    "source": "",
}


def _safe_name(name):
    raw = Path(str(name or "")).name
    if not raw or raw in {".", ".."}:
        raise ValueError("Backup file name is required.")
    return raw


def default_backup_path():
    return str((backup_service.app_data_dir / "backups").resolve())


def backup_dir():
    path = Path(backup_service.config.local_path)
    path.mkdir(parents=True, exist_ok=True)
    return path.resolve()


def _windows_drives():
    drives = []
    for letter in string.ascii_uppercase:
        root = Path(f"{letter}:\\")
        try:
            if root.exists():
                drives.append(str(root))
        except OSError:
            continue
    return drives


def prepare_location(raw_path):
    backup_path = str(raw_path or "").strip().strip('"')
    if not backup_path:
        raise ValueError("Backup location is required.")
    path = Path(backup_path).expanduser()
    if not path.is_absolute():
        raise ValueError("Enter a full folder path, for example D:\\Backups\\BikeZone.")
    try:
        path.mkdir(parents=True, exist_ok=True)
        resolved = path.resolve()
    except OSError as exc:
        raise ValueError(f"Could not use that backup location: {exc}") from exc
    if not resolved.is_dir():
        raise ValueError("Backup location must be a folder.")
    probe = resolved / ".fbr_backup_write_test"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
    except OSError as exc:
        raise ValueError(f"That folder cannot be written to: {exc}") from exc
    return resolved


def list_folders(raw_path=""):
    drives = _windows_drives()
    requested = str(raw_path or "").strip().strip('"')
    if not requested:
        return {
            "path": "",
            "parent": "",
            "drives": drives,
            "folders": [{"name": drive, "path": drive} for drive in drives],
            "truncated": False,
        }
    path = Path(requested).expanduser()
    if not path.is_absolute():
        raise ValueError("Enter a full folder path.")
    try:
        resolved = path.resolve()
    except OSError as exc:
        raise ValueError(f"Could not open that folder: {exc}") from exc
    if not resolved.exists() or not resolved.is_dir():
        raise ValueError("That folder was not found.")
    folders = []
    truncated = False
    try:
        children = sorted(resolved.iterdir(), key=lambda item: item.name.lower())
    except OSError as exc:
        raise ValueError(f"Could not read that folder: {exc}") from exc
    for child in children:
        try:
            if not child.is_dir():
                continue
        except OSError:
            continue
        folders.append({"name": child.name, "path": str(child)})
        if len(folders) >= 400:
            truncated = True
            break
    parent = "" if resolved.parent == resolved else str(resolved.parent)
    return {
        "path": str(resolved),
        "parent": parent,
        "drives": drives,
        "folders": folders,
        "truncated": truncated,
    }


def resolve_listed_backup(name):
    filename = _safe_name(name)
    suffix = Path(filename).suffix.lower()
    if not filename.startswith("backup_") or suffix not in {".enc", ".zip", ".sql"}:
        raise ValueError("Backup file was not found.")
    path = (backup_dir() / filename).resolve()
    if path.parent != backup_dir() or not path.exists():
        raise ValueError("Backup file was not found.")
    return path


def _job_file():
    return backup_service.app_data_dir / "portal_backup_job.json"


def _persist_job():
    try:
        _job_file().write_text(json.dumps(_job), encoding="utf-8")
    except OSError:
        logger.exception("Could not save backup job status")


def _load_persisted_job():
    path = _job_file()
    if not path.exists():
        return
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if isinstance(saved, dict):
        _job.update({
            "busy": bool(saved.get("busy")),
            "action": saved.get("action") or "",
            "message": saved.get("message") or "",
            "error": saved.get("error") or "",
            "result": saved.get("result"),
            "started_at": saved.get("started_at") or "",
            "progress": int(saved.get("progress") or 0),
            "progress_label": saved.get("progress_label") or "",
            "source": saved.get("source") or "",
        })
        # A process restart cannot resume a background restore.
        if _job["busy"]:
            _job.update({
                "busy": False,
                "error": "The portal restarted while a backup or restore was running. Check the backup history and try again if needed.",
                "message": "",
                "progress": 0,
                "progress_label": "",
            })


_load_persisted_job()


def reset_db_connections():
    try:
        from django.db import connections
        connections.close_all()
    except Exception:
        logger.exception("Could not reset database connections after restore")


def job_status():
    with _job_lock:
        return dict(_job)


def _set_job(**kwargs):
    with _job_lock:
        _job.update(kwargs)
        snapshot = dict(_job)
    try:
        _job_file().write_text(json.dumps(snapshot), encoding="utf-8")
    except OSError:
        logger.exception("Could not save backup job status")


def _set_progress(percent, label):
    try:
        value = max(0, min(100, int(percent)))
    except (TypeError, ValueError):
        value = 0
    text = str(label or "")
    with _job_lock:
        if _job.get("progress") == value and _job.get("progress_label") == text:
            return
        _job["progress"] = value
        _job["progress_label"] = text
        snapshot = dict(_job)
    try:
        _job_file().write_text(json.dumps(snapshot), encoding="utf-8")
    except OSError:
        logger.exception("Could not save backup progress")


def overview():
    if backup_service.config.enabled:
        backup_service.start_scheduler()
    config = backup_service.get_config()
    keys = backup_service.get_encryption_status()
    backups = []
    for item in backup_service.list_backups():
        backups.append({
            "name": item.get("name"),
            "size_mb": item.get("size_mb") or 0,
            "date": item.get("date") or "",
        })
    return {
        "config": config,
        "encryption": {
            "encrypt": bool(keys.get("encrypt")),
            "active_key_id": keys.get("active_key_id") or "",
            "key_count": keys.get("key_count") or 0,
        },
        "backups": backups,
        "job": job_status(),
        "database": "mysql" if "mysql" in (app_settings.DB_URL or "") else "sqlite",
        "default_path": default_backup_path(),
        "current_path": str(backup_dir()),
    }


def save_config(payload):
    path = prepare_location(payload.get("backup_path"))

    interval = str(payload.get("interval") or "daily").strip().lower()
    if interval not in {"hourly", "daily", "weekly", "monthly"}:
        raise ValueError("Interval must be hourly, daily, weekly, or monthly.")
    backup_time = str(payload.get("backup_time") or "00:00").strip()
    try:
        datetime.strptime(backup_time, "%H:%M")
    except ValueError as exc:
        raise ValueError("Backup time must use HH:MM.") from exc
    try:
        retention = int(payload.get("retention_days") or 30)
    except (TypeError, ValueError) as exc:
        raise ValueError("Retention days must be a number.") from exc
    retention = max(1, min(365, retention))

    backup_service.update_config(
        backup_path=str(path),
        auto_backup=bool(payload.get("auto_backup")),
        interval=interval,
        backup_time=backup_time,
        retention_days=retention,
        encrypt=bool(payload.get("encrypt", True)),
    )
    return overview()


def _run_job(action, worker, source=""):
    with _job_lock:
        if _job["busy"]:
            raise ValueError("Another backup or restore is already running.")
        _job.update({
            "busy": True,
            "action": action,
            "message": "Working...",
            "error": "",
            "result": None,
            "started_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "progress": 1,
            "progress_label": "Starting...",
            "source": source,
        })
        _persist_job()

    def run():
        try:
            result = worker()
            if result.get("success"):
                _set_job(
                    busy=False,
                    message=result.get("message") or "Done.",
                    error="",
                    result=result,
                    progress=100,
                    progress_label="Done",
                )
            else:
                _set_job(
                    busy=False,
                    message="",
                    error=result.get("message") or result.get("error") or "Operation failed.",
                    result=result,
                    progress=0,
                    progress_label="",
                )
        except Exception as exc:
            logger.exception("Portal backup job failed")
            _set_job(
                busy=False,
                message="",
                error=str(exc),
                result={"success": False, "message": str(exc)},
                progress=0,
                progress_label="",
            )

    threading.Thread(target=run, daemon=True).start()
    return job_status()


def start_backup(output_format):
    fmt = (output_format or "enc").strip().lower()
    if fmt not in {"enc", "zip", "sql"}:
        raise ValueError("Choose Encrypted (.enc), Unencrypted (.zip), or SQL (.sql).")
    if fmt == "sql" and "mysql" not in (app_settings.DB_URL or ""):
        raise ValueError("SQL backup is available only for the MySQL database.")

    def worker():
        return backup_service.create_backup(is_manual=True, output_format=fmt)

    return _run_job("backup", worker)


def _verify_restored_database():
    reset_db_connections()
    if "mysql" not in (app_settings.DB_URL or ""):
        return
    from django.db import connection
    with connection.cursor() as cursor:
        cursor.execute("SHOW TABLES")
        tables = [row[0] for row in cursor.fetchall()]
    if not tables:
        raise ValueError("Restore finished, but the database has no tables.")
    if "auth_user" not in tables:
        raise ValueError("Restore finished, but portal login tables were not restored.")


def _restore_progress(fraction, label):
    _set_progress(45 + int(50 * float(fraction)), label or "Restoring database...")


def _restore_path(path: Path):
    suffix = path.suffix.lower()
    reset_db_connections()
    try:
        if suffix == ".sql":
            if "mysql" not in (app_settings.DB_URL or ""):
                return {"success": False, "message": "SQL restore is available only for the MySQL database."}
            _set_progress(45, "Restoring database...")
            backup_service._restore_mysql(
                path,
                lambda fraction: _set_progress(45 + int(50 * float(fraction)), "Restoring database..."),
            )
            result = {"success": True, "message": "Restore successful."}
        else:
            result = backup_service.restore_backup(str(path), progress_callback=_restore_progress)
        if result.get("success"):
            _set_progress(98, "Checking restored data...")
            _verify_restored_database()
        return result
    finally:
        reset_db_connections()
        if path.name.startswith("restore_upload_"):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass


def start_restore(name=None, uploaded_file=None):
    source = "listed"
    if uploaded_file is not None:
        filename = _safe_name(uploaded_file.name)
        suffix = Path(filename).suffix.lower()
        if suffix not in ALLOWED_SUFFIXES:
            raise ValueError("Upload a .enc, .zip, or .sql backup file.")
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = backup_dir() / f"restore_upload_{stamp}{suffix}"
        with dest.open("wb") as handle:
            for chunk in uploaded_file.chunks():
                handle.write(chunk)
        target = dest
        source = "upload"
    else:
        target = resolve_listed_backup(name)

    def worker():
        _set_progress(8, "Creating a safety backup...")
        safety = backup_service.create_backup(is_manual=True, output_format="enc")
        if not safety.get("success"):
            return {
                "success": False,
                "message": "Restore cancelled because a safety backup of the current data could not be created. "
                + (safety.get("message") or ""),
            }
        _set_progress(42, "Safety backup saved. Starting restore...")
        result = _restore_path(target)
        reset_db_connections()
        if result.get("success"):
            result["message"] = (
                (result.get("message") or "Restore successful.")
                + f" A safety backup was saved first: {Path(safety.get('path') or '').name}."
                + " If the portal asks you to log in again, sign in and reopen Professional Backup."
            )
        return result

    return _run_job("restore", worker, source=source)


def delete_backup(name):
    path = resolve_listed_backup(name)
    if not backup_service.delete_backup(str(path)):
        raise ValueError("Could not delete that backup.")
    manifest = path.with_suffix(path.suffix + ".manifest.json")
    if manifest.exists():
        try:
            manifest.unlink()
        except OSError:
            pass
    return overview()


def download_path(name):
    return resolve_listed_backup(name)


def export_keys(passphrase, confirm):
    passphrase = (passphrase or "").strip()
    confirm = (confirm or "").strip()
    if not passphrase:
        raise ValueError("Set a passphrase to encrypt this key bundle.")
    if passphrase != confirm:
        raise ValueError("Passphrases do not match.")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = backup_dir() / f"fbr_backup_keys_{stamp}.fbrkeys"
    result = backup_service.export_encryption_keys(str(dest), passphrase)
    if not result.get("success"):
        raise ValueError(result.get("message") or "Export failed.")
    return dest


def import_keys(uploaded_file, passphrase):
    passphrase = (passphrase or "").strip()
    if not passphrase:
        raise ValueError("Enter the passphrase for this key bundle.")
    if uploaded_file is None:
        raise ValueError("Choose a key bundle file.")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = backup_dir() / f"import_keys_{stamp}.fbrkeys"
    with dest.open("wb") as handle:
        for chunk in uploaded_file.chunks():
            handle.write(chunk)
    try:
        result = backup_service.import_encryption_keys(str(dest), passphrase)
    finally:
        try:
            dest.unlink(missing_ok=True)
        except OSError:
            pass
    if not result.get("success"):
        raise ValueError(result.get("message") or "Import failed.")
    return overview()


def start_scheduler_if_enabled():
    try:
        if backup_service.config.enabled:
            backup_service.start_scheduler()
    except Exception:
        logger.exception("Could not start the portal backup scheduler")


def wait_for_job(timeout=180):
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = job_status()
        if not status.get("busy"):
            return status
        time.sleep(0.5)
    return job_status()
