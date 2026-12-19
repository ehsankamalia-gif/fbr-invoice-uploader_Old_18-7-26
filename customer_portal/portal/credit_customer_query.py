"""Shared filters for credit-portal customer/dealer lists."""

from django.db.models import Exists, OuterRef, Q

from .models import CreditSale, Customer, FinanceCreditSale


def customers_with_credit_loans(qs=None):
    """Customers/dealers who have at least one old credit sale or finance loan."""
    base = qs if qs is not None else Customer.objects.filter(is_deleted=False)
    return base.annotate(
        _has_finance=Exists(FinanceCreditSale.objects.filter(customer_id=OuterRef('pk'))),
        _has_old=Exists(CreditSale.objects.filter(customer_id=OuterRef('pk'))),
    ).filter(Q(_has_finance=True) | Q(_has_old=True))
