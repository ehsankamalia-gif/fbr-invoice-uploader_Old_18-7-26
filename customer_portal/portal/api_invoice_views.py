"""Staff-only "Create Invoice" feature: create a sales invoice for one
motorcycle chassis and upload it to FBR (old POS-integration scheme only -
see portal/fbr_client.py), plus a read-only list of what's been submitted
so far. Business logic lives in portal/invoice_service.py."""
import logging

from datetime import datetime

from rest_framework import generics
from rest_framework.decorators import api_view, permission_classes
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from django.db.models import F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce

from . import invoice_service
from .api_permissions import HasAnyPortalPermission, HasPortalPermission
from .fbr_client import get_active_fbr_settings
from .models import Customer, Invoice, Motorcycle, Price, ProductModel
from .serializers import InvoiceSerializer

logger = logging.getLogger(__name__)


class InvoicePagination(PageNumberPagination):
    page_size = 25
    page_size_query_param = 'page_size'
    max_page_size = 100


class InvoiceListView(generics.ListAPIView):
    serializer_class = InvoiceSerializer
    permission_classes = [HasPortalPermission('view_invoices')]
    pagination_class = InvoicePagination

    def get_queryset(self):
        qs = Invoice.objects.select_related('customer').prefetch_related('items', 'items__motorcycle').order_by('-id')
        search = (self.request.query_params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(invoice_number__icontains=search)
                | Q(fbr_invoice_number__icontains=search)
                | Q(customer__name__icontains=search)
                | Q(items__motorcycle__chassis_number__icontains=search)
                | Q(items__motorcycle__engine_number__icontains=search)
            ).distinct()
        return qs


def _naive_pkt_now():
    """Naive Asia/Karachi wall-clock, matching desktop dt.datetime.now()."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo('Asia/Karachi')).replace(tzinfo=None)
    except Exception:
        return datetime.now().replace(tzinfo=None)


def _submitted_invoices():
    """Same rule as the desktop header cards: an FBR invoice number is set."""
    return Invoice.objects.exclude(Q(fbr_invoice_number__isnull=True) | Q(fbr_invoice_number=''))


def _count_submitted_between(start, end):
    """Compare the stored naive PKT `datetime` digits directly.

    Django USE_TZ would otherwise convert the range (and DATE()) through UTC
    and shift counts by five hours versus the desktop cards.
    """
    return _submitted_invoices().extra(
        where=['datetime >= %s AND datetime <= %s'],
        params=[
            start.strftime('%Y-%m-%d %H:%M:%S'),
            end.strftime('%Y-%m-%d %H:%M:%S'),
        ],
    ).count()


@api_view(['GET'])
@permission_classes([HasAnyPortalPermission('create_invoices', 'view_invoices')])
def invoice_stats_view(request):
    """Live counts of invoices submitted to FBR today / this month / all time.

    Reads the shared invoices table, so desktop and portal uploads both count.
    Bounds match app/qt_ui/invoice_list_dialog.scope_bounds.
    """
    now = _naive_pkt_now()
    end_of_day = now.replace(hour=23, minute=59, second=59, microsecond=0)
    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    next_number = ''
    try:
        settings = get_active_fbr_settings()
        next_number = invoice_service.generate_next_invoice_number(settings.get('usin'))
    except Exception:
        next_number = ''
    return Response({
        'today': _count_submitted_between(start_of_day, end_of_day),
        'month': _count_submitted_between(start_of_month, end_of_day),
        'total': _submitted_invoices().count(),
        'next_invoice_number': next_number,
        'as_of': now.isoformat(),
    })


@api_view(['GET'])
@permission_classes([HasPortalPermission('create_invoices')])
def invoice_form_options_view(request):
    """Everything the Create Invoice form needs: in-stock motorcycles
    (for the chassis dropdown), the next invoice number preview, and the
    active FBR environment's default item naming/PCT code/tax rate."""
    try:
        settings = get_active_fbr_settings()
    except RuntimeError as e:
        return Response({'detail': str(e)}, status=400)

    motorcycles = Motorcycle.objects.select_related('product_model').filter(status=Motorcycle.IN_STOCK).order_by('chassis_number')
    bikes = [
        {
            'id': m.id,
            'chassis_number': m.chassis_number,
            'engine_number': m.engine_number,
            'model_name': m.product_model.model_name if m.product_model else '',
            'color': (m.color or '').strip().upper(),
        }
        for m in motorcycles
        if invoice_service.looks_like_stock_chassis(m.chassis_number)
    ]

    # Priced models + colors from optional_features — same source the
    # desktop invoice Model/Color dropdowns use (active prices only).
    # Stock frame colours are merged in so a CG125 GOLD / extra Pridor
    # colour still appears in the Color select (desktop addItem).
    priced_by_model = {}
    for price in Price.objects.select_related('product_model').filter(expiration_date__isnull=True):
        pm = price.product_model
        if not pm:
            continue
        entry = priced_by_model.setdefault(pm.id, {
            'id': pm.id,
            'model_name': pm.model_name,
            'colors': [],
        })
        colors_raw = ''
        if isinstance(price.optional_features, dict):
            colors_raw = price.optional_features.get('colors') or price.optional_features.get('color') or ''
        for value in invoice_service.parse_color_list(colors_raw):
            if value not in entry['colors']:
                entry['colors'].append(value)

    for m in Motorcycle.objects.select_related('product_model').exclude(color__isnull=True).exclude(color=''):
        pm = m.product_model
        if not pm:
            continue
        entry = priced_by_model.setdefault(pm.id, {
            'id': pm.id,
            'model_name': pm.model_name,
            'colors': [],
        })
        for value in invoice_service.parse_color_list(m.color):
            if value not in entry['colors']:
                entry['colors'].append(value)

    product_models = sorted(priced_by_model.values(), key=lambda m: m['model_name'] or '')
    # Keep a flat list too for any caller that only needs names/ids.
    known_colors = sorted({
        c for m in product_models for c in m['colors']
    } | {
        (c or '').strip().upper()
        for c in Motorcycle.objects.exclude(color__isnull=True).exclude(color='').values_list('color', flat=True).distinct()
        if (c or '').strip()
    })

    return Response({
        'motorcycles': bikes,
        'product_models': product_models,
        'known_colors': known_colors,
        'next_invoice_number': invoice_service.generate_next_invoice_number(settings.get('usin')),
        'default_tax_rate': float(settings.get('tax_rate') or 18.0),
        'environment': settings.get('env'),
    })


@api_view(['GET'])
@permission_classes([HasPortalPermission('create_invoices')])
def invoice_price_preview_view(request, motorcycle_id):
    """Looks up the active price for a selected motorcycle so the form can
    prefill sale value / tax / further tax before the user submits."""
    try:
        motorcycle = Motorcycle.objects.select_related('product_model').get(id=motorcycle_id)
    except Motorcycle.DoesNotExist:
        return Response({'detail': 'Motorcycle not found.'}, status=404)

    price = invoice_service.get_price_for_motorcycle(motorcycle)
    if not price:
        return Response({'price': None})

    return Response({
        'price': {
            'sale_value': price.base_price,
            'tax_charged': price.tax_amount,
            'further_tax': price.levy_amount,
        }
    })


@api_view(['GET'])
@permission_classes([HasPortalPermission('create_invoices')])
def invoice_price_preview_by_model_view(request, product_model_id):
    """Same as invoice_price_preview_view, but for a chassis that isn't in
    inventory yet - looked up by the manually-selected Model + Color
    instead of an existing motorcycle row."""
    color = request.query_params.get('color') or ''
    if not ProductModel.objects.filter(id=product_model_id).exists():
        return Response({'detail': 'Model not found.'}, status=404)

    price = invoice_service.get_price_for_model_color(product_model_id, color)
    if not price:
        return Response({'price': None})

    return Response({
        'price': {
            'sale_value': price.base_price,
            'tax_charged': price.tax_amount,
            'further_tax': price.levy_amount,
        }
    })


@api_view(['GET'])
@permission_classes([HasPortalPermission('create_invoices')])
def invoice_customer_lookup_view(request):
    """Looks up an existing customer by CNIC so the form can auto-fill
    their name/father name/phone/address - mirrors the desktop app's
    _on_invoice_cnic_changed. Returns {customer: null} rather than 404
    when nothing matches, since "not found yet" is the normal case while
    someone is still typing or this is a brand-new buyer."""
    cnic = (request.query_params.get('cnic') or '').strip()
    if not cnic:
        return Response({'customer': None})

    customer = Customer.objects.filter(cnic=cnic).first()
    if not customer:
        return Response({'customer': None})

    return Response({
        'customer': {
            'name': customer.name,
            'father_name': customer.father_name,
            'phone': customer.phone,
            'address': customer.address,
            'ntn': customer.ntn,
            'type': customer.type,
            'business_name': customer.business_name or '',
        }
    })


def _customer_payload(customer):
    return {
        'id': customer.id,
        'name': customer.name or '',
        'father_name': customer.father_name or '',
        'business_name': customer.business_name or '',
        'cnic': customer.cnic or '',
        'phone': customer.phone or '',
        'address': customer.address or '',
        'ntn': customer.ntn or '',
        'type': customer.type,
    }


@api_view(['GET'])
@permission_classes([HasPortalPermission('create_invoices')])
def invoice_recent_customers_view(request):
    """Recent buyers for the invoice form (desktop Recent Customers / F3).

    Ordered by last invoice time, then created_at. Optional ``q`` filters
    by name, CNIC, or phone so the same endpoint powers name typeahead.
    """
    query = (request.query_params.get('q') or '').strip()
    last_invoice = Invoice.objects.filter(customer_id=OuterRef('pk')).order_by('-id').values('datetime')[:1]
    qs = Customer.objects.filter(is_deleted=False).annotate(
        last_activity=Coalesce(Subquery(last_invoice), F('created_at')),
    )
    if query:
        qs = qs.filter(
            Q(name__icontains=query)
            | Q(cnic__icontains=query)
            | Q(phone__icontains=query)
            | Q(business_name__icontains=query)
        )
    rows = list(qs.order_by('-last_activity')[:15])
    return Response({'results': [_customer_payload(c) for c in rows]})


@api_view(['GET'])
@permission_classes([HasPortalPermission('create_invoices')])
def invoice_business_lookup_view(request):
    """Dealers whose business name matches what is being typed, so the
    invoice form can offer them in a dropdown and fill the buyer fields."""
    query = (request.query_params.get('q') or '').strip()
    if len(query) < 1:
        return Response({'results': []})

    dealers = (
        Customer.objects.filter(
            type=Customer.DEALER,
            is_deleted=False,
            business_name__icontains=query,
        )
        .exclude(business_name__isnull=True)
        .exclude(business_name='')
        .order_by('business_name')[:10]
    )
    return Response({
        'results': [
            {
                'id': dealer.id,
                'business_name': dealer.business_name,
                'name': dealer.name or '',
                'father_name': dealer.father_name or '',
                'cnic': dealer.cnic or '',
                'phone': dealer.phone or '',
                'address': dealer.address or '',
                'ntn': dealer.ntn or '',
                'type': dealer.type,
            }
            for dealer in dealers
        ]
    })


@api_view(['POST'])
@permission_classes([HasPortalPermission('create_invoices')])
def invoice_create_view(request):
    try:
        invoice = invoice_service.create_invoice(request.data)
    except invoice_service.InvoiceValidationError as e:
        if e.field:
            return Response({e.field: [str(e)]}, status=400)
        return Response({'detail': str(e)}, status=400)

    invoice = (
        Invoice.objects.select_related('customer')
        .prefetch_related('items__motorcycle')
        .get(pk=invoice.pk)
    )
    data = InvoiceSerializer(invoice).data
    if invoice.is_fiscalized and invoice.fbr_invoice_number:
        try:
            data['qr_code_base64'] = invoice_service.generate_qr_code_base64(invoice.fbr_invoice_number)
        except Exception:
            logger.warning('QR code generation failed for invoice %s', invoice.invoice_number, exc_info=True)
    return Response(data, status=201)
