"""Inventory import from the Atlas Honda dealer portal.

Uses the same HondaScraper and browser session as the desktop
Import Inventory from Web dialog.
"""

from __future__ import annotations

import threading
import time
from urllib.parse import urlparse

from django.db import transaction

from app.utils.url_manager import UrlManager

from .db_utils import refresh_pk_after_insert
from .invoice_service import _pk_now_literal
from .models import Motorcycle, ProductModel

DEFAULT_URL = "https://dealers.ahlportal.com"
LEGACY_URL = "https://portal.atlashonda.com.pk"

_lock = threading.RLock()
_scraper = None
_state = {
    "phase": "idle",
    "busy": False,
    "browser_ready": False,
    "message": "",
    "error": "",
    "items": [],
}


def _browser_ready():
    scraper = _scraper
    return bool(scraper and scraper.capture_service.is_running)


def _get_scraper():
    global _scraper
    if _scraper is None:
        try:
            from app.services.scraper_service import HondaScraper
        except ImportError as exc:
            raise RuntimeError(
                "Playwright is not installed on this Office PC, so the dealer browser cannot start. "
                "In customer_portal run: venv\\Scripts\\python.exe -m pip install playwright "
                "&& venv\\Scripts\\python.exe -m playwright install chromium"
            ) from exc
        _scraper = HondaScraper()
    return _scraper


def _saved_url():
    saved = UrlManager().get_default_url()
    if saved == LEGACY_URL:
        saved = DEFAULT_URL
    return saved or DEFAULT_URL


def _saved_credentials():
    import app.core.config

    app.core.config.reload_settings()
    settings = app.core.config.settings
    return settings.HONDA_PORTAL_USERNAME or "", settings.HONDA_PORTAL_PASSWORD or ""


def _clean_url(url):
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Enter a valid portal URL.")
    return url


def _snapshot():
    with _lock:
        items = list(_state["items"])
        return {
            "phase": _state["phase"],
            "busy": _state["busy"],
            "browser_ready": _browser_ready() or _state["browser_ready"],
            "message": _state["message"],
            "error": _state["error"],
            "items": items,
            "item_count": len(items),
        }


def defaults():
    username, password = _saved_credentials()
    payload = _snapshot()
    payload.update({
        "url": _saved_url(),
        "username": username,
        "password": password,
        "year": 2025,
        "cost_price": 0,
        "sale_price": 0,
        "scrape_all_pages": True,
    })
    return payload


def save_url(url):
    url = _clean_url(url)
    if not UrlManager().save_default_url(url):
        raise ValueError("Portal URL could not be saved.")
    return {"url": url, "message": "Portal URL saved."}


def save_credentials(username, password):
    username = (username or "").strip()
    password = password or ""
    try:
        from app.services.settings_service import settings_service
        settings_service.save_honda_credentials(username, password)
    except Exception as exc:
        raise RuntimeError(f"Credentials could not be saved: {exc}") from exc
    return {"message": "Credentials saved."}


def _set(**fields):
    with _lock:
        _state.update(fields)


def start_login(url, username, password):
    url = _clean_url(url)
    username = (username or "").strip()
    password = password or ""
    with _lock:
        if _state["busy"]:
            raise ValueError("A scrape session is already running.")
        _state.update({
            "phase": "launching",
            "busy": True,
            "browser_ready": False,
            "message": "Launching browser...",
            "error": "",
        })

    def worker():
        try:
            scraper = _get_scraper()
            capture = scraper.capture_service
            if not capture.is_running:
                capture.start_capture_session(url)
            deadline = time.time() + 60
            while time.time() < deadline:
                if capture.page is not None:
                    break
                thread = capture.thread
                if thread and not thread.is_alive() and capture.page is None:
                    raise RuntimeError(
                        "The dealer browser closed before it finished opening. "
                        "Install Chrome or Playwright Chromium on this Office PC and try again."
                    )
                time.sleep(0.25)
            else:
                raise RuntimeError("The dealer browser is taking too long to open.")
            scraper.login(url, username=username, password=password)
            _set(
                phase="ready",
                busy=False,
                browser_ready=True,
                message="Browser ready. Log in if needed, open the stock page, then scrape.",
                error="",
            )
        except Exception as exc:
            _set(
                phase="error",
                busy=False,
                browser_ready=_browser_ready(),
                message="",
                error=str(exc) or "Browser launch failed.",
            )

    threading.Thread(target=worker, daemon=True).start()
    return _snapshot()


def start_scrape(scrape_all_pages=True):
    with _lock:
        if _state["busy"]:
            raise ValueError("A scrape session is already running.")
        if not _browser_ready():
            raise ValueError("Launch the browser and open the stock page first.")
        _state.update({
            "phase": "scraping",
            "busy": True,
            "message": "Scraping...",
            "error": "",
        })

    def worker():
        try:
            scraper = _get_scraper()

            def on_status(message):
                _set(message=message)

            if scrape_all_pages:
                new_data = scraper.scrape_all_pages(max_pages=1000, status_callback=on_status)
            else:
                new_data = scraper.scrape_current_page()

            with _lock:
                existing = {
                    (item.get("chassis_number"), item.get("engine_number"))
                    for item in _state["items"]
                }
                added = 0
                for item in new_data or []:
                    signature = (item.get("chassis_number"), item.get("engine_number"))
                    if signature in existing:
                        continue
                    _state["items"].append(item)
                    existing.add(signature)
                    added += 1
                count = len(_state["items"])
                if count:
                    message = f"Total items: {count} (added: {added})"
                else:
                    message = "No data found. Ensure the table is visible in the browser."
                _state.update({
                    "phase": "scraped",
                    "busy": False,
                    "browser_ready": True,
                    "message": message,
                    "error": "",
                })
        except Exception as exc:
            _set(
                phase="error",
                busy=False,
                browser_ready=_browser_ready(),
                message="",
                error=str(exc) or "Scraping failed.",
            )

    threading.Thread(target=worker, daemon=True).start()
    return _snapshot()


def status():
    return _snapshot()


def _import_row(item, reason=None):
    row = {
        "purchase_order": (item.get("purchase_order") or "").strip() or None,
        "model_code": (item.get("model_code") or "").strip() or None,
        "color_code": (item.get("color_code") or "").strip().upper() or None,
        "engine_number": (item.get("engine_number") or "").strip().upper() or None,
        "chassis_number": (item.get("chassis_number") or "").strip().upper() or None,
    }
    if reason:
        row["reason"] = reason
    return row


def import_items(year, cost_price, sale_price):
    try:
        year = int(year)
        cost_price = float(cost_price)
        sale_price = float(sale_price)
    except (TypeError, ValueError):
        raise ValueError("Enter valid numeric values for year and price.")

    with _lock:
        if _state["busy"]:
            raise ValueError("Wait for scraping to finish before importing.")
        items = list(_state["items"])
    if not items:
        raise ValueError("Scrape inventory before importing.")

    chassis_list = [
        (item.get("chassis_number") or "").strip().upper()
        for item in items
        if (item.get("chassis_number") or "").strip()
    ]
    engine_list = [
        (item.get("engine_number") or "").strip().upper()
        for item in items
        if (item.get("engine_number") or "").strip()
    ]
    existing_chassis = set(
        Motorcycle.objects.filter(chassis_number__in=chassis_list).values_list("chassis_number", flat=True)
    )
    existing_engines = set(
        Motorcycle.objects.filter(engine_number__in=engine_list).values_list("engine_number", flat=True)
    )

    imported_items = []
    skipped_items = []
    seen_chassis = set()
    seen_engines = set()

    with transaction.atomic():
        for item in items:
            chassis = (item.get("chassis_number") or "").strip().upper()
            engine = (item.get("engine_number") or "").strip().upper()
            if not chassis or not engine:
                skipped_items.append(_import_row(item, "Missing chassis or engine number"))
                continue
            if chassis in existing_chassis or chassis in seen_chassis:
                skipped_items.append(_import_row(item, "Chassis already in inventory"))
                continue
            if engine in existing_engines or engine in seen_engines:
                skipped_items.append(_import_row(item, "Engine already in inventory"))
                continue

            model_name = (item.get("model_code") or "").strip() or "UNKNOWN"
            product_model = ProductModel.objects.filter(model_name=model_name).first()
            if not product_model:
                product_model = ProductModel(
                    model_name=model_name,
                    make="Honda",
                    engine_capacity="70cc" if "70" in model_name else "125cc",
                )
                product_model.save()
                refresh_pk_after_insert(product_model)

            bike = Motorcycle(
                product_model=product_model,
                year=year,
                chassis_number=chassis,
                engine_number=engine,
                color=(item.get("color_code") or "").strip().upper() or None,
                cost_price=cost_price,
                sale_price=sale_price,
                status=Motorcycle.IN_STOCK,
                purchase_date=_pk_now_literal(),
            )
            bike.save()
            refresh_pk_after_insert(bike)

            imported_items.append(_import_row(item))
            seen_chassis.add(chassis)
            seen_engines.add(engine)
            existing_chassis.add(chassis)
            existing_engines.add(engine)

    imported = len(imported_items)
    skipped = len(skipped_items)
    already = sum(
        1 for row in skipped_items
        if row.get("reason", "").startswith(("Chassis already", "Engine already"))
    )
    incomplete = skipped - already
    if imported and skipped:
        message = (
            f"Import complete. {imported} motorcycle(s) added to inventory. "
            f"{skipped} record(s) were not imported."
        )
    elif imported:
        message = f"Import complete. {imported} motorcycle(s) added to inventory."
    else:
        message = "No motorcycles were imported. Every scraped chassis is already in inventory or incomplete."

    return {
        "imported": imported,
        "skipped": skipped,
        "already_in_inventory": already,
        "incomplete": incomplete,
        "message": message,
        "imported_items": imported_items,
        "skipped_items": skipped_items,
    }
