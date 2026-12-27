"""Address shortcodes shared with the desktop Address Shortcodes screen.

Reads/writes app_configurations.address_shortcodes on the same MySQL
database as the desktop app. Do not use the desktop SQLAlchemy
settings_service here: Waitress never calls init_db(), so that session
stays on empty in-memory SQLite and save fails.
"""

import json
import logging

from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .api_permissions import IsStaffMember
from .db_utils import refresh_pk_after_insert
from .models import AppConfiguration

logger = logging.getLogger(__name__)

MANAGE_PERMS = ("create_invoices", "manage_customers", "manage_fbr_config")

DEFAULT_SHORTCODES = {
    "KT": "Tehsil Kamalia District Toba Tek Singh",
}


def _can_manage(user):
    if getattr(user, "is_superuser", False):
        return True
    return any(user.has_perm(f"portal.{code}") for code in MANAGE_PERMS)


def _as_map(raw):
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = {}
    if not isinstance(raw, dict):
        return {}
    return raw


def _normalize(raw, include_defaults=True):
    source = {**(DEFAULT_SHORTCODES if include_defaults else {}), **_as_map(raw)}
    cleaned = {}
    for code, address in source.items():
        key = str(code or "").strip().upper()
        value = str(address or "").strip()
        if key and value:
            cleaned[key] = value
    return cleaned


def _config_row():
    return AppConfiguration.objects.order_by("id").first()


def get_address_shortcodes():
    row = _config_row()
    return _normalize(row.address_shortcodes if row else None)


def set_address_shortcodes(shortcodes):
    payload = _normalize(shortcodes, include_defaults=False)
    row = _config_row()
    if not row:
        row = AppConfiguration(address_shortcodes=payload)
        row.save()
        refresh_pk_after_insert(row)
        return payload
    row.address_shortcodes = payload
    row.save(update_fields=["address_shortcodes"])
    return payload


@api_view(["GET", "PUT"])
@permission_classes([IsStaffMember])
def address_shortcodes_view(request):
    if request.method == "GET":
        return Response({
            "shortcodes": get_address_shortcodes(),
            "can_manage": _can_manage(request.user),
        })

    if not _can_manage(request.user):
        return Response({"detail": "You do not have permission to manage address shortcodes."}, status=403)

    payload = (request.data or {}).get("shortcodes")
    if not isinstance(payload, dict):
        return Response({"detail": "Shortcodes must be a code-to-address map."}, status=400)

    cleaned = {}
    for code, address in payload.items():
        key = str(code or "").strip().upper()
        value = str(address or "").strip().upper()
        if not key or not value:
            return Response({"detail": "Each shortcode needs a code and a full address."}, status=400)
        if " " in key:
            return Response({"detail": "A shortcode cannot contain spaces."}, status=400)
        cleaned[key] = value

    try:
        saved = set_address_shortcodes(cleaned)
    except Exception:
        logger.exception("Failed to save address shortcodes")
        return Response({"detail": "Could not save address shortcodes to the database."}, status=500)

    return Response({
        "shortcodes": _normalize(saved),
        "can_manage": True,
    })
