"""Invoice creation + FBR upload for the customer portal's staff-only
"Create Invoice" feature. Mirrors app/services/invoice_service.py's
create_invoice/sync_invoice on the desktop side closely enough that both
apps produce identical Invoice/InvoiceItem rows and identical FBR
submission outcomes (SYNCED/FAILED/PENDING semantics, echo detection) -
this is a deliberate port, not an import, so the two apps stay fully
independent (see portal/fbr_client.py's module docstring)."""
import logging
import re
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone

try:
    from zoneinfo import ZoneInfo
    _PKT = ZoneInfo('Asia/Karachi')
except Exception:
    _PKT = dt_timezone(timedelta(hours=5))

import base64
import io

import qrcode
import requests
from django.db import transaction
from tenacity import RetryError

from .db_utils import refresh_pk_after_insert
from .fbr_client import fbr_client, get_active_fbr_settings
from .models import Customer, Invoice, InvoiceItem, Motorcycle, Price, ProductModel

logger = logging.getLogger(__name__)


def generate_qr_code_base64(data: str) -> str:
    """Encodes `data` (the FBR-issued fiscal invoice number) into a Version 2
    (25×25) QR PNG, returned as base64. Print size is 0.70–1.00 inch on the
    Honda pad (default 1.00 inch)."""
    payload = (data or '').strip()
    qr = qrcode.QRCode(
        version=2,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=12,
        border=2,
    )
    qr.add_data(payload)
    try:
        qr.make(fit=False)
    except Exception:
        qr.make(fit=True)
    img = qr.make_image(fill_color='black', back_color='white')
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return base64.b64encode(buf.getvalue()).decode()


class InvoiceValidationError(ValueError):
    """`field`, when set, is the form field name the error is about, so the
    API can return it in DRF's standard {field: [message]} shape and the
    frontend can show it under that specific input."""

    def __init__(self, message, field=None):
        super().__init__(message)
        self.field = field


def _pk_now_literal():
    """An aware datetime whose wall-clock digits equal the current Asia/
    Karachi time, pre-labeled as UTC. Django (USE_TZ=True, TIME_ZONE=
    Asia/Karachi project-wide) would otherwise treat a naive value as PKT
    and convert it to UTC before storage, shifting the raw bytes written
    to this shared MySQL column by 5 hours relative to how the desktop
    app's SQLAlchemy layer writes naive PKT wall-clock values directly
    with no conversion. Pre-labeling as UTC makes Django's forced
    localtime-to-UTC conversion a no-op, so the literal digits written
    match the desktop app's convention exactly."""
    naive_pkt = datetime.now(_PKT).replace(tzinfo=None)
    return naive_pkt.replace(tzinfo=dt_timezone.utc)


def _utc_now_literal():
    """Same trick, for the one column (status_updated_at) the desktop app
    deliberately stores as real UTC (datetime.utcnow()), not PKT."""
    return datetime.utcnow().replace(tzinfo=dt_timezone.utc)


def _safe_message(text, max_len=255):
    """invoices.fbr_response_message is a varchar(255). FBR's own error
    responses (especially from the Digital Invoicing gateway) can be much
    longer multi-line JSON blobs, and saving one untruncated raises a MySQL
    "Data too long for column" DataError that aborts the whole request
    with a raw 500 - the invoice never gets saved at all, and the portal
    just shows a generic "Failed to create invoice." Truncating here keeps
    the save working; the full response is still preserved separately in
    fbr_full_response for anyone who needs the details."""
    text = str(text) if text is not None else ''
    text = ' '.join(text.split())  # collapse newlines/indentation from raw JSON error bodies
    return text[:max_len]


def generate_next_invoice_number(usin: str) -> str:
    """Format: {USIN}-{0001}, matching the desktop app's
    generate_next_invoice_number exactly (same prefix, same table)."""
    usin = (usin or '').strip() or 'UNKNOWN'
    last = Invoice.objects.filter(invoice_number__startswith=f'{usin}-').order_by('-id').first()
    next_seq = 1
    if last:
        try:
            next_seq = int(last.invoice_number.split('-')[-1]) + 1
        except (ValueError, IndexError):
            next_seq = 1
    return f'{usin}-{next_seq:04d}'


def parse_color_list(raw) -> list[str]:
    """Split a price `colors` value into uppercase names.

    Prices store a comma string (\"Red, Black, Blue\") or a JSON list.
    Inventory can also hold colours the price row never listed (e.g. GOLD
    on CG125) — callers merge those separately.
    """
    if raw is None or raw == '':
        return []
    if isinstance(raw, (list, tuple)):
        parts = raw
    else:
        parts = str(raw).replace(';', ',').split(',')
    colors = []
    for part in parts:
        value = str(part).strip().strip('\'"[]').strip().upper()
        if value and value not in colors:
            colors.append(value)
    return colors


def _colors_for_model(product_model_id) -> list[str]:
    """Uppercase colors from the model's active prices plus stock frames."""
    colors = []
    if not product_model_id:
        return colors
    for price in Price.objects.filter(product_model_id=product_model_id, expiration_date__isnull=True):
        raw = ''
        if isinstance(price.optional_features, dict):
            raw = price.optional_features.get('colors') or price.optional_features.get('color') or ''
        for value in parse_color_list(raw):
            if value not in colors:
                colors.append(value)
    for stored in Motorcycle.objects.filter(product_model_id=product_model_id).values_list('color', flat=True):
        for value in parse_color_list(stored):
            if value not in colors:
                colors.append(value)
    return colors


def _require_listed_color(product_model_id, color: str) -> None:
    """A model that lists colors only accepts one of those colors.

    Stock frames (CG125 GOLD, extra Pridor colours) are allowed even when
    the active price row omitted them — same as the desktop combo addItem.
    """
    allowed = _colors_for_model(product_model_id)
    if allowed and (color or '').strip().upper() not in allowed:
        raise InvoiceValidationError('Select a color for this model.', field='color')


def get_price_for_model_color(product_model_id: int, color: str):
    """Mirrors app/services/price_service.py's get_price_by_model_and_color:
    the active (expiration_date NULL) price row for the model, preferring
    whichever variant's optional_features colour list contains the given
    color, falling back to the first active price."""
    prices = list(Price.objects.filter(product_model_id=product_model_id, expiration_date__isnull=True))
    if not prices:
        return None
    target = ''.join(ch for ch in (color or '') if ch.isalpha()).lower()
    if target:
        for p in prices:
            colors_raw = ''
            if isinstance(p.optional_features, dict):
                colors_raw = p.optional_features.get('colors') or p.optional_features.get('color') or ''
            candidates = [
                ''.join(ch for ch in c if ch.isalpha()).lower()
                for c in parse_color_list(colors_raw)
            ]
            if target in [c for c in candidates if c]:
                return p
    return prices[0]


def get_price_for_motorcycle(motorcycle: Motorcycle):
    return get_price_for_model_color(motorcycle.product_model_id, motorcycle.color)


def _map_invoice_type_label(raw: str) -> str:
    """Same mapping as the desktop invoice form (app/qt_ui/main_window.py)."""
    invoice_type_label = (raw or '').strip()
    if ' - ' in invoice_type_label:
        invoice_type_label = invoice_type_label.split(' - ', 1)[1].strip()
    if 'New' in invoice_type_label and '3rd' not in invoice_type_label:
        return 'Standard'
    if invoice_type_label == 'Debit Note':
        return 'Debit Note'
    if invoice_type_label == 'Credit Note':
        return 'Credit Note'
    if '3rd Schedule New' in invoice_type_label:
        return '3rd Schedule New'
    if '3rd Schedule Credit' in invoice_type_label:
        return '3rd Schedule Credit'
    return invoice_type_label or '3rd Schedule New'


def _ref_usin_required(invoice_type_label: str) -> bool:
    label = (invoice_type_label or '').lower()
    return 'debit' in label or 'credit' in label


_CNIC_RE = re.compile(r'^\d{5}-\d{7}-\d$')
_PHONE_RE = re.compile(r'^03\d{9}$')
_NTN_COMPLETE = re.compile(r'^\d{7}(?:-\d)?$')


def _ntn_for_fbr(text: str) -> str:
    """Blank, a dash, an incomplete value, or all-one-digit NTN is omitted."""
    value = (text or '').strip()
    if value == '' or set(value) <= {'-'}:
        return ''
    if not _NTN_COMPLETE.fullmatch(value):
        return ''
    digits = ''.join(ch for ch in value if ch.isdigit())
    if len(set(digits)) == 1:
        return ''
    return value


_MONTH_IN_TEXT = re.compile(
    r'(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)',
    re.IGNORECASE,
)
_DATE_CHASSIS = re.compile(
    r'^\d{1,2}[-/]([A-Za-z]{3,9}|\d{1,2})[-/]\d{2,4}$',
)


def looks_like_stock_chassis(value: str) -> bool:
    """Invoice chassis picker should only list frame numbers, not dates
    or other figures that happen to sit in the motorcycles table."""
    text = (value or '').strip().upper()
    if len(text) < 4 or any(ch.isspace() for ch in text):
        return False
    if _DATE_CHASSIS.match(text) or _MONTH_IN_TEXT.search(text):
        return False
    if not any(ch.isalpha() for ch in text) or not any(ch.isdigit() for ch in text):
        return False
    return True


def _machine_number_error(label: str, text: str) -> str | None:
    value = (text or '').strip()
    if not value:
        return f'{label} is required.'
    if any(ch.isspace() for ch in value):
        return f'{label} cannot contain spaces.'
    if len(value) < 4:
        return f'{label} must be at least 4 characters.'
    if not any(ch.isalnum() for ch in value):
        return f'{label} must include letters or digits.'
    if label.lower().startswith('chassis') and not looks_like_stock_chassis(value):
        return f'{label} is not a valid chassis number.'
    return None


def create_invoice(data: dict) -> Invoice:
    """Creates an Invoice + single InvoiceItem for one motorcycle chassis
    and immediately attempts to upload it to FBR, exactly like the desktop
    app's "New Invoice" screen (one bike per invoice). Raises
    InvoiceValidationError for anything the caller/form should have
    prevented (bad chassis, missing buyer info, etc). FBR-side failures do
    NOT raise - the Invoice is still saved locally with sync_status FAILED
    or PENDING, same as the desktop app, so it shows up for follow-up."""
    chassis_number = (data.get('chassis_number') or '').strip().upper()
    chassis_error = _machine_number_error('Chassis number', chassis_number)
    if chassis_error:
        raise InvoiceValidationError(chassis_error, field='chassis_number')

    engine_number_raw = (data.get('engine_number') or '').strip().upper()
    engine_error = _machine_number_error('Engine number', engine_number_raw)
    if engine_error:
        raise InvoiceValidationError(engine_error, field='engine_number')

    buyer_cnic = (data.get('buyer_cnic') or '').strip()
    if not buyer_cnic:
        raise InvoiceValidationError('CNIC is required.', field='buyer_cnic')
    if not _CNIC_RE.fullmatch(buyer_cnic):
        raise InvoiceValidationError('Format must be 12345-1234567-1.', field='buyer_cnic')
    cnic_digits = ''.join(ch for ch in buyer_cnic if ch.isdigit())
    if len(set(cnic_digits)) == 1:
        raise InvoiceValidationError('CNIC cannot be the same digit repeated.', field='buyer_cnic')

    # Same field rules as the desktop invoice form (form_validation.py).
    # NTN is optional: a blank or incomplete value is omitted, not rejected.
    buyer_name = (data.get('buyer_name') or '').strip()
    name_letters = sum(1 for ch in buyer_name if ch.isalpha())
    if name_letters == 0:
        raise InvoiceValidationError('Buyer name is required.', field='buyer_name')
    if name_letters < 3 or not all(ch.isalpha() or ch.isspace() for ch in buyer_name):
        raise InvoiceValidationError('Buyer name must be at least 3 letters.', field='buyer_name')

    buyer_father_name = (data.get('buyer_father_name') or '').strip()
    father_letters = sum(1 for ch in buyer_father_name if ch.isalpha())
    if father_letters == 0:
        raise InvoiceValidationError('Father name is required.', field='buyer_father_name')
    if father_letters < 3 or not all(ch.isalpha() or ch.isspace() for ch in buyer_father_name):
        raise InvoiceValidationError('Father name must be at least 3 letters.', field='buyer_father_name')

    buyer_phone = (data.get('buyer_phone') or '').strip()
    if not buyer_phone:
        raise InvoiceValidationError('Cell number is required.', field='buyer_phone')
    if not _PHONE_RE.fullmatch(buyer_phone):
        raise InvoiceValidationError('Format must be 03XXXXXXXXX.', field='buyer_phone')

    buyer_address = (data.get('buyer_address') or '').strip()
    if not buyer_address:
        raise InvoiceValidationError('Address is required.', field='buyer_address')
    if len(buyer_address) < 5:
        raise InvoiceValidationError('Address must be at least 5 characters.', field='buyer_address')

    buyer_ntn = _ntn_for_fbr(data.get('buyer_ntn') or '')

    if not data.get('product_model_id'):
        raise InvoiceValidationError('Model is required.', field='product_model_id')
    if not (data.get('color') or '').strip():
        raise InvoiceValidationError('Color is required.', field='color')

    invoice_type_raw = (data.get('invoice_type') or '11 - 3rd Schedule New').strip()
    invoice_type_label = _map_invoice_type_label(invoice_type_raw)
    ref_usin = (data.get('ref_usin') or '').strip() or None
    if _ref_usin_required(invoice_type_raw) and not ref_usin:
        raise InvoiceValidationError(
            'Reference USIN is required for a debit or credit note.',
            field='ref_usin',
        )

    settings = get_active_fbr_settings()

    with transaction.atomic():
        motorcycle = Motorcycle.objects.select_for_update().filter(chassis_number=chassis_number).first()
        if motorcycle:
            if motorcycle.status != Motorcycle.IN_STOCK:
                raise InvoiceValidationError(f'Motorcycle {chassis_number} is already {motorcycle.status}.', field='chassis_number')

            already_fiscalized = InvoiceItem.objects.filter(
                motorcycle_id=motorcycle.id, invoice__is_fiscalized=True,
            ).exists()
            if already_fiscalized:
                raise InvoiceValidationError(f'Chassis {chassis_number} is already fiscalized with FBR.', field='chassis_number')

            _require_listed_color(motorcycle.product_model_id, (data.get('color') or '').strip())
            price = get_price_for_motorcycle(motorcycle)
        else:
            # Chassis not in inventory - mirrors the desktop app's
            # invoice_service.create_invoice fallback: create the
            # Motorcycle record on the fly, already SOLD, as long as a
            # model and color were given.
            product_model_id = data.get('product_model_id')
            color = (data.get('color') or '').strip()
            if not product_model_id:
                raise InvoiceValidationError(
                    f'Chassis {chassis_number} was not found in inventory. Select a Model.', field='product_model_id'
                )
            if not color:
                raise InvoiceValidationError(
                    f'Chassis {chassis_number} was not found in inventory. Select a Color.', field='color'
                )
            product_model = ProductModel.objects.filter(id=product_model_id).first()
            if not product_model:
                raise InvoiceValidationError('Selected model was not found.', field='product_model_id')
            _require_listed_color(product_model.id, color)

            engine_number = engine_number_raw

            motorcycle = Motorcycle(
                chassis_number=chassis_number,
                engine_number=engine_number,
                product_model=product_model,
                year=datetime.now().year,
                color=color.upper(),
                cost_price=0.0,
                sale_price=0.0,
                status=Motorcycle.SOLD,
                purchase_date=_pk_now_literal(),
            )
            motorcycle.save()
            refresh_pk_after_insert(motorcycle)

            price = get_price_for_model_color(product_model.id, color)

        def _num(key, fallback):
            val = data.get(key)
            return float(val) if val not in (None, '') else fallback

        quantity = _num('quantity', 1.0)
        if quantity <= 0:
            raise InvoiceValidationError('Quantity must be greater than zero.', field='quantity')

        tax_rate = _num('tax_rate', float(settings.get('tax_rate') or 18.0))
        unit_sale_value = _num('sale_value', float(price.base_price) if price else 0.0)
        unit_tax_charged = _num('tax_charged', float(price.tax_amount) if price else round(unit_sale_value * tax_rate / 100.0, 2))
        unit_further_tax = _num('further_tax', float(price.levy_amount) if price else round(unit_sale_value * 3.0 / 100.0, 2))
        discount = _num('discount', 0.0)

        if unit_sale_value <= 0:
            raise InvoiceValidationError('Sale value must be greater than zero.', field='sale_value')
        if unit_tax_charged < 0:
            raise InvoiceValidationError('Tax charged cannot be negative.', field='tax_charged')
        if unit_further_tax < 0:
            raise InvoiceValidationError('Further tax cannot be negative.', field='further_tax')
        if discount < 0:
            raise InvoiceValidationError('Discount cannot be negative.', field='discount')

        # sale_value/tax_charged/further_tax are per-unit; the invoice/item
        # line reports the quantity-scaled total (standard invoicing
        # convention: line total = unit price x quantity), with Quantity
        # reported separately in the FBR payload.
        sale_value = round(unit_sale_value * quantity, 2)
        tax_charged = round(unit_tax_charged * quantity, 2)
        further_tax = round(unit_further_tax * quantity, 2)
        gross = sale_value + tax_charged + further_tax
        if discount > gross:
            raise InvoiceValidationError(
                'Discount cannot be greater than the sale, tax, and further tax.',
                field='discount',
            )
        total_amount = round(gross - discount, 2)

        buyer_type = data.get('buyer_type') or Customer.INDIVIDUAL
        if buyer_type not in (Customer.INDIVIDUAL, Customer.DEALER):
            buyer_type = Customer.INDIVIDUAL

        customer = Customer.objects.filter(cnic=buyer_cnic).first()
        if customer:
            # Existing customer: don't overwrite permanent details (name,
            # father_name, phone, address) from the invoice form - only
            # NTN/type/is_deleted, matching desktop invoice_service.py.
            if buyer_ntn:
                customer.ntn = buyer_ntn.upper()
            # A converted party (converted_to_customer_at set) is never
            # re-promoted by the form; only a deliberate conversion can
            # change its type (same rule as the desktop app).
            if buyer_type == Customer.DEALER and not customer.converted_to_customer_at:
                customer.type = Customer.DEALER
            customer.is_deleted = False
            customer.save()
        else:
            # A CNIC that is not already a customer or a dealer is always
            # stored as a customer. Dealer is only kept for an existing party.
            customer = Customer(
                cnic=buyer_cnic,
                name=buyer_name.upper(),
                father_name=buyer_father_name.upper(),
                ntn=buyer_ntn.upper(),
                phone=buyer_phone,
                address=buyer_address.upper(),
                type=Customer.INDIVIDUAL,
                is_deleted=False,
                created_at=_pk_now_literal(),
            )
            customer.save()
            refresh_pk_after_insert(customer)

        usin_prefix = (settings.get('usin') or '').strip()
        invoice_number = generate_next_invoice_number(usin_prefix)

        item_name_base = settings.get('item_name') or 'Motorcycle'
        item_code_base = settings.get('item_code') or 'MOTO'
        pct_code = settings.get('pct_code') or '8711.2010'
        model_name = motorcycle.product_model.model_name
        color = motorcycle.color or ''
        final_item_name = f'{item_name_base} {model_name} {color}'.strip()
        final_item_code = f'{item_code_base}-{model_name}-{color}'.strip('-')

        invoice = Invoice(
            invoice_number=invoice_number,
            pos_id=settings.get('pos_id') or '',
            usin=invoice_number,
            datetime=_pk_now_literal(),
            customer=customer,
            total_sale_value=sale_value,
            total_tax_charged=tax_charged,
            total_further_tax=further_tax,
            total_quantity=quantity,
            total_amount=total_amount,
            discount=discount,
            payment_mode=data.get('payment_mode') or 'Cash',
            # Frozen snapshot of the buyer's type at creation (matches desktop).
            invoice_party_type=(customer.type or Customer.INDIVIDUAL),
            is_fiscalized=False,
            sync_status=Invoice.PENDING,
            fbr_response_message='Created via customer portal. Waiting for upload.',
            status_updated_at=_utc_now_literal(),
        )
        invoice.save()
        refresh_pk_after_insert(invoice)

        motorcycle.status = Motorcycle.SOLD
        motorcycle.save(update_fields=['status'])

        item = InvoiceItem(
            invoice=invoice,
            motorcycle=motorcycle,
            item_code=final_item_code,
            item_name=final_item_name,
            pct_code=pct_code,
            quantity=quantity,
            tax_rate=tax_rate,
            sale_value=sale_value,
            tax_charged=tax_charged,
            further_tax=further_tax,
            total_amount=total_amount,
            discount=discount,
        )
        item.save()
        refresh_pk_after_insert(item)

        _sync_invoice(invoice, item, settings, invoice_type_label, ref_usin)
        invoice.save()

    return invoice


def _sync_invoice(invoice: Invoice, item: InvoiceItem, settings: dict,
                  invoice_type_label: str | None = None, ref_usin: str | None = None) -> None:
    """Uploads to FBR and updates invoice.sync_status/fbr_* fields in
    place (caller is responsible for saving). Never raises - all FBR/
    network failures are captured onto the invoice itself, matching the
    desktop app's sync_invoice."""
    invoice_data = {
        'invoice_number': invoice.invoice_number,
        'datetime': invoice.datetime,
        'buyer_name': invoice.customer.name if invoice.customer else '',
        'buyer_ntn': invoice.customer.ntn if invoice.customer else '',
        'buyer_cnic': invoice.customer.cnic if invoice.customer else '',
        'buyer_phone': invoice.customer.phone if invoice.customer else '',
        'total_sale_value': invoice.total_sale_value,
        'total_tax_charged': invoice.total_tax_charged,
        'total_further_tax': invoice.total_further_tax,
        'total_quantity': invoice.total_quantity,
        'total_amount': invoice.total_amount,
        'discount': invoice.discount or 0.0,
        'payment_mode': invoice.payment_mode,
        'ref_usin': ref_usin,
        'items': [{
            'item_code': item.item_code,
            'item_name': item.item_name,
            'quantity': item.quantity,
            'tax_rate': item.tax_rate,
            'sale_value': item.sale_value,
            'tax_charged': item.tax_charged,
            'further_tax': item.further_tax,
            'total_amount': item.total_amount,
            'pct_code': item.pct_code,
            'discount': item.discount,
            'invoice_type': invoice_type_label or getattr(item, 'invoice_type', None) or settings.get('invoice_type'),
            'ref_usin': ref_usin,
        }],
    }

    try:
        try:
            response = fbr_client.post_invoice(invoice_data, settings)
            logger.info(f'FBR API Raw Response for {invoice.invoice_number}: {response}')
        except Exception as sync_err:
            logger.error(f'FBR API call failed for {invoice.invoice_number}: {sync_err}', exc_info=True)
            raise

        response_code = str(response.get('Code')) if response and response.get('Code') else None
        is_success = response_code == '100'

        returned_fbr_id = response.get('InvoiceNumber') or response.get('FBRInvoiceNo') or None
        returned_usin = response.get('USIN') or response.get('FBRUSIN') or None
        verification_url = (
            response.get('VerificationURL') or response.get('VerificationUrl') or response.get('QrCodeUrl') or None
        )
        qr_code = response.get('QrCode') or response.get('QRCode') or response.get('QRCodeImage') or None
        iris_validated = response.get('IrisValidated') if response else None
        is_verified = response.get('IsVerified') if response else None
        if is_verified is None and iris_validated is None:
            candidate = returned_usin or returned_fbr_id
            if candidate and candidate != invoice.invoice_number and len(candidate) >= 10:
                is_verified = True

        fbr_has_verification_artifacts = bool(returned_usin or verification_url or iris_validated or is_verified or qr_code)
        is_echo = (
            not fbr_has_verification_artifacts
            and returned_fbr_id is not None
            and returned_fbr_id == invoice.invoice_number
        )

        if is_success and returned_fbr_id and not is_echo:
            invoice.fbr_invoice_number = returned_fbr_id
            invoice.usin = returned_usin or returned_fbr_id or invoice.usin
            invoice.is_fiscalized = True
            invoice.sync_status = Invoice.SYNCED
            invoice.status_updated_at = _utc_now_literal()
            invoice.fbr_response_code = response_code
            response_text = response.get('Response')
            if isinstance(is_verified, bool) and is_verified:
                base_msg = 'Verified & Fiscalized'
            elif iris_validated:
                base_msg = 'Fiscalized (IRIS Validated)'
            else:
                base_msg = str(response_text) if response_text else 'Success'
            invoice.fbr_response_message = _safe_message(base_msg)
            invoice.fbr_full_response = response
            logger.info(f'FBR SUCCESS: Invoice {invoice.invoice_number} fiscalized as {returned_fbr_id}')

        elif is_echo:
            logger.error(f'FBR ECHO FAILURE: FBR returned echoed Invoice Number for {invoice.invoice_number}')
            invoice.sync_status = Invoice.FAILED
            invoice.status_updated_at = _utc_now_literal()
            invoice.fbr_response_message = 'FBR returned echoed Invoice Number (FBR Glitch)'
            invoice.fbr_full_response = response

        else:
            invoice.sync_status = Invoice.FAILED
            invoice.status_updated_at = _utc_now_literal()
            invoice.fbr_response_message = _safe_message(response.get('Response', 'Unknown Error') if response else 'No response')
            invoice.fbr_full_response = response
            logger.warning(f'FBR API Error for {invoice.invoice_number}: {invoice.fbr_response_message}')

    except requests.RequestException as net_err:
        logger.warning(f'Network error syncing {invoice.invoice_number}: {net_err}')
        invoice.sync_status = Invoice.PENDING
        invoice.status_updated_at = _utc_now_literal()
        invoice.fbr_response_message = _safe_message(f'Network Error - Queued for retry: {net_err}')

    except RetryError as retry_err:
        try:
            original_exception = retry_err.last_attempt.exception()
        except Exception:
            original_exception = None
        if isinstance(original_exception, requests.RequestException):
            invoice.sync_status = Invoice.PENDING
            invoice.status_updated_at = _utc_now_literal()
            invoice.fbr_response_message = _safe_message(f'Network Error (Max Retries) - Queued for retry: {original_exception}')
        else:
            invoice.sync_status = Invoice.FAILED
            invoice.status_updated_at = _utc_now_literal()
            invoice.fbr_response_message = _safe_message(f'Failed after retries: {original_exception}' if original_exception else 'Failed after retries')

    except Exception as e:
        logger.error(f'Invoice sync failed: {e}')
        invoice.sync_status = Invoice.FAILED
        invoice.status_updated_at = _utc_now_literal()
        invoice.fbr_response_message = _safe_message(e)
