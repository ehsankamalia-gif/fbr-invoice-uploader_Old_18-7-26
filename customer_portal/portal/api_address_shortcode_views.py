"""Address shortcodes shared with the desktop Address Shortcodes screen."""

from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from app.services.settings_service import settings_service

from .api_permissions import IsStaffMember

MANAGE_PERMS = ("create_invoices", "manage_customers", "manage_fbr_config")


def _can_manage(user):
    if getattr(user, "is_superuser", False):
        return True
    return any(user.has_perm(f"portal.{code}") for code in MANAGE_PERMS)


@api_view(["GET", "PUT"])
@permission_classes([IsStaffMember])
def address_shortcodes_view(request):
    if request.method == "GET":
        return Response({
            "shortcodes": settings_service.get_address_shortcodes(),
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

    settings_service.set_address_shortcodes(cleaned)
    return Response({
        "shortcodes": settings_service.get_address_shortcodes(),
        "can_manage": True,
    })
