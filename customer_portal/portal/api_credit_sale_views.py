"""Credit sale entry. Writes only credit and finance tables.

Old Running Credit writes credit_sales, credit_sale_items, and buyer_ledger.
Advanced Separate Finance writes one finance_credit_sales account plus its
finance_ledger debit and optional down-payment credit. Inventory status and
FBR invoices are left unchanged.
"""

import calendar
import datetime as dt

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from . import invoice_service
from .api_permissions import HasAnyPortalPermission
from .db_utils import refresh_pk_after_insert
from .credit_account_service import activate_credit_account
from .credit_return_service import (
    chassis_is_returned, create_credit_return, list_returnable_sales, list_returns,
    returned_chassis_set,
)
from .models import (
    BuyerLedger, CreditSale, CreditSaleItem, Customer, FinanceCreditSale,
    FinanceLedger,     Motorcycle, Price,
)

_WRITE = HasAnyPortalPermission('manage_finance_sales', 'view_sales')
ADVANCE_MODES = ('Cash', 'Bank Transfer', 'Credit Card', 'Cheque', 'Online/Other')


def _parse_duration(raw):
    text = (raw or '').strip()
    if not text:
        return 0, 0
    if ',' in text:
        parts = text.split(',')
        if len(parts) != 2:
            raise ValueError("Invalid format. Use 'Months,Days' (e.g., 1,15)")
        months = int(parts[0].strip() or 0)
        days = int(parts[1].strip() or 0)
    else:
        months = int(text)
        days = 0
    if months < 0 or days < 0:
        raise ValueError('Duration cannot be negative.')
    return months, days


def _format_duration(months, days):
    parts = []
    if months > 0:
        parts.append(f"{months} month{'' if months == 1 else 's'}")
    if days > 0:
        parts.append(f"{days} day{'' if days == 1 else 's'}")
    return ' '.join(parts) if parts else '0 days'


def _add_months(source, months):
    month_index = source.month - 1 + months
    year = source.year + month_index // 12
    month = month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return dt.date(year, month, min(source.day, last_day))


def _as_date(value):
    text = (value or '').strip()
    if not text:
        return timezone.localdate()
    return dt.date.fromisoformat(text[:10])


def _as_datetime(value):
    day = _as_date(value)
    return timezone.make_aware(dt.datetime.combine(day, dt.time.min))


def _money(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        raise ValueError('Enter a valid amount.')


def _chassis_taken(chassis):
    key = (chassis or '').strip()
    if not key:
        return False
    if chassis_is_returned(key):
        return False
    if CreditSaleItem.objects.filter(chassis_number__iexact=key).exists():
        return True
    return FinanceCreditSale.objects.filter(chassis_no__iexact=key).exists()


@api_view(['GET'])
@permission_classes([_WRITE])
def credit_sale_buyers_view(request):
    query = (request.GET.get('q') or '').strip()
    if not query:
        return Response({'buyers': []})
    rows = Customer.objects.filter(is_deleted=False).filter(
        Q(name__icontains=query) | Q(phone__icontains=query) | Q(cnic__icontains=query)
    ).order_by('name')[:20]
    return Response({'buyers': [
        {
            'id': c.id,
            'name': c.name,
            'type': c.type,
            'buyer_type': 'Dealer' if c.type == Customer.DEALER else 'Customer',
            'phone': c.phone or 'N/A',
            'cnic': c.cnic or 'N/A',
        }
        for c in rows
    ]})


@api_view(['GET'])
@permission_classes([_WRITE])
def credit_sale_chassis_view(request):
    """In-stock chassis for the credit-sale dropdown.

    Returns every IN_STOCK motorcycle that is not already on a credit or
    finance sale. Optional ``q`` narrows the list by chassis substring;
    without ``q`` the full stock list is returned so the form can show a
    dropdown on focus.

    Sold chassis are filtered in Python (not SQL ``EXCLUDE … IN``) because
    Motorcycle / CreditSaleItem / FinanceCreditSale chassis columns use
    different MySQL collations and cross-table compares raise OperationalError.
    """
    query = (request.GET.get('q') or '').strip()
    returned = returned_chassis_set()
    sold = {
        (c or '').strip().upper()
        for c in CreditSaleItem.objects.values_list('chassis_number', flat=True)
        if (c or '').strip()
    }
    sold.update(
        (c or '').strip().upper()
        for c in FinanceCreditSale.objects.values_list('chassis_no', flat=True)
        if (c or '').strip()
    )
    sold -= returned

    bikes_qs = (
        Motorcycle.objects.select_related('product_model')
        .filter(status=Motorcycle.IN_STOCK)
        .order_by('chassis_number')
    )
    if query:
        bikes_qs = bikes_qs.filter(chassis_number__icontains=query)

    bikes = [
        bike for bike in bikes_qs
        if (bike.chassis_number or '').strip().upper() not in sold
        and invoice_service.looks_like_stock_chassis(bike.chassis_number)
    ]
    if query:
        bikes = bikes[:50]

    model_ids = {bike.product_model_id for bike in bikes if bike.product_model_id}
    price_by_model = {}
    if model_ids:
        for price in (
            Price.objects
            .filter(product_model_id__in=model_ids, expiration_date__isnull=True)
            .order_by('id')
        ):
            price_by_model[price.product_model_id] = price

    results = []
    for bike in bikes:
        price = price_by_model.get(bike.product_model_id)
        results.append({
            'chassis': bike.chassis_number,
            'model': bike.product_model.model_name if bike.product_model_id else 'Unknown',
            'color': bike.color or '',
            'cash_price': float(price.total_price) if price and price.total_price is not None else 0.0,
            'engine_no': bike.engine_number or '',
        })
    return Response({'chassis': results})


def _latest_buyer_balance(buyer_id):
    last = BuyerLedger.objects.select_for_update().filter(customer_id=buyer_id).order_by('-id').first()
    return float(last.balance) if last else 0.0


def _create_old_sale(customer, sale_dt, months, days, advance, advance_mode, items):
    now = timezone.now()
    total_credit = sum(item['credit_price'] for item in items)
    total_cash = sum(item['cash_price'] for item in items)
    sale = CreditSale(
        sale_date=sale_dt,
        customer=customer,
        buyer_type='Dealer' if customer.type == Customer.DEALER else 'Customer',
        duration_months=months,
        duration_days=days,
        total_cash_price=total_cash,
        total_credit_price=total_credit,
        advance_payment=advance,
        advance_payment_mode=advance_mode,
        remaining_amount=total_credit - advance,
        status=CreditSale.ACTIVE,
        created_at=now,
    )
    sale.save()
    refresh_pk_after_insert(sale)

    balance = _latest_buyer_balance(customer.id)
    commitment = ''
    if months > 0 or days > 0:
        commitment = f"Customer committed to clear payment within {_format_duration(months, days)}."

    for item in items:
        if _chassis_taken(item['chassis_number']):
            raise ValueError(f"Chassis {item['chassis_number']} already sold on credit.")
        row = CreditSaleItem(
            sale=sale,
            chassis_number=item['chassis_number'],
            model=item['model'] or None,
            color=item['color'] or None,
            cash_price=item['cash_price'],
            credit_price=item['credit_price'],
        )
        row.save()
        refresh_pk_after_insert(row)

        balance += item['credit_price']
        desc = f"Motorcycle Sale - {item['model'] or 'Unknown'} - Chassis No: {item['chassis_number']}"
        if commitment:
            desc = f"{desc}\n{commitment}"
        if item['description']:
            desc = f"{desc}\n{item['description']}"
        entry = BuyerLedger(
            date=sale_dt,
            customer=customer,
            chassis_number=item['chassis_number'],
            description=desc[:255],
            debit=item['credit_price'],
            credit=0.0,
            balance=balance,
            reference_id=sale.id,
            reference_type='SALE',
            created_at=now,
        )
        entry.save()
        refresh_pk_after_insert(entry)

    if advance > 0:
        balance -= advance
        mode_suffix = f" (via {advance_mode})" if advance_mode else ''
        entry = BuyerLedger(
            date=sale_dt,
            customer=customer,
            description=f"Advance Payment Received - Invoice #{sale.id}{mode_suffix}"[:255],
            debit=0.0,
            credit=advance,
            balance=balance,
            reference_id=sale.id,
            reference_type='PAYMENT',
            created_at=now,
        )
        entry.save()
        refresh_pk_after_insert(entry)

    return {
        'kind': 'old',
        'id': sale.id,
        'message': 'Old credit sale processed and running balance updated.',
        'remaining': sale.remaining_amount,
    }


def _create_finance_sale(customer, sale_dt, due_dt, months, days, advance, advance_mode, item):
    now = timezone.now()
    count = FinanceCreditSale.objects.count()
    sale_id = f"FIN-{timezone.localtime(now).strftime('%Y%m%d')}-{count + 1:03d}"
    total_days = (months * 30) + days
    effective_months = total_days / 30.0 if total_days > 0 else 0
    remaining = item['credit_price'] - advance
    installment = remaining / effective_months if effective_months > 0 else 0
    sale = FinanceCreditSale(
        sale_id=sale_id,
        customer=customer,
        customer_name=customer.name,
        chassis_no=item['chassis_number'],
        engine_no=item.get('engine_no') or None,
        model=item['model'] or None,
        cash_price=item['cash_price'],
        credit_price=item['credit_price'],
        down_payment=advance,
        down_payment_method=advance_mode or 'Cash',
        duration_months=months,
        duration_days=days,
        installment_amount=installment,
        sale_date=sale_dt,
        due_date=due_dt,
        remaining_balance=remaining,
        status=FinanceCreditSale.ACTIVE,
        credit_type='Advanced Separate Finance',
        notes=item['description'] or None,
        created_at=now,
    )
    sale.save()
    refresh_pk_after_insert(sale)

    desc = f"Motorcycle Finance - {sale.model or 'Unknown'} - Chassis: {sale.chassis_no}"
    if sale.engine_no:
        desc = f"{desc}\nEngine No: {sale.engine_no}"
    if months > 0 or days > 0:
        desc = f"{desc}\nCustomer committed to clear payment within {_format_duration(months, days)}."
    debit = FinanceLedger(
        ledger_id=f"L-{sale.sale_id}",
        customer=customer,
        sale=sale,
        entry_type='DEBIT',
        description=desc[:500],
        debit=sale.credit_price,
        credit=0.0,
        balance=sale.credit_price,
        entry_date=sale_dt,
        created_at=now,
    )
    debit.save()
    refresh_pk_after_insert(debit)

    if advance > 0:
        mode_suffix = f" (via {advance_mode})" if advance_mode else ''
        note = f"\nNote: {item['description']}" if item['description'] else ''
        credit = FinanceLedger(
            ledger_id=f"L-{sale.sale_id}-DP",
            customer=customer,
            sale=sale,
            entry_type='CREDIT',
            description=f"Down Payment Received - {sale.sale_id}{mode_suffix}{note}"[:500],
            debit=0.0,
            credit=advance,
            balance=remaining,
            entry_date=sale_dt,
            created_at=now,
        )
        credit.save()
        refresh_pk_after_insert(credit)

    return {
        'kind': 'advanced',
        'id': sale.id,
        'sale_id': sale.sale_id,
        'message': f'Advanced Finance account {sale.sale_id} created successfully.',
        'remaining': remaining,
        'installment': installment,
    }


@api_view(['POST'])
@permission_classes([_WRITE])
def credit_account_activate_view(request):
    data = request.data or {}
    try:
        result = activate_credit_account(data.get('kind') or data.get('type'), data.get('id'))
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=400)
    return Response({
        **result,
        'message': f"{result['label']} is now {result['status']}.",
    })


@api_view(['POST'])
@permission_classes([_WRITE])
def credit_sale_create_view(request):
    data = request.data or {}
    method = (data.get('credit_method') or 'old').strip().lower()
    if method not in ('old', 'advanced'):
        return Response({'detail': 'Choose Old Running Credit or Advanced Separate Finance.'}, status=400)
    try:
        buyer_id = int(data.get('buyer_id') or 0)
    except (TypeError, ValueError):
        buyer_id = 0
    customer = Customer.objects.filter(id=buyer_id, is_deleted=False).first()
    if not customer:
        return Response({'detail': 'Please select a valid buyer from suggestions.'}, status=400)

    try:
        months, days = (0, 0) if method == 'old' else _parse_duration(data.get('duration'))
        advance = _money(data.get('advance'))
        sale_day = _as_date(data.get('sale_date'))
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=400)
    if advance < 0:
        return Response({'detail': 'Advance cannot be negative.'}, status=400)
    if method == 'advanced' and months <= 0 and days <= 0:
        return Response({'detail': 'Enter a duration for Advanced Separate Finance.'}, status=400)

    advance_mode = data.get('advance_mode') or 'Cash'
    if advance_mode not in ADVANCE_MODES:
        advance_mode = 'Cash'

    raw_items = data.get('items') or []
    items = []
    seen = set()
    for raw in raw_items:
        chassis = (raw.get('chassis_number') or '').strip().upper()
        if not chassis:
            continue
        if not invoice_service.looks_like_stock_chassis(chassis):
            return Response(
                {'detail': f'{chassis} is not a valid chassis number. Date values cannot be sold.'},
                status=400,
            )
        if chassis in seen:
            return Response({'detail': f'Chassis {chassis} is listed more than once.'}, status=400)
        seen.add(chassis)
        try:
            cash_price = _money(raw.get('cash_price'))
            credit_price = _money(raw.get('credit_price'))
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=400)
        items.append({
            'chassis_number': chassis,
            'model': (raw.get('model') or '').strip(),
            'color': (raw.get('color') or '').strip(),
            'description': (raw.get('description') or '').strip(),
            'cash_price': cash_price,
            'credit_price': credit_price,
            'engine_no': (raw.get('engine_no') or '').strip(),
        })
    if not items:
        return Response({'detail': 'Add at least one motorcycle.'}, status=400)

    total_price = round(sum(item['credit_price'] for item in items), 2)
    if round(advance, 2) > total_price:
        return Response(
            {'detail': 'Advance cannot be greater than the total price of the bike purchased.'},
            status=400,
        )

    is_customer = customer.type != Customer.DEALER
    if method == 'advanced' and len(items) > 1:
        return Response({'detail': 'Advanced Separate Finance handles each motorcycle as an independent account.'}, status=400)
    if is_customer and len(items) > 1:
        return Response({'detail': 'Customers can only purchase one motorcycle on credit.'}, status=400)

    due_day = _add_months(sale_day, months) + dt.timedelta(days=days)
    sale_dt = _as_datetime(sale_day.isoformat())
    due_dt = _as_datetime(due_day.isoformat())

    try:
        with transaction.atomic():
            if method == 'advanced':
                result = _create_finance_sale(customer, sale_dt, due_dt, months, days, advance, advance_mode, items[0])
            else:
                result = _create_old_sale(customer, sale_dt, months, days, advance, advance_mode, items)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=400)
    return Response(result, status=201)


@api_view(['GET'])
@permission_classes([_WRITE])
def credit_return_open_view(request):
    query = (request.GET.get('q') or '').strip()
    return Response({'sales': list_returnable_sales(query)})


@api_view(['GET', 'POST'])
@permission_classes([_WRITE])
def credit_returns_view(request):
    if request.method == 'GET':
        return Response({'returns': list_returns()})
    data = request.data or {}
    user_id = getattr(getattr(request, 'user', None), 'id', None)
    try:
        row = create_credit_return(
            data.get('kind'),
            data.get('sale_id'),
            data.get('chassis_number') or data.get('chassis'),
            data.get('reason') or '',
            created_by_id=user_id,
        )
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=400)
    return Response({'return': row, 'message': f"Returned {row['chassis_number']}."}, status=201)
