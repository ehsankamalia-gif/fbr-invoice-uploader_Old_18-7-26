"""Bank statements for old running credit and advance finance ledgers."""

import datetime as dt

from django.utils import timezone

from .models import BuyerLedger, Customer, FinanceLedger
from .organization_service import organization_name


def _money(value):
    return float(value or 0)


def _aware(value):
    if not value:
        return timezone.now()
    if timezone.is_naive(value):
        return timezone.make_aware(value, timezone.get_current_timezone())
    return value


def _local_date(value):
    if not value:
        return None
    value = _aware(value)
    return timezone.localtime(value).date()


def _parse_date(raw):
    raw = (raw or '').strip()
    if not raw:
        return None
    try:
        return dt.date.fromisoformat(raw)
    except ValueError:
        return None


def _party_type_label(customer):
    if customer and customer.type == Customer.DEALER:
        return 'Dealer'
    return 'Customer'


def _party_payload(customer):
    if customer is None:
        return None
    return {
        'id': customer.id,
        'name': customer.name or '',
        'phone': customer.phone or '',
        'cnic': customer.cnic or '',
        'business_name': customer.business_name or '',
        'type': customer.type or Customer.INDIVIDUAL,
        'party_type': _party_type_label(customer),
        'is_deleted': bool(customer.is_deleted),
    }


def statement_parties():
    ledger_ids = set(BuyerLedger.objects.values_list('customer_id', flat=True))
    ledger_ids.update(FinanceLedger.objects.values_list('customer_id', flat=True))
    customers = Customer.objects.filter(is_deleted=False).order_by('name', 'id')
    extra = Customer.objects.filter(id__in=ledger_ids, is_deleted=True).order_by('name', 'id')
    seen = set()
    parties = []
    for customer in list(customers) + list(extra):
        if customer.id in seen:
            continue
        seen.add(customer.id)
        payload = _party_payload(customer)
        payload['has_transactions'] = customer.id in ledger_ids
        parties.append(payload)
    return parties


def _collect_rows(customer_id=None):
    finance_qs = FinanceLedger.objects.select_related('customer', 'sale').all()
    old_qs = BuyerLedger.objects.select_related('customer').all()
    if customer_id:
        finance_qs = finance_qs.filter(customer_id=customer_id)
        old_qs = old_qs.filter(customer_id=customer_id)

    rows = []
    for entry in finance_qs:
        customer = entry.customer
        sale = entry.sale
        chassis = ''
        if sale and sale.chassis_no:
            chassis = sale.chassis_no
        reference = entry.ledger_id or (sale.sale_id if sale else f'FIN-{entry.id}')
        when = _aware(entry.entry_date)
        rows.append({
            'source': 'finance',
            'source_id': entry.id,
            'sort_dt': when,
            'date': when.isoformat(),
            'local_date': _local_date(when),
            'description': (entry.description or entry.entry_type or 'Finance transaction').strip(),
            'debit': _money(entry.debit),
            'credit': _money(entry.credit),
            'customer_id': entry.customer_id,
            'customer_name': (customer.name if customer else '') or '',
            'party_type': _party_type_label(customer),
            'account': 'Finance',
            'chassis': chassis,
            'reference': reference,
            'phone': (customer.phone if customer else '') or '',
        })
    for entry in old_qs:
        customer = entry.customer
        if entry.reference_type or entry.reference_id:
            reference = f"{entry.reference_type or 'REF'}-{entry.reference_id or ''}".strip('-')
        else:
            reference = f'OLD-{entry.id}'
        when = _aware(entry.date)
        rows.append({
            'source': 'old',
            'source_id': entry.id,
            'sort_dt': when,
            'date': when.isoformat(),
            'local_date': _local_date(when),
            'description': (entry.description or 'Old credit transaction').strip(),
            'debit': _money(entry.debit),
            'credit': _money(entry.credit),
            'customer_id': entry.customer_id,
            'customer_name': (customer.name if customer else '') or '',
            'party_type': _party_type_label(customer),
            'account': 'Old Credit',
            'chassis': entry.chassis_number or '',
            'reference': reference,
            'phone': (customer.phone if customer else '') or '',
        })

    rows.sort(key=lambda row: (row['sort_dt'], row['source'], row['source_id']))

    party_balances = {}
    combined_balance = 0.0
    for row in rows:
        change = row['debit'] - row['credit']
        party_balances[row['customer_id']] = party_balances.get(row['customer_id'], 0.0) + change
        combined_balance += change
        row['party_balance'] = party_balances[row['customer_id']]
        row['combined_balance'] = combined_balance
    return rows


def _matches_filters(row, *, from_date, to_date, party_type, account, search):
    local_day = row['local_date']
    if from_date and (local_day is None or local_day < from_date):
        return False
    if to_date and (local_day is None or local_day > to_date):
        return False
    if party_type == 'customer' and row['party_type'] != 'Customer':
        return False
    if party_type == 'dealer' and row['party_type'] != 'Dealer':
        return False
    if account == 'old' and row['account'] != 'Old Credit':
        return False
    if account == 'finance' and row['account'] != 'Finance':
        return False
    needle = (search or '').strip().lower()
    if needle:
        haystack = ' '.join([
            row['description'],
            row['customer_name'],
            row['party_type'],
            row['account'],
            row['chassis'],
            row['reference'],
            row['phone'],
        ]).lower()
        if needle not in haystack:
            return False
    return True


def _public_row(row, serial, individual):
    return {
        'serial': serial,
        'date': row['date'],
        'description': row['description'],
        'credit': row['credit'],
        'debit': row['debit'],
        'balance': row['party_balance'] if individual else row['combined_balance'],
        'party_balance': row['party_balance'],
        'combined_balance': row['combined_balance'],
        'customer_id': row['customer_id'],
        'customer_name': row['customer_name'],
        'party_type': row['party_type'],
        'account': row['account'],
        'chassis': row['chassis'],
        'reference': row['reference'],
        'source': row['source'],
        'source_id': row['source_id'],
    }


def bank_statement(
    *,
    mode='combined',
    customer_id=None,
    from_date=None,
    to_date=None,
    party_type='all',
    account='all',
    search='',
):
    individual = mode == 'individual'
    party = None
    if individual:
        if not customer_id:
            return {
                'mode': 'individual',
                'organization': organization_name(),
                'party': None,
                'parties': statement_parties(),
                'opening_balance': 0,
                'closing_balance': 0,
                'total_debit': 0,
                'total_credit': 0,
                'transaction_count': 0,
                'rows': [],
                'needs_party': True,
            }
        party = Customer.objects.filter(id=customer_id).first()
        if party is None:
            return None

    history = _collect_rows(customer_id if individual else None)
    visible = [
        row for row in history
        if _matches_filters(
            row,
            from_date=from_date,
            to_date=to_date,
            party_type=party_type,
            account=account,
            search=search,
        )
    ]

    def balance_of(row):
        if row is None:
            return 0.0
        return row['party_balance'] if individual else row['combined_balance']

    opening = 0.0
    if visible:
        first = visible[0]
        previous = None
        for row in history:
            if row is first:
                break
            previous = row
        opening = balance_of(previous)
    elif history:
        last_before = None
        for row in history:
            if from_date and row['local_date'] and row['local_date'] >= from_date:
                break
            last_before = row
        if last_before is not None:
            opening = balance_of(last_before)
        elif not from_date:
            opening = balance_of(history[-1])

    public_rows = [_public_row(row, index, individual) for index, row in enumerate(visible, start=1)]
    closing = public_rows[-1]['balance'] if public_rows else opening
    total_debit = sum(row['debit'] for row in public_rows)
    total_credit = sum(row['credit'] for row in public_rows)

    return {
        'mode': 'individual' if individual else 'combined',
        'organization': organization_name(),
        'party': _party_payload(party) if individual else None,
        'parties': statement_parties(),
        'opening_balance': opening,
        'closing_balance': closing,
        'total_debit': total_debit,
        'total_credit': total_credit,
        'transaction_count': len(public_rows),
        'history_count': len(history),
        'rows': public_rows,
        'needs_party': False,
        'filters': {
            'from_date': from_date.isoformat() if from_date else '',
            'to_date': to_date.isoformat() if to_date else '',
            'party_type': party_type or 'all',
            'account': account or 'all',
            'search': search or '',
        },
    }


def bank_statement_from_request(request):
    mode = (request.GET.get('mode') or 'combined').strip().lower()
    if mode not in ('combined', 'individual'):
        mode = 'combined'
    customer_id = request.GET.get('customer_id')
    try:
        customer_id = int(customer_id) if customer_id not in (None, '') else None
    except (TypeError, ValueError):
        customer_id = None
    party_type = (request.GET.get('party_type') or 'all').strip().lower()
    if party_type not in ('all', 'customer', 'dealer'):
        party_type = 'all'
    account = (request.GET.get('account') or 'all').strip().lower()
    if account not in ('all', 'old', 'finance'):
        account = 'all'
    return bank_statement(
        mode=mode,
        customer_id=customer_id,
        from_date=_parse_date(request.GET.get('from_date')),
        to_date=_parse_date(request.GET.get('to_date')),
        party_type=party_type,
        account=account,
        search=request.GET.get('search') or '',
    )
