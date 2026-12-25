"""Staff APIs for SMS and WhatsApp, matching the desktop Communication screens."""

from django.http import HttpResponse
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .api_permissions import HasAnyPortalPermission, HasPortalPermission
from . import communication_service as comm


def _user_id(request):
    user = getattr(request, "user", None)
    return getattr(user, "id", None)


@api_view(["GET", "PUT"])
@permission_classes([HasAnyPortalPermission("view_sms", "manage_sms")])
def sms_config_view(request):
    if request.method == "GET":
        return Response(comm.serialize_sms_config())
    if not (request.user.is_superuser or request.user.has_perm("portal.manage_sms")):
        return Response({"detail": "You do not have permission to edit SMS settings."}, status=403)
    try:
        return Response(comm.save_sms_config(request.data or {}))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_sms")])
def sms_test_connection_view(request):
    success, message = comm.test_sms_connection(request.data or {})
    return Response({"success": success, "detail": message}, status=200 if success else 400)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_sms")])
def sms_test_send_view(request):
    data = request.data or {}
    try:
        success, result, gateway = comm.send_test_sms(data.get("phone"), data)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)
    if success:
        return Response({
            "success": True,
            "detail": f"Test SMS has been sent via {gateway} Gateway.",
            "result": result,
        })
    return Response({"success": False, "detail": f"Failed to send SMS. {result}"}, status=400)


@api_view(["GET"])
@permission_classes([HasAnyPortalPermission("view_sms", "manage_sms")])
def sms_template_download_view(request):
    content = comm.sms_template_bytes()
    response = HttpResponse(
        content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="sms_template.xlsx"'
    return response


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_sms")])
def sms_bulk_preview_view(request):
    try:
        token = request.data.get("token")
        sheet = request.data.get("sheet")
        uploaded = request.FILES.get("file")
        if uploaded:
            token, _path, _name = comm.store_upload(uploaded)
        if not token:
            return Response({"detail": "Select an Excel file first."}, status=400)
        return Response(comm.preview_sms_excel(token, sheet))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_sms")])
def sms_bulk_start_view(request):
    data = request.data or {}
    try:
        campaign = comm.create_sms_campaign(
            data.get("name"), data.get("template"), data.get("token"),
            data.get("sheet"), user_id=_user_id(request),
        )
        ok, message = comm.start_sms_campaign(campaign.id, user_id=_user_id(request))
        if not ok:
            return Response({"detail": message, "campaign": comm.serialize_campaign(campaign)}, status=400)
        return Response({
            "detail": f"Campaign '{campaign.name}' has been created and started.",
            "campaign": comm.serialize_campaign(campaign),
        })
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["GET"])
@permission_classes([HasAnyPortalPermission("view_sms", "manage_sms")])
def sms_campaigns_view(request):
    return Response({"campaigns": comm.list_campaigns("SMS")})


@api_view(["GET"])
@permission_classes([HasAnyPortalPermission("view_sms", "manage_sms")])
def sms_campaign_detail_view(request, campaign_id):
    try:
        return Response(comm.campaign_details(campaign_id, channel="SMS"))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=404)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_sms")])
def sms_campaign_action_view(request, campaign_id):
    action = str((request.data or {}).get("action") or "").lower()
    try:
        if action == "start":
            ok, message = comm.start_sms_campaign(campaign_id, user_id=_user_id(request))
        elif action == "pause":
            ok, message = comm.pause_sms_campaign(campaign_id)
        elif action == "retry":
            ok, message = comm.retry_sms_campaign(campaign_id, user_id=_user_id(request))
        elif action == "delete":
            ok = comm.delete_sms_campaign(campaign_id)
            message = "Campaign deleted." if ok else "Failed to delete campaign."
        else:
            return Response({"detail": "Unknown action."}, status=400)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)
    if not ok:
        return Response({"detail": message}, status=400)
    return Response({"detail": message})


@api_view(["GET"])
@permission_classes([HasAnyPortalPermission("view_whatsapp", "manage_whatsapp")])
def whatsapp_status_view(request):
    return Response(comm.whatsapp_status())


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_whatsapp")])
def whatsapp_reset_view(request):
    try:
        return Response(comm.reset_whatsapp_instance())
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_whatsapp")])
def whatsapp_test_view(request):
    data = request.data or {}
    try:
        return Response(comm.send_whatsapp_test(data.get("phone"), data.get("message")))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_whatsapp")])
def whatsapp_preview_view(request):
    try:
        uploaded = request.FILES.get("file")
        if not uploaded:
            return Response({"detail": "Select an Excel file first."}, status=400)
        token, _path, _name = comm.store_upload(uploaded)
        return Response(comm.preview_whatsapp_excel(token))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["GET"])
@permission_classes([HasAnyPortalPermission("view_whatsapp", "manage_whatsapp")])
def whatsapp_campaigns_view(request):
    comm.ensure_whatsapp_worker()
    return Response({"campaigns": comm.list_campaigns("WHATSAPP")})


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_whatsapp")])
def whatsapp_campaign_start_view(request):
    data = request.data or {}
    try:
        campaign = comm.create_whatsapp_campaign(
            data.get("name"), data.get("template"), data.get("token"),
            user_id=_user_id(request),
        )
        ok, message = comm.start_whatsapp_campaign(campaign.id, user_id=_user_id(request))
        if not ok:
            return Response({"detail": message, "campaign": comm.serialize_campaign(campaign)}, status=400)
        return Response({
            "detail": message,
            "campaign": comm.serialize_campaign(campaign),
        })
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["GET"])
@permission_classes([HasAnyPortalPermission("view_whatsapp", "manage_whatsapp")])
def whatsapp_campaign_detail_view(request, campaign_id):
    try:
        return Response(comm.campaign_details(campaign_id, channel="WHATSAPP"))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=404)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_whatsapp")])
def whatsapp_campaign_action_view(request, campaign_id):
    action = str((request.data or {}).get("action") or "").lower()
    if action == "start":
        ok, message = comm.start_whatsapp_campaign(campaign_id, user_id=_user_id(request))
    elif action == "pause":
        ok, message = comm.pause_whatsapp_campaign(campaign_id, user_id=_user_id(request))
    elif action == "retry":
        ok, message = comm.retry_whatsapp_campaign(campaign_id, user_id=_user_id(request))
    elif action == "delete":
        ok = comm.delete_whatsapp_campaign(campaign_id, user_id=_user_id(request))
        message = "Campaign deleted successfully." if ok else "Failed to delete campaign."
    else:
        return Response({"detail": "Unknown action."}, status=400)
    if not ok:
        return Response({"detail": message}, status=400)
    return Response({"detail": message})
