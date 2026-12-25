"""Portal SMS and WhatsApp operations on the desktop app's shared tables.

Sending reuses the desktop gateway clients. Campaign state is stored with
Django ORM so the portal never writes through SQLAlchemy's process-local
session. Background workers are process-local; starting a campaign from
this portal runs the same delay, retry, and channel rules as the desktop.
"""

from __future__ import annotations

import base64
import logging
import socket
import tempfile
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from io import BytesIO
from pathlib import Path

import requests
from django.db import close_old_connections, transaction
from openpyxl import Workbook

from app.services.excel_processing_service import ExcelProcessingService
from app.services.excel_service import parse_recipients
from app.services.evolution_api_client import EvolutionAPIClient
from app.services.sms_service import sms_service

from .db_utils import refresh_pk_after_insert
from .invoice_service import _pk_now_literal
from .models import AuditLog, SMSCampaign, SMSConfiguration, SMSQueue

logger = logging.getLogger(__name__)

UPLOAD_TTL_SECONDS = 30 * 60
SMS_TEMPLATE_HEADERS = ["phone", "name", "reg_no", "custom_field_1", "custom_field_2"]
SMS_TEMPLATE_ROWS = [
    ["03001234567", "John Doe", "ABC-123", "Value1", "ValueA"],
    ["03219876543", "Jane Smith", "XYZ-789", "Value2", "ValueB"],
]

CONFIG_FIELDS = [
    "is_enabled", "gateway_type", "gateway_ip", "gateway_port", "use_https",
    "api_url", "cloud_username", "cloud_password", "gateway_username",
    "gateway_password", "api_key", "delay_seconds", "owner_phone_number",
    "invoice_template", "booking_template", "spare_ledger_credit_template",
    "spare_ledger_debit_template", "credit_sale_template", "credit_payment_template",
    "finance_sale_template", "finance_installment_template",
    "invoice_sms_enabled", "booking_sms_enabled", "spare_credit_sms_enabled",
    "spare_debit_sms_enabled", "credit_sale_payment_sms_enabled",
    "finance_sale_installment_sms_enabled",
]
BOOL_FIELDS = {
    "is_enabled", "use_https", "invoice_sms_enabled", "booking_sms_enabled",
    "spare_credit_sms_enabled", "spare_debit_sms_enabled",
    "credit_sale_payment_sms_enabled", "finance_sale_installment_sms_enabled",
}

_excel = ExcelProcessingService()
_uploads = {}
_uploads_lock = threading.Lock()
_sms_workers = {}
_sms_lock = threading.Lock()
_wa_client = EvolutionAPIClient()
_wa_worker = None
_wa_lock = threading.Lock()
_wa_stop = threading.Event()


def _now():
    return _pk_now_literal()


def _utc_naive():
    return datetime.utcnow()


def _fmt_dt(value):
    if not value:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M")
    return str(value)


def _audit(action, resource_id, details=None, user_id=None):
    try:
        row = AuditLog(
            user_id=user_id,
            action=action,
            resource_type="CAMPAIGN",
            resource_id=resource_id,
            details=details or {},
            created_at=_now(),
        )
        row.save()
        refresh_pk_after_insert(row)
    except Exception:
        logger.exception("Could not write communication audit log")


def get_sms_config():
    config = SMSConfiguration.objects.order_by("id").first()
    if config:
        return config
    config = SMSConfiguration(
        is_enabled=False,
        gateway_type="WIFI",
        gateway_port="8080",
        delay_seconds=5,
        invoice_sms_enabled=True,
        booking_sms_enabled=True,
        spare_credit_sms_enabled=True,
        spare_debit_sms_enabled=True,
        credit_sale_payment_sms_enabled=True,
        finance_sale_installment_sms_enabled=True,
        updated_at=_now(),
    )
    config.save()
    refresh_pk_after_insert(config)
    return config


def serialize_sms_config(config=None):
    config = config or get_sms_config()
    data = {field: getattr(config, field) for field in CONFIG_FIELDS}
    for field in BOOL_FIELDS:
        data[field] = bool(data.get(field))
    data["delay_seconds"] = int(data.get("delay_seconds") or 5)
    data["gateway_type"] = data.get("gateway_type") or "WIFI"
    data["gateway_port"] = data.get("gateway_port") or "8080"
    for field in CONFIG_FIELDS:
        if field not in BOOL_FIELDS and field != "delay_seconds" and data.get(field) is None:
            data[field] = ""
    data["updated_at"] = _fmt_dt(config.updated_at)
    return data


def save_sms_config(payload):
    config = get_sms_config()
    gateway_type = str(payload.get("gateway_type") or "WIFI").upper()
    if gateway_type not in ("WIFI", "CLOUD"):
        raise ValueError("Gateway type must be WIFI or CLOUD.")
    try:
        delay = int(payload.get("delay_seconds") or 5)
    except (TypeError, ValueError) as exc:
        raise ValueError("Bulk delay must be a number of seconds.") from exc
    delay = max(1, min(120, delay))

    for field in CONFIG_FIELDS:
        if field not in payload and field != "delay_seconds":
            continue
        if field in BOOL_FIELDS:
            setattr(config, field, bool(payload.get(field)))
        elif field == "delay_seconds":
            config.delay_seconds = delay
        elif field == "gateway_type":
            config.gateway_type = gateway_type
        else:
            value = payload.get(field)
            setattr(config, field, "" if value is None else str(value).strip())
    config.delay_seconds = delay
    config.gateway_type = gateway_type
    config.updated_at = _now()
    config.save()
    return serialize_sms_config(config)


def _gateway_values(payload=None):
    saved = serialize_sms_config()
    data = dict(saved)
    if payload:
        for field in CONFIG_FIELDS:
            if field in payload:
                data[field] = payload.get(field)
    return data


def test_sms_connection(payload=None):
    data = _gateway_values(payload)
    gateway_type = str(data.get("gateway_type") or "WIFI").upper()
    if gateway_type == "WIFI":
        return _test_wifi_connection(data)
    return _test_cloud_connection(data)


def _test_wifi_connection(data):
    ip = str(data.get("gateway_ip") or "").strip()
    port = str(data.get("gateway_port") or "").strip()
    user = str(data.get("gateway_username") or "").strip()
    pwd = str(data.get("gateway_password") or "").strip()
    use_https = bool(data.get("use_https"))
    if not ip or not port:
        return False, "Please enter Phone IP and Port."
    try:
        is_public = "." in ip and not ip.startswith(("192.", "10.", "172.16."))
        sock_timeout = 5.0 if is_public else 3.0
        protocol = "https" if use_https else "http"
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(sock_timeout)
        result = sock.connect_ex((ip, int(port)))
        sock.close()
        if result != 0:
            if is_public:
                msg = (
                    f"The Public IP {ip} is unreachable on port {port}. "
                    "Check port forwarding and that the SMS Gateway app is running."
                )
            else:
                msg = (
                    f"The Local IP {ip} is unreachable on port {port}. "
                    "Keep the phone and this computer on the same WiFi, with the gateway app open."
                )
            return False, msg

        endpoints = ["/message", "/sms", "/send", "/"]
        found = []
        auth_variants = [({}, {})]
        if user and pwd:
            auth_str = base64.b64encode(f"{user}:{pwd}".encode()).decode()
            auth_variants.append(({"Authorization": f"Basic {auth_str}"}, {}))
        protocols_to_try = [protocol, "http" if protocol == "https" else "https"]
        for proto in protocols_to_try:
            for path in endpoints:
                url = f"{proto}://{ip}:{port}{path}"
                path_found = False
                for headers, params in auth_variants:
                    try:
                        req_timeout = 4 if is_public else 2
                        response = requests.post(url, headers=headers, params=params, timeout=req_timeout)
                        if response.status_code in [200, 201, 202, 401, 403]:
                            found.append(f"{path} ({proto.upper()}, Status {response.status_code})")
                            path_found = True
                            break
                    except Exception:
                        continue
                if not path_found:
                    try:
                        req_timeout = 4 if is_public else 2
                        response = requests.get(url, timeout=req_timeout)
                        if response.status_code in [200, 401, 403, 405]:
                            found.append(f"{path} ({proto.upper()}, Status {response.status_code})")
                    except Exception:
                        continue
            if found:
                break
        if found:
            return True, f"Found active endpoints at {ip}:{port}: " + "; ".join(found)
        return False, f"Could not find any active SMS service at {ip}:{port} via HTTP or HTTPS."
    except Exception as exc:
        return False, f"Error: {exc}"


def _test_cloud_connection(data):
    url = str(data.get("api_url") or "").strip()
    user = str(data.get("cloud_username") or "").strip()
    pwd = str(data.get("cloud_password") or "").strip()
    api_key = str(data.get("api_key") or "").strip()
    if not url:
        return False, "Please enter the Cloud API URL."
    try:
        headers = {"Content-Type": "application/json", "User-Agent": "FBR-Uploader/2.0"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
            headers["X-API-KEY"] = api_key
        if user and pwd:
            auth_str = base64.b64encode(f"{user}:{pwd}".encode()).decode()
            if "Authorization" not in headers:
                headers["Authorization"] = f"Basic {auth_str}"
            headers["X-USERNAME"] = user
            headers["X-PASSWORD"] = pwd
        params = {}
        if user and pwd:
            params.update({"username": user, "password": pwd, "user": user, "pass": pwd})
        if api_key:
            params.update({"api_key": api_key, "apikey": api_key})
        test_payload = {"to": "0000000000", "message": "Connection Test", "sender": "TEST"}
        response = requests.post(url, headers=headers, json=test_payload, params=params, timeout=10.0)
        if response.status_code == 405:
            response = requests.get(url, headers=headers, params=params, timeout=10.0)
        response_text = response.text.lower()
        auth_errors = ["invalid", "error", "failed", "unauthorized", "wrong", "mismatch", "denied"]
        if response.status_code in [200, 201, 202]:
            if any(err in response_text for err in auth_errors):
                return False, (
                    "The cloud server responded with Status 200 OK, but the message says: "
                    f"{response.text[:200]}"
                )
            return True, f"Successfully connected and authenticated with the cloud server. Status {response.status_code}."
        if response.status_code in [401, 403]:
            return False, f"The cloud server rejected your credentials (Status {response.status_code})."
        return False, f"Server responded with error status: {response.status_code}"
    except Exception as exc:
        return False, f"Could not reach the cloud server. Error: {exc}"


def send_test_sms(phone, payload=None):
    phone = (phone or "").strip()
    if not phone:
        raise ValueError("Please enter a recipient phone number.")
    data = _gateway_values(payload)
    gateway_type = str(data.get("gateway_type") or "WIFI").upper()
    if gateway_type == "WIFI":
        ip = str(data.get("gateway_ip") or "").strip()
        port = str(data.get("gateway_port") or "").strip()
        if not ip or not port:
            raise ValueError("Please ensure WiFi IP and Port are set.")
        success, result = sms_service.send_sms_via_wifi(
            ip, port, phone, "Test SMS from FBR WiFi Gateway.",
            api_key=str(data.get("api_key") or "").strip() or None,
            username=str(data.get("gateway_username") or "").strip() or None,
            password=str(data.get("gateway_password") or "").strip() or None,
            use_https=bool(data.get("use_https")),
            total_timeout=30.0,
        )
    else:
        api_url = str(data.get("api_url") or "").strip()
        if not api_url:
            raise ValueError("Please ensure Cloud API URL is set.")
        success, result = sms_service.send_sms_via_cloud(
            api_url, phone, "Test SMS from FBR Cloud Gateway.",
            str(data.get("api_key") or "").strip() or None,
            str(data.get("cloud_username") or "").strip() or None,
            str(data.get("cloud_password") or "").strip() or None,
        )
    return success, result, gateway_type


def sms_template_bytes():
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(SMS_TEMPLATE_HEADERS)
    for row in SMS_TEMPLATE_ROWS:
        ws.append(row)
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _purge_uploads():
    cutoff = time.time() - UPLOAD_TTL_SECONDS
    stale = [token for token, item in _uploads.items() if item["created"] < cutoff]
    for token in stale:
        item = _uploads.pop(token, None)
        if item and item.get("path"):
            try:
                Path(item["path"]).unlink(missing_ok=True)
            except OSError:
                pass


def store_upload(uploaded_file):
    suffix = Path(uploaded_file.name or "upload.xlsx").suffix.lower() or ".xlsx"
    if suffix not in {".xlsx", ".xlsm", ".xls"}:
        raise ValueError("Upload an Excel file (.xlsx, .xlsm, or .xls).")
    handle = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    try:
        for chunk in uploaded_file.chunks():
            handle.write(chunk)
    finally:
        handle.close()
    token = uuid.uuid4().hex
    with _uploads_lock:
        _purge_uploads()
        _uploads[token] = {
            "path": handle.name,
            "name": uploaded_file.name,
            "created": time.time(),
        }
    return token, handle.name, uploaded_file.name


def get_upload(token):
    with _uploads_lock:
        _purge_uploads()
        item = _uploads.get(token)
    if not item:
        raise ValueError("The uploaded Excel file expired. Please upload it again.")
    return item


def _normalize_phone_cell(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    if text.endswith(".0") and text[:-2].isdigit():
        text = text[:-2]
    return text


def preview_sms_excel(token, sheet_name=None):
    item = get_upload(token)
    sheets = _excel.get_sheet_names(item["path"])
    if not sheets:
        raise ValueError("No sheets found in the Excel file.")
    sheet_name = sheet_name or sheets[0]
    data, headers = _excel.read_excel(item["path"], sheet_name=sheet_name)
    for row in data:
        for key, value in list(row.items()):
            if "phone" in key or "mobile" in key or "number" in key or "cell" in key or "contact" in key:
                row[key] = _normalize_phone_cell(value)
    validation = _excel.validate_data(data, headers)
    preview = []
    for row in (validation.get("valid_data") or [])[:100]:
        preview.append({key: "" if value is None else str(value) for key, value in row.items()})
    return {
        "token": token,
        "filename": item["name"],
        "sheets": sheets,
        "sheet": sheet_name,
        "headers": headers,
        "row_count": len(data),
        "success": bool(validation.get("success")),
        "error": validation.get("error") or "",
        "valid_count": validation.get("valid_count") or 0,
        "invalid_count": validation.get("invalid_count") or 0,
        "preview": preview,
        "placeholders": headers,
    }


def _find_phone_column(keys):
    keywords = ["phone", "number", "cell", "mobile", "contact", "wa"]
    lowered = {key: key.lower() for key in keys}
    for key, low in lowered.items():
        if low in keywords:
            return key
    for key, low in lowered.items():
        if any(word in low for word in keywords):
            return key
    return None


def _find_name_column(keys):
    keywords = ["name", "customer", "recipient", "person", "client"]
    lowered = {key: key.lower() for key in keys}
    for key, low in lowered.items():
        if low in keywords:
            return key
    for key, low in lowered.items():
        if any(word in low for word in keywords):
            return key
    return None


def _apply_template(template, row):
    text = template or ""
    for key, value in row.items():
        text = text.replace("{" + str(key) + "}", "" if value is None else str(value))
    return text


def create_sms_campaign(name, template, token, sheet_name=None, user_id=None):
    name = (name or "").strip()
    template = (template or "").strip()
    if not name:
        raise ValueError("Enter a campaign name.")
    if not template:
        raise ValueError("Please enter a message template.")
    config = get_sms_config()
    if not config.is_enabled:
        raise ValueError(
            "The SMS Module is currently disabled. Enable SMS Module on SMS Configuration and save."
        )
    if SMSCampaign.objects.filter(name=name).exists():
        raise ValueError(f"A campaign named '{name}' already exists. Please choose a different name.")

    preview = preview_sms_excel(token, sheet_name)
    if not preview["success"]:
        raise ValueError(preview["error"] or "Excel validation failed.")
    item = get_upload(token)
    data, headers = _excel.read_excel(item["path"], sheet_name=preview["sheet"])
    for row in data:
        for key, value in list(row.items()):
            row[key] = value if not isinstance(value, str) else value
    validation = _excel.validate_data(
        [
            {
                key: _normalize_phone_cell(value)
                if any(word in key for word in ("phone", "mobile", "number", "cell", "contact"))
                else value
                for key, value in row.items()
            }
            for row in data
        ],
        headers,
    )
    rows = validation.get("valid_data") or []
    if not rows:
        raise ValueError("No valid recipients found in the Excel file.")

    phone_col = _find_phone_column(rows[0].keys())
    name_col = _find_name_column(rows[0].keys())
    with transaction.atomic():
        campaign = SMSCampaign(
            name=name,
            template=template[:1000],
            channel="SMS",
            total_recipients=len(rows),
            status="PENDING",
            sent_count=0,
            failed_count=0,
            excel_file_path=(item["name"] or "")[:255],
            merge_fields=headers,
            created_at=_now(),
            is_deleted=False,
        )
        campaign.save()
        refresh_pk_after_insert(campaign)
        for row in rows:
            phone = _normalize_phone_cell(row.get(phone_col))
            if not phone:
                continue
            message = SMSQueue(
                campaign=campaign,
                channel="SMS",
                phone_number=phone[:20],
                recipient_name=str(row.get(name_col) or "N/A")[:100],
                message=_apply_template(template, row)[:1000],
                status="PENDING",
                retry_count=0,
                max_retries=3,
                is_read=False,
                response_received=False,
                created_at=_now(),
            )
            message.save()
            refresh_pk_after_insert(message)
    _audit("CREATE", campaign.id, {"name": name, "recipients": len(rows), "channel": "SMS"}, user_id)
    return campaign


def serialize_campaign(campaign):
    return {
        "id": campaign.id,
        "name": campaign.name,
        "template": campaign.template,
        "channel": campaign.channel or "SMS",
        "total_recipients": campaign.total_recipients or 0,
        "sent_count": campaign.sent_count or 0,
        "failed_count": campaign.failed_count or 0,
        "status": campaign.status,
        "error_message": campaign.error_message or "",
        "created_at": _fmt_dt(campaign.created_at),
        "started_at": _fmt_dt(campaign.started_at),
        "completed_at": _fmt_dt(campaign.completed_at),
        "is_deleted": bool(campaign.is_deleted),
    }


def list_campaigns(channel):
    qs = SMSCampaign.objects.all().order_by("-created_at", "-id")
    if channel == "WHATSAPP":
        qs = qs.filter(channel="WHATSAPP", is_deleted=False)
    else:
        qs = qs.exclude(channel="WHATSAPP")
    return [serialize_campaign(row) for row in qs]


def campaign_details(campaign_id, channel=None):
    campaign = SMSCampaign.objects.filter(id=campaign_id).first()
    if not campaign:
        raise ValueError("Campaign not found.")
    if channel == "WHATSAPP" and (campaign.channel != "WHATSAPP" or campaign.is_deleted):
        raise ValueError("Campaign not found.")
    messages = SMSQueue.objects.filter(campaign_id=campaign.id).order_by("id")
    return {
        "campaign": serialize_campaign(campaign),
        "messages": [
            {
                "id": msg.id,
                "phone_number": msg.phone_number,
                "recipient_name": msg.recipient_name or "",
                "message": msg.message,
                "status": msg.status,
                "error_message": msg.error_message or "",
                "sent_at": _fmt_dt(msg.sent_at),
                "retry_count": msg.retry_count or 0,
            }
            for msg in messages
        ],
    }


class _SMSWorker(threading.Thread):
    def __init__(self, campaign_id):
        super().__init__(daemon=True)
        self.campaign_id = campaign_id
        self._stop_event = threading.Event()

    def stop(self):
        self._stop_event.set()

    def run(self):
        close_old_connections()
        try:
            campaign = SMSCampaign.objects.filter(id=self.campaign_id).first()
            if not campaign:
                return
            config = SMSConfiguration.objects.filter(is_enabled=True).order_by("id").first()
            if not config:
                campaign.status = "FAILED"
                campaign.error_message = "SMS Module is disabled in Settings."
                campaign.save(update_fields=["status", "error_message"])
                return

            campaign.status = "RUNNING"
            if not campaign.started_at:
                campaign.started_at = _now()
            campaign.save(update_fields=["status", "started_at"])

            msg_ids = list(
                SMSQueue.objects.filter(campaign_id=self.campaign_id, status="PENDING")
                .order_by("id")
                .values_list("id", flat=True)
            )
            total_campaign = campaign.total_recipients or len(msg_ids)
            sent = campaign.sent_count or 0
            failed = campaign.failed_count or 0

            for index, msg_id in enumerate(msg_ids):
                if self._stop_event.is_set():
                    SMSCampaign.objects.filter(id=self.campaign_id).update(status="PAUSED", paused_at=_now())
                    return
                if index > 0 or sent > 0 or failed > 0:
                    delay = config.delay_seconds or 5
                    for _ in range(int(delay)):
                        if self._stop_event.is_set():
                            SMSCampaign.objects.filter(id=self.campaign_id).update(status="PAUSED", paused_at=_now())
                            return
                        time.sleep(1)

                close_old_connections()
                msg = SMSQueue.objects.filter(id=msg_id).first()
                if not msg:
                    continue
                msg.status = "SENDING"
                msg.save(update_fields=["status"])

                if (config.gateway_type or "WIFI") == "CLOUD" and config.api_url:
                    success, result = sms_service.send_sms_via_cloud(
                        config.api_url, msg.phone_number, msg.message,
                        config.api_key, config.cloud_username, config.cloud_password,
                    )
                else:
                    success, result = sms_service.send_sms_via_wifi(
                        config.gateway_ip, config.gateway_port, msg.phone_number, msg.message,
                        api_key=config.api_key, username=config.gateway_username,
                        password=config.gateway_password, use_https=bool(config.use_https),
                    )

                close_old_connections()
                msg = SMSQueue.objects.filter(id=msg_id).first()
                campaign = SMSCampaign.objects.filter(id=self.campaign_id).first()
                if not msg or not campaign:
                    continue
                if success:
                    msg.status = "SENT"
                    msg.sent_at = _now()
                    msg.error_message = None
                    sent += 1
                else:
                    msg.status = "FAILED"
                    msg.error_message = str(result)[:255]
                    failed += 1
                msg.save()
                campaign.sent_count = sent
                campaign.failed_count = failed
                campaign.save(update_fields=["sent_count", "failed_count"])

            close_old_connections()
            campaign = SMSCampaign.objects.filter(id=self.campaign_id).first()
            if not campaign:
                return
            if self._stop_event.is_set():
                campaign.status = "PAUSED"
                campaign.paused_at = _now()
                campaign.save(update_fields=["status", "paused_at"])
            elif (campaign.sent_count or 0) + (campaign.failed_count or 0) >= (campaign.total_recipients or 0):
                campaign.status = "COMPLETED"
                campaign.completed_at = _now()
                campaign.save(update_fields=["status", "completed_at"])
        except Exception as exc:
            logger.exception("SMS campaign worker failed")
            close_old_connections()
            SMSCampaign.objects.filter(id=self.campaign_id).update(
                status="FAILED", error_message=str(exc)[:500],
            )
        finally:
            close_old_connections()
            with _sms_lock:
                current = _sms_workers.get(self.campaign_id)
                if current is self:
                    _sms_workers.pop(self.campaign_id, None)


def start_sms_campaign(campaign_id, user_id=None):
    campaign = SMSCampaign.objects.filter(id=campaign_id).exclude(channel="WHATSAPP").first()
    if not campaign:
        raise ValueError("Campaign not found.")
    if campaign.status == "RUNNING":
        with _sms_lock:
            worker = _sms_workers.get(campaign_id)
            if worker and worker.is_alive():
                return False, "Campaign is already running."
    if campaign.status == "COMPLETED":
        return False, "Campaign is already completed."
    config = get_sms_config()
    if not config.is_enabled:
        raise ValueError("The SMS Module is currently disabled.")
    with _sms_lock:
        worker = _sms_workers.get(campaign_id)
        if worker and worker.is_alive():
            return False, "Campaign is already running."
        worker = _SMSWorker(campaign_id)
        _sms_workers[campaign_id] = worker
        worker.start()
    _audit("START", campaign_id, {"channel": "SMS"}, user_id)
    return True, "Campaign started."


def pause_sms_campaign(campaign_id):
    with _sms_lock:
        worker = _sms_workers.get(campaign_id)
        if worker and worker.is_alive():
            worker.stop()
            return True, "Campaign pause requested."
    campaign = SMSCampaign.objects.filter(id=campaign_id).first()
    if campaign and campaign.status == "RUNNING":
        campaign.status = "PAUSED"
        campaign.paused_at = _now()
        campaign.save(update_fields=["status", "paused_at"])
        return True, "Campaign paused."
    return False, "Campaign is not running."


def retry_sms_campaign(campaign_id, user_id=None):
    failed = list(SMSQueue.objects.filter(campaign_id=campaign_id, status="FAILED"))
    if not failed:
        return False, "No failed messages to retry."
    for msg in failed:
        msg.status = "PENDING"
        msg.error_message = None
        msg.save(update_fields=["status", "error_message"])
    campaign = SMSCampaign.objects.filter(id=campaign_id).first()
    if campaign:
        campaign.failed_count = max(0, (campaign.failed_count or 0) - len(failed))
        campaign.status = "PENDING"
        campaign.save(update_fields=["failed_count", "status"])
    ok, message = start_sms_campaign(campaign_id, user_id=user_id)
    if not ok:
        return False, message
    return True, f"Retrying {len(failed)} failed messages."


def delete_sms_campaign(campaign_id):
    pause_sms_campaign(campaign_id)
    campaign = SMSCampaign.objects.filter(id=campaign_id).exclude(channel="WHATSAPP").first()
    if not campaign:
        return False
    SMSQueue.objects.filter(campaign_id=campaign.id).delete()
    campaign.delete()
    return True


def preview_whatsapp_excel(token):
    item = get_upload(token)
    recipients, columns = parse_recipients(item["path"])
    phone_col = next(
        (col for col in columns if any(key in col.lower() for key in ["phone", "mobile", "number", "contact"])),
        columns[0] if columns else "",
    )
    preview = []
    for row in recipients[:100]:
        preview.append({
            "name": str(row.get("name") or row.get("Name") or "N/A"),
            "phone": _normalize_phone_cell(row.get(phone_col)),
            "status": "Ready",
        })
    return {
        "token": token,
        "filename": item["name"],
        "columns": columns,
        "row_count": len(recipients),
        "preview": preview,
        "placeholders": columns,
    }


def create_whatsapp_campaign(name, template, token, user_id=None):
    name = (name or "").strip()
    template = (template or "").strip()
    if not name or not template:
        raise ValueError("Please provide campaign name, template, and Excel file.")
    if SMSCampaign.objects.filter(name=name).exists():
        raise ValueError(f"A campaign named '{name}' already exists. Please choose a different name.")
    item = get_upload(token)
    recipients, columns = parse_recipients(item["path"])
    if not recipients:
        raise ValueError("No recipients found in the Excel file.")
    keywords = ["phone", "mobile", "number", "contact", "wa", "cell"]
    phone_col = next((col for col in columns if any(key in col.lower() for key in keywords)), columns[0])

    with transaction.atomic():
        campaign = SMSCampaign(
            name=name,
            template=template[:1000],
            channel="WHATSAPP",
            total_recipients=len(recipients),
            excel_file_path=(item["name"] or "")[:255],
            merge_fields=columns,
            status="PENDING",
            sent_count=0,
            failed_count=0,
            created_at=_now(),
            is_deleted=False,
        )
        campaign.save()
        refresh_pk_after_insert(campaign)
        for person in recipients:
            message_text = template
            for col in columns:
                message_text = message_text.replace("{" + col + "}", "" if person.get(col) is None else str(person.get(col)))
            phone_val = _normalize_phone_cell(person.get(phone_col))
            row = SMSQueue(
                campaign=campaign,
                channel="WHATSAPP",
                phone_number=phone_val[:20],
                recipient_name=str(person.get("name") or person.get("Name") or "Recipient")[:100],
                message=message_text[:1000],
                status="PENDING",
                retry_count=0,
                max_retries=3,
                is_read=False,
                response_received=False,
                created_at=_now(),
            )
            row.save()
            refresh_pk_after_insert(row)
    _audit("CREATE", campaign.id, {"name": name, "recipients": len(recipients), "channel": "WHATSAPP"}, user_id)
    return campaign


def whatsapp_status():
    ensure_whatsapp_worker()
    state_data = _wa_client.get_connection_state()
    if "error" in state_data:
        detail = state_data.get("error") or "Could not reach Evolution API."
        if "actively refused" in detail or "Failed to establish" in detail or "Max retries" in detail:
            detail = (
                "Could not reach the Evolution API. Start the WhatsApp service "
                f"at {_wa_client.api_url or 'the configured Evolution URL'} and try again."
            )
        return {
            "state": "error",
            "label": "ERROR",
            "detail": detail,
            "qr": "",
            "connected": False,
        }
    state = (state_data.get("instance") or {}).get("state") or "OFFLINE"
    qr = ""
    if str(state).lower() != "open":
        qr_data = _wa_client.get_qr_code() or {}
        qr = qr_data.get("base64") or ""
        if qr and "," in qr:
            qr = qr.split(",", 1)[1]
    labels = {
        "open": "CONNECTED",
        "connecting": "CONNECTING",
        "creating": "CREATING INSTANCE",
        "close": "DISCONNECTED",
        "disconnected": "DISCONNECTED",
    }
    return {
        "state": str(state).lower(),
        "label": labels.get(str(state).lower(), str(state).upper()),
        "detail": "",
        "qr": qr,
        "connected": str(state).lower() == "open",
    }


def reset_whatsapp_instance():
    success, result = _wa_client.logout_instance()
    if not success:
        raise ValueError(f"Reset failed: {result}")
    return {"detail": "WhatsApp instance logged out. Scan the QR code again to reconnect."}


def send_whatsapp_test(number, text):
    number = (number or "").strip()
    text = (text or "").strip()
    if not number or not text:
        raise ValueError("Please enter number and message.")
    success, result = _wa_client.send_text(number, text)
    if not success:
        raise ValueError(str(result))
    return {"detail": "Test WhatsApp message sent.", "result": result}


def _attempt_whatsapp_send(msg, campaign):
    exists, result = _wa_client.check_number_exists(msg.phone_number)
    if not exists:
        msg.status = "FAILED"
        msg.error_message = str(result)[:255]
        history = list(msg.retry_history or [])
        history.append({
            "timestamp": _utc_naive().isoformat(),
            "error": str(result),
            "attempt": (msg.retry_count or 0) + 1,
            "is_temporary": False,
        })
        msg.retry_history = history
        msg.save()
        if campaign:
            campaign.failed_count = (campaign.failed_count or 0) + 1
            campaign.save(update_fields=["failed_count"])
        return

    success, send_result = _wa_client.send_text(msg.phone_number, msg.message)
    if success:
        msg.status = "SENT"
        msg.sent_at = _now()
        msg.error_message = None
        msg.save()
        if campaign:
            campaign.sent_count = (campaign.sent_count or 0) + 1
            campaign.save(update_fields=["sent_count"])
        return

    result_text = str(send_result)
    lowered = result_text.lower()
    is_temporary = any(term in lowered for term in [
        "network", "timeout", "server error", "500", "503", "504", "connection",
        "reset", "failed to fetch", "econnreset", "etimedout",
    ])
    msg.retry_count = (msg.retry_count or 0) + 1
    msg.error_message = result_text[:255]
    history = list(msg.retry_history or [])
    history.append({
        "timestamp": _utc_naive().isoformat(),
        "error": result_text,
        "attempt": msg.retry_count,
        "is_temporary": is_temporary,
    })
    msg.retry_history = history
    if is_temporary and msg.retry_count < (msg.max_retries or 3):
        delay = min(60 * (2 ** max(msg.retry_count - 1, 0)), 86400)
        msg.status = "PENDING"
        msg.next_retry_at = datetime.now(dt_timezone.utc) + timedelta(seconds=delay)
    else:
        msg.status = "FAILED"
        if campaign:
            campaign.failed_count = (campaign.failed_count or 0) + 1
            campaign.save(update_fields=["failed_count"])
    msg.save()


def _whatsapp_loop():
    while not _wa_stop.is_set():
        try:
            close_old_connections()
            campaign = (
                SMSCampaign.objects.filter(channel="WHATSAPP", status="RUNNING", is_deleted=False)
                .order_by("-created_at", "-id")
                .first()
            )
            if campaign:
                state = (_wa_client.get_connection_state().get("instance") or {}).get("state")
                if str(state).lower() != "open":
                    time.sleep(3)
                    continue
                pending = list(
                    SMSQueue.objects.filter(campaign_id=campaign.id, status="PENDING").order_by("id")[:10]
                )
                if not pending:
                    campaign.status = "COMPLETED"
                    campaign.completed_at = _now()
                    campaign.save(update_fields=["status", "completed_at"])
                else:
                    for msg in pending:
                        campaign.refresh_from_db()
                        if campaign.status != "RUNNING" or campaign.is_deleted or _wa_stop.is_set():
                            break
                        _attempt_whatsapp_send(msg, campaign)
                        time.sleep(2)
            else:
                time.sleep(2)
                continue
        except Exception:
            logger.exception("WhatsApp campaign worker error")
            time.sleep(3)
        finally:
            close_old_connections()
        time.sleep(0.2)


def ensure_whatsapp_worker():
    global _wa_worker
    with _wa_lock:
        if _wa_worker and _wa_worker.is_alive():
            return
        _wa_stop.clear()
        _wa_worker = threading.Thread(target=_whatsapp_loop, daemon=True)
        _wa_worker.start()


def start_whatsapp_campaign(campaign_id, user_id=None):
    campaign = SMSCampaign.objects.filter(id=campaign_id, channel="WHATSAPP", is_deleted=False).first()
    if not campaign:
        return False, "Campaign not found or deleted"
    if (campaign.total_recipients or 0) == 0:
        return False, "No targeting recipients found for this campaign."
    if not campaign.template or len(campaign.template.strip()) < 5:
        return False, "Creative assets missing: Campaign template is too short or empty."
    if campaign.status in ["RUNNING", "COMPLETED"]:
        return False, f"Invalid operation: Campaign is already {campaign.status}"
    campaign.status = "RUNNING"
    if not campaign.started_at:
        campaign.started_at = _now()
    campaign.save(update_fields=["status", "started_at"])
    _audit("START", campaign_id, {"status": "RUNNING", "total": campaign.total_recipients}, user_id)
    ensure_whatsapp_worker()
    return True, "Campaign started successfully"


def pause_whatsapp_campaign(campaign_id, user_id=None):
    campaign = SMSCampaign.objects.filter(id=campaign_id, channel="WHATSAPP", is_deleted=False).first()
    if not campaign:
        return False, "Campaign not found"
    if campaign.status != "RUNNING":
        return False, f"Invalid operation: Cannot pause campaign in {campaign.status} state"
    campaign.status = "PAUSED"
    campaign.paused_at = _now()
    campaign.save(update_fields=["status", "paused_at"])
    _audit("PAUSE", campaign_id, {"reason": "User manual stop"}, user_id)
    return True, "Campaign paused successfully"


def retry_whatsapp_campaign(campaign_id, user_id=None):
    campaign = SMSCampaign.objects.filter(id=campaign_id, channel="WHATSAPP", is_deleted=False).first()
    if not campaign:
        return False, "Campaign not found"
    failed = SMSQueue.objects.filter(campaign_id=campaign_id, status="FAILED")
    count = failed.count()
    if count:
        failed.update(status="PENDING", retry_count=0, next_retry_at=_now(), error_message=None)
    campaign.status = "RUNNING"
    campaign.failed_count = 0
    if not campaign.started_at:
        campaign.started_at = _now()
    campaign.save(update_fields=["status", "failed_count", "started_at"])
    _audit("RETRY_ALL", campaign_id, {"count": count}, user_id)
    ensure_whatsapp_worker()
    return True, "Retry process started."


def delete_whatsapp_campaign(campaign_id, user_id=None):
    campaign = SMSCampaign.objects.filter(id=campaign_id, channel="WHATSAPP").first()
    if not campaign:
        return False
    if campaign.is_deleted:
        return True
    campaign.is_deleted = True
    campaign.deleted_at = _now()
    campaign.status = "CANCELLED"
    campaign.save(update_fields=["is_deleted", "deleted_at", "status"])
    cancelled = SMSQueue.objects.filter(campaign_id=campaign_id, status="PENDING").update(status="CANCELLED")
    _audit("SOFT_DELETE", campaign_id, {"name": campaign.name, "cancelled_messages": cancelled}, user_id)
    return True
