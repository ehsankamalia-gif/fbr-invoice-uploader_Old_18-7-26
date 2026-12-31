"""Desktop-parity APIs: prices, dealers, captured data, bookings, quotations,
sales/FBR reports, and print-document lookup. Reads/writes the same MySQL
tables as the PyQt desktop app (managed=False models)."""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.views import APIView

from .api_permissions import HasPortalPermission
from .credit_customer_query import customers_with_credit_loans
from .models import (
    AdvanceBooking,
    AdvanceBookingModelCounter,
    AuthorityLetterRequest,
    CapturedData,
    Customer,
    Invoice,
    InvoiceItem,
    Motorcycle,
    Price,
    ProductModel,
    Quotation,
    QuotationAccessoryItem,
    QuotationCounter,
    QuotationItem,
)
from . import invoice_service
from .organization_service import print_organization
from .serializers import PriceSerializer


def _print_organization():
    return print_organization()


def _now():
    return timezone.now()


def _sanitize_model_code(model_name: str) -> str:
    code = re.sub(r'[^A-Z0-9]+', '', (model_name or '').upper())
    return (code[:20] or 'MODEL')


def _next_booking_number(model_name: str) -> tuple[str, str, int]:
    model_code = _sanitize_model_code(model_name)
    counter = AdvanceBookingModelCounter.objects.filter(model_code=model_code).first()
    if counter:
        seq = int(counter.last_seq or 0) + 1
        counter.last_seq = seq
        counter.updated_at = _now()
        counter.save(update_fields=['last_seq', 'updated_at'])
    else:
        last = (
            AdvanceBooking.objects.filter(model_code=model_code)
            .order_by('-model_seq')
            .first()
        )
        seq = int(last.model_seq or 0) + 1 if last and last.model_seq else 1
        AdvanceBookingModelCounter.objects.create(
            model_code=model_code, last_seq=seq, updated_at=_now(),
        )
    return f'{model_code}-{seq}', model_code, seq


def _next_quotation_number() -> str:
    counter = QuotationCounter.objects.filter(counter_key='GLOBAL').first()
    if counter:
        seq = int(counter.last_seq or 0) + 1
        counter.last_seq = seq
        counter.updated_at = _now()
        counter.save(update_fields=['last_seq', 'updated_at'])
    else:
        seq = Quotation.objects.count() + 1
        QuotationCounter.objects.create(
            counter_key='GLOBAL', last_seq=seq, updated_at=_now(),
        )
    return f'Q-{seq:06d}'


# --- Prices -----------------------------------------------------------------


class PriceListCreateView(APIView):
    def get_permissions(self):
        code = 'view_prices' if self.request.method == 'GET' else 'manage_prices'
        return [HasPortalPermission(code)()]

    def get(self, request):
        qs = Price.objects.select_related('product_model').filter(expiration_date__isnull=True)
        search = (request.GET.get('search') or '').strip()
        color = (request.GET.get('color') or '').strip().upper()
        if search:
            qs = qs.filter(
                Q(product_model__model_name__icontains=search)
                | Q(optional_features__icontains=search)
            )
        rows = []
        for p in qs.order_by('product_model__model_name'):
            colors = ''
            if isinstance(p.optional_features, dict):
                colors = str(p.optional_features.get('colors') or '')
            if color and color not in colors.upper():
                continue
            rows.append({
                'id': p.id,
                'product_model': p.product_model_id,
                'model_name': p.product_model.model_name if p.product_model else '',
                'colors': colors,
                'base_price': p.base_price,
                'tax_amount': p.tax_amount,
                'levy_amount': p.levy_amount,
                'total_price': p.total_price,
                'effective_date': p.effective_date,
                'currency': p.currency,
            })
        return Response({'prices': rows, 'count': len(rows)})

    def post(self, request):
        serializer = PriceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        price = serializer.save()
        return Response(PriceSerializer(price).data, status=201)


class PriceDetailView(APIView):
    permission_classes = [HasPortalPermission('manage_prices')]

    def get_object(self, pk):
        return Price.objects.select_related('product_model').filter(pk=pk).first()

    def get(self, request, pk):
        price = self.get_object(pk)
        if not price:
            return Response({'detail': 'Not found.'}, status=404)
        return Response(PriceSerializer(price).data)

    def put(self, request, pk):
        price = self.get_object(pk)
        if not price:
            return Response({'detail': 'Not found.'}, status=404)
        serializer = PriceSerializer(price, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, pk):
        price = self.get_object(pk)
        if not price:
            return Response({'detail': 'Not found.'}, status=404)
        price.expiration_date = _now()
        price.save(update_fields=['expiration_date'])
        return Response({'ok': True})


# --- Dealers (Customer.type == DEALER) --------------------------------------


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_dealers')])
def dealers_list_view(request):
    """Credit-portal dealers: dealers who have taken bikes on credit/loan."""
    search = (request.GET.get('search') or '').strip()
    qs = customers_with_credit_loans(
        Customer.objects.filter(is_deleted=False, type=Customer.DEALER)
    )
    if search:
        qs = qs.filter(
            Q(name__icontains=search)
            | Q(business_name__icontains=search)
            | Q(cnic__icontains=search)
            | Q(phone__icontains=search)
            | Q(address__icontains=search)
        )
    dealers = [
        {
            'id': c.id,
            'name': c.name,
            'business_name': c.business_name or '',
            'contact_name': c.name,
            'cnic': c.cnic,
            'phone': c.phone or '',
            'address': c.address or '',
            'ntn': c.ntn or '',
            'converted_to_customer_at': c.converted_to_customer_at,
        }
        for c in qs.order_by('business_name', 'name')
    ]
    return Response({'dealers': dealers, 'count': len(dealers)})


# --- Captured data ----------------------------------------------------------


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_captured_data')])
def captured_data_list_view(request):
    search = (request.GET.get('search') or '').strip()
    qs = CapturedData.objects.filter(is_deleted=False)
    if search:
        qs = qs.filter(
            Q(name__icontains=search)
            | Q(cnic__icontains=search)
            | Q(cell__icontains=search)
            | Q(chassis_number__icontains=search)
            | Q(engine_number__icontains=search)
            | Q(model__icontains=search)
        )
    rows = [
        {
            'id': r.id,
            'name': r.name or '',
            'father': r.father or '',
            'cnic': r.cnic or '',
            'cell': r.cell or '',
            'chassis_number': r.chassis_number or '',
            'engine_number': r.engine_number or '',
            'model': r.model or '',
            'color': r.color or '',
            'address': r.address or '',
            'created_at': r.created_at,
        }
        for r in qs.order_by('-created_at')[:500]
    ]
    return Response({'rows': rows, 'count': len(rows)})


@api_view(['POST'])
@permission_classes([HasPortalPermission('manage_captured_data')])
def captured_data_soft_delete_view(request, pk):
    row = CapturedData.objects.filter(pk=pk, is_deleted=False).first()
    if not row:
        return Response({'detail': 'Not found.'}, status=404)
    row.is_deleted = True
    row.save(update_fields=['is_deleted'])
    return Response({'ok': True})


# --- Inventory (enhanced) ---------------------------------------------------


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_inventory')])
def inventory_enhanced_view(request):
    search = (request.GET.get('search') or '').strip()
    status = (request.GET.get('status') or 'All').strip()
    model_name = (request.GET.get('model') or '').strip()
    color = (request.GET.get('color') or '').strip().upper()

    qs = Motorcycle.objects.select_related('product_model').all()
    if search:
        qs = qs.filter(
            Q(chassis_number__icontains=search)
            | Q(engine_number__icontains=search)
            | Q(color__icontains=search)
            | Q(product_model__model_name__icontains=search)
        )
    if status in ('IN_STOCK', 'SOLD'):
        qs = qs.filter(status=status)
    if model_name and model_name != 'All Models':
        qs = qs.filter(product_model__model_name=model_name)
    if color and color != 'ALL COLORS':
        qs = qs.filter(color__iexact=color)

    filtered_total = qs.count()
    bikes = list(qs.order_by('product_model__model_name', 'chassis_number')[:500])

    # Status chips stay search/model/color scoped (not status-scoped)
    status_base = Motorcycle.objects.select_related('product_model').all()
    if search:
        status_base = status_base.filter(
            Q(chassis_number__icontains=search)
            | Q(engine_number__icontains=search)
            | Q(color__icontains=search)
            | Q(product_model__model_name__icontains=search)
        )
    if model_name and model_name != 'All Models':
        status_base = status_base.filter(product_model__model_name=model_name)
    if color and color != 'ALL COLORS':
        status_base = status_base.filter(color__iexact=color)
    status_counts = dict(
        status_base.values_list('status').annotate(c=Count('id')).values_list('status', 'c')
    )
    in_stock = status_counts.get('IN_STOCK', 0)
    sold = status_counts.get('SOLD', 0)

    model_counts = list(
        qs.values('product_model__model_name')
        .annotate(count=Count('id'))
        .order_by('-count')
    )
    models = list(
        ProductModel.objects.order_by('model_name').values_list('model_name', flat=True)
    )
    colors = sorted({
        (c or '').strip().upper()
        for c in Motorcycle.objects.exclude(color__isnull=True).exclude(color='')
        .values_list('color', flat=True).distinct()
        if (c or '').strip()
    })

    motorcycles = [
        {
            'id': m.id,
            'chassis_number': m.chassis_number,
            'engine_number': m.engine_number,
            'model_name': m.product_model.model_name if m.product_model else '',
            'color': m.color or '',
            'status': m.status,
            'status_label': 'In Stock' if m.status == 'IN_STOCK' else (
                'Sold' if m.status == 'SOLD' else m.status
            ),
        }
        for m in bikes
    ]
    return Response({
        'motorcycles': motorcycles,
        'filtered_total': filtered_total,
        'shown': len(motorcycles),
        'summary': {
            'total': in_stock + sold,
            'in_stock': in_stock,
            'sold': sold,
            'by_model': [
                {'model': r['product_model__model_name'] or '(No Model)', 'count': r['count']}
                for r in model_counts
            ],
        },
        'filters': {
            'models': ['All Models'] + list(models),
            'colors': ['All Colors'] + colors,
        },
    })


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_inventory')])
def inventory_export_csv_view(request):
    search = (request.GET.get('search') or '').strip()
    status = (request.GET.get('status') or 'All').strip()
    model_name = (request.GET.get('model') or '').strip()
    color = (request.GET.get('color') or '').strip().upper()
    qs = Motorcycle.objects.select_related('product_model').all()
    if search:
        qs = qs.filter(
            Q(chassis_number__icontains=search)
            | Q(engine_number__icontains=search)
            | Q(color__icontains=search)
            | Q(product_model__model_name__icontains=search)
        )
    if status in ('IN_STOCK', 'SOLD'):
        qs = qs.filter(status=status)
    if model_name and model_name != 'All Models':
        qs = qs.filter(product_model__model_name=model_name)
    if color and color != 'ALL COLORS':
        qs = qs.filter(color__iexact=color)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['Chassis', 'Engine', 'Model', 'Color', 'Status'])
    for m in qs.order_by('product_model__model_name', 'chassis_number')[:5000]:
        label = 'In Stock' if m.status == 'IN_STOCK' else (
            'Sold' if m.status == 'SOLD' else (m.status or '')
        )
        writer.writerow([
            m.chassis_number, m.engine_number,
            m.product_model.model_name if m.product_model else '',
            m.color or '', label,
        ])
    out = HttpResponse(buf.getvalue(), content_type='text/csv')
    out['Content-Disposition'] = 'attachment; filename="inventory.csv"'
    return out


# --- Advance bookings -------------------------------------------------------


@api_view(['GET', 'POST'])
@permission_classes([HasPortalPermission('view_advance_bookings')])
def advance_bookings_view(request):
    if request.method == 'GET':
        search = (request.GET.get('search') or '').strip()
        status = (request.GET.get('status') or '').strip().upper()
        qs = AdvanceBooking.objects.all()
        if search:
            qs = qs.filter(
                Q(booking_number__icontains=search)
                | Q(customer_name__icontains=search)
                | Q(customer_phone__icontains=search)
                | Q(motorcycle_model__icontains=search)
            )
        if status in ('ACTIVE', 'DELIVERED', 'CANCELLED'):
            qs = qs.filter(status=status)
        rows = [
            {
                'id': b.id,
                'booking_number': b.booking_number,
                'created_at': b.created_at,
                'customer_name': b.customer_name,
                'customer_phone': b.customer_phone or '',
                'motorcycle_model': b.motorcycle_model,
                'color': b.color,
                'total_price': b.total_price,
                'advance_paid': b.advance_paid,
                'balance_amount': b.balance_amount,
                'delivery_paid': b.delivery_paid,
                'status': b.status,
                'delivered_at': b.delivered_at,
            }
            for b in qs.order_by('-created_at')[:500]
        ]
        active = AdvanceBooking.objects.filter(status='ACTIVE').count()
        advances = AdvanceBooking.objects.filter(status='ACTIVE').aggregate(
            s=Sum('advance_remaining')
        )['s'] or 0
        pending = AdvanceBooking.objects.filter(status='ACTIVE').aggregate(
            s=Sum('balance_amount')
        )['s'] or 0
        return Response({
            'bookings': rows,
            'stats': {
                'active': active,
                'advances_held': advances,
                'pending_balance': pending,
                'delivered': AdvanceBooking.objects.filter(status='DELIVERED').count(),
            },
        })

    if not request.user.is_superuser and not request.user.has_perm('portal.manage_advance_bookings'):
        return Response({'detail': 'Permission denied.'}, status=403)

    data = request.data
    name = str(data.get('customer_name') or '').strip().upper()
    model = str(data.get('motorcycle_model') or '').strip().upper()
    color = str(data.get('color') or '').strip().upper()
    try:
        total_price = float(data.get('total_price') or 0)
        advance_paid = float(data.get('advance_paid') or 0)
    except (TypeError, ValueError):
        return Response({'detail': 'Invalid price amounts.'}, status=400)
    phone = str(data.get('customer_phone') or '').strip()

    if not name:
        return Response({'detail': 'Customer Name is required.'}, status=400)
    if not model:
        return Response({'detail': 'Motorcycle Model is required.'}, status=400)
    if not color:
        return Response({'detail': 'Color is required.'}, status=400)
    if total_price <= 0:
        return Response({'detail': 'Total Price must be greater than zero.'}, status=400)
    if advance_paid < 0 or advance_paid > total_price:
        return Response({'detail': 'Advance Amount is invalid.'}, status=400)

    with transaction.atomic():
        booking_number, model_code, model_seq = _next_booking_number(model)
        booking = AdvanceBooking(
            booking_number=booking_number,
            created_at=_now(),
            customer_name=name,
            customer_phone=phone,
            motorcycle_model=model,
            model_code=model_code,
            model_seq=model_seq,
            color=color,
            total_price=total_price,
            advance_paid=advance_paid,
            balance_amount=total_price - advance_paid,
            delivery_paid=0.0,
            status='ACTIVE',
            advance_remaining=advance_paid,
            advance_applied=0.0,
        )
        booking.save()

    return Response({
        'id': booking.id,
        'booking_number': booking.booking_number,
        'status': booking.status,
    }, status=201)


@api_view(['POST'])
@permission_classes([HasPortalPermission('manage_advance_bookings')])
def advance_booking_action_view(request, booking_number):
    booking = AdvanceBooking.objects.filter(booking_number=booking_number).first()
    if not booking:
        return Response({'detail': 'Not found.'}, status=404)
    action = (request.data.get('action') or '').strip().lower()
    if action == 'deliver':
        try:
            delivery_paid = float(request.data.get('delivery_paid') or booking.balance_amount or 0)
        except (TypeError, ValueError):
            delivery_paid = booking.balance_amount or 0
        booking.status = 'DELIVERED'
        booking.delivered_at = _now()
        booking.delivery_paid = delivery_paid
        booking.balance_amount = 0
        booking.save()
    elif action == 'cancel':
        booking.status = 'CANCELLED'
        booking.save(update_fields=['status'])
    elif action == 'reactivate':
        booking.status = 'ACTIVE'
        booking.delivered_at = None
        booking.save(update_fields=['status', 'delivered_at'])
    else:
        return Response({'detail': 'Unknown action.'}, status=400)
    return Response({'ok': True, 'status': booking.status})


# --- Quotations -------------------------------------------------------------


@api_view(['GET', 'POST'])
@permission_classes([HasPortalPermission('view_quotations')])
def quotations_view(request):
    if request.method == 'GET':
        search = (request.GET.get('search') or '').strip()
        qs = Quotation.objects.all()
        if search:
            qs = qs.filter(
                Q(quotation_number__icontains=search)
                | Q(customer_name__icontains=search)
                | Q(customer_phone__icontains=search)
            )
        rows = [
            {
                'id': q.id,
                'quotation_number': q.quotation_number,
                'created_at': q.created_at,
                'customer_name': q.customer_name,
                'customer_phone': q.customer_phone or '',
                'subtotal': q.subtotal,
                'discount_amount': q.discount_amount,
                'total_amount': q.total_amount,
                'status': q.status,
            }
            for q in qs.order_by('-created_at')[:500]
        ]
        return Response({'quotations': rows, 'count': len(rows)})

    if not request.user.is_superuser and not request.user.has_perm('portal.manage_quotations'):
        return Response({'detail': 'Permission denied.'}, status=403)

    data = request.data
    name = str(data.get('customer_name') or '').strip().upper()
    if not name:
        return Response({'detail': 'Customer Name is required.'}, status=400)
    items = data.get('items') or []
    if not items:
        return Response({'detail': 'At least one line item is required.'}, status=400)

    validated = []
    for idx, raw in enumerate(items, start=1):
        model = str(raw.get('motorcycle_model') or '').strip().upper()
        color = str(raw.get('color') or '').strip().upper()
        try:
            qty = float(raw.get('quantity') or 0)
            unit = float(raw.get('unit_price') or 0)
        except (TypeError, ValueError):
            return Response({'detail': f'Line {idx}: invalid numbers.'}, status=400)
        if not model or qty <= 0 or unit <= 0:
            return Response({'detail': f'Line {idx}: model, quantity, and unit price are required.'}, status=400)
        validated.append({
            'line_no': idx,
            'motorcycle_model': model,
            'color': color,
            'quantity': qty,
            'unit_price': unit,
            'line_total': round(qty * unit, 2),
        })

    accessories = []
    for idx, raw in enumerate(data.get('accessory_items') or [], start=1):
        item_name = str(raw.get('item_name') or '').strip().upper()
        try:
            qty = float(raw.get('quantity') or 0)
            unit = float(raw.get('unit_price') or 0)
        except (TypeError, ValueError):
            return Response({'detail': f'Accessory {idx}: invalid numbers.'}, status=400)
        if not item_name or qty <= 0 or unit < 0:
            return Response({'detail': f'Accessory {idx}: invalid.'}, status=400)
        accessories.append({
            'line_no': idx,
            'item_name': item_name,
            'quantity': qty,
            'unit_price': unit,
            'line_total': round(qty * unit, 2),
        })

    moto_sub = round(sum(i['line_total'] for i in validated), 2)
    acc_sub = round(sum(i['line_total'] for i in accessories), 2)
    subtotal = round(moto_sub + acc_sub, 2)
    try:
        discount = float(data.get('discount_amount') or 0)
    except (TypeError, ValueError):
        discount = 0
    if discount < 0 or discount > subtotal:
        return Response({'detail': 'Discount is invalid.'}, status=400)

    with transaction.atomic():
        qnum = _next_quotation_number()
        now = _now()
        quotation = Quotation(
            quotation_number=qnum,
            created_at=now,
            updated_at=now,
            customer_name=name,
            customer_phone=str(data.get('customer_phone') or '').strip(),
            customer_address=str(data.get('customer_address') or '').strip().upper(),
            subtotal=subtotal,
            accessories_subtotal=acc_sub,
            discount_amount=discount,
            total_amount=round(subtotal - discount, 2),
            notes=str(data.get('notes') or '').strip(),
            status='PENDING',
            created_by=getattr(request.user, 'username', None),
        )
        quotation.save()
        for item in validated:
            QuotationItem(quotation=quotation, **item).save()
        for item in accessories:
            QuotationAccessoryItem(quotation=quotation, **item).save()

    return Response({
        'id': quotation.id,
        'quotation_number': quotation.quotation_number,
        'total_amount': quotation.total_amount,
    }, status=201)


@api_view(['GET', 'POST'])
@permission_classes([HasPortalPermission('view_quotations')])
def quotation_detail_view(request, quotation_number):
    quotation = Quotation.objects.filter(quotation_number=quotation_number).first()
    if not quotation:
        return Response({'detail': 'Not found.'}, status=404)

    if request.method == 'GET':
        items = list(QuotationItem.objects.filter(quotation=quotation).order_by('line_no'))
        accessories = list(QuotationAccessoryItem.objects.filter(quotation=quotation).order_by('line_no'))
        return Response({
            'id': quotation.id,
            'quotation_number': quotation.quotation_number,
            'created_at': quotation.created_at,
            'customer_name': quotation.customer_name,
            'customer_phone': quotation.customer_phone or '',
            'customer_address': quotation.customer_address or '',
            'subtotal': quotation.subtotal,
            'accessories_subtotal': quotation.accessories_subtotal,
            'discount_amount': quotation.discount_amount,
            'total_amount': quotation.total_amount,
            'notes': quotation.notes or '',
            'status': quotation.status,
            'items': [
                {
                    'motorcycle_model': i.motorcycle_model,
                    'color': i.color or '',
                    'quantity': i.quantity,
                    'unit_price': i.unit_price,
                    'line_total': i.line_total,
                }
                for i in items
            ],
            'accessory_items': [
                {
                    'item_name': a.item_name,
                    'quantity': a.quantity,
                    'unit_price': a.unit_price,
                    'line_total': a.line_total,
                }
                for a in accessories
            ],
        })

    if not request.user.is_superuser and not request.user.has_perm('portal.manage_quotations'):
        return Response({'detail': 'Permission denied.'}, status=403)
    action = (request.data.get('action') or '').strip().lower()
    if action == 'cancel':
        quotation.status = 'CANCELLED'
    elif action == 'reactivate':
        quotation.status = 'PENDING'
    else:
        return Response({'detail': 'Unknown action.'}, status=400)
    quotation.updated_at = _now()
    quotation.save(update_fields=['status', 'updated_at'])
    return Response({'ok': True, 'status': quotation.status})


# --- Sales & FBR reports + print document -----------------------------------


def _report_date(value):
    try:
        return dt.datetime.strptime(value, '%Y-%m-%d').date().isoformat()
    except (TypeError, ValueError):
        return ''


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_sales_reports')])
def sales_reports_view(request):
    search = (request.GET.get('search') or '').strip()
    status = (request.GET.get('status') or '').strip().upper()
    date_from = (request.GET.get('date_from') or '').strip()
    date_to = (request.GET.get('date_to') or '').strip()

    qs = Invoice.objects.select_related('customer').prefetch_related('items__motorcycle').all()
    if search:
        match = (
            Q(invoice_number__icontains=search)
            | Q(fbr_invoice_number__icontains=search)
            | Q(customer__name__icontains=search)
            | Q(customer__phone__icontains=search)
            | Q(items__motorcycle__chassis_number__icontains=search)
            | Q(items__motorcycle__engine_number__icontains=search)
            | Q(items__item_name__icontains=search)
        )
        phone_digits = re.sub(r'\D+', '', search)
        if phone_digits and re.fullmatch(r'[\d\s\-()+]+', search):
            match |= Q(customer__phone__icontains=phone_digits)
        qs = qs.filter(match).distinct()
    if status in ('PENDING', 'SYNCED', 'FAILED'):
        qs = qs.filter(sync_status=status)
    # Invoice datetimes are stored as naive Pakistan wall-clock values.
    # datetime__date converts them as UTC and shifts the calendar day, so
    # compare the stored digits directly, matching the desktop report.
    date_from = _report_date(date_from)
    date_to = _report_date(date_to)
    if date_from:
        qs = qs.extra(where=['invoices.datetime >= %s'], params=[f'{date_from} 00:00:00'])
    if date_to:
        qs = qs.extra(where=['invoices.datetime <= %s'], params=[f'{date_to} 23:59:59'])

    summary = {
        'total': qs.count(),
        'synced': qs.filter(sync_status='SYNCED').count(),
        'pending': qs.filter(sync_status='PENDING').count(),
        'failed': qs.filter(sync_status='FAILED').count(),
    }

    try:
        page = max(1, int(request.GET.get('page') or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = int(request.GET.get('page_size') or 25)
    except (TypeError, ValueError):
        page_size = 25
    page_size = min(max(page_size, 1), 100)

    ordered = qs.order_by('-datetime', '-id')
    count = ordered.count()
    total_pages = max(1, (count + page_size - 1) // page_size) if count else 1
    if page > total_pages:
        page = total_pages
    start = (page - 1) * page_size

    rows = []
    for inv in ordered[start:start + page_size]:
        item = next(iter(inv.items.all()), None)
        bike = item.motorcycle if item else None
        rows.append({
            'id': inv.id,
            'datetime': inv.datetime,
            'invoice_number': inv.invoice_number,
            'fbr_invoice_number': inv.fbr_invoice_number or '',
            'buyer': inv.customer.name if inv.customer else '',
            'chassis': bike.chassis_number if bike else '',
            'engine': bike.engine_number if bike else '',
            'total': inv.total_amount,
            'status': inv.sync_status,
        })
    return Response({
        'invoices': rows,
        'summary': summary,
        'count': count,
        'page': page,
        'page_size': page_size,
    })


def _fbr_uploaded_invoice_filter():
    """Same rule as the desktop Print Document search: an FBR invoice number is set."""
    return Q(invoice__fbr_invoice_number__isnull=False) & ~Q(invoice__fbr_invoice_number='')


def _normalize_chassis(value):
    return (value or '').strip().upper()


def _latest_authority_request(chassis):
    key = _normalize_chassis(chassis)
    if not key:
        return None
    return (
        AuthorityLetterRequest.objects
        .filter(chassis_number__iexact=key)
        .order_by('-created_at', '-id')
        .first()
    )


def _authority_request_row(chassis, request_id=None):
    key = _normalize_chassis(chassis)
    if request_id not in (None, ''):
        try:
            pk = int(request_id)
        except (TypeError, ValueError):
            pk = None
        if pk:
            row = AuthorityLetterRequest.objects.filter(id=pk).first()
            if row and (not key or _normalize_chassis(row.chassis_number) == key):
                return row
            return None
    return None


def _authority_request_chassis(query=''):
    rows = AuthorityLetterRequest.objects.all().order_by('-created_at', '-id')
    if query:
        rows = rows.filter(chassis_number__icontains=query)
    pending = []
    rest = []
    seen = set()
    for chassis, status in rows.values_list('chassis_number', 'status'):
        text = _normalize_chassis(chassis)
        if not text or text in seen:
            continue
        seen.add(text)
        if status == AuthorityLetterRequest.PENDING:
            pending.append(text)
        else:
            rest.append(text)
    return pending, rest


def _apply_authority_request(payload, chassis, request_id=None, row=None):
    row = row or _authority_request_row(chassis, request_id)
    if not row:
        return payload
    payload['buyer'] = row.name or payload.get('buyer') or ''
    payload['father_name'] = row.father_name or payload.get('father_name') or ''
    payload['address'] = row.address or payload.get('address') or ''
    if row.engine_number:
        payload['engine'] = row.engine_number
    payload['chassis'] = _normalize_chassis(row.chassis_number) or payload.get('chassis') or chassis
    payload['from_authority_request'] = True
    payload['authority_request_id'] = row.id
    return payload


def _rates_for_bike(bike):
    if not bike:
        return 0.0, 0.0, 0.0, 0.0
    price = invoice_service.get_price_for_motorcycle(bike)
    if not price:
        sale = float(bike.sale_price or 0)
        return sale, 0.0, 0.0, sale
    sale = float(price.base_price or 0)
    tax = float(price.tax_amount or 0)
    levy = float(price.levy_amount or 0)
    total = float(price.total_price or 0) or round(sale + tax + levy, 2)
    return sale, tax, levy, total


def _payload_from_bike(chassis, bike):
    sale_value, tax_charged, further_tax, total = _rates_for_bike(bike)
    model = ''
    if bike and getattr(bike, 'product_model', None):
        model = bike.product_model.model_name or ''
    return {
        'invoice_number': '',
        'serial_number': '',
        'fbr_invoice_number': '',
        'qr_code_base64': '',
        'sync_status': 'Authority request',
        'datetime': '',
        'buyer': '',
        'buyer_cnic': '',
        'father_name': '',
        'address': '',
        'chassis': (bike.chassis_number if bike else chassis) or chassis,
        'engine': (bike.engine_number if bike else '') or '',
        'color': ((bike.color if bike else '') or ''),
        'year': str(bike.year) if bike and bike.year else '',
        'model': model,
        'total': total,
        'sale_value': sale_value,
        'tax_charged': tax_charged,
        'further_tax': further_tax,
        'organization': _print_organization(),
    }


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_print_document')])
def print_document_chassis_view(request):
    """Sold FBR chassis plus frames from authority letter requests."""
    query = (request.GET.get('q') or '').strip()
    items = (
        InvoiceItem.objects
        .filter(
            _fbr_uploaded_invoice_filter(),
            motorcycle__isnull=False,
            motorcycle__status=Motorcycle.SOLD,
        )
        .exclude(motorcycle__chassis_number__isnull=True)
        .exclude(motorcycle__chassis_number='')
    )
    if query:
        items = items.filter(motorcycle__chassis_number__icontains=query)
    chassis = []
    seen = set()
    pending, requested = _authority_request_chassis(query)
    for text in pending:
        if text in seen:
            continue
        seen.add(text)
        chassis.append(text)
    for value in items.order_by('motorcycle__chassis_number').values_list('motorcycle__chassis_number', flat=True):
        text = _normalize_chassis(value)
        if not text or text in seen:
            continue
        if not invoice_service.looks_like_stock_chassis(text):
            continue
        seen.add(text)
        chassis.append(text)
    for text in requested:
        if text in seen:
            continue
        seen.add(text)
        chassis.append(text)
    return Response({'chassis': chassis})


def _print_model_rates(item, bike):
    """Exclusive, sales tax, NEV (levy), and inclusive from the model's price list."""
    price = None
    if bike:
        price = invoice_service.get_price_for_motorcycle(bike)
    if not price:
        model_id = getattr(bike, 'product_model_id', None) if bike else None
        if not model_id:
            code = (item.item_code or '').strip()
            name = (item.item_name or '').strip()
            product = None
            if code:
                product = ProductModel.objects.filter(item_code__iexact=code).first()
            if not product and name:
                product = ProductModel.objects.filter(model_name__iexact=name).first()
            if not product and name:
                needle = name.upper()
                for pm in ProductModel.objects.all():
                    mname = (pm.model_name or '').strip().upper()
                    if mname and mname in needle:
                        product = pm
                        break
            if product:
                model_id = product.id
        if model_id:
            color = (bike.color if bike else '') or ''
            price = invoice_service.get_price_for_model_color(model_id, color)
    if price:
        sale = float(price.base_price or 0)
        tax = float(price.tax_amount or 0)
        levy = float(price.levy_amount or 0)
        total = float(price.total_price or 0) or round(sale + tax + levy, 2)
        return sale, tax, levy, total
    inv = item.invoice
    sale = float(item.sale_value or 0) or float(inv.total_sale_value or 0)
    tax = float(item.tax_charged or 0) or float(inv.total_tax_charged or 0)
    levy = float(item.further_tax or 0) or float(inv.total_further_tax or 0)
    total = float(item.total_amount or 0) or float(inv.total_amount or 0)
    if not total:
        total = round(sale + tax + levy, 2)
    return sale, tax, levy, total


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_print_document')])
def print_document_lookup_view(request):
    chassis = _normalize_chassis(request.GET.get('chassis'))
    request_id = request.GET.get('al') or request.GET.get('request_id')
    if not chassis:
        return Response({'detail': 'chassis query param is required.'}, status=400)
    item = (
        InvoiceItem.objects.select_related(
            'invoice', 'invoice__customer', 'motorcycle', 'motorcycle__product_model',
        )
        .filter(
            _fbr_uploaded_invoice_filter(),
            motorcycle__chassis_number__iexact=chassis,
            motorcycle__status=Motorcycle.SOLD,
        )
        .order_by('-invoice__datetime')
        .first()
    )
    if item and item.invoice:
        inv = item.invoice
        bike = item.motorcycle
        sale_value, tax_charged, further_tax, total = _print_model_rates(item, bike)
        fbr_no = (inv.fbr_invoice_number or '').strip()
        qr_b64 = ''
        if fbr_no:
            try:
                qr_b64 = invoice_service.generate_qr_code_base64(fbr_no)
            except Exception:
                qr_b64 = ''
        payload = {
            'invoice_number': inv.invoice_number,
            'serial_number': str(inv.id or ''),
            'fbr_invoice_number': fbr_no,
            'qr_code_base64': qr_b64,
            'sync_status': inv.sync_status,
            'datetime': inv.datetime,
            'buyer': inv.customer.name if inv.customer else '',
            'buyer_cnic': inv.customer.cnic if inv.customer else '',
            'father_name': (inv.customer.father_name if inv.customer else '') or '',
            'address': (inv.customer.address if inv.customer else '') or '',
            'chassis': bike.chassis_number if bike else chassis,
            'engine': bike.engine_number if bike else '',
            'color': (bike.color if bike else '') or '',
            'year': (bike.year if bike else '') or '',
            'model': item.item_name or '',
            'total': total,
            'sale_value': sale_value,
            'tax_charged': tax_charged,
            'further_tax': further_tax,
            'organization': _print_organization(),
        }
        if request_id:
            payload = _apply_authority_request(payload, chassis, request_id)
        return Response(payload)

    bike = (
        Motorcycle.objects
        .select_related('product_model')
        .filter(chassis_number__iexact=chassis)
        .first()
    )
    row = _authority_request_row(chassis, request_id) or (
        None if request_id else _latest_authority_request(chassis)
    )
    if not bike and not row:
        return Response({'detail': 'No sold FBR invoice found for that chassis.'}, status=404)
    payload = _payload_from_bike(chassis, bike)
    if row:
        payload = _apply_authority_request(payload, chassis, request_id, row=row)
    return Response(payload)


def _honda_layout_path(filename='honda_invoice_positions.json'):
    folder = Path(settings.BASE_DIR) / 'data'
    folder.mkdir(parents=True, exist_ok=True)
    return folder / filename


_HONDA_FONT_FAMILIES = {
    'Arial, Helvetica, sans-serif',
    '"Jameel Noori Nastaleeq", serif',
    'Calibri, Arial, sans-serif',
    'Times New Roman, Times, serif',
    'Georgia, serif',
    'Verdana, Geneva, sans-serif',
    'Consolas, "Courier New", monospace',
    '"Courier New", Courier, monospace',
}
_HONDA_COLOR = re.compile(r'^#[0-9A-Fa-f]{6}$')


def _pad_layout_view(request, filename):
    """Saved drag positions and text style for a Honda print pad."""
    path = _honda_layout_path(filename)
    if request.method == 'GET':
        if not path.exists():
            return Response({})
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError):
            data = {}
        return Response(data if isinstance(data, dict) else {})
    payload = request.data if isinstance(request.data, dict) else {}
    cleaned = {}
    for key, value in payload.items():
        if not isinstance(key, str) or not isinstance(value, dict):
            continue
        entry = {}
        try:
            if value.get('left') is not None and value.get('top') is not None:
                entry['left'] = round(float(value.get('left')), 2)
                entry['top'] = round(float(value.get('top')), 2)
        except (TypeError, ValueError):
            pass
        try:
            font_size = float(value.get('fontSize'))
            if 6 <= font_size <= 36:
                entry['fontSize'] = round(font_size, 1)
        except (TypeError, ValueError):
            pass
        try:
            size_inch = float(value.get('sizeInch'))
            if 0.7 <= size_inch <= 1.0:
                entry['sizeInch'] = round(size_inch, 2)
        except (TypeError, ValueError):
            pass
        color = value.get('color')
        if isinstance(color, str) and _HONDA_COLOR.match(color.strip()):
            entry['color'] = color.strip()
        family = value.get('fontFamily')
        if isinstance(family, str) and family in _HONDA_FONT_FAMILIES:
            entry['fontFamily'] = family
        weight = value.get('fontWeight')
        if weight in ('bold', '700', 700, 'normal', '400', 400):
            entry['fontWeight'] = 'bold' if weight in ('bold', '700', 700) else 'normal'
        style = value.get('fontStyle')
        if style in ('italic', 'normal'):
            entry['fontStyle'] = style
        deco = value.get('textDecoration')
        if deco in ('underline', 'none'):
            entry['textDecoration'] = deco
        try:
            width_mm = float(value.get('widthMm'))
            if 12 <= width_mm <= 45:
                entry['widthMm'] = round(width_mm, 1)
        except (TypeError, ValueError):
            pass
        html = value.get('richHtml')
        if isinstance(html, str) and len(html) <= 20000:
            entry['richHtml'] = html
        text = value.get('richText')
        if isinstance(text, str) and len(text) <= 2000:
            entry['richText'] = text
        if entry:
            cleaned[key] = entry
    path.write_text(json.dumps(cleaned, indent=2), encoding='utf-8')
    return Response(cleaned)


@api_view(['GET', 'PUT'])
@permission_classes([HasPortalPermission('view_print_document')])
def honda_invoice_layout_view(request):
    """Saved drag positions and text style for Honda invoice-pad print fields."""
    return _pad_layout_view(request, 'honda_invoice_positions.json')


@api_view(['GET', 'PUT'])
@permission_classes([HasPortalPermission('view_print_document')])
def honda_authority_layout_view(request):
    """Saved drag positions and text style for Honda authority-letter print fields."""
    return _pad_layout_view(request, 'honda_authority_positions.json')
