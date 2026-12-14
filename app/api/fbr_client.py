import requests
import json
import urllib3
import hmac
import hashlib
from app.core.logger import logger
from app.api.schemas import InvoiceCreate
from app.services.settings_service import settings_service
from app.services.money import money, money_float

# Suppress only the single InsecureRequestWarning from urllib3 needed for FBR Sandbox
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# HTTP statuses that do not prove FBR refused the invoice. A gateway timeout
# or a 500 can happen after FBR has already stored the sale.
_UNKNOWN_HTTP_STATUSES = {408, 500, 502, 503, 504}


class FBRTransportError(Exception):
    """The invoice was submitted, or may have been submitted, and FBR's decision is not known.

    There is no status-lookup call in this client. The caller must not post the
    invoice again until someone reconciles it against the FBR portal.
    """


class FBRRejectedError(Exception):
    """FBR answered and refused the invoice. The sale was not accepted."""


class FBRClient:
    def __init__(self):
        pass

    def post_invoice(self, invoice_data: dict):
        """Sends invoice data to FBR, using the configured FBR credentials."""
        settings = settings_service.get_active_settings()

        # MAPPING FIX: Use correct keys as returned by settings_service.get_active_settings()
        base_url = settings.get("base_url", "")
        auth_token = settings.get("token", "")

        if not base_url:
             logger.error("FBR API Base URL is not configured in settings!")
             raise Exception("FBR API URL is missing. Please check FBR Configuration settings.")

        # Safeguard: no FBR credentials configured yet must never submit to
        # FBR's live gateway with blank values - that's a guaranteed-wrong,
        # unidentifiable submission. Fail fast, locally, before any network
        # call, instead of sending garbage to FBR.
        pos_id_configured = settings.get("pos_id", "")
        if not pos_id_configured or not auth_token:
            missing = [name for name, val in (("POS ID", pos_id_configured), ("Auth Token", auth_token)) if not val]
            logger.error(f"FBR configuration incomplete - missing: {', '.join(missing)}")
            raise Exception(
                f"FBR is not configured (missing {' and '.join(missing)}). "
                "Configure FBR credentials in Settings before submitting invoices."
            )

        headers = {
            "Authorization": f"Bearer {auth_token}",
            "Content-Type": "application/json"
        }

        # The configured base_url is expected to be the complete endpoint to
        # POST to. Some FBR integration styles bake the full resource path
        # into the URL already (e.g. the newer Digital Invoicing API's
        # ".../postinvoicedata_sb"), while older POS-integration URLs were
        # stored with "/PostData" already appended (e.g. ".../api/Live/PostData").
        # Previously this always appended "/PostData" unless the URL already
        # ended with it, which broke the newer style with a 404 (FBR's
        # gateway has no ".../postinvoicedata_sb/PostData" route) - so no
        # suffix is assumed or appended here anymore.
        url = base_url.rstrip('/')

        if not url.startswith("http"):
             logger.error(f"Invalid FBR API URL: {url}")
             raise Exception(f"Invalid FBR API URL: {url}. Ensure it starts with http:// or https://")
        try:
            # FBR usually expects a specific JSON structure.
            # We map our internal structure to FBR's expected structure here.
            payload = self._transform_to_fbr_format(invoice_data, settings)
            
            # Log the settings used for this transmission as requested by user
            logger.info(f"FBR Sync: Using Business Rules - Name: {settings.get('business_name')}, "
                        f"Tax: {settings.get('tax_rate')}%, PCT: {settings.get('pct_code')}, "
                        f"Type: {settings.get('invoice_type')}, Discount: {settings.get('discount')}%")
            
            # Validate payload before sending
            self._validate_payload(payload)
            
            # Generate and add Signature if secret_key is provided
            secret_key = settings.get("secret_key")
            if secret_key:
                signature = self._generate_signature(payload, secret_key)
                # payload["Signature"] = signature # FBR usually expects it inside the JSON
                # Actually, some versions expect it in the header, some in the body.
                # The standard for Pakistani FBR is in the body.
                # However, looking at _transform_to_fbr_format, it's not there.
                # I'll add it here.
                payload["Signature"] = signature
                logger.info(f"FBR Sync: Payload signed successfully.")
            else:
                logger.warning(f"FBR Sync: No Secret Key configured. Sending unsigned payload.")

            logger.info(f"Sending invoice {invoice_data.get('invoice_number')} to FBR...")
            logger.debug(f"FBR Payload: {json.dumps(payload, default=str)}")
            
            # Determine if SSL verification should be enabled (Enabled for Production, Disabled for Sandbox)
            is_production = settings.get("env", "SANDBOX").upper() == "PRODUCTION"
            
            # A lost response must not be posted again automatically. Only a
            # connect timeout means the request never left this machine, so
            # only that case is tried again.
            connect_attempts = 0
            while True:
                try:
                    response = requests.post(
                        url,
                        json=payload,
                        headers=headers,
                        timeout=(10, 60),
                        verify=is_production # FBR uses self-signed certs in SANDBOX but valid certs in PRODUCTION
                    )
                    break
                except requests.ConnectTimeout:
                    connect_attempts += 1
                    if connect_attempts >= 3:
                        raise FBRTransportError(
                            "FBR could not be connected. The invoice was not confirmed."
                        )
                except requests.RequestException as e:
                    raise self._classify_transport_error(e) from e

            try:
                response.raise_for_status()
            except requests.HTTPError as e:
                raise self._classify_transport_error(e) from e
            try:
                return response.json()
            except ValueError as e:
                raise FBRTransportError(
                    "FBR answered, but the response could not be read. "
                    "The invoice may already have been accepted."
                ) from e
            
        except requests.RequestException as e:
            logger.error(f"FBR API connection failed: {str(e)}")
            raise self._classify_transport_error(e) from e

    def _classify_transport_error(self, exc: requests.RequestException) -> Exception:
        """Split a definite FBR refusal from an outcome that is still unknown."""
        response = getattr(exc, "response", None)
        if response is None:
            logger.error(f"FBR API connection failed: {exc}")
            return FBRTransportError(f"FBR did not confirm the invoice: {exc}")
        status = response.status_code
        body = response.text or ""
        logger.error(f"FBR Error Response ({status}): {body}")
        if status in _UNKNOWN_HTTP_STATUSES:
            return FBRTransportError(
                f"FBR did not confirm the invoice (HTTP {status}). It may already have been accepted."
            )
        return FBRRejectedError(f"FBR rejected the invoice ({status}): {body}")

    def _generate_signature(self, payload: dict, secret_key: str) -> str:
        """
        Generates HMAC-SHA256 signature for the payload.
        FBR Pakistan standard: HMAC-SHA256 of the JSON string using the secret key.
        """
        # Ensure we have a consistent JSON string (keys sorted, no extra whitespace)
        # Note: FBR's requirement for JSON normalization might vary, 
        # but sorted keys is a safe standard for deterministic hashing.
        payload_str = json.dumps(payload, sort_keys=True, separators=(',', ':'))
        
        signature = hmac.new(
            secret_key.encode('utf-8'),
            payload_str.encode('utf-8'),
            hashlib.sha256
        ).hexdigest().upper()
        
        return signature

    def _validate_payload(self, payload: dict):
        """
        Validates the generated payload against FBR specifications.
        Raises ValueError if validation fails.
        """
        required_fields = ["POSID", "USIN", "DateTime", "Items", "TotalBillAmount", "PaymentMode", "InvoiceType"]
        for field in required_fields:
            if field not in payload:
                raise ValueError(f"Missing required field in FBR payload: {field}")
            if payload[field] is None:
                raise ValueError(f"Field {field} cannot be None")

        if not isinstance(payload["POSID"], int):
            raise ValueError(f"POSID must be an integer, got {type(payload['POSID'])}")

        if not payload["Items"]:
            raise ValueError("Invoice must have at least one item")

        if payload["TotalBillAmount"] <= 0:
            raise ValueError(f"TotalBillAmount must be positive, got {payload['TotalBillAmount']}")
        
        if payload["PaymentMode"] not in [1, 2, 3, 4, 5, 6]:
             raise ValueError(f"Invalid PaymentMode: {payload['PaymentMode']}. Must be 1-6.")

        # Validate Buyer NTN length (max 9 chars with hyphen, e.g. 1234567-8)
        if payload.get("BuyerNTN"):
            if len(payload["BuyerNTN"]) > 9:
                raise ValueError(f"BuyerNTN exceeds 9 character limit: {payload['BuyerNTN']}")

        # Validate Buyer CNIC length (max 13 digits, stripped of hyphens)
        if payload.get("BuyerCNIC"):
            if len(payload["BuyerCNIC"]) > 13:
                raise ValueError(f"BuyerCNIC exceeds 13 character limit: {payload['BuyerCNIC']}")

        # Validate items
        for i, item in enumerate(payload["Items"]):
            if not item.get("ItemCode"):
                 raise ValueError(f"Item {i} missing ItemCode")
            if not item.get("ItemName"):
                 raise ValueError(f"Item {i} missing ItemName")
            if item.get("Quantity", 0) <= 0:
                 raise ValueError(f"Item {i} Quantity must be positive")
            if not item.get("PCTCode") or len(item.get("PCTCode")) != 8:
                 raise ValueError(f"Item {i} Invalid PCTCode: {item.get('PCTCode')}")
            if item.get("TaxRate") is None:
                 raise ValueError(f"Item {i} missing TaxRate")
            if item.get("InvoiceType") not in [1, 2, 3, 11, 12]:
                 raise ValueError(f"Item {i} Invalid InvoiceType: {item.get('InvoiceType')}. Must be 1,2,3,11,12.")

    def _validate_pct_code(self, pct_code: str) -> str:
        """
        Validates and formats a PCT / HS code.
        FBR requires exactly 8 digits. Dots, dashes, and spaces are separators
        only (8711.2010 -> 87112010). A missing or malformed code is rejected
        so a sale is never fiscalized under a substituted general-goods code.
        """
        if pct_code is None or not str(pct_code).strip():
            raise ValueError("PCT code is required and must be exactly 8 digits.")

        clean_code = str(pct_code).replace("-", "").replace(" ", "").replace(".", "").strip()
        if not clean_code.isdigit() or len(clean_code) != 8:
            raise ValueError(
                f"Invalid PCT code '{pct_code}'. FBR requires exactly 8 digits "
                "(for example 8711.2010)."
            )
        return clean_code

    def _digits_only(self, value: str) -> str:
        return "".join(ch for ch in str(value) if ch.isdigit())

    def _normalize_buyer_cnic(self, raw) -> str | None:
        if raw is None or not str(raw).strip():
            return None
        digits = self._digits_only(raw)
        if len(digits) != 13:
            raise ValueError(
                f"Buyer CNIC must be exactly 13 digits (got {len(digits)}). "
                "Dashes are allowed, but the number cannot be shortened or padded."
            )
        return digits

    def _normalize_buyer_ntn(self, raw) -> str | None:
        if raw is None or not str(raw).strip() or set(str(raw).strip()) <= {"-"}:
            return None
        digits = self._digits_only(raw)
        if len(digits) == 7:
            return digits
        if len(digits) == 8:
            return f"{digits[:7]}-{digits[7]}"
        raise ValueError(
            f"Buyer NTN must be 7 digits, or 8 digits with the check digit "
            f"(for example 1234567-8). Got '{raw}'."
        )

    def _transform_to_fbr_format(self, data: dict, settings: dict) -> dict:
        """
        Transforms internal invoice data to FBR compliant JSON.
        """
        # Map Invoice Type string to Integer for FBR
        # FBR Spec: 1=New, 2=Debit, 3=Credit, 11=3rd Schedule New, 12=3rd Schedule Credit
        invoice_type_map = {
            "Standard": 1,
            "New": 1,
            "Debit Note": 2,
            "Debit": 2,
            "Credit Note": 3,
            "Credit": 3,
            "3rd Schedule New": 11,
            "3rd Schedule Credit": 12,
        }
        
        # Get default invoice type from settings or fall back to Standard/New (1)
        setting_invoice_type = settings.get("invoice_type", "Standard")
        default_invoice_type_int = invoice_type_map.get(setting_invoice_type, 1)

        total_header_discount = 0.0
        total_further = 0.0
        total_additional = 0.0
        total_other = 0.0
        items = []
        for item in data.get("items", []):
            raw_pct = item.get("pct_code")
            if not raw_pct and settings.get("pct_code"):
                raw_pct = settings.get("pct_code")
                
            pct_code = self._validate_pct_code(raw_pct)
            
            discount = money_float(item.get("discount") or 0.0)
            total_header_discount = money_float(money(total_header_discount) + money(discount))

            item_invoice_type_str = item.get("invoice_type") or setting_invoice_type
            item_invoice_type_int = invoice_type_map.get(item_invoice_type_str, default_invoice_type_int)

            item_ref_usin = item.get("ref_usin") or None

            sale_value = money_float(item.get("sale_value", 0.0))
            tax_charged = money_float(item.get("tax_charged", 0.0))
            # Further tax is kept locally as its own figure and is never sent
            # as FurtherTax. For FBR it is folded into SaleValue (base + further).
            ft = money_float(item.get("further_tax", 0.0))
            total_further = money_float(money(total_further) + money(ft))
            fbr_sale_value = money_float(money(sale_value) + money(ft))
            fbr_line = money_float(money(fbr_sale_value) + money(tax_charged) - money(discount))
            local_line = fbr_line
            line_stored = money_float(item.get("total_amount", 0.0))
            if abs(local_line - line_stored) > 0.01:
                raise ValueError(
                    f"Item '{item.get('item_name') or item.get('item_code')}' total {line_stored:.2f} "
                    f"does not equal sale {sale_value:.2f} + tax {tax_charged:.2f} + further tax {ft:.2f} "
                    f"- discount {discount:.2f} ({local_line:.2f})."
                )

            items.append({
                "ItemCode": str(item.get("item_code")),
                "ItemName": str(item.get("item_name")),
                "Quantity": round(float(item.get("quantity", 0.0)), 2),
                "PCTCode": pct_code,
                "TaxRate": round(float(item.get("tax_rate", 0.0)), 2),
                "SaleValue": fbr_sale_value,
                "TotalAmount": fbr_line,
                "TaxCharged": tax_charged,
                "Discount": discount,
                "InvoiceType": item_invoice_type_int,
                "RefUSIN": item_ref_usin,
            })

        # Map Payment Mode string to Integer - MATCHES FBR OFFICIAL TABLE 1
        # 1. Cash, 2. Card, 3. Gift Voucher, 4. Loyalty Card, 5. Mixed, 6. Cheque
        payment_mode_map = {
            "Cash": 1,
            "Card": 2,
            "Gift Voucher": 3,
            "Loyalty Card": 4,
            "Mixed": 5,
            "Cheque": 6,
            # Common aliases used in existing code (backward compat):
            "Pay Order": 6,  # Map Pay Order to Cheque (6) as closest match
            "Online": 5,     # Map Online to Mixed (5) as closest match since not in FBR list
        }
        
        mode_str = data.get("payment_mode", "1")
        # Handle if it is already int or string digit
        if isinstance(mode_str, int):
            mode_int = mode_str
        elif isinstance(mode_str, str) and mode_str.isdigit():
             mode_int = int(mode_str)
        else:
             mode_int = payment_mode_map.get(mode_str, 1) # Default to 1 (Cash)

        # Format DateTime as YYYY-MM-DD HH:MM:SS
        # Use Asia/Karachi timezone if available; if naive datetime provided, assume it's already PKT
        dt_str = None
        dt_obj = data.get("datetime")
        if dt_obj:
            try:
                import datetime as dt_mod
                try:
                    from zoneinfo import ZoneInfo
                    PKT = ZoneInfo("Asia/Karachi")
                except Exception:
                    PKT = dt_mod.timezone(dt_mod.timedelta(hours=5))

                if dt_obj.tzinfo is None:
                    # Naive datetime: treat as already in PKT
                    dt_str = dt_obj.strftime("%Y-%m-%d %H:%M:%S")
                else:
                    # Aware datetime: convert to PKT
                    dt_pkt = dt_obj.astimezone(PKT)
                    dt_str = dt_pkt.strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                # Fallback to naive stringification
                dt_str = dt_obj.strftime("%Y-%m-%d %H:%M:%S")

        # Handle POSID casting if numeric
        pos_id = settings.get("pos_id", "")
        try:
             pos_id = int(pos_id)
        except (ValueError, TypeError):
             pass

        # USIN = Unique Sales Invoice Number, must be unique per invoice.
        # Use the actual internal invoice_number (prefix+sequence) instead of just the settings prefix.
        # Fall back to settings prefix only if invoice_number is missing.
        usin_value = data.get("invoice_number") or settings.get("usin", "") or ""

        buyer_cnic = self._normalize_buyer_cnic(data.get("buyer_cnic"))
        buyer_ntn = self._normalize_buyer_ntn(data.get("buyer_ntn"))
        if not buyer_cnic and not buyer_ntn:
            raise ValueError(
                f"Invoice {data.get('invoice_number') or ''} needs a buyer CNIC or NTN before it can be sent to FBR."
            )

        # Optional Header-level RefUSIN (for Debit/Credit Note referencing original invoice USIN)
        ref_usin_header = data.get("ref_usin") or None

        # Header discount applies only when the lines themselves carry none,
        # so a single invoice-level discount is not added on top of line discounts.
        header_discount = money_float(data.get("discount") or 0.0)
        if total_header_discount <= 0 and header_discount > 0:
            total_header_discount = header_discount

        reported_further_tax = money_float(total_further)
        header_further = money_float(data.get("total_further_tax") or 0.0)
        if abs(header_further - reported_further_tax) > 0.01:
            raise ValueError(
                f"Invoice further tax {header_further:.2f} does not match the sum of "
                f"item further tax {reported_further_tax:.2f}."
            )

        # Locally further tax is separate. On FBR it is folded into SaleValue,
        # so TotalSaleValue = base sale + further tax, and TotalBillAmount is
        # that figure plus sales tax minus discount. FurtherTax is still omitted.
        total_sale = money_float(data.get("total_sale_value", 0.0))
        total_tax = money_float(data.get("total_tax_charged", 0.0))
        total_discount = money_float(total_header_discount)
        fbr_sale_total = money_float(money(total_sale) + money(reported_further_tax))
        local_total = money_float(money(fbr_sale_total) + money(total_tax) - money(total_discount))
        stored_total = money_float(data.get("total_amount", 0.0))
        if stored_total > 0 and abs(local_total - stored_total) > 0.01:
            raise ValueError(
                f"Invoice total {stored_total:.2f} does not equal sale {total_sale:.2f} + "
                f"tax {total_tax:.2f} + further tax {reported_further_tax:.2f} - "
                f"discount {total_discount:.2f} ({local_total:.2f})."
            )
        total_sale = fbr_sale_total
        final_total = local_total

        # Header InvoiceType must agree with the item(s)' own InvoiceType -
        # mirror the first item's already-resolved value (user's per-invoice
        # selection, falling back to the settings default same as the item
        # did) instead of always using the settings default directly, which
        # previously let the header silently disagree with what was actually
        # selected for the (single, per the app's single-vehicle-per-invoice
        # rule) item.
        header_invoice_type_int = items[0]["InvoiceType"] if items else default_invoice_type_int

        return {
            # Per FBR's official spec, InvoiceNumber's status is "Blank" - it is
            # an output-only field FBR fills in with the assigned fiscal invoice
            # number in its response; the .Net reference example explicitly sets
            # it to string.Empty when sending. USIN (below) is our own reference
            # number instead. Sending our own invoice number here was incorrect
            # and is the most likely cause of the "Bulk data upload functionality
            # is no more available" rejection (FBR's gateway not treating this as
            # a real-time single-invoice submission).
            "InvoiceNumber": "",
            "POSID": pos_id,
            "USIN": usin_value,
            "RefUSIN": ref_usin_header,
            "DateTime": dt_str,
            "BuyerNTN": buyer_ntn,
            "BuyerCNIC": buyer_cnic,
            "BuyerName": data.get("buyer_name") or "Buyer Name",
            "BuyerPhoneNumber": data.get("buyer_phone") or None,
            "TotalSaleValue": total_sale,
            "TotalTaxCharged": total_tax,
            "TotalQuantity": round(float(data.get("total_quantity", 0.0)), 2),
            "Discount": total_discount,
            "TotalBillAmount": final_total,
            "PaymentMode": mode_int,
            "InvoiceType": header_invoice_type_int,
            "Items": items
        }

fbr_client = FBRClient()
