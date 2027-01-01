"""Phase 1 JSON API for the Vue 3 SPA rewrite: customer portal (full vertical
slice) + admin dashboard (proves the pattern on the permission-gated side).

Read-only endpoints port the exact query/aggregation logic already used by
the server-rendered views in views.py - see portal/views.py for the
templates being replaced page-by-page (see the SPA rewrite plan)."""

import datetime as dt

from django.contrib.auth import authenticate, login as auth_login, logout as auth_login_out
from django.db.models import Sum, Count, Q
from django.utils import timezone
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .api_auth import CustomerPrincipal, CustomerSessionAuthentication
from .api_permissions import IsCustomer, IsStaffMember, HasPortalPermission, HasAnyPortalPermission
from .db_utils import refresh_pk_after_insert
from .credit_customer_query import customers_with_credit_loans
from .forms import LoginForm
from .models import (
    Customer, FinanceCreditSale, FinanceInstallment, FinanceLedger,
    Motorcycle, CreditSale, CreditSaleItem, BuyerLedger,
    SpareLedgerTransaction, Invoice,
)


# --- Shared session/auth endpoints ------------------------------------------

def _customer_payload(customer):
    return {
        'id': customer.id,
        'name': customer.name,
        'type': customer.type,
        'father_name': customer.father_name,
        'business_name': customer.business_name,
        'ntn': customer.ntn,
        'cnic': customer.cnic,
        'phone': customer.phone,
        'address': customer.address,
        'created_at': customer.created_at,
    }


def _user_payload(user):
    role = 'admin' if user.is_superuser else 'staff'
    # get_all_permissions() returns 'app_label.codename' strings, but every
    # other place a permission code is compared (STAFF_MODULES, route
    # meta.perm, HasPortalPermission's argument) uses the bare codename -
    # strip the 'portal.' prefix here so the frontend's `can(code)` getter
    # actually matches instead of silently never matching for staff users.
    permissions = [] if role == 'admin' else sorted(
        codename.split('.', 1)[1] for codename in user.get_all_permissions()
        if codename.startswith('portal.')
    )
    return {
        'id': user.id,
        'username': user.username,
        'role': role,
        'permissions': permissions,
    }


def _session_customer(request):
    customer_id = request.session.get('customer_id')
    if not customer_id:
        return None
    return Customer.objects.filter(id=customer_id, is_deleted=False).first()


def _session_staff(request):
    user = request.user
    if isinstance(user, CustomerPrincipal):
        # Customer authentication may have replaced request.user. Read the
        # staff login from the Django session instead.
        user_id = request.session.get('_auth_user_id')
        if not user_id:
            return None
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.filter(pk=user_id, is_active=True, is_staff=True).first()
    if getattr(user, 'is_authenticated', False) and getattr(user, 'is_staff', False):
        return user
    return None


@api_view(['GET'])
@permission_classes([AllowAny])
def session_view(request):
    """'Who am I' - shared by both the customer portal and the admin app."""
    area = (request.GET.get('area') or '').strip().lower()
    customer = _session_customer(request)
    staff = _session_staff(request)

    if area == 'customer' and customer:
        return Response({'role': 'customer', 'customer': _customer_payload(customer)})
    if area == 'admin' and staff:
        payload = _user_payload(staff)
        return Response({'role': payload['role'], 'user': payload})

    if customer and not staff:
        return Response({'role': 'customer', 'customer': _customer_payload(customer)})
    if staff:
        payload = _user_payload(staff)
        return Response({'role': payload['role'], 'user': payload})
    if customer:
        return Response({'role': 'customer', 'customer': _customer_payload(customer)})
    return Response({'role': 'anonymous'})


@api_view(['POST'])
@permission_classes([AllowAny])
def customer_login_view(request):
    form = LoginForm(request.data)
    if not form.is_valid():
        return Response({'errors': form.errors}, status=400)

    customer = form.cleaned_data['customer']
    # Staff and customer portals share one browser session. A leftover staff
    # login makes DRF authenticate the admin user first, so customer APIs
    # return 403 and the dashboard never leaves its loading spinner.
    if getattr(request.user, 'is_authenticated', False):
        auth_login_out(request)
    request.session['customer_id'] = customer.id
    request.session['customer_name'] = customer.name
    request.session['customer_type'] = customer.type
    return Response({'customer': _customer_payload(customer)})


@api_view(['POST'])
@authentication_classes([CustomerSessionAuthentication])
@permission_classes([IsCustomer])
def customer_logout_view(request):
    request.session.flush()
    return Response({'ok': True})


@api_view(['POST'])
@permission_classes([AllowAny])
def staff_login_view(request):
    username = request.data.get('username', '')
    password = request.data.get('password', '')
    user = authenticate(request, username=username, password=password)

    if user is None:
        return Response({'errors': {'__all__': ['Invalid username or password.']}}, status=400)
    if not user.is_staff:
        return Response({'errors': {'__all__': ['This login is for staff and admin accounts only.']}}, status=400)

    for key in ('customer_id', 'customer_name', 'customer_type'):
        request.session.pop(key, None)
    auth_login(request, user)
    return Response({'user': _user_payload(user)})


@api_view(['POST'])
@permission_classes([IsStaffMember])
def staff_logout_view(request):
    auth_login_out(request)
    return Response({'ok': True})


# --- Customer portal ---------------------------------------------------------

@api_view(['GET'])
@authentication_classes([CustomerSessionAuthentication])
@permission_classes([IsCustomer])
def customer_dashboard_view(request):
    customer = request.user.customer
    customer_id = customer.id

    finance_active = FinanceCreditSale.objects.filter(
        customer_id=customer_id, status__in=['ACTIVE', 'OVERDUE']
    ).order_by('-sale_date')
    finance_closed = FinanceCreditSale.objects.filter(
        customer_id=customer_id, status='CLOSED'
    ).order_by('-sale_date')
    old_active = CreditSale.objects.filter(
        customer_id=customer_id, remaining_amount__gt=0
    ).order_by('-sale_date')
    old_closed = CreditSale.objects.filter(
        customer_id=customer_id, remaining_amount=0
    ).order_by('-sale_date')

    active_loans = []
    for loan in finance_active:
        active_loans.append({
            'type': 'finance', 'id': loan.id, 'chassis_no': loan.chassis_no,
            'sale_date': loan.sale_date, 'total_price': loan.credit_price,
            'paid': loan.credit_price - loan.remaining_balance,
            'remaining': loan.remaining_balance, 'status': loan.status,
        })
    for loan in old_active:
        item = CreditSaleItem.objects.filter(sale=loan).first()
        active_loans.append({
            'type': 'old', 'id': loan.id,
            'chassis_no': item.chassis_number if item else '',
            'sale_date': loan.sale_date, 'total_price': loan.total_credit_price,
            'paid': loan.total_credit_price - loan.remaining_amount,
            'remaining': loan.remaining_amount, 'status': 'ACTIVE',
        })
    active_loans.sort(key=lambda x: x['sale_date'], reverse=True)

    closed_loans = []
    for loan in finance_closed:
        closed_loans.append({
            'type': 'finance', 'id': loan.id, 'chassis_no': loan.chassis_no,
            'sale_date': loan.sale_date, 'total_price': loan.credit_price,
        })
    for loan in old_closed:
        item = CreditSaleItem.objects.filter(sale=loan).first()
        closed_loans.append({
            'type': 'old', 'id': loan.id,
            'chassis_no': item.chassis_number if item else '',
            'sale_date': loan.sale_date, 'total_price': loan.total_credit_price,
        })
    closed_loans.sort(key=lambda x: x['sale_date'], reverse=True)
    closed_loans = closed_loans[:5]

    total_outstanding = sum(l['remaining'] for l in active_loans)
    finance_payments = FinanceLedger.objects.filter(
        sale__customer_id=customer_id, credit__gt=0
    ).aggregate(total=Sum('credit'))['total'] or 0
    old_payments = BuyerLedger.objects.filter(
        customer_id=customer_id, credit__gt=0
    ).aggregate(total=Sum('credit'))['total'] or 0

    return Response({
        'customer': _customer_payload(customer),
        'active_loans': active_loans,
        'closed_loans': closed_loans,
        'total_outstanding': total_outstanding,
        'total_paid': finance_payments + old_payments,
    })


@api_view(['GET'])
@authentication_classes([CustomerSessionAuthentication])
@permission_classes([IsCustomer])
def customer_loan_detail_view(request, loan_type, loan_id):
    customer_id = request.user.customer.id

    if loan_type == 'finance':
        loan = FinanceCreditSale.objects.filter(id=loan_id, customer_id=customer_id).first()
        if loan is None:
            return Response({'detail': 'Not found.'}, status=404)
        ledger_entries = list(FinanceLedger.objects.filter(sale=loan).order_by('entry_date', 'id'))
        payment_entries = FinanceLedger.objects.filter(sale=loan, credit__gt=0).order_by('-entry_date', '-id')
        chassis_no = loan.chassis_no
        loan_status = loan.status
        loan_payload = {
            'id': loan.id, 'sale_id': loan.sale_id, 'sale_date': loan.sale_date,
            'due_date': loan.due_date, 'total_price': loan.credit_price,
            'remaining': loan.remaining_balance, 'cash_price': loan.cash_price,
            'credit_price': loan.credit_price, 'down_payment': loan.down_payment,
            'installment_amount': loan.installment_amount,
            'duration_months': loan.duration_months, 'duration_days': loan.duration_days,
        }
    else:
        loan = CreditSale.objects.filter(id=loan_id, customer_id=customer_id).first()
        if loan is None:
            return Response({'detail': 'Not found.'}, status=404)
        items = CreditSaleItem.objects.filter(sale=loan)
        chassis_numbers = [item.chassis_number for item in items if item.chassis_number]

        query = Q(customer_id=customer_id)
        query &= (Q(reference_id=loan.id) | Q(chassis_number__in=chassis_numbers)) if chassis_numbers else Q(reference_id=loan.id)

        seen_ids = set()
        ledger_entries = []
        for entry in BuyerLedger.objects.filter(query).order_by('date', 'id'):
            if entry.id not in seen_ids:
                seen_ids.add(entry.id)
                ledger_entries.append(entry)

        payment_entries = BuyerLedger.objects.filter(query, credit__gt=0).order_by('-date', '-id')
        chassis_no = chassis_numbers[0] if chassis_numbers else ''
        loan_status = 'ACTIVE' if loan.remaining_amount > 0 else 'CLOSED'
        loan_payload = {
            'id': loan.id, 'sale_id': loan.id, 'sale_date': loan.sale_date,
            'due_date': None, 'total_price': loan.total_credit_price,
            'remaining': loan.remaining_amount,
        }

        total_debits = sum(getattr(e, 'debit', 0) for e in ledger_entries)
        has_sufficient_debits = abs(total_debits - loan.total_credit_price) < 0.01
        has_initial_debit = any(abs(getattr(e, 'debit', 0) - loan.total_credit_price) < 0.01 for e in ledger_entries)
        if not has_sufficient_debits and not has_initial_debit:
            class VirtualEntry:
                def __init__(self, date, description, debit):
                    self.entry_date = date
                    self.description = description
                    self.debit = debit
                    self.credit = 0.0
            ledger_entries = [VirtualEntry(loan.sale_date, f"Credit Sale - {chassis_no or 'Motorcycle'}", loan.total_credit_price)] + ledger_entries

    balance = 0.0
    ledger_with_balance = []
    for entry in ledger_entries:
        entry_date = entry.entry_date if hasattr(entry, 'entry_date') else entry.date
        balance += entry.debit - entry.credit
        ledger_with_balance.append({
            'date': entry_date, 'description': entry.description,
            'debit': entry.debit, 'credit': entry.credit, 'running_balance': balance,
        })

    payment_history = []
    for entry in payment_entries:
        entry_date = entry.entry_date if hasattr(entry, 'entry_date') else entry.date
        payment_history.append({'date': entry_date, 'description': entry.description, 'amount': entry.credit})

    motorcycle_color = None
    motorcycle_engine_no = None
    if chassis_no:
        motorcycle = Motorcycle.objects.filter(chassis_number=chassis_no).first()
        if motorcycle:
            motorcycle_color = motorcycle.color
            motorcycle_engine_no = motorcycle.engine_number

    return Response({
        'loan_type': loan_type,
        'loan_status': loan_status,
        'loan': loan_payload,
        'chassis_no': chassis_no,
        'motorcycle_color': motorcycle_color,
        'motorcycle_engine_no': motorcycle_engine_no,
        'payment_entries': payment_history,
        'ledger_with_balance': ledger_with_balance,
    })


@api_view(['GET'])
@authentication_classes([CustomerSessionAuthentication])
@permission_classes([IsCustomer])
def customer_payments_view(request):
    customer_id = request.user.customer.id
    finance_sales = FinanceCreditSale.objects.filter(customer_id=customer_id)
    finance_payments = FinanceLedger.objects.filter(sale__in=finance_sales, credit__gt=0).order_by('-entry_date', '-id')
    old_payments = BuyerLedger.objects.filter(customer_id=customer_id, credit__gt=0).order_by('-date', '-id')

    entries = []
    for p in finance_payments:
        entries.append({'type': 'finance', 'date': p.entry_date, 'description': p.description or '', 'amount': p.credit, 'chassis_no': p.sale.chassis_no})
    for p in old_payments:
        entries.append({'type': 'old', 'date': p.date, 'description': p.description or '', 'amount': p.credit, 'chassis_no': p.chassis_number or ''})
    entries.sort(key=lambda x: x['date'], reverse=True)
    entries = entries[:100]

    return Response({'payment_entries': entries, 'total_paid': sum(e['amount'] for e in entries)})


@api_view(['GET'])
@authentication_classes([CustomerSessionAuthentication])
@permission_classes([IsCustomer])
def customer_profile_view(request):
    return Response({'customer': _customer_payload(request.user.customer)})


def _bike_key(chassis):
    return str(chassis or '').strip().upper()


def _blank_purchased_bike(chassis):
    return {
        'chassis': chassis,
        'engine': '',
        'model': '',
        'make': '',
        'color': '',
        'year': None,
        'sale_date': None,
        'invoice_number': '',
        'fbr_invoice_number': '',
        'purchase_type': '',
        'payment_mode': '',
        'amount': 0,
        'loan_type': None,
        'loan_id': None,
    }


def _fill_purchased_bike(rec, **fields):
    for key, value in fields.items():
        if value in (None, ''):
            continue
        if key == 'sale_date':
            if rec['sale_date'] is None or value < rec['sale_date']:
                rec['sale_date'] = value
            continue
        if key == 'amount':
            if not rec['amount']:
                rec['amount'] = value
            continue
        if key == 'purchase_type':
            rank = {'Finance': 3, 'Credit': 2, 'Cash': 1}
            if rank.get(value, 0) >= rank.get(rec.get('purchase_type'), 0):
                rec['purchase_type'] = value
            continue
        if not rec.get(key):
            rec[key] = value


def _apply_motorcycle_record(rec, motorcycle):
    if not motorcycle:
        return
    model = getattr(motorcycle, 'product_model', None)
    _fill_purchased_bike(
        rec,
        engine=motorcycle.engine_number or '',
        model=(model.model_name if model else '') or '',
        make=(model.make if model else '') or '',
        color=motorcycle.color or '',
        year=motorcycle.year,
    )


def _as_dt(value):
    if value is None:
        return dt.datetime.min.replace(tzinfo=dt.timezone.utc)
    if getattr(value, 'tzinfo', None) is None:
        return value.replace(tzinfo=dt.timezone.utc)
    return value


def _sort_sale_date(row):
    return _as_dt(row.get('sale_date'))


def _customer_purchased_motorcycles(customer_id):
    from .credit_return_service import chassis_is_returned

    bikes = {}

    def rec_for(chassis):
        key = _bike_key(chassis)
        if not key:
            return None
        if key not in bikes:
            bikes[key] = _blank_purchased_bike(key)
        return bikes[key]

    for loan in FinanceCreditSale.objects.filter(customer_id=customer_id).order_by('-sale_date'):
        if chassis_is_returned(loan.chassis_no):
            continue
        rec = rec_for(loan.chassis_no)
        if rec is None:
            continue
        _fill_purchased_bike(
            rec,
            engine=loan.engine_no or '',
            model=loan.model or '',
            sale_date=loan.sale_date,
            purchase_type='Finance',
            payment_mode='Finance',
            amount=loan.credit_price or loan.cash_price or 0,
            loan_type='finance',
            loan_id=loan.id,
        )

    credit_items = CreditSaleItem.objects.filter(sale__customer_id=customer_id).select_related('sale')
    for item in credit_items:
        chassis = item.chassis_number or ''
        if '#' in chassis or chassis_is_returned(chassis):
            continue
        rec = rec_for(item.chassis_number)
        if rec is None:
            continue
        sale = item.sale
        _fill_purchased_bike(
            rec,
            model=item.model or '',
            color=item.color or '',
            sale_date=sale.sale_date if sale else None,
            purchase_type='Credit',
            payment_mode='Credit',
            amount=item.credit_price or item.cash_price or (sale.total_credit_price if sale else 0) or 0,
            loan_type='old',
            loan_id=sale.id if sale else None,
        )

    if bikes:
        invoices = (
            Invoice.objects.filter(customer_id=customer_id)
            .prefetch_related('items__motorcycle')
            .order_by('-datetime', '-id')
        )
        for inv in invoices:
            for item in inv.items.all():
                bike = item.motorcycle
                rec = bikes.get(_bike_key(bike.chassis_number if bike else ''))
                if rec is None:
                    continue
                _fill_purchased_bike(
                    rec,
                    invoice_number=inv.invoice_number or '',
                    fbr_invoice_number=inv.fbr_invoice_number or '',
                    model=item.item_name or '',
                )

        stock = Motorcycle.objects.filter(chassis_number__in=list(bikes.keys())).select_related('product_model')
        by_chassis = {_bike_key(m.chassis_number): m for m in stock}
        for key, rec in bikes.items():
            _apply_motorcycle_record(rec, by_chassis.get(key))

    rows = [
        row for row in bikes.values()
        if (row.get('purchase_type') or '') in ('Credit', 'Finance')
    ]
    rows.sort(key=_sort_sale_date, reverse=True)
    return rows


@api_view(['GET'])
@authentication_classes([CustomerSessionAuthentication])
@permission_classes([IsCustomer])
def customer_motorcycles_view(request):
    customer = request.user.customer
    motorcycles = _customer_purchased_motorcycles(customer.id)
    return Response({
        'customer': _customer_payload(customer),
        'motorcycles': motorcycles,
        'total': len(motorcycles),
    })


@api_view(['GET'])
@authentication_classes([CustomerSessionAuthentication])
@permission_classes([IsCustomer])
def customer_running_ledger_view(request):
    customer_id = request.user.customer.id
    finance_sales = FinanceCreditSale.objects.filter(customer_id=customer_id)
    finance_ledger = FinanceLedger.objects.filter(sale__in=finance_sales).order_by('entry_date', 'created_at', 'id')
    old_ledger = BuyerLedger.objects.filter(customer_id=customer_id).order_by('date', 'created_at', 'id')

    all_entries = []
    for e in finance_ledger:
        all_entries.append({
            'type': 'finance', 'date': e.entry_date, 'id': e.id,
            'description': e.description, 'debit': e.debit, 'credit': e.credit,
            'created_at': e.created_at,
        })
    for e in old_ledger:
        all_entries.append({
            'type': 'old', 'date': e.date, 'id': e.id,
            'description': e.description, 'debit': e.debit, 'credit': e.credit,
            'created_at': e.created_at,
        })
    all_entries.sort(key=lambda x: (
        _as_dt(x['date']),
        _as_dt(x.get('created_at')),
        0 if x.get('type') == 'old' else 1,
        x.get('id') or 0,
    ))

    balance = 0.0
    total_paid = 0.0
    total_debit = 0.0
    total_credit = 0.0
    ledger_with_balance = []
    for e in all_entries:
        balance += e['debit'] - e['credit']
        total_debit += e['debit'] or 0
        total_credit += e['credit'] or 0
        if e['credit'] > 0:
            total_paid += e['credit']
        row = {k: v for k, v in e.items() if k != 'created_at'}
        ledger_with_balance.append({**row, 'running_balance': balance})

    return Response({
        'ledger_with_balance': ledger_with_balance,
        'total_paid': total_paid,
        'total_debit': total_debit,
        'total_credit': total_credit,
        'credit_minus_debit': total_credit - total_debit,
    })


# --- Admin ---------------------------------------------------------------

@api_view(['GET'])
@permission_classes([HasPortalPermission('view_dashboard')])
def admin_dashboard_view(request):
    total_customers = Customer.objects.filter(is_deleted=False).count()
    total_credit_customers = Customer.objects.annotate(
        credit_count_finance=Count('financecreditsale'),
        credit_count_old=Count('creditsale__creditsaleitem')
    ).filter(
        Q(credit_count_finance__gt=0) | Q(credit_count_old__gt=0), is_deleted=False
    ).count()

    total_sales = FinanceCreditSale.objects.count() + CreditSaleItem.objects.count()

    total_outstanding = (
        (FinanceCreditSale.objects.filter(status__in=['ACTIVE', 'OVERDUE']).aggregate(t=Sum('remaining_balance'))['t'] or 0)
        + (CreditSale.objects.filter(status__in=['ACTIVE', 'OVERDUE']).aggregate(t=Sum('remaining_amount'))['t'] or 0)
    )
    total_paid = (
        (FinanceInstallment.objects.filter(status='PAID').aggregate(t=Sum('paid_amount'))['t'] or 0)
        + (BuyerLedger.objects.filter(credit__gt=0).aggregate(t=Sum('credit'))['t'] or 0)
    )

    recent_sales = [
        {'id': s.id, 'customer_name': s.customer_name, 'status': s.status, 'sale_date': s.sale_date}
        for s in FinanceCreditSale.objects.all().order_by('-sale_date')[:10]
    ]
    recent_payments = [
        {'id': p.id, 'customer_name': p.customer.name, 'paid_amount': p.paid_amount, 'payment_date': p.payment_date}
        for p in FinanceInstallment.objects.filter(status='PAID').select_related('customer').order_by('-payment_date')[:10]
    ]

    sales_by_status = list(
        FinanceCreditSale.objects.values('status').annotate(count=Count('id'), total=Sum('remaining_balance')).order_by('status')
    )

    finance_chassis = FinanceCreditSale.objects.values_list('chassis_no', flat=True)
    credit_sale_chassis = CreditSaleItem.objects.values_list('chassis_number', flat=True)
    all_chassis = list(finance_chassis) + list(credit_sale_chassis)
    motorcycles_by_model = list(
        Motorcycle.objects.filter(chassis_number__in=all_chassis).values(
            'product_model__id', 'product_model__model_name'
        ).annotate(
            count=Count('id'),
            in_stock=Count('id', filter=Q(status=Motorcycle.IN_STOCK)),
            sold=Count('id', filter=Q(status=Motorcycle.SOLD)),
        ).order_by('product_model__model_name')
    )

    return Response({
        'total_customers': total_customers,
        'total_credit_customers': total_credit_customers,
        'total_sales': total_sales,
        'total_outstanding': total_outstanding,
        'total_paid': total_paid,
        'recent_sales': recent_sales,
        'recent_payments': recent_payments,
        'sales_by_status': sales_by_status,
        'motorcycles_by_model': motorcycles_by_model,
    })


# --- Admin: Phase 2 read-only reports --------------------------------------

@api_view(['GET'])
@permission_classes([HasPortalPermission('view_customers')])
def admin_customers_view(request):
    """Credit-portal customers: individuals who have taken bikes on credit/loan."""
    customers = customers_with_credit_loans(
        Customer.objects.filter(is_deleted=False, type=Customer.INDIVIDUAL)
    ).order_by('-id')
    results = [
        {
            'id': customer.id,
            'name': customer.name,
            'type': customer.type,
            'phone': customer.phone,
            'cnic': customer.cnic,
            'address': customer.address or '',
        }
        for customer in customers
    ]
    return Response({'customers': results})


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_customer_summary')])
def admin_customer_summary_view(request):
    customers = Customer.objects.filter(is_deleted=False)
    search_query = request.GET.get('search', '')
    if search_query:
        customers = customers.filter(
            Q(name__icontains=search_query) | Q(phone__icontains=search_query) | Q(cnic__icontains=search_query)
        )

    results = []
    for customer in customers:
        finance_sales = FinanceCreditSale.objects.filter(customer=customer)
        total_bikes_finance = len(finance_sales)
        total_credit_finance = sum(sale.credit_price for sale in finance_sales)
        total_remaining_finance = sum(sale.remaining_balance for sale in finance_sales)

        old_sales = CreditSale.objects.filter(customer=customer)
        total_bikes_old = 0
        total_credit_old = 0
        total_remaining_old = 0
        for sale in old_sales:
            items = CreditSaleItem.objects.filter(sale=sale)
            total_bikes_old += len(items)
            total_credit_old += sale.total_credit_price
            total_remaining_old += sale.remaining_amount

        total_bikes = total_bikes_finance + total_bikes_old
        if total_bikes == 0:
            continue

        total_paid_finance = FinanceLedger.objects.filter(customer=customer, credit__gt=0).aggregate(t=Sum('credit'))['t'] or 0
        total_paid_old = BuyerLedger.objects.filter(customer=customer, credit__gt=0).aggregate(t=Sum('credit'))['t'] or 0

        if total_bikes_finance > 0 and total_bikes_old > 0:
            ledger_type = 'Combined'
        elif total_bikes_finance > 0:
            ledger_type = 'Finance'
        else:
            ledger_type = 'Old'

        results.append({
            'id': customer.id, 'name': customer.name, 'phone': customer.phone or '-', 'cnic': customer.cnic or '-',
            'total_bikes': total_bikes,
            'total_credit': total_credit_finance + total_credit_old,
            'total_paid': total_paid_finance + total_paid_old,
            'total_remaining': total_remaining_finance + total_remaining_old,
            'ledger_type': ledger_type,
        })

    results.sort(key=lambda x: (-x['total_bikes'], x['name']))
    return Response({'customers': results})


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_customer_summary')])
def admin_customer_detail_view(request, customer_id):
    customer = Customer.objects.filter(id=customer_id, is_deleted=False).first()
    if customer is None:
        return Response({'detail': 'Not found.'}, status=404)

    finance_sales = FinanceCreditSale.objects.filter(customer=customer).order_by('-sale_date')
    old_sales = CreditSale.objects.filter(customer=customer).order_by('-sale_date')

    all_sales = []
    for sale in finance_sales:
        all_sales.append({
            'type': 'Finance', 'id': sale.id, 'sale_id': sale.sale_id, 'chassis_no': sale.chassis_no,
            'credit_price': sale.credit_price, 'remaining': sale.remaining_balance,
            'status': sale.status, 'sale_date': sale.sale_date,
        })
    for sale in old_sales:
        all_sales.append({
            'type': 'Old', 'id': sale.id, 'sale_id': None, 'chassis_no': None,
            'credit_price': sale.total_credit_price, 'remaining': sale.remaining_amount,
            'status': sale.status, 'sale_date': sale.sale_date,
        })
    all_sales.sort(key=lambda x: x['sale_date'], reverse=True)

    finance_payments = FinanceLedger.objects.filter(customer=customer, credit__gt=0).order_by('-entry_date', '-id')
    old_payments = BuyerLedger.objects.filter(customer=customer, credit__gt=0).order_by('-date', '-id')

    all_payments = []
    for p in finance_payments:
        all_payments.append({'type': 'Finance', 'ledger_id': p.ledger_id, 'date': p.entry_date, 'description': p.description, 'amount': p.credit})
    for p in old_payments:
        all_payments.append({'type': 'Old', 'ledger_id': p.id, 'date': p.date, 'description': p.description, 'amount': p.credit})
    all_payments.sort(key=lambda x: x['date'], reverse=True)

    total_credit = (finance_sales.aggregate(t=Sum('credit_price'))['t'] or 0) + (old_sales.aggregate(t=Sum('total_credit_price'))['t'] or 0)
    total_remaining = (finance_sales.aggregate(t=Sum('remaining_balance'))['t'] or 0) + (old_sales.aggregate(t=Sum('remaining_amount'))['t'] or 0)
    total_paid = (finance_payments.aggregate(t=Sum('credit'))['t'] or 0) + (old_payments.aggregate(t=Sum('credit'))['t'] or 0)

    return Response({
        'customer': {'id': customer.id, 'name': customer.name, 'phone': customer.phone, 'cnic': customer.cnic},
        'all_sales': all_sales,
        'all_payments': all_payments,
        'total_credit': total_credit,
        'total_remaining': total_remaining,
        'total_paid': total_paid,
    })


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_customer_summary')])
def admin_customer_ledger_view(request, customer_id):
    customer = Customer.objects.filter(id=customer_id, is_deleted=False).first()
    if customer is None:
        return Response({'detail': 'Not found.'}, status=404)

    finance_entries = FinanceLedger.objects.filter(customer=customer).order_by('entry_date')
    old_entries = BuyerLedger.objects.filter(customer=customer).order_by('date')

    all_transactions = []
    for e in finance_entries:
        all_transactions.append({'type': 'Finance Ledger', 'date': e.entry_date, 'description': e.description or 'Transaction', 'debit': e.debit or 0, 'credit': e.credit or 0})
    for e in old_entries:
        all_transactions.append({'type': 'Old Ledger', 'date': e.date, 'description': e.description or 'Transaction', 'debit': e.debit or 0, 'credit': e.credit or 0})
    all_transactions.sort(key=lambda x: x['date'])

    balance = 0
    for t in all_transactions:
        balance += t['debit'] - t['credit']
        t['balance'] = balance

    return Response({
        'customer': {'id': customer.id, 'name': customer.name, 'phone': customer.phone, 'cnic': customer.cnic},
        'transactions': all_transactions,
    })


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_sales')])
def admin_credit_sale_dashboard_view(request):
    from .credit_sale_dashboard_service import credit_sale_dashboard
    return Response(credit_sale_dashboard())


@api_view(['GET'])
@permission_classes([HasAnyPortalPermission(
    'view_combined_ledger', 'view_old_credit_ledger', 'view_finance_credit_ledger',
    'view_transactions', 'view_sales',
)])
def admin_bank_statement_view(request):
    from .bank_statement_service import bank_statement_from_request
    payload = bank_statement_from_request(request)
    if payload is None:
        return Response({'detail': 'Customer or dealer not found.'}, status=404)
    return Response(payload)


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_sales')])
def admin_sales_view(request):
    finance_sales = FinanceCreditSale.objects.select_related('customer').order_by('-sale_date')
    old_sales = CreditSale.objects.select_related('customer').prefetch_related('creditsaleitem_set').order_by('-sale_date')

    all_sales = []
    for sale in finance_sales:
        all_sales.append({
            'type': 'Finance', 'id': sale.id, 'sale_id': sale.sale_id, 'customer_name': sale.customer_name,
            'chassis_no': sale.chassis_no, 'status': sale.status,
            'remaining_balance': sale.remaining_balance, 'sale_date': sale.sale_date,
        })
    for sale in old_sales:
        chassis = ', '.join(
            item.chassis_number for item in sale.creditsaleitem_set.all() if item.chassis_number
        )
        all_sales.append({
            'type': 'Old', 'id': sale.id, 'sale_id': None, 'customer_name': sale.customer.name,
            'chassis_no': chassis or None, 'status': sale.status,
            'remaining_balance': sale.remaining_amount, 'sale_date': sale.sale_date,
        })
    all_sales.sort(key=lambda x: x['sale_date'], reverse=True)
    return Response({'sales': all_sales})


def _motorcycle_lookup(chassis_numbers):
    found = {}
    if not chassis_numbers:
        return found
    for bike in Motorcycle.objects.filter(chassis_number__in=chassis_numbers):
        found[bike.chassis_number] = bike
    return found


def _ledger_rows(entries, date_attr):
    rows = []
    for entry in entries:
        rows.append({
            'date': getattr(entry, date_attr),
            'description': entry.description or '',
            'debit': entry.debit or 0,
            'credit': entry.credit or 0,
            'balance': entry.balance or 0,
        })
    return rows


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_sales')])
def admin_sale_detail_view(request, kind, sale_id):
    kind = (kind or '').strip().lower()
    if kind == 'finance':
        sale = FinanceCreditSale.objects.select_related('customer').filter(id=sale_id).first()
        if sale is None:
            return Response({'detail': 'Credit sale was not found.'}, status=404)
        bike = Motorcycle.objects.filter(chassis_number=sale.chassis_no).first()
        ledger = FinanceLedger.objects.filter(sale=sale).order_by('entry_date', 'id')
        customer = sale.customer
        return Response({
            'type': 'Finance',
            'kind': 'finance',
            'id': sale.id,
            'sale_id': sale.sale_id,
            'status': sale.status,
            'sale_date': sale.sale_date,
            'due_date': sale.due_date,
            'duration_months': sale.duration_months,
            'duration_days': sale.duration_days,
            'customer': {
                'id': customer.id if customer else None,
                'name': sale.customer_name or (customer.name if customer else ''),
                'phone': customer.phone if customer else '',
                'cnic': customer.cnic if customer else '',
                'buyer_type': 'Dealer' if customer and customer.type == Customer.DEALER else 'Customer',
            },
            'cash_price': sale.cash_price,
            'credit_price': sale.credit_price,
            'advance': sale.down_payment,
            'advance_mode': sale.down_payment_method,
            'remaining': sale.remaining_balance,
            'installment_amount': sale.installment_amount,
            'notes': sale.notes or '',
            'items': [{
                'chassis_number': sale.chassis_no,
                'model': sale.model or '',
                'color': (bike.color if bike else '') or '',
                'engine_no': sale.engine_no or (bike.engine_number if bike else '') or '',
                'cash_price': sale.cash_price,
                'credit_price': sale.credit_price,
            }],
            'ledger': _ledger_rows(ledger, 'entry_date'),
        })

    if kind != 'old':
        return Response({'detail': 'Credit sale was not found.'}, status=404)

    sale = CreditSale.objects.select_related('customer').filter(id=sale_id).first()
    if sale is None:
        return Response({'detail': 'Credit sale was not found.'}, status=404)
    items = list(CreditSaleItem.objects.filter(sale=sale).order_by('id'))
    chassis_numbers = [item.chassis_number for item in items if item.chassis_number]
    bikes = _motorcycle_lookup(chassis_numbers)
    ledger_query = Q(customer_id=sale.customer_id, reference_id=sale.id)
    if chassis_numbers:
        ledger_query |= Q(customer_id=sale.customer_id, chassis_number__in=chassis_numbers)
    ledger = BuyerLedger.objects.filter(ledger_query).order_by('date', 'id')
    customer = sale.customer
    return Response({
        'type': 'Old',
        'kind': 'old',
        'id': sale.id,
        'sale_id': f'OLD-{sale.id}',
        'status': sale.status,
        'sale_date': sale.sale_date,
        'due_date': None,
        'duration_months': sale.duration_months,
        'duration_days': sale.duration_days,
        'customer': {
            'id': customer.id,
            'name': customer.name,
            'phone': customer.phone or '',
            'cnic': customer.cnic or '',
            'buyer_type': sale.buyer_type or ('Dealer' if customer.type == Customer.DEALER else 'Customer'),
        },
        'cash_price': sale.total_cash_price,
        'credit_price': sale.total_credit_price,
        'advance': sale.advance_payment,
        'advance_mode': sale.advance_payment_mode,
        'remaining': sale.remaining_amount,
        'installment_amount': None,
        'notes': '',
        'items': [{
            'chassis_number': item.chassis_number,
            'model': item.model or '',
            'color': item.color or ((bikes.get(item.chassis_number).color if bikes.get(item.chassis_number) else '') or ''),
            'engine_no': (bikes.get(item.chassis_number).engine_number if bikes.get(item.chassis_number) else '') or '',
            'cash_price': item.cash_price,
            'credit_price': item.credit_price,
        } for item in items],
        'ledger': _ledger_rows(ledger, 'date'),
    })


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_payments')])
def admin_payments_view(request):
    finance_ledger_payments = FinanceLedger.objects.select_related('customer').filter(credit__gt=0).order_by('-entry_date')
    buyer_ledger_payments = BuyerLedger.objects.select_related('customer').filter(credit__gt=0).order_by('-date')

    all_payments = []
    for entry in finance_ledger_payments:
        all_payments.append({
            'id': entry.id, 'type': 'Finance Payment', 'payment_id': entry.ledger_id,
            'customer_name': entry.customer.name, 'amount': entry.credit, 'status': 'PAID',
            'date': entry.entry_date, 'description': entry.description or 'Finance payment',
            'editable': True,
        })
    for entry in buyer_ledger_payments:
        all_payments.append({
            'id': entry.id, 'type': 'Old System Payment', 'payment_id': f'BUYER-LEDGER-{entry.id}',
            'customer_name': entry.customer.name, 'amount': entry.credit, 'status': 'PAID',
            'date': entry.date, 'description': entry.description or 'Old system payment',
            'editable': False,
        })
    all_payments.sort(key=lambda x: x['date'], reverse=True)

    return Response({'payments': all_payments, 'total_amount': sum(p['amount'] for p in all_payments)})


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_inventory')])
def admin_inventory_view(request):
    motorcycles = Motorcycle.objects.select_related('product_model').order_by('-id')
    results = [
        {
            'id': m.id, 'chassis_number': m.chassis_number, 'engine_number': m.engine_number,
            'model_name': m.product_model.model_name if m.product_model else '',
            'color': m.color, 'status': m.status,
        }
        for m in motorcycles
    ]
    return Response({'motorcycles': results})


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_transactions')])
def admin_transactions_view(request):
    finance_entries = FinanceLedger.objects.select_related('customer', 'sale').order_by('-entry_date')
    old_entries = BuyerLedger.objects.select_related('customer').order_by('-date')

    all_entries = []
    for entry in finance_entries:
        all_entries.append({
            'id': entry.id, 'ledger_id': entry.ledger_id, 'customer_name': entry.customer.name,
            'entry_type': entry.entry_type, 'debit': entry.debit, 'credit': entry.credit,
            'balance': entry.balance, 'date': entry.entry_date,
        })
    for entry in old_entries:
        all_entries.append({
            'id': entry.id, 'ledger_id': f'OLD-LEDGER-{entry.id}', 'customer_name': entry.customer.name,
            'entry_type': 'DEBIT' if entry.debit > 0 else 'CREDIT',
            'debit': entry.debit, 'credit': entry.credit, 'balance': entry.balance, 'date': entry.date,
        })
    all_entries.sort(key=lambda x: x['date'], reverse=True)
    return Response({'ledger_entries': all_entries[:100]})


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_old_credit_ledger')])
def admin_old_credit_ledger_view(request):
    sales = CreditSale.objects.select_related('customer').order_by('-sale_date')
    results = [
        {
            'id': s.id, 'customer_name': s.customer.name, 'credit_price': s.total_credit_price,
            'remaining': s.remaining_amount, 'status': s.status, 'sale_date': s.sale_date,
        }
        for s in sales
    ]
    return Response({'sales': results})


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_finance_credit_ledger')])
def admin_finance_credit_ledger_view(request):
    sales = FinanceCreditSale.objects.select_related('customer').order_by('-sale_date')
    results = [
        {
            'id': s.id, 'sale_id': s.sale_id, 'customer_name': s.customer_name, 'chassis_no': s.chassis_no,
            'credit_price': s.credit_price, 'remaining_balance': s.remaining_balance,
            'status': s.status, 'sale_date': s.sale_date,
        }
        for s in sales
    ]
    return Response({'sales': results})


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_combined_ledger')])
def admin_combined_ledger_view(request):
    finance_sales = FinanceCreditSale.objects.select_related('customer').order_by('-sale_date')
    old_sales = CreditSale.objects.select_related('customer').order_by('-sale_date')

    all_sales = []
    for sale in finance_sales:
        all_sales.append({
            'type': 'Finance', 'id': sale.id, 'sale_id': sale.sale_id, 'customer_name': sale.customer_name,
            'chassis_no': sale.chassis_no, 'status': sale.status,
            'remaining': sale.remaining_balance, 'credit_price': sale.credit_price, 'sale_date': sale.sale_date,
        })
    for sale in old_sales:
        all_sales.append({
            'type': 'Old', 'id': sale.id, 'sale_id': None, 'customer_name': sale.customer.name,
            'chassis_no': None, 'status': sale.status,
            'remaining': sale.remaining_amount, 'credit_price': sale.total_credit_price, 'sale_date': sale.sale_date,
        })
    all_sales.sort(key=lambda x: x['sale_date'], reverse=True)
    return Response({'sales': all_sales})


def _spare_ledger_base_queryset():
    return SpareLedgerTransaction.objects.filter(
        Q(description__isnull=True) | ~Q(description__startswith='Advance Booking -')
    )


def _spare_month_key(day):
    """Desktop cycle: 6th of the month through 5th of the next."""
    if day.day >= 6:
        return (day + dt.timedelta(days=30)).strftime('%Y-%m')
    return day.strftime('%Y-%m')


def _spare_closing_balance():
    credits = 0.0
    debits = 0.0
    for tx in _spare_ledger_base_queryset():
        amount = float(tx.amount or 0)
        if tx.trans_type == 'CREDIT':
            credits += amount
        else:
            debits += amount
    return credits - debits


def _spare_recent_rows(limit=8):
    rows = []
    for tx in _spare_ledger_base_queryset().order_by('-timestamp', '-id')[:limit]:
        rows.append({
            'id': tx.id,
            'timestamp': tx.timestamp,
            'trans_type': tx.trans_type,
            'amount': float(tx.amount or 0),
            'cash_type': tx.cash_type,
            'cash_type_display': tx.get_cash_type_display() if tx.trans_type == 'CREDIT' else 'Spare Part Order',
            'reference_number': tx.reference_number or '',
            'description': tx.description or '',
            'month_key': tx.month_key or '',
        })
    return rows


@api_view(['GET', 'POST'])
@permission_classes([HasPortalPermission('view_spare_ledger')])
def admin_spare_ledger_entry_view(request):
    """Fast spare-parts amount entry (desktop spare ledger add-transaction)."""
    if request.method == 'GET':
        return Response({
            'balance': _spare_closing_balance(),
            'recent': _spare_recent_rows(),
            'today': timezone.localdate().isoformat(),
        })

    data = request.data or {}
    trans_type = (data.get('trans_type') or '').strip().upper()
    if trans_type not in (SpareLedgerTransaction.CREDIT, SpareLedgerTransaction.DEBIT):
        return Response({'detail': 'Choose Money In (Credit) or Spare Order (Debit).'}, status=400)
    try:
        amount = float(data.get('amount') or 0)
    except (TypeError, ValueError):
        return Response({'detail': 'Enter a valid amount.'}, status=400)
    if amount <= 0:
        return Response({'detail': 'Amount must be greater than zero.'}, status=400)

    if trans_type == SpareLedgerTransaction.CREDIT:
        cash_type = (data.get('cash_type') or SpareLedgerTransaction.HARD_CASH).strip().upper()
        if cash_type not in (SpareLedgerTransaction.HARD_CASH, SpareLedgerTransaction.BANK):
            cash_type = SpareLedgerTransaction.HARD_CASH
    else:
        cash_type = SpareLedgerTransaction.HARD_CASH

    try:
        day = dt.date.fromisoformat(str(data.get('txn_date') or timezone.localdate())[:10])
    except ValueError:
        return Response({'detail': 'Enter a valid date.'}, status=400)

    now = timezone.localtime()
    if day == now.date():
        stamp = now.replace(microsecond=0)
    else:
        stamp = timezone.make_aware(dt.datetime.combine(day, dt.time(12, 0)))

    txn = SpareLedgerTransaction(
        timestamp=stamp,
        trans_type=trans_type,
        amount=amount,
        cash_type=cash_type,
        reference_number=(data.get('reference_number') or '').strip()[:50] or None,
        description=(data.get('description') or '').strip()[:255] or None,
        month_key=_spare_month_key(day),
    )
    txn.save()
    refresh_pk_after_insert(txn)

    return Response({
        'id': txn.id,
        'message': (
            f"Recorded spare order of Rs. {amount:,.2f}."
            if trans_type == SpareLedgerTransaction.DEBIT
            else f"Recorded Rs. {amount:,.2f} in."
        ),
        'balance': _spare_closing_balance(),
        'recent': _spare_recent_rows(),
    }, status=201)


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_spare_ledger')])
def admin_spare_ledger_transactions_view(request):
    selected_month = request.GET.get('month') or ''
    selected_trans_type = request.GET.get('trans_type') or ''

    transactions = _spare_ledger_base_queryset().order_by('timestamp')
    if selected_month:
        transactions = transactions.filter(month_key=selected_month)
    if selected_trans_type:
        transactions = transactions.filter(trans_type=selected_trans_type)

    total_credits = 0.0
    total_debits = 0.0
    for tx in transactions:
        amount = float(tx.amount or 0)
        if tx.trans_type == 'CREDIT':
            total_credits += amount
        else:
            total_debits += amount

    running_balance = 0.0
    rows = []
    for tx in transactions:
        amount = float(tx.amount or 0)
        running_balance += amount if tx.trans_type == 'CREDIT' else -amount
        rows.append({
            'id': tx.id,
            'timestamp': tx.timestamp,
            'cash_type_display': tx.get_cash_type_display(),
            'reference_number': tx.reference_number,
            'description': tx.description,
            'trans_type': tx.trans_type,
            'amount': tx.amount,
            'month_key': tx.month_key,
            'balance': running_balance,
        })

    unique_months = sorted(_spare_ledger_base_queryset().values_list('month_key', flat=True).distinct())

    return Response({
        'total_credits': total_credits,
        'total_debits': total_debits,
        'closing_balance': total_credits - total_debits,
        'transactions': rows,
        'unique_months': [m for m in unique_months if m],
        'selected_month': selected_month,
        'selected_trans_type': selected_trans_type,
    })


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_spare_ledger')])
def admin_spare_ledger_monthly_report_view(request):
    transactions = _spare_ledger_base_queryset().order_by('timestamp')

    month_stats = {}
    for tx in transactions:
        key = tx.month_key or 'N/A'
        stats = month_stats.setdefault(key, {'bank_credit': 0.0, 'hard_cash_credit': 0.0, 'bank_debit': 0.0, 'hard_cash_debit': 0.0})
        amount = float(tx.amount or 0)
        is_bank = tx.cash_type == 'BANK'
        if tx.trans_type == 'CREDIT':
            stats['bank_credit' if is_bank else 'hard_cash_credit'] += amount
        else:
            stats['bank_debit' if is_bank else 'hard_cash_debit'] += amount

    report_data = []
    running_bf = 0.0
    for month_key in sorted(month_stats.keys()):
        stats = month_stats[month_key]
        total_in = stats['bank_credit'] + stats['hard_cash_credit']
        total_out = stats['bank_debit'] + stats['hard_cash_debit']
        closing_balance = running_bf + total_in - total_out
        report_data.append({
            'month_key': month_key, 'brought_forward': running_bf,
            'bank_credit': stats['bank_credit'], 'hard_cash_credit': stats['hard_cash_credit'], 'total_credit': total_in,
            'bank_debit': stats['bank_debit'], 'hard_cash_debit': stats['hard_cash_debit'], 'total_debit': total_out,
            'closing_balance': closing_balance, 'carried_forward': closing_balance,
        })
        running_bf = closing_balance

    return Response({
        'report_data': report_data,
        'grand_total_in': sum(r['total_credit'] for r in report_data),
        'grand_total_out': sum(r['total_debit'] for r in report_data),
        'overall_balance': running_bf,
    })


@api_view(['GET'])
@permission_classes([HasPortalPermission('view_spare_ledger')])
def admin_spare_ledger_monthly_summary_view(request):
    transactions = _spare_ledger_base_queryset().order_by('timestamp')

    month_stats = {}
    for tx in transactions:
        key = tx.month_key or 'N/A'
        stats = month_stats.setdefault(key, {'bank_credit': 0.0, 'hard_cash_credit': 0.0, 'total_debit': 0.0})
        amount = float(tx.amount or 0)
        is_bank = tx.cash_type == 'BANK'
        if tx.trans_type == 'CREDIT':
            stats['bank_credit' if is_bank else 'hard_cash_credit'] += amount
        else:
            stats['total_debit'] += amount

    report_data = []
    running_balance = 0.0
    for month_key in sorted(month_stats.keys()):
        stats = month_stats[month_key]
        total_credit = stats['bank_credit'] + stats['hard_cash_credit']
        monthly_balance = running_balance + total_credit - stats['total_debit']
        report_data.append({
            'date': month_key, 'previous_month_balance': running_balance,
            'bank_credit': stats['bank_credit'], 'cash_credit': stats['hard_cash_credit'],
            'sp_order': stats['total_debit'], 'monthly_balance': monthly_balance,
        })
        running_balance = monthly_balance

    current_balance = report_data[-1]['monthly_balance'] if report_data else 0.0
    return Response({'report_data': report_data, 'current_balance': current_balance})
