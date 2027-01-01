"""Record Old Running Credit payments the same way the desktop recovery form does."""

import calendar
import datetime as dt
import logging
import re

from django.db import connection, transaction
from django.db.models import Sum
from django.utils import timezone

from .db_utils import refresh_pk_after_insert
from .finance_installment_service import PAYMENT_MODES, _as_datetime, _money
from .models import BuyerLedger, CreditPayment, CreditSale, CreditSaleItem, Customer, Motorcycle

logger = logging.getLogger(__name__)


def buyer_old_credit_summary(customer_id):
    remaining = CreditSale.objects.filter(
        customer_id=customer_id, remaining_amount__gt=0,
    ).aggregate(total=Sum('remaining_amount'))['total'] or 0
    last = BuyerLedger.objects.filter(customer_id=customer_id).order_by('-id').first()
    open_sales = CreditSale.objects.filter(customer_id=customer_id, remaining_amount__gt=0).count()
    return {
        'remaining_amount': float(remaining or 0),
        'ledger_balance': float(last.balance) if last else 0.0,
        'open_sales': open_sales,
        'has_old_credit': open_sales > 0 or last is not None,
    }


def _add_months(source, months):
    month_index = source.month - 1 + int(months or 0)
    year = source.year + month_index // 12
    month = month_index % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return source.replace(year=year, month=month, day=min(source.day, last_day))


def customer_active_old_accounts(customer_id):
    """Open old running-credit sales for the installment recovery table."""
    sales = list(
        CreditSale.objects.filter(customer_id=customer_id, remaining_amount__gt=0)
        .exclude(status=CreditSale.CLOSED)
        .order_by('-sale_date', '-id')
    )
    if not sales:
        return []
    sale_ids = [sale.id for sale in sales]
    items_by_sale = {}
    chassis_numbers = []
    for item in CreditSaleItem.objects.filter(sale_id__in=sale_ids).order_by('id'):
        items_by_sale.setdefault(item.sale_id, []).append(item)
        if item.chassis_number:
            chassis_numbers.append(item.chassis_number)
    engines = {
        bike.chassis_number: bike.engine_number or ''
        for bike in Motorcycle.objects.filter(chassis_number__in=chassis_numbers)
    }
    rows = []
    for sale in sales:
        items = items_by_sale.get(sale.id, [])
        models = [item.model for item in items if item.model]
        chassis = [item.chassis_number for item in items if item.chassis_number]
        engine_values = [engines.get(number) or 'N/A' for number in chassis]
        sale_moment = sale.sale_date
        if sale_moment and timezone.is_aware(sale_moment):
            sale_moment = timezone.localtime(sale_moment)
        sale_day = sale_moment.date() if hasattr(sale_moment, 'date') else sale_moment
        due_day = _add_months(sale_day, sale.duration_months) + dt.timedelta(days=int(sale.duration_days or 0))
        credit = float(sale.total_credit_price or 0)
        remaining = float(sale.remaining_amount or 0)
        rows.append({
            'id': f'OLD-{sale.id}',
            'kind': 'old',
            'sale_pk': sale.id,
            'sale_id': f'OLD-{sale.id}',
            'customer_id': sale.customer_id,
            'model': ', '.join(models),
            'chassis_no': ', '.join(chassis),
            'engine_no': ', '.join(engine_values) if engine_values else 'N/A',
            'sale_date': sale.sale_date.isoformat() if sale.sale_date else None,
            'due_date': due_day.isoformat(),
            'credit_price': credit,
            'paid_amount': credit - remaining,
            'remaining_balance': remaining,
            'status': sale.status,
        })
    return rows


def _normalize_pk_mobile(phone):
    digits = re.sub(r'\D', '', str(phone or ''))
    if len(digits) == 11 and digits.startswith('03'):
        return digits
    if len(digits) == 12 and digits.startswith('923'):
        return '0' + digits[2:]
    if len(digits) == 10 and digits.startswith('3'):
        return '0' + digits
    return digits


def _latest_balance(customer_id):
    last = BuyerLedger.objects.select_for_update().filter(customer_id=customer_id).order_by('-id').first()
    return float(last.balance) if last else 0.0


def _write_ledger_row(customer_id, payment_date, description, debit, credit, balance, payment_id):
    now = timezone.now()
    entry = BuyerLedger(
        date=payment_date,
        customer_id=customer_id,
        description=description[:255],
        debit=debit,
        credit=credit,
        balance=balance,
        reference_id=payment_id,
        reference_type='PAYMENT',
        created_at=now,
    )
    entry.save()
    refresh_pk_after_insert(entry)
    return entry


def _queue_sms(payment, new_balance):
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                'SELECT is_enabled, credit_sale_payment_sms_enabled, credit_payment_template '
                'FROM sms_configurations LIMIT 1'
            )
            row = cursor.fetchone()
            if not row or not row[0] or not row[1]:
                return
            template = row[2] or (
                'Dear {customer}, installment of Rs. {amount} received. Penalty: Rs. {penalty}. '
                'Discount: Rs. {discount}. Remaining balance: Rs. {balance}.'
            )
            cursor.execute('SELECT name, phone FROM customers WHERE id = %s', [payment.customer_id])
            customer = cursor.fetchone()
            if not customer:
                return
            phone = _normalize_pk_mobile(customer[1])
            if not phone:
                return
            message = template.format(
                customer=customer[0] or f'Customer #{payment.customer_id}',
                amount=float(payment.amount or 0),
                penalty=float(payment.penalty_amount or 0),
                discount=float(payment.discount_amount or 0),
                balance=float(new_balance or 0),
            )
            cursor.execute(
                'INSERT INTO sms_queue (channel, phone_number, message, status, retry_count, max_retries, '
                'is_read, response_received, created_at) '
                'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)',
                ['SMS', phone, message[:1000], 'PENDING', 0, 3, 0, 0, timezone.now()],
            )
    except Exception as exc:
        logger.error('Error queueing old credit payment SMS for %s: %s', payment.id, exc, exc_info=True)


def create_old_credit_payment(data):
    customer_id = data.get('customer') or data.get('customer_id') or data.get('buyer_id')
    if not customer_id or not Customer.objects.filter(pk=customer_id, is_deleted=False).exists():
        raise ValueError('Invalid Buyer selected.')

    amount = _money(data.get('paid_amount', data.get('amount') or 0) or 0, 'amount')
    penalty = _money(data.get('penalty_amount', 0) or 0, 'penalty')
    discount = _money(data.get('discount_amount', 0) or 0, 'discount')
    if amount < 0 or penalty < 0 or discount < 0:
        raise ValueError('Amount, penalty, and discount cannot be negative.')
    entered = [value for value in (amount, penalty, discount) if value > 0]
    if len(entered) != 1:
        raise ValueError('Add amount, penalty, or discount one at a time.')
    net_amount = amount + penalty - discount

    payment_mode = (data.get('payment_method') or data.get('payment_mode') or 'Cash').strip() or 'Cash'
    if payment_mode not in PAYMENT_MODES:
        payment_mode = 'Cash'
    reference = (data.get('reference_no') or data.get('invoice_reference') or '').strip()[:50] or None
    payment_date = _as_datetime(data.get('payment_date'))
    now = timezone.now()

    with transaction.atomic():
        payment = CreditPayment(
            payment_date=payment_date,
            customer_id=int(customer_id),
            amount=amount,
            penalty_amount=penalty,
            discount_amount=discount,
            net_amount=net_amount,
            payment_mode=payment_mode,
            invoice_reference=reference,
            created_at=now,
        )
        payment.save()
        refresh_pk_after_insert(payment)

        current_balance = _latest_balance(payment.customer_id)
        ref_suffix = f'\nRef: {reference}' if reference else ''

        if penalty > 0:
            current_balance += penalty
            _write_ledger_row(
                payment.customer_id, payment_date, f'Late Payment Penalty{ref_suffix}',
                penalty, 0.0, current_balance, payment.id,
            )
        if discount > 0:
            current_balance -= discount
            _write_ledger_row(
                payment.customer_id, payment_date, f'Early Payment Discount{ref_suffix}',
                0.0, discount, current_balance, payment.id,
            )
        if amount > 0:
            current_balance -= amount
            mode_suffix = f' (via {payment_mode})' if payment_mode else ''
            _write_ledger_row(
                payment.customer_id, payment_date, f'Payment Received{mode_suffix}{ref_suffix}',
                0.0, amount, current_balance, payment.id,
            )

        sales = list(CreditSale.objects.select_for_update().filter(
            customer_id=payment.customer_id, remaining_amount__gt=0,
        ).order_by('sale_date', 'id'))
        if penalty > 0 and sales:
            sale = sales[0]
            sale.remaining_amount = float(sale.remaining_amount or 0) + penalty
            sale.status = CreditSale.ACTIVE
            sale.save(update_fields=['remaining_amount', 'status'])
        else:
            remaining_payment = amount or discount
            for sale in sales:
                if remaining_payment <= 0:
                    break
                apply_amount = min(float(sale.remaining_amount or 0), remaining_payment)
                sale.remaining_amount = float(sale.remaining_amount or 0) - apply_amount
                remaining_payment -= apply_amount
                if sale.remaining_amount <= 0:
                    sale.remaining_amount = 0
                    sale.status = CreditSale.CLOSED
                sale.save(update_fields=['remaining_amount', 'status'])

    payment = CreditPayment.objects.select_related('customer').get(pk=payment.pk)
    last = BuyerLedger.objects.filter(customer_id=payment.customer_id).order_by('-id').first()
    new_balance = float(last.balance) if last else 0.0
    _queue_sms(payment, new_balance)
    return payment, new_balance
