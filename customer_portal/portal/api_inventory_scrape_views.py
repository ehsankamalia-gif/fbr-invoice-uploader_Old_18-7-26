"""Staff API for importing motorcycle stock from the Honda dealer portal."""

from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .api_permissions import HasPortalPermission
from . import inventory_scrape_service as scrape


@api_view(["GET"])
@permission_classes([HasPortalPermission("manage_inventory")])
def inventory_scrape_defaults_view(request):
    return Response(scrape.defaults())


@api_view(["GET"])
@permission_classes([HasPortalPermission("manage_inventory")])
def inventory_scrape_status_view(request):
    return Response(scrape.status())


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_inventory")])
def inventory_scrape_save_url_view(request):
    try:
        return Response(scrape.save_url(request.data.get("url")))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_inventory")])
def inventory_scrape_save_credentials_view(request):
    data = request.data or {}
    try:
        return Response(scrape.save_credentials(data.get("username"), data.get("password")))
    except (ValueError, RuntimeError) as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_inventory")])
def inventory_scrape_launch_view(request):
    data = request.data or {}
    try:
        return Response(scrape.start_login(data.get("url"), data.get("username"), data.get("password")))
    except (ValueError, RuntimeError) as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_inventory")])
def inventory_scrape_run_view(request):
    data = request.data or {}
    scrape_all = data.get("scrape_all_pages", True)
    if isinstance(scrape_all, str):
        scrape_all = scrape_all.strip().lower() not in ("0", "false", "no")
    try:
        return Response(scrape.start_scrape(bool(scrape_all)))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["POST"])
@permission_classes([HasPortalPermission("manage_inventory")])
def inventory_scrape_import_view(request):
    data = request.data or {}
    try:
        return Response(scrape.import_items(
            data.get("year", 2025),
            data.get("cost_price", 0),
            data.get("sale_price", 0),
        ))
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)
