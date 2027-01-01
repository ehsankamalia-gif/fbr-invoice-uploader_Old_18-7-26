"""Credit sale dashboard figures for old running credit and advance finance."""

import datetime as dt

from django.db.models import Count, Max, Sum
from django.utils import timezone

from .models import (
    BuyerLedger, CreditPayment, CreditSale, CreditSaleItem, Customer,
    FinanceCreditSale, FinanceInstallment, FinanceLedger,
)
from .old_credit_payment_service import _add_months


def _money(value):
    return float(value or 0)


def _local_date(value):
    if not value:
        return None
    if timezone.is_aware(value):
        value = timezone.localtime(value)
    return value.date() if hasattr(value, 'date') else value


def _old_due_date(sale):
    sale_day = _local_date(sale.sale_date)
    if not sale_day:
        return None
    return _add_months(sale_day, sale.duration_months) + dt.timedelta(days=int(sale.duration_days or 0))


def _is_overdue(status, remaining, due_day, today):
    if float(remaining or 0) <= 0:
        return False
    if status == 'OVERDUE':
        return True
    return bool(due_day and due_day < today)


def credit_sale_dashboard():
    today = timezone.localdate()
    old_sales_total = _money(CreditSale.objects.aggregate(total=Sum('total_credit_price'))['total'])
    finance_sales_total = _money(FinanceCreditSale.objects.aggregate(total=Sum('credit_price'))['total'])
    old_received = _money(BuyerLedger.objects.aggregate(total=Sum('credit'))['total'])
    finance_received = _money(FinanceLedger.objects.aggregate(total=Sum('credit'))['total'])

    old_open = list(
        CreditSale.objects.select_related('customer')
        .filter(status__in=[CreditSale.ACTIVE, CreditSale.OVERDUE])
    )
    finance_open = list(
        FinanceCreditSale.objects.select_related('customer')
        .filter(status__in=[FinanceCreditSale.ACTIVE, FinanceCreditSale.OVERDUE])
    )
    old_outstanding = sum(_money(sale.remaining_amount) for sale in old_open)
    finance_outstanding = sum(_money(sale.remaining_balance) for sale in finance_open)

    latest_ids = [
        row['max_id']
        for row in BuyerLedger.objects.values('customer_id').annotate(max_id=Max('id'))
    ]
    old_balances = {
        row.customer_id: _money(row.balance)
        for row in BuyerLedger.objects.filter(id__in=latest_ids)
    }
    finance_balances = {}
    finance_units = {}
    for row in FinanceCreditSale.objects.values('customer_id').annotate(
        remaining=Sum('remaining_balance'),
        units=Count('id'),
    ):
        finance_balances[row['customer_id']] = _money(row['remaining'])
        finance_units[row['customer_id']] = int(row['units'] or 0)

    old_units = {}
    chassis_by_customer = {}
    for item in CreditSaleItem.objects.select_related('sale'):
        customer_id = item.sale.customer_id
        old_units[customer_id] = old_units.get(customer_id, 0) + 1
        if item.chassis_number:
            chassis_by_customer.setdefault(customer_id, []).append(item.chassis_number)
    for sale in FinanceCreditSale.objects.all():
        if sale.chassis_no:
            chassis_by_customer.setdefault(sale.customer_id, []).append(sale.chassis_no)

    overdue_customers = set()
    due_accounts = []
    due_soon_limit = today + dt.timedelta(days=7)

    def _account_status(status, remaining, due_day):
        if _is_overdue(status, remaining, due_day, today):
            return 'OVERDUE'
        if due_day and due_day <= due_soon_limit and float(remaining or 0) > 0:
            return 'DUE'
        return None

    for sale in old_open:
        due_day = _old_due_date(sale)
        account_status = _account_status(sale.status, sale.remaining_amount, due_day)
        if not account_status:
            continue
        if account_status == 'OVERDUE':
            overdue_customers.add(sale.customer_id)
        overdue_days = (today - due_day).days if due_day and due_day < today else 0
        due_accounts.append({
            'kind': 'old',
            'id': sale.id,
            'sale_id': f'OLD-{sale.id}',
            'customer_id': sale.customer_id,
            'customer_name': sale.customer.name if sale.customer_id else '',
            'chassis_no': '',
            'due_date': due_day.isoformat() if due_day else None,
            'remaining': _money(sale.remaining_amount),
            'overdue_days': overdue_days,
            'status': account_status,
        })
    old_chassis = {}
    for item in CreditSaleItem.objects.filter(sale_id__in=[sale.id for sale in old_open]):
        old_chassis.setdefault(item.sale_id, []).append(item.chassis_number)
    for row in due_accounts:
        if row['kind'] == 'old':
            row['chassis_no'] = ', '.join(chassis for chassis in old_chassis.get(row['id'], []) if chassis)

    for sale in finance_open:
        due_day = _local_date(sale.due_date)
        account_status = _account_status(sale.status, sale.remaining_balance, due_day)
        if not account_status:
            continue
        if account_status == 'OVERDUE':
            overdue_customers.add(sale.customer_id)
        overdue_days = (today - due_day).days if due_day and due_day < today else 0
        due_accounts.append({
            'kind': 'finance',
            'id': sale.id,
            'sale_id': sale.sale_id,
            'customer_id': sale.customer_id,
            'customer_name': sale.customer_name or (sale.customer.name if sale.customer_id else ''),
            'chassis_no': sale.chassis_no or '',
            'due_date': due_day.isoformat() if due_day else None,
            'remaining': _money(sale.remaining_balance),
            'overdue_days': overdue_days,
            'status': account_status,
        })
    due_accounts.sort(key=lambda row: (0 if row['status'] == 'OVERDUE' else 1, row['due_date'] or '', -row['remaining']))

    last_old_payment = {
        row['customer_id']: row['last_date']
        for row in CreditPayment.objects.values('customer_id').annotate(last_date=Max('payment_date'))
    }
    last_finance_payment = {
        row['customer_id']: row['last_date']
        for row in FinanceInstallment.objects.values('customer_id').annotate(last_date=Max('payment_date'))
    }

    customer_ids = set(old_balances) | set(old_units) | set(finance_balances)
    customers = {
        customer.id: customer
        for customer in Customer.objects.filter(id__in=customer_ids, is_deleted=False)
    }
    buyers = []
    for customer_id in customer_ids:
        customer = customers.get(customer_id)
        if not customer:
            continue
        old_balance = old_balances.get(customer_id, 0)
        finance_balance = finance_balances.get(customer_id, 0)
        balance = old_balance + finance_balance
        dates = [value for value in (last_old_payment.get(customer_id), last_finance_payment.get(customer_id)) if value]
        last_payment = max(dates) if dates else None
        if balance <= 0:
            status = 'CLEARED'
        elif customer_id in overdue_customers:
            status = 'OVERDUE'
        else:
            status = 'ACTIVE'
        buyers.append({
            'id': customer.id,
            'name': customer.name,
            'phone': customer.phone or '',
            'buyer_type': 'Dealer' if customer.type == Customer.DEALER else 'Customer',
            'balance': balance,
            'old_balance': old_balance,
            'finance_balance': finance_balance,
            'status': status,
            'total_units': old_units.get(customer_id, 0) + finance_units.get(customer_id, 0),
            'has_old': customer_id in old_units or customer_id in old_balances,
            'has_finance': customer_id in finance_units,
            'last_payment_date': last_payment.isoformat() if last_payment else None,
            'chassis': chassis_by_customer.get(customer_id, []),
        })
    buyers.sort(key=lambda row: (-row['balance'], row['name']))

    recent_sales = []
    for sale in CreditSale.objects.select_related('customer').order_by('-sale_date', '-id')[:8]:
        recent_sales.append({
            'kind': 'old',
            'id': sale.id,
            'sale_id': f'OLD-{sale.id}',
            'customer_name': sale.customer.name if sale.customer_id else '',
            'amount': _money(sale.total_credit_price),
            'remaining': _money(sale.remaining_amount),
            'status': sale.status,
            'sale_date': sale.sale_date.isoformat() if sale.sale_date else None,
        })
    for sale in FinanceCreditSale.objects.order_by('-sale_date', '-id')[:8]:
        recent_sales.append({
            'kind': 'finance',
            'id': sale.id,
            'sale_id': sale.sale_id,
            'customer_name': sale.customer_name,
            'amount': _money(sale.credit_price),
            'remaining': _money(sale.remaining_balance),
            'status': sale.status,
            'sale_date': sale.sale_date.isoformat() if sale.sale_date else None,
        })
    recent_sales.sort(key=lambda row: row['sale_date'] or '', reverse=True)
    recent_sales = recent_sales[:10]

    recent_payments = []
    for payment in CreditPayment.objects.select_related('customer').order_by('-payment_date', '-id')[:8]:
        recent_payments.append({
            'kind': 'old',
            'id': payment.id,
            'customer_id': payment.customer_id,
            'customer_name': payment.customer.name if payment.customer_id else '',
            'amount': _money(payment.net_amount or payment.amount),
            'payment_date': payment.payment_date.isoformat() if payment.payment_date else None,
        })
    for payment in FinanceInstallment.objects.select_related('customer').order_by('-payment_date', '-id')[:8]:
        recent_payments.append({
            'kind': 'finance',
            'id': payment.id,
            'customer_id': payment.customer_id,
            'customer_name': payment.customer.name if payment.customer_id else '',
            'amount': _money(payment.paid_amount),
            'payment_date': payment.payment_date.isoformat() if payment.payment_date else None,
        })
    recent_payments.sort(key=lambda row: row['payment_date'] or '', reverse=True)
    recent_payments = recent_payments[:10]

    active_accounts = sum(1 for sale in old_open if _money(sale.remaining_amount) > 0) + sum(
        1 for sale in finance_open if _money(sale.remaining_balance) > 0
    )
    return {
        'total_sales': old_sales_total + finance_sales_total,
        'total_received': old_received + finance_received,
        'total_outstanding': sum(row['balance'] for row in buyers),
        'old_sales_total': old_sales_total,
        'finance_sales_total': finance_sales_total,
        'old_outstanding': old_outstanding,
        'finance_outstanding': finance_outstanding,
        'old_received': old_received,
        'finance_received': finance_received,
        'credit_customers': len(buyers),
        'active_accounts': active_accounts,
        'overdue_accounts': sum(1 for row in due_accounts if row['status'] == 'OVERDUE'),
        'due_soon_accounts': sum(1 for row in due_accounts if row['status'] == 'DUE'),
        'cleared_customers': sum(1 for row in buyers if row['status'] == 'CLEARED'),
        'units_sold': sum(row['total_units'] for row in buyers),
        'buyers': buyers,
        'recent_sales': recent_sales,
        'recent_payments': recent_payments,
        'due_accounts': due_accounts[:20],
    }
