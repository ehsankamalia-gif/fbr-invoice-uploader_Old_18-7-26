"""Reopen closed Old Running Credit and Advanced Separate Finance accounts."""

from django.utils import timezone

from .models import CreditSale, FinanceCreditSale


def activate_credit_account(kind, sale_id):
    kind = str(kind or '').strip().lower()
    try:
        sale_id = int(sale_id)
    except (TypeError, ValueError):
        raise ValueError('Invalid credit account.')

    if kind in ('finance', 'advanced'):
        sale = FinanceCreditSale.objects.filter(pk=sale_id).first()
        if not sale:
            raise ValueError('Finance account not found.')
        if sale.status != FinanceCreditSale.CLOSED:
            raise ValueError('This finance account is already open.')
        remaining = float(sale.remaining_balance or 0)
        if sale.due_date and sale.due_date < timezone.now() and remaining > 0:
            sale.status = FinanceCreditSale.OVERDUE
        else:
            sale.status = FinanceCreditSale.ACTIVE
        sale.save(update_fields=['status'])
        return {
            'kind': 'finance',
            'id': sale.id,
            'label': sale.sale_id,
            'status': sale.status,
            'remaining': remaining,
        }

    if kind in ('old', 'old_running_credit'):
        sale = CreditSale.objects.filter(pk=sale_id).first()
        if not sale:
            raise ValueError('Old running credit account not found.')
        if sale.status != CreditSale.CLOSED:
            raise ValueError('This old running credit account is already open.')
        sale.status = CreditSale.ACTIVE
        sale.save(update_fields=['status'])
        return {
            'kind': 'old',
            'id': sale.id,
            'label': f'OLD-{sale.id}',
            'status': sale.status,
            'remaining': float(sale.remaining_amount or 0),
        }

    raise ValueError('Choose an old running credit or finance account.')
