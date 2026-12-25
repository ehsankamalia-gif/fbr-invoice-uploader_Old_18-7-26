from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey, Boolean, JSON, Index, Enum, Text, UniqueConstraint
from sqlalchemy.orm import relationship, declarative_base
import datetime as dt
import enum
try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

Base = declarative_base()

def _get_pk_tz() -> dt.tzinfo:
    if ZoneInfo is not None:
        try:
            return ZoneInfo("Asia/Karachi")
        except Exception:
            pass
    return dt.timezone(dt.timedelta(hours=5))


_PK_TZ = _get_pk_tz()


def pk_now() -> dt.datetime:
    return dt.datetime.now(_PK_TZ).replace(tzinfo=None)


class CustomerType(str, enum.Enum):
    INDIVIDUAL = "INDIVIDUAL"
    DEALER = "DEALER"


class Company(Base):
    """The single registered business entity this installation represents.
    Holds its name/address/NTN/CNIC/contact info and invoice-print branding
    - the application's one source of truth for "the company," read
    wherever company info is needed (printed documents, FBR submission,
    reports)."""
    __tablename__ = "companies"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False, unique=True)
    ntn = Column(String(20), nullable=True)
    cnic = Column(String(20), nullable=True)
    address = Column(String(255), nullable=True)
    phone = Column(String(20), nullable=True)
    email = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)

    # Invoice Print Template: this company's own default logo (base64 data
    # URL), separate per company since a resold install must show each
    # business's own branding on its invoices, not a shared global one.
    logo_data_url = Column(Text, nullable=True)
    logo_name = Column(String(200), nullable=True)


class Customer(Base):
    __tablename__ = "customers"
    __table_args__ = (
        Index('uq_business_cnic', 'business_name', 'cnic', unique=True),
    )

    id = Column(Integer, primary_key=True, index=True)
    cnic = Column(String(20), nullable=False, index=True, unique=True)
    name = Column(String(100), nullable=False)
    father_name = Column(String(100), nullable=True)
    business_name = Column(String(100), nullable=True)
    normalized_business_name = Column(String(100), nullable=True, index=True, unique=True)
    ntn = Column(String(20), nullable=True)
    phone = Column(String(20), nullable=True)
    address = Column(String(255), nullable=True)
    type = Column(String(20), default=CustomerType.INDIVIDUAL)
    is_deleted = Column(Boolean, default=False)

    # Set when a Dealer is converted to a Customer (see
    # app/services/party_conversion_service.py); cleared if converted back.
    converted_to_customer_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, default=dt.datetime.utcnow)

    invoices = relationship("Invoice", back_populates="customer")

class PartyTypeHistory(Base):
    """Audit trail of Dealer <-> Customer conversions."""
    __tablename__ = "party_type_history"

    id = Column(Integer, primary_key=True, index=True)
    party_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    old_type = Column(String(20), nullable=False)
    new_type = Column(String(20), nullable=False)
    changed_at = Column(DateTime, default=pk_now, nullable=False)
    changed_by = Column(String(100), nullable=True)


class ProductModel(Base):
    __tablename__ = "product_models"

    id = Column(Integer, primary_key=True, index=True)
    model_name = Column(String(50), nullable=False, unique=True)
    make = Column(String(50), default="Honda")
    engine_capacity = Column(String(20), nullable=True)

    pct_code = Column(String(20), nullable=True)
    item_code = Column(String(50), nullable=True)

    motorcycles = relationship("Motorcycle", back_populates="product_model")
    prices = relationship("Price", back_populates="product_model")
    purchase_order_items = relationship("PurchaseOrderItem", back_populates="product_model")

class Invoice(Base):
    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True, index=True)
    invoice_number = Column(String(50), index=True, nullable=False, unique=True)
    pos_id = Column(String(20), nullable=False)
    usin = Column(String(50), nullable=False) # Updated to be Unique in context, but FBR allows multiple? USIN is unique POS ID basically.
    datetime = Column(DateTime, default=pk_now)

    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    customer = relationship("Customer", back_populates="invoices")
    
    total_sale_value = Column(Float, nullable=False)
    total_tax_charged = Column(Float, nullable=False)
    total_further_tax = Column(Float, default=0.0)
    total_quantity = Column(Float, nullable=False)
    total_amount = Column(Float, nullable=False)
    discount = Column(Float, default=0.0)
    
    payment_mode = Column(String(20), default="Cash")

    # Snapshot of the buyer's type (INDIVIDUAL / DEALER) taken when the invoice
    # was created. Never recomputed from the customer's current type, so
    # converting a dealer to a customer leaves old invoices classified as-is.
    # NULL only on rows written by code that predates this column.
    invoice_party_type = Column(String(20), nullable=True, index=True)

    fbr_invoice_number = Column(String(50), nullable=True)
    is_fiscalized = Column(Boolean, default=False)
    # PENDING: saved, not yet accepted, safe to send.
    # PROCESSING: a send is in flight.
    # UNKNOWN: FBR was contacted and the result was not confirmed. Do not send again.
    # FAILED: FBR explicitly refused the invoice. The frame stays reserved until this invoice is deleted.
    # SYNCED: FBR accepted. The frame cannot be sold again.
    sync_status = Column(String(20), default="PENDING")
    status_updated_at = Column(DateTime, default=dt.datetime.utcnow)
    fbr_response_code = Column(String(10), nullable=True)
    fbr_response_message = Column(String(255), nullable=True)
    fbr_full_response = Column(JSON, nullable=True)
    # One entry per submission attempt: status, time, and the message recorded then.
    submission_log = Column(JSON, nullable=True)
    
    # Sequential processing fields
    upload_attempts = Column(Integer, default=0)
    max_upload_attempts = Column(Integer, default=5)
    next_upload_attempt = Column(DateTime, nullable=True)
    upload_priority = Column(Integer, default=0)
    is_processing = Column(Boolean, default=False)
    
    items = relationship("InvoiceItem", back_populates="invoice", cascade="all, delete-orphan")

class InvoiceItem(Base):
    __tablename__ = "invoice_items"

    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=False)
    
    motorcycle_id = Column(Integer, ForeignKey("motorcycles.id"), nullable=True)
    motorcycle = relationship("Motorcycle")
    
    item_code = Column(String(50), nullable=False)
    item_name = Column(String(100), nullable=False)
    pct_code = Column(String(20), nullable=True)
    
    quantity = Column(Float, nullable=False)
    tax_rate = Column(Float, nullable=False)
    sale_value = Column(Float, nullable=False)
    tax_charged = Column(Float, nullable=False)
    further_tax = Column(Float, default=0.0)
    total_amount = Column(Float, nullable=False)
    discount = Column(Float, default=0.0)
    invoice_type = Column(String(20), nullable=True)

    invoice = relationship("Invoice", back_populates="items")

    __table_args__ = (
        # One invoice line per motorcycle. Deleting the invoice (an authorized
        # release after a confirmed FBR rejection) frees the frame for another sale.
        UniqueConstraint("motorcycle_id", name="uq_invoice_item_motorcycle"),
    )


class AdvanceBooking(Base):
    __tablename__ = "advance_bookings"

    id = Column(Integer, primary_key=True, index=True)
    booking_number = Column(String(50), index=True, nullable=False, unique=True)
    created_at = Column(DateTime, default=pk_now, index=True)

    customer_name = Column(String(100), nullable=False)
    customer_phone = Column(String(20), nullable=True)
    motorcycle_model = Column(String(50), nullable=False)
    model_code = Column(String(30), index=True, nullable=True)
    model_seq = Column(Integer, index=True, nullable=True)
    color = Column(String(30), nullable=False)

    total_price = Column(Float, nullable=False)
    advance_paid = Column(Float, nullable=False)
    balance_amount = Column(Float, nullable=False)
    delivery_paid = Column(Float, default=0.0, nullable=False)

    status = Column(String(20), default="ACTIVE", index=True)
    delivered_at = Column(DateTime, nullable=True, index=True)
    advance_remaining = Column(Float, default=0.0, nullable=False)
    advance_applied = Column(Float, default=0.0, nullable=False)


class AdvanceBookingModelCounter(Base):
    __tablename__ = "advance_booking_model_counters"

    id = Column(Integer, primary_key=True, index=True)
    model_code = Column(String(30), unique=True, index=True, nullable=False)
    last_seq = Column(Integer, default=0, nullable=False)
    updated_at = Column(DateTime, default=dt.datetime.utcnow, index=True)


class AdvanceBookingAudit(Base):
    __tablename__ = "advance_booking_audit"

    id = Column(Integer, primary_key=True, index=True)
    booking_number = Column(String(50), index=True, nullable=False)
    action = Column(String(30), index=True, nullable=False)
    amount = Column(Float, nullable=False)
    before_advance_remaining = Column(Float, nullable=False)
    after_advance_remaining = Column(Float, nullable=False)
    before_balance_amount = Column(Float, nullable=True)
    after_balance_amount = Column(Float, nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)
    note = Column(String(255), nullable=True)


class Quotation(Base):
    """A standalone sales quotation. Completely independent of Invoice/
    AdvanceBooking - line items snapshot their model/color/price at save
    time (see QuotationItem) rather than foreign-keying into ProductModel/
    Price, so a later Price Table change never rewrites a historical
    quotation."""
    __tablename__ = "quotations"

    id = Column(Integer, primary_key=True, index=True)
    quotation_number = Column(String(50), index=True, nullable=False, unique=True)
    created_at = Column(DateTime, default=pk_now, index=True)
    updated_at = Column(DateTime, default=pk_now, nullable=True)

    customer_name = Column(String(100), nullable=False)
    customer_phone = Column(String(20), nullable=True)
    customer_address = Column(String(255), nullable=True)

    subtotal = Column(Float, nullable=False, default=0.0)  # motorcycles + accessories combined
    accessories_subtotal = Column(Float, nullable=False, default=0.0)
    discount_amount = Column(Float, nullable=False, default=0.0)
    total_amount = Column(Float, nullable=False, default=0.0)

    valid_until = Column(DateTime, nullable=True)
    notes = Column(String(500), nullable=True)

    status = Column(String(20), default="PENDING", index=True)  # PENDING | CANCELLED
    created_by = Column(String(100), nullable=True)

    items = relationship("QuotationItem", back_populates="quotation", cascade="all, delete-orphan")
    accessory_items = relationship("QuotationAccessoryItem", back_populates="quotation", cascade="all, delete-orphan")


class QuotationItem(Base):
    __tablename__ = "quotation_items"

    id = Column(Integer, primary_key=True, index=True)
    quotation_id = Column(Integer, ForeignKey("quotations.id"), nullable=False)
    quotation = relationship("Quotation", back_populates="items")

    line_no = Column(Integer, nullable=False, default=1)
    motorcycle_model = Column(String(50), nullable=False)  # plain snapshot, not FK'd to ProductModel
    color = Column(String(255), nullable=True)  # all colors available for this model, comma-separated (display only, not a single selection)
    quantity = Column(Float, nullable=False, default=1.0)
    unit_price = Column(Float, nullable=False)
    line_total = Column(Float, nullable=False)


class QuotationAccessoryItem(Base):
    """Add-on items (helmet, safeguard, etc.) manually priced by staff -
    deliberately no catalog/price table of its own, unlike motorcycle line
    items, per explicit instruction."""
    __tablename__ = "quotation_accessory_items"

    id = Column(Integer, primary_key=True, index=True)
    quotation_id = Column(Integer, ForeignKey("quotations.id"), nullable=False)
    quotation = relationship("Quotation", back_populates="accessory_items")

    line_no = Column(Integer, nullable=False, default=1)
    item_name = Column(String(100), nullable=False)
    quantity = Column(Float, nullable=False, default=1.0)
    unit_price = Column(Float, nullable=False)
    line_total = Column(Float, nullable=False)


class QuotationCounter(Base):
    __tablename__ = "quotation_counters"

    id = Column(Integer, primary_key=True, index=True)
    counter_key = Column(String(30), unique=True, index=True, nullable=False, default="GLOBAL")
    last_seq = Column(Integer, default=0, nullable=False)
    updated_at = Column(DateTime, default=dt.datetime.utcnow)


class CapturedData(Base):
    __tablename__ = "captured_data"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=True)
    father = Column(String(100), nullable=True)
    cnic = Column(String(20), nullable=True)
    cell = Column(String(20), nullable=True)
    address = Column(String(255), nullable=True)

    chassis_number = Column(String(50), index=True, nullable=False, unique=True)
    engine_number = Column(String(50), nullable=True)
    color = Column(String(30), nullable=True)
    model = Column(String(50), nullable=True)
    
    is_deleted = Column(Boolean, default=False)
    created_at = Column(DateTime, default=dt.datetime.utcnow)

class Motorcycle(Base):
    __tablename__ = "motorcycles"

    id = Column(Integer, primary_key=True, index=True)

    product_model_id = Column(Integer, ForeignKey("product_models.id"), nullable=False)
    product_model = relationship("ProductModel", back_populates="motorcycles")

    vin = Column(String(50), nullable=True, unique=True)
    chassis_number = Column(String(50), nullable=False, unique=True)
    engine_number = Column(String(50), nullable=False, unique=True)
    
    year = Column(Integer, nullable=False)
    color = Column(String(30), nullable=True)
    
    cost_price = Column(Float, nullable=False)
    sale_price = Column(Float, nullable=False)
    
    status = Column(String(20), default="IN_STOCK")
    purchase_date = Column(DateTime, default=dt.datetime.utcnow)
    
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=True)
    supplier = relationship("Supplier", back_populates="motorcycles")

    @property
    def model(self):
        return self.product_model.model_name if self.product_model else None

    @property
    def make(self):
        return self.product_model.make if self.product_model else None

class Price(Base):
    __tablename__ = "prices"

    id = Column(Integer, primary_key=True, index=True)

    product_model_id = Column(Integer, ForeignKey("product_models.id"), nullable=False)
    product_model = relationship("ProductModel", back_populates="prices")
    
    base_price = Column(Float, nullable=False)
    tax_amount = Column(Float, nullable=False)
    levy_amount = Column(Float, nullable=False)
    total_price = Column(Float, nullable=False)
    
    optional_features = Column(JSON, nullable=True)
    
    effective_date = Column(DateTime, default=dt.datetime.utcnow, index=True)
    expiration_date = Column(DateTime, nullable=True, index=True)
    currency = Column(String(10), default='Rs')

    __table_args__ = (
        Index('idx_price_model_active', 'product_model_id', 'expiration_date'),
    )

    @property
    def model(self):
        return self.product_model.model_name if self.product_model else None

class Supplier(Base):
    __tablename__ = "suppliers"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    contact_person = Column(String(100), nullable=True)
    phone = Column(String(20), nullable=True)
    email = Column(String(100), nullable=True)
    address = Column(String(255), nullable=True)
    
    motorcycles = relationship("Motorcycle", back_populates="supplier")

class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id = Column(Integer, primary_key=True, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"), nullable=False)
    order_date = Column(DateTime, default=dt.datetime.utcnow)
    status = Column(String(20), default="PENDING")
    total_amount = Column(Float, default=0.0)
    
    supplier = relationship("Supplier")
    items = relationship("PurchaseOrderItem", back_populates="order", cascade="all, delete-orphan")

class PurchaseOrderItem(Base):
    __tablename__ = "purchase_order_items"

    id = Column(Integer, primary_key=True, index=True)
    po_id = Column(Integer, ForeignKey("purchase_orders.id"), nullable=False)
    
    product_model_id = Column(Integer, ForeignKey("product_models.id"), nullable=False)
    product_model = relationship("ProductModel", back_populates="purchase_order_items")
    
    color = Column(String(30), nullable=True)
    quantity = Column(Integer, nullable=False)
    unit_price = Column(Float, nullable=False)
    total_price = Column(Float, nullable=False)
    
    order = relationship("PurchaseOrder", back_populates="items")

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(20), default="sales")
    is_active = Column(Boolean, default=True)


class StaffAccount(Base):
    """A logged-in desktop operator - Admin or Staff."""
    __tablename__ = "desktop_staff_accounts"

    ADMIN = "ADMIN"
    STAFF = "STAFF"

    id = Column(Integer, primary_key=True, index=True)
    mobile_number = Column(String(20), nullable=False, index=True, unique=True)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(150), nullable=False)
    role = Column(String(10), nullable=False, default=STAFF)
    is_active = Column(Boolean, default=True)
    created_by_id = Column(Integer, ForeignKey("desktop_staff_accounts.id"), nullable=True)
    created_at = Column(DateTime, default=pk_now)
    updated_at = Column(DateTime, default=pk_now, onupdate=pk_now)


class StaffPermission(Base):
    """One granted module codename for a Staff account (see
    app/core/staff_modules.py for the fixed list of codenames). Admin
    accounts bypass this table entirely (full access) - only Staff rows are
    ever looked up here."""
    __tablename__ = "desktop_staff_permissions"
    __table_args__ = (
        Index("uq_staff_account_module", "staff_account_id", "module_code", unique=True),
    )

    id = Column(Integer, primary_key=True, index=True)
    staff_account_id = Column(Integer, ForeignKey("desktop_staff_accounts.id"), nullable=False, index=True)
    module_code = Column(String(50), nullable=False)


class PasswordResetOTP(Base):
    """A one-time code for the login screen's "Forgot Password" flow, keyed
    by mobile_number. verified_at and consumed_at are separate, sequential
    steps (not a single "used" flag) so a verified-but-not-yet-spent code
    can't be reused indefinitely - see app/services/staff_account_service.py's
    OTP functions for the request -> verify -> reset lifecycle this supports."""
    __tablename__ = "password_reset_otps"

    id = Column(Integer, primary_key=True, index=True)
    mobile_number = Column(String(20), nullable=False, index=True)
    otp_hash = Column(String(255), nullable=False)
    attempts = Column(Integer, default=0)
    expires_at = Column(DateTime, nullable=False)
    verified_at = Column(DateTime, nullable=True)
    consumed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=pk_now)


class FBRConfiguration(Base):
    __tablename__ = "fbr_configurations"

    id = Column(Integer, primary_key=True, index=True)
    environment = Column(String(20), nullable=False, unique=True)
    is_active = Column(Boolean, default=False)
    
    api_base_url = Column(String(255), nullable=False)
    pos_id = Column(String(50), nullable=True)
    usin = Column(String(50), nullable=True)
    auth_token = Column(String(500), nullable=True)
    secret_key = Column(String(255), nullable=True) # New field for HMAC signature
    
    tax_rate = Column(Float, default=18.0)
    invoice_type = Column(String(20), default="3rd Schedule New")
    discount = Column(Float, default=0.0)
    pos_fee = Column(Float, default=1.0)
    
    pct_code = Column(String(20), default="8711.2010")
    item_code = Column(String(50), nullable=True)
    item_name = Column(String(100), nullable=True)
    business_name = Column(String(100), nullable=True, default="Ehsan Trader")
    
    updated_at = Column(DateTime, default=dt.datetime.utcnow, onupdate=dt.datetime.utcnow)

class MigrationHistory(Base):
    __tablename__ = "migration_history"

    id = Column(Integer, primary_key=True, index=True)
    version = Column(Integer, nullable=False, unique=True)
    description = Column(String(255), nullable=True)
    applied_at = Column(DateTime, default=dt.datetime.utcnow)

# --- Spare Parts Ledger ---
class LedgerTransactionType(str, enum.Enum):
    CREDIT = "CREDIT"  # Deposit
    DEBIT = "DEBIT"    # Spare part order

class SpareLedgerTransaction(Base):
    __tablename__ = "spare_ledger_transactions"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=dt.datetime.utcnow, index=True)
    trans_type = Column(String(10), nullable=False)
    amount = Column(Float, nullable=False)
    reference_number = Column(String(50), nullable=True)
    description = Column(String(255), nullable=True)
    cash_type = Column(String(20), nullable=True, default="HARD_CASH") # BANK or HARD_CASH
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    month_key = Column(String(7), index=True)  # YYYY-MM of closing cycle (6th..5th)

class SpareLedgerMonthlyClose(Base):
    __tablename__ = "spare_ledger_monthly_close"

    id = Column(Integer, primary_key=True, index=True)
    month_key = Column(String(7), nullable=False, unique=True)  # YYYY-MM representing cycle ending on 5th
    closed_at = Column(DateTime, nullable=False)
    opening_balance = Column(Float, default=0.0)
    total_credits = Column(Float, default=0.0)
    total_debits = Column(Float, default=0.0)
    closing_balance = Column(Float, default=0.0)
    carried_forward = Column(Float, default=0.0)
    status = Column(String(10), default="CLOSED")

class SpareLedgerAudit(Base):
    __tablename__ = "spare_ledger_audit"

    id = Column(Integer, primary_key=True, index=True)
    action = Column(String(50), nullable=False)  # CREATE_TXN, UPDATE_TXN, CLOSE_MONTH, EXPORT
    timestamp = Column(DateTime, default=dt.datetime.utcnow)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    transaction_id = Column(Integer, ForeignKey("spare_ledger_transactions.id"), nullable=True)
    details = Column(JSON, nullable=True)

# --- SMS & WhatsApp Module ---
class SMSStatus(str, enum.Enum):
    PENDING = "PENDING"
    SENDING = "SENDING"
    SENT = "SENT"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    SCHEDULED = "SCHEDULED"

class SMSCampaign(Base):
    __tablename__ = "sms_campaigns"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False, unique=True)
    template = Column(String(1000), nullable=False)
    channel = Column(String(20), default="SMS") # SMS, WHATSAPP
    total_recipients = Column(Integer, default=0)
    sent_count = Column(Integer, default=0)
    failed_count = Column(Integer, default=0)
    status = Column(String(20), default="PENDING", index=True) # PENDING, RUNNING, COMPLETED, PAUSED
    error_message = Column(String(500), nullable=True)
    
    # Metadata for Excel-based campaigns
    excel_file_path = Column(String(255), nullable=True)
    merge_fields = Column(JSON, nullable=True) # List of column names found in Excel
    
    scheduled_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)
    started_at = Column(DateTime, nullable=True)
    paused_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    
    is_deleted = Column(Boolean, default=False, index=True)
    deleted_at = Column(DateTime, nullable=True)
    
    messages = relationship("SMSQueue", back_populates="campaign", cascade="all, delete-orphan")

class SMSQueue(Base):
    __tablename__ = "sms_queue"

    id = Column(Integer, primary_key=True, index=True)
    campaign_id = Column(Integer, ForeignKey("sms_campaigns.id"), nullable=True)
    channel = Column(String(20), default="SMS") # SMS, WHATSAPP
    phone_number = Column(String(20), nullable=False, index=True)
    recipient_name = Column(String(100), nullable=True)
    message = Column(String(1000), nullable=False)
    status = Column(String(20), default=SMSStatus.PENDING, index=True)
    
    # Retry Logic Fields
    retry_count = Column(Integer, default=0)
    max_retries = Column(Integer, default=3)
    next_retry_at = Column(DateTime, nullable=True, index=True)
    retry_history = Column(JSON, nullable=True) # List of {timestamp, error, attempt}
    
    error_message = Column(String(255), nullable=True)
    
    # Reference to invoice if applicable
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=True)
    
    # Analytics data
    is_read = Column(Boolean, default=False)
    read_at = Column(DateTime, nullable=True)
    response_received = Column(Boolean, default=False)
    last_response = Column(String(500), nullable=True)
    
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)
    sent_at = Column(DateTime, nullable=True)
    scheduled_at = Column(DateTime, nullable=True, index=True)
    
    campaign = relationship("SMSCampaign", back_populates="messages")
    invoice = relationship("Invoice")

class SMSConfiguration(Base):
    __tablename__ = "sms_configurations"

    id = Column(Integer, primary_key=True, index=True)
    is_enabled = Column(Boolean, default=False)
    gateway_type = Column(String(20), default="WIFI") # WIFI or CLOUD
    
    # WiFi Gateway Settings (SMS)
    gateway_ip = Column(String(100), nullable=True) 
    gateway_port = Column(String(10), default="8080")
    use_https = Column(Boolean, default=False)
    
    # Cloud/Common Settings
    api_url = Column(String(255), nullable=True) # Cloud Server URL
    cloud_username = Column(String(100), nullable=True)
    cloud_password = Column(String(100), nullable=True)
    gateway_username = Column(String(100), nullable=True) # WiFi Username
    gateway_password = Column(String(100), nullable=True) # WiFi Password
    api_key = Column(String(100), nullable=True)
    delay_seconds = Column(Integer, default=5)
    
    # Templates
    invoice_template = Column(String(500), default="Dear {customer}, your invoice {invoice_no} for Rs. {amount} has been generated. FBR ID: {fbr_id}")
    booking_template = Column(String(500), default="Dear {customer}, your booking for {model} ({color}) is confirmed. Booking #: {booking_no}. Paid: Rs. {paid}. Balance: Rs. {balance}.")
    otp_template = Column(String(500), default="Your verification code is {code}")
    owner_phone_number = Column(String(20), nullable=True)
    spare_ledger_credit_template = Column(String(500), default="Spare Ledger: Credit received of Rs. {amount} via {source}. Reference: {reference}. Description: {description}. Balance: Rs. {balance}")
    spare_ledger_debit_template = Column(String(500), default="Spare Ledger: Debit/Order of Rs. {amount} via {source}. Reference: {reference}. Description: {description}. Balance: Rs. {balance}")
    credit_sale_template = Column(String(500), default="Dear {customer}, credit sale of {model} (Chassis: {chassis}) is confirmed. Credit: Rs. {credit_price}. Advance: Rs. {advance}. Balance: Rs. {balance}.")
    credit_payment_template = Column(String(500), default="Dear {customer}, installment of Rs. {amount} received. Penalty: Rs. {penalty}. Discount: Rs. {discount}. Remaining balance: Rs. {balance}.")
    finance_sale_template = Column(String(500), default="Dear {customer}, finance account {sale_id} for {model} (Chassis: {chassis}) is confirmed. Finance: Rs. {credit_price}. Down: Rs. {down}. Balance: Rs. {balance}.")
    finance_installment_template = Column(String(500), default="Dear {customer}, installment of Rs. {amount} received for {sale_id}. New balance: Rs. {balance}.")

    # Per-feature enable/disable toggles (all default True so existing production installs keep SMS flowing after upgrade)
    invoice_sms_enabled = Column(Boolean, default=True)
    booking_sms_enabled = Column(Boolean, default=True)
    spare_credit_sms_enabled = Column(Boolean, default=True)
    spare_debit_sms_enabled = Column(Boolean, default=True)
    credit_sale_payment_sms_enabled = Column(Boolean, default=True)
    finance_sale_installment_sms_enabled = Column(Boolean, default=True)
    
    updated_at = Column(DateTime, default=dt.datetime.utcnow, onupdate=dt.datetime.utcnow)

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, nullable=True) # Optional link to user table if it exists
    action = Column(String(50), nullable=False) # DELETE, RETRY, START, etc.
    resource_type = Column(String(50), nullable=False) # CAMPAIGN, MESSAGE
    resource_id = Column(Integer, nullable=False)
    details = Column(JSON, nullable=True)
    ip_address = Column(String(45), nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)

class AppConfiguration(Base):
    __tablename__ = "app_configurations"

    id = Column(Integer, primary_key=True, index=True)
    auto_push_enabled = Column(Boolean, default=False)
    auto_push_interval = Column(Integer, default=5) # seconds
    address_shortcodes = Column(JSON, nullable=True)
    urdu_font_enabled = Column(Boolean, default=False)
    urdu_font_family = Column(String(200), default="Jameel Noori Nastaleeq")
    urdu_font_path = Column(String(500), default="")
    urdu_font_size = Column(Integer, default=14)
    ui_font_enabled = Column(Boolean, default=False)
    ui_font_family = Column(String(200), default="")
    ui_font_size = Column(Integer, default=13)
    sidebar_font_size = Column(Integer, default=15)
    sidebar_group_font_size = Column(Integer, default=12)
    sidebar_header_font_size = Column(Integer, default=18)
    sidebar_footer_font_size = Column(Integer, default=15)
    sidebar_exit_font_size = Column(Integer, default=16)
    sidebar_collapsed_font_size = Column(Integer, default=18)

    # Invoice Print Template: user-supplied default logo (persisted as base64 data URL)
    invoice_logo_data_url = Column(Text, nullable=True)
    invoice_logo_name = Column(String(200), nullable=True)

    # Invoice formatting standardization (ensures identical appearance on all PCs)
    invoice_font_family = Column(String(200), default="Arial, sans-serif")
    invoice_font_field_size_pt = Column(Integer, default=11)
    invoice_font_label_size_pt = Column(Integer, default=9)
    invoice_font_weight_field = Column(Integer, default=600)
    invoice_font_weight_label = Column(Integer, default=500)
    invoice_business_name_size_pt = Column(Integer, default=16)
    invoice_business_name_weight = Column(Integer, default=800)
    invoice_color_label = Column(String(20), default="#555555")
    invoice_mono_font_family = Column(String(200), default="Consolas, 'Courier New', monospace")

    updated_at = Column(DateTime, default=dt.datetime.utcnow, onupdate=dt.datetime.utcnow)


class CreditBook(Base):
    __tablename__ = "credit_book"

    id = Column(Integer, primary_key=True, index=True)
    date = Column(DateTime, default=dt.datetime.utcnow, index=True)
    customer_name = Column(String(100), nullable=False, index=True)
    chassis_no = Column(String(50), nullable=False, index=True)
    model = Column(String(50), nullable=True)
    color = Column(String(30), nullable=True)
    price = Column(Float, nullable=True)
    decided_amount = Column(Float, nullable=False)
    advance = Column(Float, nullable=False)
    months = Column(Integer, default=0)
    days = Column(Integer, default=0)
    remaining_balance = Column(Float, nullable=False)
    description = Column(String(500), nullable=True)
    
    created_at = Column(DateTime, default=dt.datetime.utcnow)


class BulkCreditPurchase(Base):
    __tablename__ = "bulk_credit_purchases"

    id = Column(Integer, primary_key=True, index=True)
    date = Column(DateTime, default=dt.datetime.utcnow, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    customer_name = Column(String(100), nullable=False)
    
    total_amount = Column(Float, default=0.0)
    total_advance = Column(Float, default=0.0)
    remaining_balance = Column(Float, default=0.0)
    
    months = Column(Integer, default=0)
    days = Column(Integer, default=0)
    
    status = Column(String(20), default="ACTIVE") # ACTIVE, COMPLETED, OVERDUE
    description = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)

    items = relationship("BulkCreditItem", back_populates="purchase", cascade="all, delete-orphan")
    schedules = relationship("CreditPaymentSchedule", back_populates="purchase", cascade="all, delete-orphan")
    customer = relationship("Customer")

class BulkCreditItem(Base):
    __tablename__ = "bulk_credit_items"

    id = Column(Integer, primary_key=True, index=True)
    purchase_id = Column(Integer, ForeignKey("bulk_credit_purchases.id"), nullable=False)
    
    chassis_no = Column(String(50), nullable=False, index=True)
    engine_no = Column(String(50), nullable=True)
    model = Column(String(50), nullable=True)
    color = Column(String(30), nullable=True)
    
    unit_price = Column(Float, nullable=False)
    discount = Column(Float, default=0.0)
    net_price = Column(Float, nullable=False)
    
    purchase = relationship("BulkCreditPurchase", back_populates="items")

class CreditPaymentSchedule(Base):
    __tablename__ = "credit_payment_schedules"

    id = Column(Integer, primary_key=True, index=True)
    purchase_id = Column(Integer, ForeignKey("bulk_credit_purchases.id"), nullable=False)
    
    installment_no = Column(Integer, nullable=False)
    due_date = Column(DateTime, nullable=False)
    amount_due = Column(Float, nullable=False)
    amount_paid = Column(Float, default=0.0)
    status = Column(String(20), default="PENDING") # PENDING, PAID, PARTIAL
    
    purchase = relationship("BulkCreditPurchase", back_populates="schedules")


class CreditSale(Base):
    __tablename__ = "credit_sales"

    id = Column(Integer, primary_key=True, index=True)
    sale_date = Column(DateTime, default=dt.datetime.utcnow, index=True)
    buyer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    buyer_type = Column(String(20), nullable=False) # Customer or Dealer
    duration_months = Column(Integer, default=0)
    duration_days = Column(Integer, default=0)
    
    total_cash_price = Column(Float, default=0.0)
    total_credit_price = Column(Float, default=0.0)
    advance_payment = Column(Float, default=0.0)
    advance_payment_mode = Column(String(50), default="Cash")
    remaining_amount = Column(Float, default=0.0)
    
    status = Column(String(20), default="ACTIVE")
    created_at = Column(DateTime, default=dt.datetime.utcnow)

    items = relationship("CreditSaleItem", back_populates="sale", cascade="all, delete-orphan")
    buyer = relationship("Customer")

class CreditSaleItem(Base):
    __tablename__ = "credit_sale_items"

    id = Column(Integer, primary_key=True, index=True)
    sale_id = Column(Integer, ForeignKey("credit_sales.id"), nullable=False)

    chassis_number = Column(String(50), nullable=False, index=True, unique=True)
    model = Column(String(50), nullable=True)
    color = Column(String(30), nullable=True)
    cash_price = Column(Float, nullable=False)
    credit_price = Column(Float, nullable=False)
    
    sale = relationship("CreditSale", back_populates="items")

class CreditPayment(Base):
    __tablename__ = "credit_payments"

    id = Column(Integer, primary_key=True, index=True)
    payment_date = Column(DateTime, default=dt.datetime.utcnow, index=True)
    buyer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    amount = Column(Float, nullable=False) # Base payment amount
    penalty_amount = Column(Float, default=0.0)
    discount_amount = Column(Float, default=0.0)
    net_amount = Column(Float, nullable=False) # amount + penalty - discount
    payment_mode = Column(String(50), default="Cash") # Cash, Bank Transfer, Credit Card, etc.
    invoice_reference = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)

    buyer = relationship("Customer")

class BuyerLedger(Base):
    __tablename__ = "buyer_ledger"

    id = Column(Integer, primary_key=True, index=True)
    date = Column(DateTime, default=dt.datetime.utcnow, index=True)
    buyer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    chassis_number = Column(String(50), nullable=True, index=True)
    description = Column(String(255), nullable=True)
    debit = Column(Float, default=0.0) # For sales
    credit = Column(Float, default=0.0) # For payments
    balance = Column(Float, default=0.0) # Running balance
    
    reference_id = Column(Integer, nullable=True) # ID of CreditSale or CreditPayment
    reference_type = Column(String(20), nullable=True) # SALE or PAYMENT
    
    created_at = Column(DateTime, default=dt.datetime.utcnow)

    buyer = relationship("Customer")


class ReportTemplate(Base):
    __tablename__ = "report_templates"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False, unique=True)
    description = Column(String(500), nullable=True)
    definition = Column(JSON, nullable=False)
    is_active = Column(Boolean, default=True)
    created_by_user_id = Column(Integer, nullable=True)
    created_by_role = Column(String(20), default="admin")
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=dt.datetime.utcnow, onupdate=dt.datetime.utcnow, index=True)


class ReportSchedule(Base):
    __tablename__ = "report_schedules"

    id = Column(Integer, primary_key=True, index=True)
    template_id = Column(Integer, ForeignKey("report_templates.id"), nullable=False, index=True)
    enabled = Column(Boolean, default=True, index=True)
    interval_minutes = Column(Integer, default=60)
    export_format = Column(String(10), default="pdf")
    recipients = Column(JSON, nullable=True)
    last_run_at = Column(DateTime, nullable=True, index=True)
    created_by_user_id = Column(Integer, nullable=True)
    created_by_role = Column(String(20), default="admin")
    created_at = Column(DateTime, default=dt.datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=dt.datetime.utcnow, onupdate=dt.datetime.utcnow, index=True)

    template = relationship("ReportTemplate")


class ReportRun(Base):
    __tablename__ = "report_runs"

    id = Column(Integer, primary_key=True, index=True)
    schedule_id = Column(Integer, ForeignKey("report_schedules.id"), nullable=False, index=True)
    status = Column(String(20), default="STARTED", index=True)
    started_at = Column(DateTime, default=dt.datetime.utcnow, index=True)
    finished_at = Column(DateTime, nullable=True, index=True)
    file_path = Column(String(500), nullable=True)
    error_message = Column(String(1000), nullable=True)

    schedule = relationship("ReportSchedule")


class PrintTemplateLayout(Base):
    __tablename__ = "print_template_layouts"

    id = Column(Integer, primary_key=True, index=True)
    template_name = Column(String(80), unique=True, index=True, nullable=False)
    positions = Column(JSON, nullable=False)
    updated_at = Column(DateTime, default=dt.datetime.utcnow, onupdate=dt.datetime.utcnow, index=True)


class FinanceCreditSale(Base):
    __tablename__ = "finance_credit_sales"

    id = Column(Integer, primary_key=True, index=True)
    sale_id = Column(String(50), index=True, nullable=False, unique=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    customer_name = Column(String(100), nullable=False)
    chassis_no = Column(String(50), nullable=False, index=True)
    engine_no = Column(String(50), nullable=True)
    model = Column(String(50), nullable=True)
    cash_price = Column(Float, default=0.0)
    credit_price = Column(Float, default=0.0)
    down_payment = Column(Float, default=0.0)
    down_payment_method = Column(String(50), default="Cash")
    duration_months = Column(Integer, default=0)
    duration_days = Column(Integer, default=0)
    installment_amount = Column(Float, default=0.0)
    sale_date = Column(DateTime, default=dt.datetime.utcnow, index=True)
    due_date = Column(DateTime, nullable=True, index=True)
    remaining_balance = Column(Float, default=0.0)
    status = Column(String(20), default="ACTIVE") # ACTIVE, CLOSED, OVERDUE
    credit_type = Column(String(50), default="Advanced Separate Finance")
    notes = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)

    customer = relationship("Customer")

class FinanceInstallment(Base):
    __tablename__ = "finance_installments"

    id = Column(Integer, primary_key=True, index=True)
    payment_id = Column(String(50), index=True, nullable=False, unique=True)
    sale_id = Column(Integer, ForeignKey("finance_credit_sales.id"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    paid_amount = Column(Float, nullable=False)
    penalty_amount = Column(Float, default=0.0)
    discount_amount = Column(Float, default=0.0)
    payment_date = Column(DateTime, default=dt.datetime.utcnow, index=True)
    payment_method = Column(String(50), default="Cash")
    reference_no = Column(String(50), nullable=True)
    notes = Column(String(500), nullable=True)
    loan_id = Column(Integer, nullable=True)
    installment_no = Column(Integer, nullable=True)
    due_date = Column(DateTime, nullable=True)
    principal_due = Column(Float, default=0.0)
    interest_due = Column(Float, default=0.0)
    fees_due = Column(Float, default=0.0)
    total_due = Column(Float, default=0.0)
    late_fee_accrued = Column(Float, default=0.0)
    late_fee_last_calculated_at = Column(DateTime, nullable=True)
    status = Column(String(20), default="PAID")
    paid_principal = Column(Float, default=0.0)
    paid_interest = Column(Float, default=0.0)
    paid_fees = Column(Float, default=0.0)
    paid_total = Column(Float, default=0.0)
    paid_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)

    sale = relationship("FinanceCreditSale")
    customer = relationship("Customer")

class FinanceLedger(Base):
    __tablename__ = "finance_ledger"

    id = Column(Integer, primary_key=True, index=True)
    ledger_id = Column(String(50), index=True, nullable=False, unique=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False, index=True)
    sale_id = Column(Integer, ForeignKey("finance_credit_sales.id"), nullable=True, index=True)
    entry_type = Column(String(20), nullable=False)
    description = Column(String(500), nullable=True)
    debit = Column(Float, default=0.0)
    credit = Column(Float, default=0.0)
    balance = Column(Float, default=0.0)
    entry_date = Column(DateTime, default=dt.datetime.utcnow, index=True)
    created_at = Column(DateTime, default=dt.datetime.utcnow)

    customer = relationship("Customer")
    sale = relationship("FinanceCreditSale")

