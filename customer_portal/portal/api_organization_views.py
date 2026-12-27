"""Organization configuration shared with the desktop Company Information screen.

Reads and writes the single `companies` row used by the desktop app, portal
branding, printed documents, and FBR seller name.
"""

import logging

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .api_permissions import IsAdminRole
from .db_utils import refresh_pk_after_insert
from .models import Company, FBRConfiguration
from .organization_service import (
    FALLBACK_NAME,
    ensure_company_logo_columns,
    get_company,
    organization_branding,
    organization_profile,
)

logger = logging.getLogger(__name__)

MAX_LOGO_CHARS = 1_500_000


def _clean_text(value, limit):
    return str(value or "").strip()[:limit]


def _apply_fbr_business_name(name):
    seller = name[:100]
    FBRConfiguration.objects.all().update(business_name=seller)


@api_view(["GET"])
@permission_classes([AllowAny])
def organization_branding_view(request):
    try:
        return Response(organization_branding())
    except Exception:
        logger.exception("Organization branding lookup failed.")
        return Response({"name": FALLBACK_NAME, "logo_data_url": "", "logo_name": ""})


@api_view(["GET", "PUT"])
@permission_classes([IsAdminRole])
def organization_config_view(request):
    if request.method == "GET":
        try:
            return Response(organization_profile())
        except Exception:
            logger.exception("Organization configuration lookup failed.")
            return Response({"detail": "Could not load organization configuration."}, status=500)

    name = _clean_text(request.data.get("name"), 150)
    if not name:
        return Response({"detail": "Organization name is required."}, status=400)

    logo_data_url = str(request.data.get("logo_data_url") or "").strip()
    logo_name = _clean_text(request.data.get("logo_name"), 200)
    if logo_data_url:
        if not logo_data_url.startswith("data:image/"):
            return Response({"detail": "Logo must be an image file."}, status=400)
        if len(logo_data_url) > MAX_LOGO_CHARS:
            return Response({"detail": "Logo file is too large."}, status=400)
    else:
        logo_name = ""

    if not ensure_company_logo_columns():
        return Response({"detail": "Could not prepare organization logo storage."}, status=500)

    company = get_company()
    created = False
    if not company:
        company = Company(name=name)
        created = True

    company.name = name
    company.address = _clean_text(request.data.get("address"), 255)
    company.phone = _clean_text(request.data.get("phone"), 20)
    company.email = _clean_text(request.data.get("email"), 255)
    company.ntn = _clean_text(request.data.get("ntn"), 20)
    company.cnic = _clean_text(request.data.get("cnic"), 20)
    company.logo_data_url = logo_data_url or None
    company.logo_name = logo_name or None
    company.save()
    if created or not company.pk:
        refresh_pk_after_insert(company)

    try:
        _apply_fbr_business_name(name)
    except Exception as exc:
        logger.error("Failed to apply organization name to FBR settings: %s", exc)

    return Response(organization_profile())
