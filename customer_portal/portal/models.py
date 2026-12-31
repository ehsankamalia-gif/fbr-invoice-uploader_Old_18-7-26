from django.db import models
from django.contrib.auth.models import User


# Codename/label pairs for the fine-grained access a Staff account can be
# granted by an Admin. Registered as real Django permissions (see
# StaffAccess below) so they work with the standard `user.has_perm(...)`
# / `{% if perms.portal.xxx %}` machinery.
STAFF_MODULES = [
    ('view_dashboard', 'View admin dashboard'),
    ('view_customers', 'View customers'),
    ('view_customer_summary', 'View customer summary'),
    ('view_sales', 'View credit sales'),
    ('view_payments', 'View payments'),
    ('view_inventory', 'View inventory'),
    ('view_transactions', 'View transaction history'),
    ('view_portal_accounts', 'View customer portal accounts'),
    ('manage_portal_accounts', 'Create/reset/block customer portal accounts'),
    ('view_old_credit_ledger', 'View old running credit ledger'),
    ('view_finance_credit_ledger', 'View advance separate finance ledger'),
    ('view_combined_ledger', 'View combined credit ledger'),
    ('view_spare_ledger', 'View spare parts ledger'),
    ('export_data', 'Export sales/payments to CSV'),
    ('manage_customers', 'Add/edit customer records'),
    ('manage_product_models', 'Add/edit/delete product models'),
    ('manage_inventory', 'Add/edit/delete motorcycles'),
    ('manage_finance_sales', 'Add/edit/delete finance credit sales'),
    ('manage_finance_installments', 'Add/edit/delete finance installments'),
    ('manage_finance_ledger', 'Add/edit/delete finance ledger entries'),
    ('view_invoices', 'View submitted sales invoices'),
    ('create_invoices', 'Create new sales invoices and upload them to FBR'),
    ('manage_fbr_config', 'View & edit FBR configuration (POS ID, tokens, active environment)'),
    # Desktop parity modules (shared MySQL tables with the PyQt app)
    ('view_prices', 'View motorcycle price list'),
    ('manage_prices', 'Add/edit motorcycle prices'),
    ('view_dealers', 'View dealer directory'),
    ('manage_dealers', 'Add/edit dealer records'),
    ('view_captured_data', 'View browser-captured customer data'),
    ('manage_captured_data', 'Soft-delete captured data rows'),
    ('view_advance_bookings', 'View motorcycle advance bookings'),
    ('manage_advance_bookings', 'Create/update advance bookings'),
    ('view_quotations', 'View sales quotations'),
    ('manage_quotations', 'Create/cancel sales quotations'),
    ('view_sales_reports', 'View sales & FBR submission reports'),
    ('view_print_document', 'Lookup and reprint FBR invoices by chassis'),
    ('view_sms', 'View SMS configuration and campaigns'),
    ('manage_sms', 'Edit SMS settings and run SMS campaigns'),
    ('view_whatsapp', 'View WhatsApp connection and campaigns'),
    ('manage_whatsapp', 'Connect WhatsApp and run WhatsApp campaigns'),
    ('view_backup', 'View professional database backups'),
    ('manage_backup', 'Create, restore, and manage database backups'),
]


class StaffAccess(models.Model):
    """Not a real table - exists only to register the STAFF_MODULES permissions."""

    class Meta:
        managed = False
        default_permissions = ()
        permissions = STAFF_MODULES

    def __str__(self):
        return 'Staff Access Permissions'


class UserProfile(models.Model):
    """Role for a django.contrib.auth.User in the customer portal's staff/admin area."""

    ADMIN = 'ADMIN'
    STAFF = 'STAFF'
    ROLE_CHOICES = [
        (ADMIN, 'Admin'),
        (STAFF, 'Staff'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default=STAFF)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'portal_user_profile'

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"


class Company(models.Model):
    """The single registered business entity this installation represents."""
    id = models.IntegerField(primary_key=True)
    name = models.CharField(max_length=150, unique=True)
    ntn = models.CharField(max_length=20, null=True, blank=True)
    cnic = models.CharField(max_length=20, null=True, blank=True)
    address = models.CharField(max_length=255, null=True, blank=True)
    phone = models.CharField(max_length=20, null=True, blank=True)
    email = models.CharField(max_length=255, null=True, blank=True)
    created_at = models.DateTimeField(null=True)
    logo_data_url = models.TextField(null=True, blank=True)
    logo_name = models.CharField(max_length=200, null=True, blank=True)

    class Meta:
        db_table = 'companies'
        managed = False

    def __str__(self):
        return self.name


class Customer(models.Model):
    INDIVIDUAL = 'INDIVIDUAL'
    DEALER = 'DEALER'
    TYPE_CHOICES = [
        (INDIVIDUAL, 'Individual'),
        (DEALER, 'Dealer'),
    ]

    id = models.IntegerField(primary_key=True)
    cnic = models.CharField(max_length=20, null=False, unique=True)
    name = models.CharField(max_length=100)
    father_name = models.CharField(max_length=100, null=True)
    business_name = models.CharField(max_length=100, null=True)
    normalized_business_name = models.CharField(max_length=100, null=True, unique=True)
    ntn = models.CharField(max_length=20, null=True)
    phone = models.CharField(max_length=20, null=True)
    address = models.CharField(max_length=255, null=True)
    type = models.CharField(max_length=20, choices=TYPE_CHOICES, default=INDIVIDUAL)
    is_deleted = models.BooleanField(default=False)
    # Set by the desktop app's Dealer -> Customer conversion; the column is
    # added to the shared table by the desktop app's migration (v25).
    converted_to_customer_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'customers'
        managed = False

    def __str__(self):
        return self.name


class ProductModel(models.Model):
    id = models.IntegerField(primary_key=True)
    model_name = models.CharField(max_length=50, unique=True)
    make = models.CharField(max_length=50, default='Honda')
    engine_capacity = models.CharField(max_length=20, null=True)
    pct_code = models.CharField(max_length=20, null=True)
    item_code = models.CharField(max_length=50, null=True)

    class Meta:
        db_table = 'product_models'
        managed = False

    def __str__(self):
        return self.model_name


class Motorcycle(models.Model):
    IN_STOCK = 'IN_STOCK'
    SOLD = 'SOLD'
    STATUS_CHOICES = [
        (IN_STOCK, 'In Stock'),
        (SOLD, 'Sold'),
    ]

    id = models.IntegerField(primary_key=True)
    product_model = models.ForeignKey(ProductModel, on_delete=models.DO_NOTHING, db_column='product_model_id')
    vin = models.CharField(max_length=50, null=True, unique=True)
    chassis_number = models.CharField(max_length=50, unique=True)
    engine_number = models.CharField(max_length=50, unique=True)
    year = models.IntegerField()
    color = models.CharField(max_length=30, null=True)
    cost_price = models.FloatField()
    sale_price = models.FloatField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=IN_STOCK)
    purchase_date = models.DateTimeField()

    class Meta:
        db_table = 'motorcycles'
        managed = False

    def __str__(self):
        return f"{self.chassis_number} - {self.product_model.model_name}"


class Price(models.Model):
    id = models.IntegerField(primary_key=True)
    product_model = models.ForeignKey(ProductModel, on_delete=models.DO_NOTHING, db_column='product_model_id')
    base_price = models.FloatField()
    tax_amount = models.FloatField()
    levy_amount = models.FloatField()
    total_price = models.FloatField()
    optional_features = models.JSONField(null=True, blank=True)
    effective_date = models.DateTimeField(null=True)
    expiration_date = models.DateTimeField(null=True)
    currency = models.CharField(max_length=10, default='Rs')

    class Meta:
        db_table = 'prices'
        managed = False

    def __str__(self):
        return f"{self.product_model.model_name} - {self.base_price}"


class Invoice(models.Model):
    """Mirrors the desktop app's SQLAlchemy Invoice model (app/db/models.py) -
    same shared `invoices` table. Only the columns the old (non-Digital-
    Invoicing) upload flow actually uses are declared here; the table also
    has several unused columns left over from an abandoned Digital
    Invoicing attempt (invoice_type, scenario_id, seller_province, etc.) -
    the desktop app never populates them either, so they're intentionally
    left out here too and simply stay NULL, matching existing rows."""

    PENDING = 'PENDING'
    SYNCED = 'SYNCED'
    FAILED = 'FAILED'
    STATUS_CHOICES = [
        (PENDING, 'Pending'),
        (SYNCED, 'Synced'),
        (FAILED, 'Failed'),
    ]

    id = models.IntegerField(primary_key=True)
    invoice_number = models.CharField(max_length=50, unique=True)
    pos_id = models.CharField(max_length=20)
    usin = models.CharField(max_length=50)
    datetime = models.DateTimeField(null=True)
    customer = models.ForeignKey(Customer, on_delete=models.DO_NOTHING, db_column='customer_id', null=True)
    total_sale_value = models.FloatField()
    total_tax_charged = models.FloatField()
    total_further_tax = models.FloatField(default=0.0)
    total_quantity = models.FloatField()
    total_amount = models.FloatField()
    discount = models.FloatField(default=0.0)
    payment_mode = models.CharField(max_length=20, default='Cash')
    # Snapshot of the buyer's type (INDIVIDUAL/DEALER) at creation time; never
    # recomputed. Same column the desktop app writes.
    invoice_party_type = models.CharField(max_length=20, null=True, blank=True)
    fbr_invoice_number = models.CharField(max_length=50, null=True, blank=True)
    is_fiscalized = models.BooleanField(default=False)
    sync_status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PENDING)
    fbr_response_code = models.CharField(max_length=10, null=True, blank=True)
    fbr_response_message = models.CharField(max_length=255, null=True, blank=True)
    fbr_full_response = models.JSONField(null=True, blank=True)
    status_updated_at = models.DateTimeField(null=True)
    upload_attempts = models.IntegerField(default=0)
    max_upload_attempts = models.IntegerField(default=5)
    upload_priority = models.IntegerField(default=0)
    is_processing = models.BooleanField(default=False)

    class Meta:
        db_table = 'invoices'
        managed = False

    def __str__(self):
        return self.invoice_number


class InvoiceItem(models.Model):
    id = models.IntegerField(primary_key=True)
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, db_column='invoice_id', related_name='items')
    motorcycle = models.ForeignKey(Motorcycle, on_delete=models.DO_NOTHING, db_column='motorcycle_id', null=True)
    item_code = models.CharField(max_length=50)
    item_name = models.CharField(max_length=100)
    pct_code = models.CharField(max_length=20, null=True, blank=True)
    quantity = models.FloatField()
    tax_rate = models.FloatField()
    sale_value = models.FloatField()
    tax_charged = models.FloatField()
    further_tax = models.FloatField(default=0.0)
    total_amount = models.FloatField()
    discount = models.FloatField(default=0.0)

    class Meta:
        db_table = 'invoice_items'
        managed = False

    def __str__(self):
        return f"{self.item_name} ({self.invoice.invoice_number})"


class FBRConfiguration(models.Model):
    """The active FBR environment (base URL, POS ID, USIN, auth token, tax
    rules) - editable from both the desktop app's Settings screen and the
    portal's own FBR Configuration page. One row per environment."""

    id = models.IntegerField(primary_key=True)
    environment = models.CharField(max_length=20, unique=True)
    is_active = models.BooleanField(default=False)
    api_base_url = models.CharField(max_length=255)
    pos_id = models.CharField(max_length=50, null=True, blank=True)
    usin = models.CharField(max_length=50, null=True, blank=True)
    auth_token = models.CharField(max_length=500, null=True, blank=True)
    secret_key = models.CharField(max_length=255, null=True, blank=True)
    tax_rate = models.FloatField(default=18.0)
    invoice_type = models.CharField(max_length=20, default='Standard')
    discount = models.FloatField(default=0.0)
    pos_fee = models.FloatField(default=1.0)
    pct_code = models.CharField(max_length=20, default='8711.2010')
    item_code = models.CharField(max_length=50, null=True, blank=True)
    item_name = models.CharField(max_length=100, null=True, blank=True)
    business_name = models.CharField(max_length=100, null=True, blank=True, default='Ehsan Trader')

    class Meta:
        db_table = 'fbr_configurations'
        managed = False

    def __str__(self):
        return self.environment


class FinanceCreditSale(models.Model):
    ACTIVE = 'ACTIVE'
    CLOSED = 'CLOSED'
    OVERDUE = 'OVERDUE'
    STATUS_CHOICES = [
        (ACTIVE, 'Active'),
        (CLOSED, 'Closed'),
        (OVERDUE, 'Overdue'),
    ]

    id = models.IntegerField(primary_key=True)
    sale_id = models.CharField(max_length=50, unique=True)
    customer = models.ForeignKey(Customer, on_delete=models.DO_NOTHING, db_column='customer_id')
    customer_name = models.CharField(max_length=100)
    chassis_no = models.CharField(max_length=50)
    engine_no = models.CharField(max_length=50, null=True)
    model = models.CharField(max_length=50, null=True)
    cash_price = models.FloatField(default=0.0)
    credit_price = models.FloatField(default=0.0)
    down_payment = models.FloatField(default=0.0)
    down_payment_method = models.CharField(max_length=50, default='Cash')
    duration_months = models.IntegerField(default=0)
    duration_days = models.IntegerField(default=0)
    installment_amount = models.FloatField(default=0.0)
    sale_date = models.DateTimeField()
    due_date = models.DateTimeField(null=True)
    remaining_balance = models.FloatField(default=0.0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=ACTIVE)
    credit_type = models.CharField(max_length=50, default='Advanced Separate Finance')
    notes = models.CharField(max_length=500, null=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'finance_credit_sales'
        managed = False

    def __str__(self):
        return f"{self.sale_id} - {self.customer_name}"


class FinanceInstallment(models.Model):
    PENDING = 'PENDING'
    PAID = 'PAID'
    PARTIAL = 'PARTIAL'
    STATUS_CHOICES = [
        (PENDING, 'Pending'),
        (PAID, 'Paid'),
        (PARTIAL, 'Partial'),
    ]

    id = models.IntegerField(primary_key=True)
    payment_id = models.CharField(max_length=50, unique=True)
    sale = models.ForeignKey(FinanceCreditSale, on_delete=models.DO_NOTHING, db_column='sale_id')
    customer = models.ForeignKey(Customer, on_delete=models.DO_NOTHING, db_column='customer_id')
    paid_amount = models.FloatField()
    penalty_amount = models.FloatField(default=0.0)
    discount_amount = models.FloatField(default=0.0)
    payment_date = models.DateTimeField()
    payment_method = models.CharField(max_length=50, default='Cash')
    reference_no = models.CharField(max_length=50, null=True)
    notes = models.CharField(max_length=500, null=True)
    loan_id = models.IntegerField(null=True)
    installment_no = models.IntegerField(null=True)
    due_date = models.DateTimeField(null=True)
    principal_due = models.FloatField(default=0.0)
    interest_due = models.FloatField(default=0.0)
    fees_due = models.FloatField(default=0.0)
    total_due = models.FloatField(default=0.0)
    late_fee_accrued = models.FloatField(default=0.0)
    late_fee_last_calculated_at = models.DateTimeField(null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PAID)
    paid_principal = models.FloatField(default=0.0)
    paid_interest = models.FloatField(default=0.0)
    paid_fees = models.FloatField(default=0.0)
    paid_total = models.FloatField(default=0.0)
    paid_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'finance_installments'
        managed = False
        ordering = ['-payment_date']

    def __str__(self):
        return f"{self.payment_id} - {self.paid_amount}"


class FinanceLedger(models.Model):
    id = models.IntegerField(primary_key=True)
    ledger_id = models.CharField(max_length=50, unique=True)
    customer = models.ForeignKey(Customer, on_delete=models.DO_NOTHING, db_column='customer_id')
    sale = models.ForeignKey(FinanceCreditSale, on_delete=models.DO_NOTHING, db_column='sale_id', null=True)
    entry_type = models.CharField(max_length=20)
    description = models.CharField(max_length=500, null=True)
    debit = models.FloatField(default=0.0)
    credit = models.FloatField(default=0.0)
    balance = models.FloatField(default=0.0)
    entry_date = models.DateTimeField()
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'finance_ledger'
        managed = False
        ordering = ['-entry_date']

    def __str__(self):
        return f"{self.ledger_id} - {self.entry_type}"


class CustomerPortalAuth(models.Model):
    customer = models.OneToOneField(Customer, on_delete=models.CASCADE, db_column='customer_id')
    phone_number = models.CharField(max_length=20, unique=True)
    password_hash = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'customer_portal_auth'
        managed = True

    def __str__(self):
        return f"{self.customer.name} - {self.phone_number}"


class CreditSale(models.Model):
    ACTIVE = 'ACTIVE'
    CLOSED = 'CLOSED'
    OVERDUE = 'OVERDUE'
    STATUS_CHOICES = [
        (ACTIVE, 'Active'),
        (CLOSED, 'Closed'),
        (OVERDUE, 'Overdue'),
    ]

    id = models.IntegerField(primary_key=True)
    sale_date = models.DateTimeField()
    customer = models.ForeignKey(Customer, on_delete=models.DO_NOTHING, db_column='buyer_id')
    buyer_type = models.CharField(max_length=20)
    duration_months = models.IntegerField(default=0)
    duration_days = models.IntegerField(default=0)

    total_cash_price = models.FloatField(default=0.0)
    total_credit_price = models.FloatField(default=0.0)
    advance_payment = models.FloatField(default=0.0)
    advance_payment_mode = models.CharField(max_length=50, default='Cash')
    remaining_amount = models.FloatField(default=0.0)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=ACTIVE)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'credit_sales'
        managed = False

    def __str__(self):
        return f"Credit Sale {self.id} - {self.customer.name}"


class CreditSaleItem(models.Model):
    id = models.IntegerField(primary_key=True)
    sale = models.ForeignKey(CreditSale, on_delete=models.DO_NOTHING, db_column='sale_id')
    chassis_number = models.CharField(max_length=50, unique=True)
    model = models.CharField(max_length=50, null=True)
    color = models.CharField(max_length=30, null=True)
    cash_price = models.FloatField()
    credit_price = models.FloatField()

    class Meta:
        db_table = 'credit_sale_items'
        managed = False

    def __str__(self):
        return f"{self.model} - {self.chassis_number}"


class CreditPayment(models.Model):
    id = models.IntegerField(primary_key=True)
    payment_date = models.DateTimeField()
    customer = models.ForeignKey(Customer, on_delete=models.DO_NOTHING, db_column='buyer_id')
    amount = models.FloatField()
    penalty_amount = models.FloatField(default=0.0)
    discount_amount = models.FloatField(default=0.0)
    net_amount = models.FloatField()
    payment_mode = models.CharField(max_length=50, default='Cash')
    invoice_reference = models.CharField(max_length=50, null=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'credit_payments'
        managed = False

    def __str__(self):
        return f"{self.id} - {self.customer.name}"


class BuyerLedger(models.Model):
    id = models.IntegerField(primary_key=True)
    date = models.DateTimeField()
    customer = models.ForeignKey(Customer, on_delete=models.DO_NOTHING, db_column='buyer_id')
    chassis_number = models.CharField(max_length=50, null=True)
    description = models.CharField(max_length=255, null=True)
    debit = models.FloatField(default=0.0)
    credit = models.FloatField(default=0.0)
    balance = models.FloatField(default=0.0)
    reference_id = models.IntegerField(null=True)
    reference_type = models.CharField(max_length=20, null=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'buyer_ledger'
        managed = False

    def __str__(self):
        return f"{self.id} - {self.customer.name}"


class CreditSaleReturn(models.Model):
    """Portal-managed credit-sale returns. Does not change desktop table schemas."""

    OLD = 'old'
    FINANCE = 'finance'
    KIND_CHOICES = [
        (OLD, 'Old Running Credit'),
        (FINANCE, 'Finance'),
    ]

    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    sale_id = models.IntegerField()
    sale_label = models.CharField(max_length=50, blank=True, default='')
    customer_id = models.IntegerField()
    customer_name = models.CharField(max_length=100)
    chassis_number = models.CharField(max_length=50, unique=True)
    model = models.CharField(max_length=50, blank=True, default='')
    color = models.CharField(max_length=30, blank=True, default='')
    credit_price = models.FloatField(default=0.0)
    remaining_reversed = models.FloatField(default=0.0)
    amount_paid = models.FloatField(default=0.0)
    reason = models.CharField(max_length=255, blank=True, default='')
    return_date = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    created_by_id = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = 'portal_credit_sale_returns'
        ordering = ['-return_date', '-id']

    def __str__(self):
        return f"Return {self.chassis_number} ({self.kind})"


class AuthorityLetterRequest(models.Model):
    """Customer requests an authority letter for a credit motorcycle."""

    PENDING = 'PENDING'
    ISSUED = 'ISSUED'
    STATUS_CHOICES = [
        (PENDING, 'Pending'),
        (ISSUED, 'Issued'),
    ]

    customer_id = models.IntegerField()
    customer_account_name = models.CharField(max_length=100)
    chassis_number = models.CharField(max_length=50)
    engine_number = models.CharField(max_length=50)
    name = models.CharField(max_length=150)
    father_name = models.CharField(max_length=150)
    address = models.CharField(max_length=255)
    phone = models.CharField(max_length=20, blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    seen_at = models.DateTimeField(null=True, blank=True)
    issued_at = models.DateTimeField(null=True, blank=True)
    issued_by_id = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = 'portal_authority_letter_requests'
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f"Authority letter {self.chassis_number} ({self.status})"


class SpareLedgerTransaction(models.Model):
    CREDIT = 'CREDIT'
    DEBIT = 'DEBIT'
    TRANS_TYPE_CHOICES = [
        (CREDIT, 'Credit'),
        (DEBIT, 'Debit'),
    ]

    BANK = 'BANK'
    HARD_CASH = 'HARD_CASH'
    CASH_TYPE_CHOICES = [
        (BANK, 'Bank'),
        (HARD_CASH, 'Cash'),
    ]

    id = models.IntegerField(primary_key=True)
    timestamp = models.DateTimeField()
    trans_type = models.CharField(max_length=10, choices=TRANS_TYPE_CHOICES)
    amount = models.FloatField()
    reference_number = models.CharField(max_length=50, null=True)
    description = models.CharField(max_length=255, null=True)
    cash_type = models.CharField(max_length=20, choices=CASH_TYPE_CHOICES, default=HARD_CASH)
    created_by_user_id = models.IntegerField(null=True)
    month_key = models.CharField(max_length=7, null=True)

    class Meta:
        db_table = 'spare_ledger_transactions'
        managed = False
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.id} - {self.trans_type} - {self.amount}"


class SpareLedgerMonthlyClose(models.Model):
    CLOSED = 'CLOSED'
    STATUS_CHOICES = [
        (CLOSED, 'Closed'),
    ]

    id = models.IntegerField(primary_key=True)
    month_key = models.CharField(max_length=7, unique=True)
    closed_at = models.DateTimeField()
    opening_balance = models.FloatField(default=0.0)
    total_credits = models.FloatField(default=0.0)
    total_debits = models.FloatField(default=0.0)
    closing_balance = models.FloatField(default=0.0)
    carried_forward = models.FloatField(default=0.0)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=CLOSED)

    class Meta:
        db_table = 'spare_ledger_monthly_close'
        managed = False
        ordering = ['-month_key']

    def __str__(self):
        return f"{self.month_key} - {self.closing_balance}"


class CapturedData(models.Model):
    id = models.IntegerField(primary_key=True)
    name = models.CharField(max_length=100, null=True)
    father = models.CharField(max_length=100, null=True)
    cnic = models.CharField(max_length=20, null=True)
    cell = models.CharField(max_length=20, null=True)
    chassis_number = models.CharField(max_length=50, null=True, unique=True)
    engine_number = models.CharField(max_length=50, null=True)
    model = models.CharField(max_length=50, null=True)
    color = models.CharField(max_length=30, null=True)
    address = models.CharField(max_length=255, null=True)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'captured_data'
        managed = False

    def __str__(self):
        return f"{self.name} - {self.chassis_number}"


class AdvanceBooking(models.Model):
    """Mirrors desktop `advance_bookings` (shared table)."""

    ACTIVE = 'ACTIVE'
    DELIVERED = 'DELIVERED'
    CANCELLED = 'CANCELLED'

    id = models.IntegerField(primary_key=True)
    booking_number = models.CharField(max_length=50, unique=True)
    created_at = models.DateTimeField()
    customer_name = models.CharField(max_length=100)
    customer_phone = models.CharField(max_length=20, null=True, blank=True)
    motorcycle_model = models.CharField(max_length=50)
    model_code = models.CharField(max_length=30, null=True, blank=True)
    model_seq = models.IntegerField(null=True, blank=True)
    color = models.CharField(max_length=30)
    total_price = models.FloatField()
    advance_paid = models.FloatField()
    balance_amount = models.FloatField()
    delivery_paid = models.FloatField(default=0.0)
    status = models.CharField(max_length=20, default=ACTIVE)
    delivered_at = models.DateTimeField(null=True, blank=True)
    advance_remaining = models.FloatField(default=0.0)
    advance_applied = models.FloatField(default=0.0)

    class Meta:
        db_table = 'advance_bookings'
        managed = False
        ordering = ['-created_at']

    def __str__(self):
        return self.booking_number


class AdvanceBookingModelCounter(models.Model):
    id = models.IntegerField(primary_key=True)
    model_code = models.CharField(max_length=30, unique=True)
    last_seq = models.IntegerField(default=0)
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'advance_booking_model_counters'
        managed = False


class Quotation(models.Model):
    PENDING = 'PENDING'
    CANCELLED = 'CANCELLED'

    id = models.IntegerField(primary_key=True)
    quotation_number = models.CharField(max_length=50, unique=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField(null=True, blank=True)
    customer_name = models.CharField(max_length=100)
    customer_phone = models.CharField(max_length=20, null=True, blank=True)
    customer_address = models.CharField(max_length=255, null=True, blank=True)
    subtotal = models.FloatField(default=0.0)
    accessories_subtotal = models.FloatField(default=0.0)
    discount_amount = models.FloatField(default=0.0)
    total_amount = models.FloatField(default=0.0)
    valid_until = models.DateTimeField(null=True, blank=True)
    notes = models.CharField(max_length=500, null=True, blank=True)
    status = models.CharField(max_length=20, default=PENDING)
    created_by = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        db_table = 'quotations'
        managed = False
        ordering = ['-created_at']

    def __str__(self):
        return self.quotation_number


class QuotationItem(models.Model):
    id = models.IntegerField(primary_key=True)
    quotation = models.ForeignKey(
        Quotation, on_delete=models.DO_NOTHING, db_column='quotation_id', related_name='items',
    )
    line_no = models.IntegerField(default=1)
    motorcycle_model = models.CharField(max_length=50)
    color = models.CharField(max_length=255, null=True, blank=True)
    quantity = models.FloatField(default=1.0)
    unit_price = models.FloatField()
    line_total = models.FloatField()

    class Meta:
        db_table = 'quotation_items'
        managed = False


class QuotationAccessoryItem(models.Model):
    id = models.IntegerField(primary_key=True)
    quotation = models.ForeignKey(
        Quotation, on_delete=models.DO_NOTHING, db_column='quotation_id', related_name='accessory_items',
    )
    line_no = models.IntegerField(default=1)
    item_name = models.CharField(max_length=100)
    quantity = models.FloatField(default=1.0)
    unit_price = models.FloatField()
    line_total = models.FloatField()

    class Meta:
        db_table = 'quotation_accessory_items'
        managed = False


class QuotationCounter(models.Model):
    id = models.IntegerField(primary_key=True)
    counter_key = models.CharField(max_length=30, unique=True, default='GLOBAL')
    last_seq = models.IntegerField(default=0)
    updated_at = models.DateTimeField()

    class Meta:
        db_table = 'quotation_counters'
        managed = False


class SMSConfiguration(models.Model):
    """Shared SMS gateway settings used by both the desktop app and this portal."""

    id = models.IntegerField(primary_key=True)
    is_enabled = models.BooleanField(default=False)
    gateway_type = models.CharField(max_length=20, default='WIFI')
    gateway_ip = models.CharField(max_length=100, null=True, blank=True)
    gateway_port = models.CharField(max_length=10, default='8080')
    use_https = models.BooleanField(default=False)
    api_url = models.CharField(max_length=255, null=True, blank=True)
    cloud_username = models.CharField(max_length=100, null=True, blank=True)
    cloud_password = models.CharField(max_length=100, null=True, blank=True)
    gateway_username = models.CharField(max_length=100, null=True, blank=True)
    gateway_password = models.CharField(max_length=100, null=True, blank=True)
    api_key = models.CharField(max_length=100, null=True, blank=True)
    delay_seconds = models.IntegerField(default=5)
    invoice_template = models.CharField(max_length=500, null=True, blank=True)
    booking_template = models.CharField(max_length=500, null=True, blank=True)
    otp_template = models.CharField(max_length=500, null=True, blank=True)
    owner_phone_number = models.CharField(max_length=20, null=True, blank=True)
    spare_ledger_credit_template = models.CharField(max_length=500, null=True, blank=True)
    spare_ledger_debit_template = models.CharField(max_length=500, null=True, blank=True)
    credit_sale_template = models.CharField(max_length=500, null=True, blank=True)
    credit_payment_template = models.CharField(max_length=500, null=True, blank=True)
    finance_sale_template = models.CharField(max_length=500, null=True, blank=True)
    finance_installment_template = models.CharField(max_length=500, null=True, blank=True)
    invoice_sms_enabled = models.BooleanField(default=True)
    booking_sms_enabled = models.BooleanField(default=True)
    spare_credit_sms_enabled = models.BooleanField(default=True)
    spare_debit_sms_enabled = models.BooleanField(default=True)
    credit_sale_payment_sms_enabled = models.BooleanField(default=True)
    finance_sale_installment_sms_enabled = models.BooleanField(default=True)
    updated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'sms_configurations'
        managed = False


class SMSCampaign(models.Model):
    """Shared SMS/WhatsApp campaign header."""

    id = models.IntegerField(primary_key=True)
    name = models.CharField(max_length=100, unique=True)
    template = models.CharField(max_length=1000)
    channel = models.CharField(max_length=20, default='SMS')
    total_recipients = models.IntegerField(default=0)
    sent_count = models.IntegerField(default=0)
    failed_count = models.IntegerField(default=0)
    status = models.CharField(max_length=20, default='PENDING')
    error_message = models.CharField(max_length=500, null=True, blank=True)
    excel_file_path = models.CharField(max_length=255, null=True, blank=True)
    merge_fields = models.JSONField(null=True, blank=True)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField()
    started_at = models.DateTimeField(null=True, blank=True)
    paused_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    is_deleted = models.BooleanField(default=False)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'sms_campaigns'
        managed = False


class SMSQueue(models.Model):
    """One outbound SMS or WhatsApp message."""

    id = models.IntegerField(primary_key=True)
    campaign = models.ForeignKey(
        SMSCampaign, on_delete=models.DO_NOTHING, db_column='campaign_id',
        null=True, blank=True, related_name='messages',
    )
    channel = models.CharField(max_length=20, default='SMS')
    phone_number = models.CharField(max_length=20)
    recipient_name = models.CharField(max_length=100, null=True, blank=True)
    message = models.CharField(max_length=1000)
    status = models.CharField(max_length=20, default='PENDING')
    retry_count = models.IntegerField(default=0)
    max_retries = models.IntegerField(default=3)
    next_retry_at = models.DateTimeField(null=True, blank=True)
    retry_history = models.JSONField(null=True, blank=True)
    error_message = models.CharField(max_length=255, null=True, blank=True)
    invoice_id = models.IntegerField(null=True, blank=True)
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    response_received = models.BooleanField(default=False)
    last_response = models.CharField(max_length=500, null=True, blank=True)
    created_at = models.DateTimeField()
    sent_at = models.DateTimeField(null=True, blank=True)
    scheduled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'sms_queue'
        managed = False


class AuditLog(models.Model):
    id = models.IntegerField(primary_key=True)
    user_id = models.IntegerField(null=True, blank=True)
    action = models.CharField(max_length=50)
    resource_type = models.CharField(max_length=50)
    resource_id = models.IntegerField()
    details = models.JSONField(null=True, blank=True)
    ip_address = models.CharField(max_length=45, null=True, blank=True)
    created_at = models.DateTimeField()

    class Meta:
        db_table = 'audit_logs'
        managed = False


class AppConfiguration(models.Model):
    """Desktop app_configurations row (shared MySQL). Portal only maps
    address shortcodes here; other columns stay under the desktop app."""

    id = models.IntegerField(primary_key=True)
    address_shortcodes = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = 'app_configurations'
        managed = False
