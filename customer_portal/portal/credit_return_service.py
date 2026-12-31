"""Return a motorcycle from an old-running or finance credit sale."""

from django.db import transaction
from django.utils import timezone

from .db_utils import refresh_pk_after_insert
from .models import (
    BuyerLedger, CreditSale, CreditSaleItem, CreditSaleReturn, Customer,
    FinanceCreditSale, FinanceLedger, Motorcycle,
)


def returned_chassis_set():
    return {
        (c or '').strip().upper()
        for c in CreditSaleReturn.objects.values_list('chassis_number', flat=True)
        if (c or '').strip()
    }


def chassis_is_returned(chassis):
    key = (chassis or '').strip().upper()
    if not key:
        return False
    return CreditSaleReturn.objects.filter(chassis_number__iexact=key).exists()


def _matches_query(query, *parts):
    if not query:
        return True
    hay = ' '.join(str(p or '') for p in parts).upper()
    return query in hay


def _restock(chassis):
    bike = Motorcycle.objects.filter(chassis_number__iexact=chassis).first()
    if bike and bike.status != Motorcycle.IN_STOCK:
        bike.status = Motorcycle.IN_STOCK
        bike.save(update_fields=['status'])


def _latest_buyer_balance(buyer_id):
    last = BuyerLedger.objects.select_for_update().filter(customer_id=buyer_id).order_by('-id').first()
    return float(last.balance) if last else 0.0


def serialize_return(row):
    return {
        'id': row.id,
        'kind': row.kind,
        'kind_label': 'Finance' if row.kind == CreditSaleReturn.FINANCE else 'Old',
        'sale_id': row.sale_id,
        'sale_label': row.sale_label or '',
        'customer_id': row.customer_id,
        'customer_name': row.customer_name,
        'chassis_number': row.chassis_number,
        'model': row.model or '',
        'color': row.color or '',
        'credit_price': float(row.credit_price or 0),
        'remaining_reversed': float(row.remaining_reversed or 0),
        'amount_paid': float(row.amount_paid or 0),
        'reason': row.reason or '',
        'return_date': row.return_date,
    }


def list_returnable_sales(query=''):
    query = (query or '').strip().upper()
    returned = returned_chassis_set()
    rows = []

    items = CreditSaleItem.objects.select_related('sale', 'sale__customer').order_by('-sale__sale_date', '-id')
    for item in items:
        chassis = (item.chassis_number or '').strip().upper()
        if not chassis or chassis in returned:
            continue
        sale = item.sale
        customer = sale.customer if sale else None
        name = customer.name if customer else ''
        if not _matches_query(query, name, chassis, item.model, sale.id if sale else ''):
            continue
        remaining = float(sale.remaining_amount or 0) if sale else 0
        price = float(item.credit_price or 0)
        paid = max(0.0, price - remaining) if remaining <= price else max(0.0, float(sale.total_credit_price or 0) - remaining)
        rows.append({
            'kind': 'old',
            'kind_label': 'Old',
            'sale_id': sale.id if sale else None,
            'sale_label': f'OLD-{sale.id}' if sale else '',
            'customer_id': customer.id if customer else None,
            'customer_name': name,
            'chassis_number': chassis,
            'model': item.model or '',
            'color': item.color or '',
            'credit_price': price,
            'remaining': remaining,
            'amount_paid': paid,
            'status': sale.status if sale else '',
            'sale_date': sale.sale_date if sale else None,
        })

    for sale in FinanceCreditSale.objects.select_related('customer').order_by('-sale_date', '-id'):
        chassis = (sale.chassis_no or '').strip().upper()
        if not chassis or chassis in returned:
            continue
        name = sale.customer_name or (sale.customer.name if sale.customer_id else '')
        if not _matches_query(query, name, chassis, sale.model, sale.sale_id, sale.id):
            continue
        remaining = float(sale.remaining_balance or 0)
        price = float(sale.credit_price or 0)
        rows.append({
            'kind': 'finance',
            'kind_label': 'Finance',
            'sale_id': sale.id,
            'sale_label': sale.sale_id or f'FIN-{sale.id}',
            'customer_id': sale.customer_id,
            'customer_name': name,
            'chassis_number': chassis,
            'model': sale.model or '',
            'color': '',
            'credit_price': price,
            'remaining': remaining,
            'amount_paid': max(0.0, price - remaining),
            'status': sale.status,
            'sale_date': sale.sale_date,
        })

    rows.sort(key=lambda r: r.get('sale_date') or timezone.now(), reverse=True)
    return rows


def list_returns():
    return [serialize_return(row) for row in CreditSaleReturn.objects.all()[:200]]


@transaction.atomic
def create_credit_return(kind, sale_id, chassis, reason='', created_by_id=None):
    kind = (kind or '').strip().lower()
    chassis = (chassis or '').strip().upper()
    reason = (reason or '').strip()[:255]
    if kind not in (CreditSaleReturn.OLD, CreditSaleReturn.FINANCE):
        raise ValueError('Choose Old Running Credit or Finance.')
    if not chassis:
        raise ValueError('Chassis number is required.')
    if chassis_is_returned(chassis):
        raise ValueError(f'Chassis {chassis} was already returned.')
    try:
        sale_id = int(sale_id)
    except (TypeError, ValueError):
        raise ValueError('Select a valid credit sale.')

    now = timezone.now()
    if kind == CreditSaleReturn.OLD:
        record = _return_old(sale_id, chassis, reason, now, created_by_id)
    else:
        record = _return_finance(sale_id, chassis, reason, now, created_by_id)
    _restock(chassis)
    return serialize_return(record)


def _return_old(sale_id, chassis, reason, now, created_by_id):
    sale = CreditSale.objects.select_for_update().filter(id=sale_id).first()
    if sale is None:
        raise ValueError('Old credit sale was not found.')
    item = CreditSaleItem.objects.filter(sale=sale, chassis_number__iexact=chassis).first()
    if item is None:
        raise ValueError(f'Chassis {chassis} is not on this old credit sale.')
    customer = Customer.objects.filter(id=sale.customer_id).first()
    if customer is None:
        raise ValueError('Customer record was not found.')

    price = float(item.credit_price or 0)
    remaining = float(sale.remaining_amount or 0)
    reversed_remaining = min(remaining, price)
    paid = max(0.0, price - reversed_remaining)

    balance = _latest_buyer_balance(customer.id) - price
    note = f"Credit Sale Return - {item.model or 'Motorcycle'} - Chassis No: {chassis}"
    if reason:
        note = f"{note} - {reason}"
    entry = BuyerLedger(
        date=now,
        customer=customer,
        chassis_number=chassis,
        description=note[:255],
        debit=0.0,
        credit=price,
        balance=balance,
        reference_id=sale.id,
        reference_type='RETURN',
        created_at=now,
    )
    entry.save()
    refresh_pk_after_insert(entry)

    sale.remaining_amount = max(0.0, remaining - price)
    still_out = [
        row.chassis_number for row in CreditSaleItem.objects.filter(sale=sale)
        if (row.chassis_number or '').strip().upper() != chassis
        and not chassis_is_returned(row.chassis_number)
    ]
    if not still_out:
        sale.remaining_amount = 0
        sale.status = CreditSale.CLOSED
    sale.save(update_fields=['remaining_amount', 'status'])

    record = CreditSaleReturn(
        kind=CreditSaleReturn.OLD,
        sale_id=sale.id,
        sale_label=f'OLD-{sale.id}',
        customer_id=customer.id,
        customer_name=customer.name,
        chassis_number=chassis,
        model=item.model or '',
        color=item.color or '',
        credit_price=price,
        remaining_reversed=reversed_remaining,
        amount_paid=paid,
        reason=reason,
        return_date=now,
        created_by_id=created_by_id,
    )
    record.save()
    _release_old_item(item, chassis, record.id)
    return record


def _release_old_item(item, chassis, return_id):
    """Free the unique chassis on credit_sale_items so it can be sold again."""
    suffix = f'#R{return_id}'
    keep = max(8, 50 - len(suffix))
    item.chassis_number = f'{(chassis or "")[:keep]}{suffix}'
    item.save(update_fields=['chassis_number'])


def _return_finance(sale_id, chassis, reason, now, created_by_id):
    sale = FinanceCreditSale.objects.select_for_update().filter(id=sale_id).first()
    if sale is None:
        raise ValueError('Finance credit sale was not found.')
    if (sale.chassis_no or '').strip().upper() != chassis:
        raise ValueError(f'Chassis {chassis} is not on this finance sale.')
    customer = Customer.objects.filter(id=sale.customer_id).first()
    if customer is None:
        raise ValueError('Customer record was not found.')

    price = float(sale.credit_price or 0)
    remaining = float(sale.remaining_balance or 0)
    reversed_remaining = min(remaining, price)
    paid = max(0.0, price - remaining)
    last = FinanceLedger.objects.select_for_update().filter(sale=sale).order_by('-id').first()
    balance = float(last.balance if last else remaining) - price

    note = f"Credit Sale Return - {sale.model or 'Motorcycle'} - Chassis: {chassis}"
    if reason:
        note = f"{note} - {reason}"
    entry = FinanceLedger(
        ledger_id=f"L-{sale.sale_id}-RET"[:50],
        customer=customer,
        sale=sale,
        entry_type='CREDIT',
        description=note[:500],
        debit=0.0,
        credit=price,
        balance=balance,
        entry_date=now,
        created_at=now,
    )
    entry.save()
    refresh_pk_after_insert(entry)

    sale.remaining_balance = 0
    sale.status = FinanceCreditSale.CLOSED
    sale.save(update_fields=['remaining_balance', 'status'])

    record = CreditSaleReturn(
        kind=CreditSaleReturn.FINANCE,
        sale_id=sale.id,
        sale_label=sale.sale_id or f'FIN-{sale.id}',
        customer_id=customer.id,
        customer_name=sale.customer_name or customer.name,
        chassis_number=chassis,
        model=sale.model or '',
        color='',
        credit_price=price,
        remaining_reversed=reversed_remaining,
        amount_paid=paid,
        reason=reason,
        return_date=now,
        created_by_id=created_by_id,
    )
    record.save()
    return record
