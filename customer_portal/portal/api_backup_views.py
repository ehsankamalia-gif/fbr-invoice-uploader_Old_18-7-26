"""Staff APIs for professional database backup and restore."""

from django.http import FileResponse
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .api_permissions import HasAnyPortalPermission, HasPortalPermission
from . import backup_portal_service as backups


@api_view(["GET"])
@permission_classes([HasAnyPortalPermission("view_backup", "manage_backup")])
def backup_overview_view(request):
    return Response(backups.overview())


@api_view(["GET"])
@permission_classes([HasAnyPortalPermission("view_backup", "manage_backup")])
def backup_job_view(request):
    return Response(backups.job_status())


@api_view(["GET"])
@permission_classes([HasPortalPermission("manage_backup")])
def backup_folders_view(request):
    try:
        return Response(backups.list_folders(request.GET.get("path")))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["PUT"])
@permission_classes([HasPortalPermission("manage_backup")])
def backup_config_view(request):
    try:
        return Response(backups.save_config(request.data or {}))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_backup")])
def backup_create_view(request):
    try:
        return Response(backups.start_backup((request.data or {}).get("format")))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_backup")])
def backup_restore_view(request):
    data = request.data or {}
    confirm = str(data.get("confirm") or request.POST.get("confirm") or "")
    if confirm != "RESTORE":
        return Response({"detail": "Type RESTORE to confirm that current data will be overwritten."}, status=400)
    try:
        uploaded = request.FILES.get("file")
        return Response(backups.start_restore(name=data.get("name") or request.POST.get("name"), uploaded_file=uploaded))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_backup")])
def backup_delete_view(request):
    try:
        return Response(backups.delete_backup((request.data or {}).get("name")))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["GET"])
@permission_classes([HasAnyPortalPermission("view_backup", "manage_backup")])
def backup_download_view(request):
    try:
        path = backups.download_path(request.GET.get("name"))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=404)
    return FileResponse(path.open("rb"), as_attachment=True, filename=path.name)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_backup")])
def backup_keys_export_view(request):
    data = request.data or {}
    try:
        path = backups.export_keys(data.get("passphrase"), data.get("confirm"))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)
    return FileResponse(path.open("rb"), as_attachment=True, filename="fbr_backup_keys.fbrkeys")


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_backup")])
def backup_keys_import_view(request):
    try:
        return Response(backups.import_keys(request.FILES.get("file"), request.data.get("passphrase") or request.POST.get("passphrase")))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)
