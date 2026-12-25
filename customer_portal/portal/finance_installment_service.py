"""Record finance installments the same way the desktop recovery form does.

Desktop create_finance_installment:
- auto-generates PAY-YYYYMMDD-NNN
- rejects a payment above the remaining balance
- lowers the finance sale remaining balance and closes the account at zero
- writes a CREDIT finance_ledger row
- queues the installment-received SMS
"""

import datetime as dt
import logging
import re

from django.db import connection, transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from .db_utils import refresh_pk_after_insert
from .models import Customer, FinanceCreditSale, FinanceInstallment, FinanceLedger

logger = logging.getLogger(__name__)

PAYMENT_MODES = ('Cash', 'Bank Transfer', 'Credit Card', 'Cheque', 'Online/Other')


def serialize_account(sale):
    paid = float(sale.credit_price or 0) - float(sale.remaining_balance or 0)
    due = sale.due_date
    sale_date = sale.sale_date
    return {
        'id': sale.id,
        'sale_id': sale.sale_id,
        'customer_id': sale.customer_id,
        'customer_name': sale.customer_name,
        'model': sale.model or '',
        'chassis_no': sale.chassis_no or '',
        'engine_no': sale.engine_no or 'N/A',
        'sale_date': sale_date.isoformat() if sale_date else None,
        'due_date': due.isoformat() if due else None,
        'credit_price': float(sale.credit_price or 0),
        'paid_amount': paid,
        'remaining_balance': float(sale.remaining_balance or 0),
        'installment_amount': float(sale.installment_amount or 0),
        'status': sale.status,
        'label': (
            f"{sale.sale_id} | {sale.model or 'N/A'} | Ch#: {sale.chassis_no or 'N/A'} | "
            f"Bal: {float(sale.remaining_balance or 0):,.0f}"
        ),
    }


def customer_active_accounts(customer_id):
    sales = FinanceCreditSale.objects.filter(
        customer_id=customer_id,
    ).exclude(status=FinanceCreditSale.CLOSED).order_by('-sale_date')
    return [serialize_account(sale) for sale in sales]


def _money(value, field_name):
    try:
        amount = float(value)
    except (TypeError, ValueError):
        raise ValueError(f'Enter a valid {field_name}.')
    return amount


def _as_datetime(value):
    if not value:
        return timezone.now()
    text = str(value).strip()
    parsed = parse_datetime(text)
    if parsed:
        if timezone.is_naive(parsed):
            return timezone.make_aware(parsed)
        return parsed
    day = parse_date(text[:10])
    if not day:
        raise ValueError('Enter a valid payment date.')
    return timezone.make_aware(dt.datetime.combine(day, dt.time.min))


def _next_payment_id():
    count = FinanceInstallment.objects.count()
    stamp = timezone.localtime().strftime('%Y%m%d')
    n = count + 1
    candidate = f'PAY-{stamp}-{n:03d}'
    while FinanceInstallment.objects.filter(payment_id=candidate).exists():
        n += 1
        candidate = f'PAY-{stamp}-{n:03d}'
    return candidate


def _ledger_description(sale, payment_method, reference_no, notes):
    mode_suffix = f' (via {payment_method})' if payment_method else ''
    desc = f'Installment Received - {sale.sale_id}{mode_suffix}'
    if reference_no and str(reference_no).strip():
        desc += f'\nRef: {str(reference_no).strip()}'
    if notes and str(notes).strip():
        desc += f'\nNote: {str(notes).strip()}'
    return desc[:500]


def _reopen_status(sale):
    if float(sale.remaining_balance or 0) <= 0:
        sale.status = FinanceCreditSale.CLOSED
        return
    due = sale.due_date
    if due and due < timezone.now():
        sale.status = FinanceCreditSale.OVERDUE
    else:
        sale.status = FinanceCreditSale.ACTIVE


def _parse_entry(data, fallback=None):
    amount = _money(
        data.get('paid_amount', getattr(fallback, 'paid_amount', 0) if fallback else 0),
        'amount',
    )
    penalty = _money(
        data.get('penalty_amount', getattr(fallback, 'penalty_amount', 0) if fallback else 0) or 0,
        'penalty',
    )
    discount = _money(
        data.get('discount_amount', getattr(fallback, 'discount_amount', 0) if fallback else 0) or 0,
        'discount',
    )
    if amount < 0 or penalty < 0 or discount < 0:
        raise ValueError('Amount, penalty, and discount cannot be negative.')
    entered = [value for value in (amount, penalty, discount) if value > 0]
    if len(entered) != 1:
        raise ValueError('Add amount, penalty, or discount one at a time.')
    return amount, penalty, discount


def _apply_entry(sale, amount, penalty, discount):
    remaining = float(sale.remaining_balance or 0)
    if penalty > 0:
        sale.remaining_balance = remaining + penalty
        if sale.status == FinanceCreditSale.CLOSED:
            _reopen_status(sale)
        sale.save(update_fields=['remaining_balance', 'status'])
        return
    reduction = amount or discount
    label = 'Discount' if discount > 0 else 'Payment amount'
    if reduction > remaining + 0.01:
        raise ValueError(
            f'{label} exceeds the remaining balance (Rs. {remaining:,.2f}).'
        )
    sale.remaining_balance = remaining - reduction
    if sale.remaining_balance <= 0:
        sale.remaining_balance = 0
        sale.status = FinanceCreditSale.CLOSED
    sale.save(update_fields=['remaining_balance', 'status'])


def _reverse_entry(sale, installment):
    amount, penalty, discount = _entry_amounts(installment)
    remaining = float(sale.remaining_balance or 0)
    if penalty > 0:
        sale.remaining_balance = max(remaining - penalty, 0)
    else:
        sale.remaining_balance = remaining + (amount or discount)
    _reopen_status(sale)
    sale.save(update_fields=['remaining_balance', 'status'])


def _apply_payment(sale, amount):
    _apply_entry(sale, amount, 0, 0)


def _reverse_payment(sale, amount):
    sale.remaining_balance = float(sale.remaining_balance or 0) + float(amount or 0)
    _reopen_status(sale)
    sale.save(update_fields=['remaining_balance', 'status'])


def _normalize_pk_mobile(phone):
    digits = re.sub(r'\D', '', str(phone or ''))
    if len(digits) == 11 and digits.startswith('03'):
        return digits
    if len(digits) == 12 and digits.startswith('923'):
        return '0' + digits[2:]
    if len(digits) == 10 and digits.startswith('3'):
        return '0' + digits
    return digits


def _queue_sms(installment, sale):
    """Queue the same installment-received SMS the desktop app sends."""
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                'SELECT is_enabled, finance_sale_installment_sms_enabled, finance_installment_template '
                'FROM sms_configurations LIMIT 1'
            )
            row = cursor.fetchone()
            if not row or not row[0] or not row[1]:
                return
            template = row[2] or (
                'Dear {customer}, installment of Rs. {amount} received for {sale_id}. New balance: Rs. {balance}.'
            )
            cursor.execute('SELECT name, phone FROM customers WHERE id = %s', [installment.customer_id])
            customer = cursor.fetchone()
            if not customer:
                return
            phone = _normalize_pk_mobile(customer[1])
            if not phone:
                return
            recorded = (
                float(installment.paid_amount or 0)
                or float(getattr(installment, 'penalty_amount', 0) or 0)
                or float(getattr(installment, 'discount_amount', 0) or 0)
            )
            message = template.format(
                customer=customer[0] or f'Customer #{installment.customer_id}',
                amount=recorded,
                sale_id=getattr(sale, 'sale_id', 'N/A'),
                balance=float(getattr(sale, 'remaining_balance', 0) or 0),
            )
            cursor.execute(
                'INSERT INTO sms_queue (channel, phone_number, message, status, retry_count, max_retries, '
                'is_read, response_received, created_at) '
                'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)',
                ['SMS', phone, message[:1000], 'PENDING', 0, 3, 0, 0, timezone.now()],
            )
    except Exception as exc:
        logger.error('Error queueing finance installment SMS for %s: %s', installment.payment_id, exc, exc_info=True)


def _entry_amounts(installment):
    amount = float(installment.paid_amount or 0)
    penalty = float(getattr(installment, 'penalty_amount', 0) or 0)
    discount = float(getattr(installment, 'discount_amount', 0) or 0)
    return amount, penalty, discount


def _ledger_entry_values(installment, sale):
    amount, penalty, discount = _entry_amounts(installment)
    ref_suffix = ''
    if installment.reference_no and str(installment.reference_no).strip():
        ref_suffix = f'\nRef: {str(installment.reference_no).strip()}'
    if penalty > 0:
        return {
            'entry_type': 'DEBIT',
            'description': f'Late Payment Penalty - {sale.sale_id}{ref_suffix}'[:500],
            'debit': penalty,
            'credit': 0.0,
        }
    if discount > 0:
        return {
            'entry_type': 'CREDIT',
            'description': f'Early Payment Discount - {sale.sale_id}{ref_suffix}'[:500],
            'debit': 0.0,
            'credit': discount,
        }
    return {
        'entry_type': 'CREDIT',
        'description': _ledger_description(
            sale, installment.payment_method, installment.reference_no, installment.notes,
        ),
        'debit': 0.0,
        'credit': amount,
    }


def _write_ledger(installment, sale):
    now = timezone.now()
    values = _ledger_entry_values(installment, sale)
    entry = FinanceLedger(
        ledger_id=f'L-{installment.payment_id}',
        customer_id=installment.customer_id,
        sale=sale,
        entry_type=values['entry_type'],
        description=values['description'],
        debit=values['debit'],
        credit=values['credit'],
        balance=float(sale.remaining_balance or 0),
        entry_date=installment.payment_date,
        created_at=now,
    )
    entry.save()
    refresh_pk_after_insert(entry)
    return entry


def _sync_ledger(installment, sale):
    entry = FinanceLedger.objects.filter(ledger_id=f'L-{installment.payment_id}').first()
    if not entry:
        return _write_ledger(installment, sale)
    values = _ledger_entry_values(installment, sale)
    entry.customer_id = installment.customer_id
    entry.sale = sale
    entry.entry_type = values['entry_type']
    entry.debit = values['debit']
    entry.credit = values['credit']
    entry.balance = float(sale.remaining_balance or 0)
    entry.entry_date = installment.payment_date
    entry.description = values['description']
    entry.save()
    return entry


def _load_sale(sale_id, customer_id=None, allow_closed=False):
    try:
        sale = FinanceCreditSale.objects.select_related('customer').get(pk=int(sale_id))
    except (TypeError, ValueError, FinanceCreditSale.DoesNotExist):
        raise ValueError('Finance account not found.')
    if customer_id not in (None, '', sale.customer_id) and int(customer_id) != int(sale.customer_id):
        raise ValueError('Selected finance account does not belong to this buyer.')
    if not allow_closed and sale.status == FinanceCreditSale.CLOSED:
        raise ValueError('This finance account is closed.')
    return sale


def create_finance_installment(data):
    customer_id = data.get('customer') or data.get('customer_id')
    if not customer_id:
        raise ValueError('Invalid Buyer selected.')
    if not Customer.objects.filter(pk=customer_id, is_deleted=False).exists():
        raise ValueError('Invalid Buyer selected.')

    sale = _load_sale(data.get('sale') or data.get('sale_id'), customer_id)
    amount, penalty, discount = _parse_entry(data)

    payment_method = (data.get('payment_method') or 'Cash').strip() or 'Cash'
    if payment_method not in PAYMENT_MODES:
        payment_method = 'Cash'
    reference_no = (data.get('reference_no') or '').strip() or None
    recorded = amount or penalty or discount
    notes = (data.get('notes') or '').strip() or f'Net: {recorded:.2f}'
    payment_date = _as_datetime(data.get('payment_date'))
    now = timezone.now()

    with transaction.atomic():
        sale = FinanceCreditSale.objects.select_for_update().get(pk=sale.pk)
        _apply_entry(sale, amount, penalty, discount)
        installment = FinanceInstallment(
            payment_id=_next_payment_id(),
            sale=sale,
            customer_id=sale.customer_id,
            paid_amount=amount,
            penalty_amount=penalty,
            discount_amount=discount,
            payment_date=payment_date,
            payment_method=payment_method,
            reference_no=reference_no,
            notes=notes,
            status=FinanceInstallment.PAID,
            paid_total=amount,
            paid_at=payment_date,
            created_at=now,
        )
        installment.save()
        refresh_pk_after_insert(installment)
        _write_ledger(installment, sale)

    installment = FinanceInstallment.objects.select_related('customer', 'sale').get(pk=installment.pk)
    sale.refresh_from_db()
    _queue_sms(installment, sale)
    return installment


def update_finance_installment(installment, data):
    sale_id = data.get('sale', installment.sale_id)
    customer_id = data.get('customer', installment.customer_id)
    amount, penalty, discount = _parse_entry(data, installment)

    payment_method = (data.get('payment_method') or installment.payment_method or 'Cash').strip() or 'Cash'
    if payment_method not in PAYMENT_MODES:
        payment_method = installment.payment_method or 'Cash'
    reference_no = data.get('reference_no', installment.reference_no)
    if reference_no is not None:
        reference_no = str(reference_no).strip() or None
    notes = data.get('notes', installment.notes)
    payment_date = _as_datetime(data.get('payment_date') or installment.payment_date)

    with transaction.atomic():
        old_sale = FinanceCreditSale.objects.select_for_update().get(pk=installment.sale_id)
        _reverse_entry(old_sale, installment)

        new_sale = FinanceCreditSale.objects.select_for_update().get(
            pk=_load_sale(sale_id, customer_id, allow_closed=True).pk
        )
        _apply_entry(new_sale, amount, penalty, discount)

        installment.sale = new_sale
        installment.customer_id = new_sale.customer_id
        installment.paid_amount = amount
        installment.penalty_amount = penalty
        installment.discount_amount = discount
        installment.payment_date = payment_date
        installment.payment_method = payment_method
        installment.reference_no = reference_no
        installment.notes = notes
        installment.paid_total = amount
        installment.paid_at = payment_date
        installment.status = FinanceInstallment.PAID
        installment.save()
        _sync_ledger(installment, new_sale)

    return FinanceInstallment.objects.select_related('customer', 'sale').get(pk=installment.pk)


def delete_finance_installment(installment):
    with transaction.atomic():
        sale = FinanceCreditSale.objects.select_for_update().get(pk=installment.sale_id)
        _reverse_entry(sale, installment)
        FinanceLedger.objects.filter(ledger_id=f'L-{installment.payment_id}').delete()
        installment.delete()
