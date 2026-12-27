"""FBR submission for invoices created in the customer portal.

This is a deliberate, self-contained port of the desktop app's
app/api/fbr_client.py - NOT an import of it. The two apps are kept fully
independent (the desktop app must never be touched or affected by portal
work), but the wire format sent to FBR must stay byte-for-byte identical
between them, since FBR's gateway has repeatedly rejected payloads that
don't exactly match its documented schema (see the desktop app's own
history of "Bulk data upload functionality is no more available" / Code 112
failures). Keep this file in sync with app/api/fbr_client.py's
_transform_to_fbr_format/_validate_payload/_validate_pct_code by hand if
that file ever changes - do not "simplify" or diverge the payload shape.

Per explicit standing instruction, this only ever uses the older
POS-integration scheme (POSID/USIN/PascalCase fields) - never FBR's newer
Digital Invoicing ("di_data") scheme.
"""
import hashlib
import hmac
import json
import logging
from decimal import Decimal, ROUND_HALF_UP

import requests
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from .models import FBRConfiguration
from .organization_service import organization_name

logger = logging.getLogger(__name__)


def _seller_business_name(config) -> str:
    try:
        name = organization_name()
        if name:
            return name[:100]
    except Exception:
        logger.exception('Could not read organization name for FBR seller.')
    return (config.business_name or 'Ehsan Trader')

_CENT = Decimal('0.01')


def _money(value) -> Decimal:
    if value is None or value == '':
        return Decimal('0.00')
    return Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)


def _money_float(value) -> float:
    return float(_money(value))


def get_active_fbr_settings() -> dict:
    """Read the FBR environment currently marked active by the desktop
    app's Settings screen (or the portal's own FBR Configuration page).

    The desktop app's startup code can race when two instances launch at
    once, creating duplicate SANDBOX/PRODUCTION rows with blank values
    (environment isn't actually enforced unique at the DB level for this
    managed=False table) - order_by('id') keeps this deterministic rather
    than picking an arbitrary duplicate."""
    config = FBRConfiguration.objects.filter(is_active=True).order_by('id').first()
    if not config:
        config = FBRConfiguration.objects.filter(environment='SANDBOX').order_by('id').first()
    if not config:
        raise RuntimeError('No FBR configuration found. Configure it from the desktop app or the FBR Configuration page first.')

    return {
        'env': config.environment,
        'base_url': config.api_base_url,
        'pos_id': config.pos_id,
        'usin': config.usin,
        'token': config.auth_token,
        'secret_key': config.secret_key,
        'tax_rate': str(config.tax_rate),
        'pct_code': config.pct_code,
        'invoice_type': config.invoice_type,
        'discount': str(config.discount),
        'item_code': config.item_code,
        'item_name': config.item_name,
        'business_name': _seller_business_name(config),
    }


class FBRClient:
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type(requests.RequestException),
    )
    def post_invoice(self, invoice_data: dict, settings: dict):
        base_url = (settings.get('base_url') or '').strip()
        auth_token = settings.get('token', '')

        if not base_url:
            logger.error('FBR API Base URL is not configured!')
            raise Exception('FBR API URL is missing. Please check the FBR Configuration in the desktop app.')

        # Safeguard: an empty/unconfigured FBR setup must never submit to
        # FBR's live gateway with blank values - that's a guaranteed-wrong,
        # unidentifiable submission. Fail fast, locally, before any network
        # call, instead of sending garbage to FBR.
        pos_id_configured = settings.get('pos_id', '')
        if not pos_id_configured or not auth_token:
            missing = [name for name, val in (('POS ID', pos_id_configured), ('Auth Token', auth_token)) if not val]
            logger.error(f'FBR configuration incomplete - missing: {", ".join(missing)}')
            raise Exception(
                f"FBR is not configured (missing {' and '.join(missing)}). "
                'Configure FBR credentials from the FBR Configuration page before submitting invoices.'
            )

        headers = {
            'Authorization': f'Bearer {auth_token}',
            'Content-Type': 'application/json',
        }

        # The configured base_url is the complete endpoint to POST to -
        # no "/PostData" suffix is assumed or appended (matches the
        # desktop app's fbr_client.py post_invoice).
        url = base_url.rstrip('/')
        if not url.startswith('http'):
            raise Exception(f'Invalid FBR API URL: {url}. Must start with http:// or https://')

        payload = self._transform_to_fbr_format(invoice_data, settings)
        self._validate_payload(payload)

        secret_key = settings.get('secret_key')
        if secret_key:
            payload['Signature'] = self._generate_signature(payload, secret_key)

        logger.info(f"Sending invoice {invoice_data.get('invoice_number')} to FBR...")
        logger.debug(f'FBR Payload: {json.dumps(payload, default=str)}')

        is_production = (settings.get('env', 'SANDBOX') or '').upper() == 'PRODUCTION'

        try:
            response = requests.post(
                url,
                json=payload,
                headers=headers,
                timeout=(10, 60),
                verify=is_production,
            )
            response.raise_for_status()
            return response.json()
        except requests.RequestException as e:
            logger.error(f'FBR API connection failed: {e}')
            if getattr(e, 'response', None) is not None:
                logger.error(f'FBR Error Response: {e.response.text}')
                raise Exception(f'FBR Error: {e.response.status_code} - {e.response.text}')
            raise

    def _generate_signature(self, payload: dict, secret_key: str) -> str:
        payload_str = json.dumps(payload, sort_keys=True, separators=(',', ':'))
        return hmac.new(secret_key.encode('utf-8'), payload_str.encode('utf-8'), hashlib.sha256).hexdigest().upper()

    def _validate_payload(self, payload: dict):
        required_fields = ['POSID', 'USIN', 'DateTime', 'Items', 'TotalBillAmount', 'PaymentMode', 'InvoiceType']
        for field in required_fields:
            if field not in payload:
                raise ValueError(f'Missing required field in FBR payload: {field}')
            if payload[field] is None:
                raise ValueError(f'Field {field} cannot be None')

        if not isinstance(payload['POSID'], int):
            raise ValueError(f"POSID must be an integer, got {type(payload['POSID'])}")
        if not payload['Items']:
            raise ValueError('Invoice must have at least one item')
        if payload['TotalBillAmount'] <= 0:
            raise ValueError(f"TotalBillAmount must be positive, got {payload['TotalBillAmount']}")
        if payload['PaymentMode'] not in [1, 2, 3, 4, 5, 6]:
            raise ValueError(f"Invalid PaymentMode: {payload['PaymentMode']}. Must be 1-6.")

        if payload.get('BuyerNTN') and len(payload['BuyerNTN']) > 9:
            raise ValueError(f"BuyerNTN exceeds 9 character limit: {payload['BuyerNTN']}")
        if payload.get('BuyerCNIC') and len(payload['BuyerCNIC']) > 13:
            raise ValueError(f"BuyerCNIC exceeds 13 character limit: {payload['BuyerCNIC']}")

        for i, item in enumerate(payload['Items']):
            if not item.get('ItemCode'):
                raise ValueError(f'Item {i} missing ItemCode')
            if not item.get('ItemName'):
                raise ValueError(f'Item {i} missing ItemName')
            if item.get('Quantity', 0) <= 0:
                raise ValueError(f'Item {i} Quantity must be positive')
            if not item.get('PCTCode') or len(item.get('PCTCode')) != 8:
                raise ValueError(f"Item {i} Invalid PCTCode: {item.get('PCTCode')}")
            if item.get('TaxRate') is None:
                raise ValueError(f'Item {i} missing TaxRate')
            if item.get('InvoiceType') not in [1, 2, 3, 11, 12]:
                raise ValueError(f"Item {i} Invalid InvoiceType: {item.get('InvoiceType')}. Must be 1,2,3,11,12.")

    def _validate_pct_code(self, pct_code: str) -> str:
        if pct_code is None or not str(pct_code).strip():
            raise ValueError('PCT code is required and must be exactly 8 digits.')

        clean_code = str(pct_code).replace('-', '').replace(' ', '').replace('.', '').strip()
        if not clean_code.isdigit() or len(clean_code) != 8:
            raise ValueError(
                f"Invalid PCT code '{pct_code}'. FBR requires exactly 8 digits "
                '(for example 8711.2010).'
            )
        return clean_code

    def _digits_only(self, value: str) -> str:
        return ''.join(ch for ch in str(value) if ch.isdigit())

    def _normalize_buyer_cnic(self, raw):
        if raw is None or not str(raw).strip():
            return None
        digits = self._digits_only(raw)
        if len(digits) != 13:
            raise ValueError(
                f'Buyer CNIC must be exactly 13 digits (got {len(digits)}). '
                'Dashes are allowed, but the number cannot be shortened or padded.'
            )
        return digits

    def _normalize_buyer_ntn(self, raw):
        if raw is None or not str(raw).strip() or set(str(raw).strip()) <= {'-'}:
            return None
        digits = self._digits_only(raw)
        if len(digits) == 7:
            return digits
        if len(digits) == 8:
            return f'{digits[:7]}-{digits[7]}'
        raise ValueError(
            f'Buyer NTN must be 7 digits, or 8 digits with the check digit '
            f"(for example 1234567-8). Got '{raw}'."
        )

    def _transform_to_fbr_format(self, data: dict, settings: dict) -> dict:
        invoice_type_map = {
            'Standard': 1,
            'New': 1,
            'Debit Note': 2,
            'Debit': 2,
            'Credit Note': 3,
            'Credit': 3,
            '3rd Schedule New': 11,
            '3rd Schedule Credit': 12,
        }
        setting_invoice_type = settings.get('invoice_type', 'Standard')
        default_invoice_type_int = invoice_type_map.get(setting_invoice_type, 1)

        total_header_discount = 0.0
        total_further = 0.0
        items = []
        for item in data.get('items', []):
            raw_pct = item.get('pct_code')
            if not raw_pct and settings.get('pct_code'):
                raw_pct = settings.get('pct_code')

            pct_code = self._validate_pct_code(raw_pct)

            discount = _money_float(item.get('discount') or 0.0)
            total_header_discount = _money_float(_money(total_header_discount) + _money(discount))

            item_invoice_type_str = item.get('invoice_type') or setting_invoice_type
            item_invoice_type_int = invoice_type_map.get(item_invoice_type_str, default_invoice_type_int)

            item_ref_usin = item.get('ref_usin') or None

            sale_value = _money_float(item.get('sale_value', 0.0))
            tax_charged = _money_float(item.get('tax_charged', 0.0))
            ft = _money_float(item.get('further_tax', 0.0))
            total_further = _money_float(_money(total_further) + _money(ft))
            fbr_sale_value = _money_float(_money(sale_value) + _money(ft))
            fbr_line = _money_float(_money(fbr_sale_value) + _money(tax_charged) - _money(discount))
            line_stored = _money_float(item.get('total_amount', 0.0))
            if abs(fbr_line - line_stored) > 0.01:
                raise ValueError(
                    f"Item '{item.get('item_name') or item.get('item_code')}' total {line_stored:.2f} "
                    f'does not equal sale {sale_value:.2f} + tax {tax_charged:.2f} + further tax {ft:.2f} '
                    f'- discount {discount:.2f} ({fbr_line:.2f}).'
                )

            items.append({
                'ItemCode': str(item.get('item_code')),
                'ItemName': str(item.get('item_name')),
                'Quantity': round(float(item.get('quantity', 0.0)), 2),
                'PCTCode': pct_code,
                'TaxRate': round(float(item.get('tax_rate', 0.0)), 2),
                'SaleValue': fbr_sale_value,
                'TotalAmount': fbr_line,
                'TaxCharged': tax_charged,
                'Discount': discount,
                'InvoiceType': item_invoice_type_int,
                'RefUSIN': item_ref_usin,
            })

        payment_mode_map = {
            'Cash': 1,
            'Card': 2,
            'Gift Voucher': 3,
            'Loyalty Card': 4,
            'Mixed': 5,
            'Cheque': 6,
            'Pay Order': 6,
            'Online': 5,
        }

        mode_str = data.get('payment_mode', '1')
        if isinstance(mode_str, int):
            mode_int = mode_str
        elif isinstance(mode_str, str) and mode_str.isdigit():
            mode_int = int(mode_str)
        else:
            mode_int = payment_mode_map.get(mode_str, 1)

        dt_str = None
        dt_obj = data.get('datetime')
        if dt_obj:
            try:
                import datetime as dt_mod
                try:
                    from zoneinfo import ZoneInfo
                    PKT = ZoneInfo('Asia/Karachi')
                except Exception:
                    PKT = dt_mod.timezone(dt_mod.timedelta(hours=5))

                if getattr(dt_obj, 'tzinfo', None) is None:
                    dt_str = dt_obj.strftime('%Y-%m-%d %H:%M:%S')
                else:
                    dt_pkt = dt_obj.astimezone(PKT)
                    dt_str = dt_pkt.strftime('%Y-%m-%d %H:%M:%S')
            except Exception:
                dt_str = dt_obj.strftime('%Y-%m-%d %H:%M:%S')

        pos_id = settings.get('pos_id', '')
        try:
            pos_id = int(pos_id)
        except (ValueError, TypeError):
            pass

        usin_value = data.get('invoice_number') or settings.get('usin', '') or ''

        buyer_cnic = self._normalize_buyer_cnic(data.get('buyer_cnic'))
        buyer_ntn = self._normalize_buyer_ntn(data.get('buyer_ntn'))
        if not buyer_cnic and not buyer_ntn:
            raise ValueError(
                f"Invoice {data.get('invoice_number') or ''} needs a buyer CNIC or NTN before it can be sent to FBR."
            )

        ref_usin_header = data.get('ref_usin') or None

        header_discount = _money_float(data.get('discount') or 0.0)
        if total_header_discount <= 0 and header_discount > 0:
            total_header_discount = header_discount

        reported_further_tax = _money_float(total_further)
        header_further = _money_float(data.get('total_further_tax') or 0.0)
        if abs(header_further - reported_further_tax) > 0.01:
            raise ValueError(
                f'Invoice further tax {header_further:.2f} does not match the sum of '
                f'item further tax {reported_further_tax:.2f}.'
            )

        total_sale = _money_float(data.get('total_sale_value', 0.0))
        total_tax = _money_float(data.get('total_tax_charged', 0.0))
        total_discount = _money_float(total_header_discount)
        fbr_sale_total = _money_float(_money(total_sale) + _money(reported_further_tax))
        local_total = _money_float(_money(fbr_sale_total) + _money(total_tax) - _money(total_discount))
        stored_total = _money_float(data.get('total_amount', 0.0))
        if stored_total > 0 and abs(local_total - stored_total) > 0.01:
            raise ValueError(
                f'Invoice total {stored_total:.2f} does not equal sale {total_sale:.2f} + '
                f'tax {total_tax:.2f} + further tax {reported_further_tax:.2f} - '
                f'discount {total_discount:.2f} ({local_total:.2f}).'
            )
        total_sale = fbr_sale_total
        final_total = local_total

        header_invoice_type_int = items[0]['InvoiceType'] if items else default_invoice_type_int

        return {
            'InvoiceNumber': '',
            'POSID': pos_id,
            'USIN': usin_value,
            'RefUSIN': ref_usin_header,
            'DateTime': dt_str,
            'BuyerNTN': buyer_ntn,
            'BuyerCNIC': buyer_cnic,
            'BuyerName': data.get('buyer_name') or 'Buyer Name',
            'BuyerPhoneNumber': data.get('buyer_phone') or None,
            'TotalSaleValue': total_sale,
            'TotalTaxCharged': total_tax,
            'TotalQuantity': round(float(data.get('total_quantity', 0.0)), 2),
            'Discount': total_discount,
            'TotalBillAmount': final_total,
            'PaymentMode': mode_int,
            'InvoiceType': header_invoice_type_int,
            'Items': items,
        }


fbr_client = FBRClient()
