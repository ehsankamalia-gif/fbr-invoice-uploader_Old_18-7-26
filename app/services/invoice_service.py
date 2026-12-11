from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
import requests
from tenacity import RetryError
from app.db.models import Invoice, InvoiceItem, Motorcycle, Customer, CustomerType, ProductModel
from app.api.schemas import InvoiceCreate
from app.api.fbr_client import FBRRejectedError, FBRTransportError, fbr_client
from app.services.money import money, money_float
from app.core.logger import logger
from datetime import datetime
from typing import Optional
import json


def _format_cnic(raw: str) -> str:
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    if len(digits) == 13:
        return f"{digits[:5]}-{digits[5:12]}-{digits[12]}"
    return str(raw or "").strip()


def _stored_invoice_type(label: str) -> str:
    text = (label or "").strip()
    if " - " in text:
        text = text.split(" - ", 1)[1].strip()
    if "3rd Schedule Credit" in text:
        return "3rd Schedule Credit"
    if "3rd Schedule" in text:
        return "3rd Schedule New"
    if "Debit" in text:
        return "Debit Note"
    if "Credit" in text:
        return "Credit Note"
    if "New" in text or text == "Standard":
        return "Standard"
    return text or "3rd Schedule New"


def _safe_message(text, max_len: int = 255) -> str:
    """invoices.fbr_response_message is a varchar(255). FBR's own error
    responses (especially from the Digital Invoicing gateway) can be much
    longer multi-line JSON blobs, and saving one untruncated raises a MySQL
    "Data too long for column" DataError that aborts the whole save - the
    invoice never gets persisted at all, not even as FAILED. Truncating
    here keeps the save working; the full response is still preserved
    separately in fbr_full_response for anyone who needs the details."""
    text = str(text) if text is not None else ""
    text = " ".join(text.split())  # collapse newlines/indentation from raw JSON error bodies
    return text[:max_len]


class InvoiceService:
    def is_chassis_used_in_posted_invoice(self, db: Session, chassis_number: str) -> bool:
        """
        Check if a chassis number has been used in any posted invoice.
        Returns True if the chassis number is found in any existing invoice.
        """
        if not chassis_number:
            return False
            
        chassis_number = chassis_number.upper()
        
        # Check for existence in InvoiceItems linked to this chassis
        # We join with Invoice to ensure the invoice actually exists (though integrity constraints should ensure this)
        count = db.query(InvoiceItem).join(Motorcycle).join(Invoice).filter(
            Motorcycle.chassis_number == chassis_number
        ).count()
        
        return count > 0

    def is_chassis_uploaded_to_fbr(self, db: Session, chassis_number: str) -> bool:
        """
        Check if a chassis number has already been uploaded to FBR.
        Returns True if the chassis is linked to a fiscalized invoice.
        """
        if not chassis_number:
            return False
        
        chassis_number = chassis_number.upper().strip()
        
        # Check through Motorcycle relationship
        from app.db.models import Invoice, InvoiceItem, Motorcycle
        exists = db.query(InvoiceItem).join(Invoice).filter(
            InvoiceItem.motorcycle_id.in_(
                db.query(Motorcycle.id).filter(Motorcycle.chassis_number == chassis_number)
            ),
            Invoice.is_fiscalized == True
        ).first()
        
        return exists is not None

    def blocking_invoice_for_chassis(self, db: Session, chassis_number: str) -> Optional[Invoice]:
        """The invoice that currently holds this frame, if any.

        A frame stays on its invoice until that invoice is deleted after a
        confirmed FBR rejection, or until it was never sent. A second sale is
        refused in every other state, including PENDING, PROCESSING, UNKNOWN,
        FAILED, and SYNCED.
        """
        chassis_number = (chassis_number or "").strip().upper()
        if not chassis_number:
            return None
        return (
            db.query(Invoice)
            .join(InvoiceItem)
            .join(Motorcycle)
            .filter(Motorcycle.chassis_number == chassis_number)
            .order_by(Invoice.id.desc())
            .first()
        )

    def _lock_motorcycle(self, db: Session, chassis_number: str) -> Optional[Motorcycle]:
        """Lock the inventory row on MySQL so two sales cannot claim one frame."""
        query = db.query(Motorcycle).filter(Motorcycle.chassis_number == chassis_number)
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "mysql":
            query = query.with_for_update()
        return query.first()

    def create_invoice(self, db: Session, invoice_in: InvoiceCreate):
        # 1. Calculate totals
        total_sale_value = money(0)
        total_tax_charged = money(0)
        total_further_tax = money(0)
        total_quantity = 0.0
        total_amount = money(0)
        total_item_discount = money(0)

        db_items = []
        for item in invoice_in.items:
            # 1. A frame already on any invoice cannot start a second one.
            if item.chassis_number:
                held = self.blocking_invoice_for_chassis(db, item.chassis_number)
                if held is not None:
                    logger.error(
                        "AUDIT FAILURE: Chassis %s is already on invoice %s (%s).",
                        item.chassis_number, held.invoice_number, held.sync_status,
                    )
                    raise ValueError(
                        f"Chassis {item.chassis_number} is already on invoice {held.invoice_number} "
                        f"({held.sync_status}). Retry that invoice. Do not create another one."
                    )

            sale_value = money(item.sale_value)
            tax_charged = money(item.tax_charged)
            further_tax = money(getattr(item, "further_tax", 0) or 0)
            line_discount = money(item.discount or 0)
            if min(sale_value, tax_charged, further_tax, line_discount) < 0:
                raise ValueError("Prices, taxes, and discounts cannot be negative.")
            if money(item.quantity) <= 0:
                raise ValueError("Quantity must be greater than zero.")
            gross = sale_value + tax_charged + further_tax
            if line_discount > gross:
                raise ValueError("Discount cannot be greater than the sale, tax, and further tax.")
            line_total = money(gross - line_discount)

            # Enforce quantity 1 as per user request
            item.quantity = 1
            # Update totals
            total_sale_value += sale_value
            total_tax_charged += tax_charged
            total_further_tax += further_tax
            total_item_discount += line_discount
            total_quantity += item.quantity
            total_amount += line_total
            sale_value = money_float(sale_value)
            tax_charged = money_float(tax_charged)
            further_tax = money_float(further_tax)
            line_total = money_float(line_total)

            # Inventory Logic: Check and Update Status
            motorcycle_id = None
            if item.chassis_number:
                # Find bike by chassis
                lookup_chassis = item.chassis_number.upper()
                bike = self._lock_motorcycle(db, lookup_chassis)
                held_after_lock = self.blocking_invoice_for_chassis(db, lookup_chassis)
                if held_after_lock is not None:
                    raise ValueError(
                        f"Chassis {lookup_chassis} is already on invoice {held_after_lock.invoice_number} "
                        f"({held_after_lock.sync_status}). Retry that invoice. Do not create another one."
                    )
                if bike:
                    if bike.status != "IN_STOCK":
                        # Check if it was sold in a fiscalized invoice?
                        # Simplified: If status is not IN_STOCK, error.
                        raise ValueError(f"Motorcycle Chassis {lookup_chassis} is already {bike.status}")
                    
                    # Mark as SOLD
                    bike.status = "SOLD"
                    motorcycle_id = bike.id
                    db.add(bike) # Ensure update is tracked
                else:
                    # Create new motorcycle if details are provided (User Request: Add to inventory as SOLD)
                    if getattr(item, 'model_name', None) and getattr(item, 'color', None):
                        product_model = db.query(ProductModel).filter(ProductModel.model_name == item.model_name).first()
                        if product_model:
                            # Use 0.0 for prices as per user request (Do not save price in inventory for auto-created bikes)
                            # Handle empty engine number by making it unique to avoid IntegrityError
                            engine_num = (item.engine_number or "").strip()
                            if not engine_num or engine_num.upper() == "UNKNOWN":
                                engine_num = f"UNKNOWN-{lookup_chassis}"
                            else:
                                engine_num = engine_num.upper()

                            new_bike = Motorcycle(
                                chassis_number=lookup_chassis,
                                engine_number=engine_num,
                                product_model_id=product_model.id,
                                year=datetime.now().year,
                                color=item.color.upper(),
                                cost_price=0.0,
                                sale_price=0.0,
                                status="SOLD",
                                purchase_date=datetime.now(),
                            )
                            db.add(new_bike)
                            db.flush() # To get ID
                            motorcycle_id = new_bike.id
                            logger.info(f"Created new SOLD motorcycle for chassis {item.chassis_number}")
                        else:
                             logger.warning(f"Model {item.model_name} not found. Cannot create motorcycle for chassis {item.chassis_number}.")
                    else:
                        logger.warning(f"Chassis {item.chassis_number} not found in Inventory. Missing model/color to create.")

            db_item = InvoiceItem(
                item_code=item.item_code,
                item_name=item.item_name,
                pct_code=item.pct_code,
                quantity=1,
                tax_rate=item.tax_rate,
                sale_value=sale_value,
                further_tax=further_tax,
                tax_charged=tax_charged,
                total_amount=line_total,
                discount=money_float(line_discount),
                motorcycle_id=motorcycle_id,
                invoice_type=item.invoice_type,
                # Removed chassis_number, engine_number from InvoiceItem
            )
            db_items.append(db_item)

        # Customer Logic: Find or Create
        customer = None
        if invoice_in.buyer_cnic:
            customer = db.query(Customer).filter(Customer.cnic == invoice_in.buyer_cnic).first()
        
        if customer:
            # Customer already exists - do NOT overwrite their name, father_name,
            # phone, or address. Those are permanent customer details managed
            # via the Customer Directory, not the invoice form.
            # Only update NTN and is_deleted as those are administrative fields.
            if invoice_in.buyer_ntn: customer.ntn = (invoice_in.buyer_ntn or "").upper()

            # An invoice NEVER changes an existing record's type (Dealer stays Dealer, Customer
            # stays Customer). It used to promote a customer to Dealer whenever the form's hidden
            # "dealer selected" flag was stale. Only the Dealers page / the Convert button
            # create dealers or change a record's type.

            # Reactivate if they were deleted
            customer.is_deleted = False
        else:
            # Create new - enforce CNIC uniqueness via service layer
            from app.services.customer_service import customer_service
            
            # Double-check: another process may have created a customer with this CNIC
            existing_by_cnic = customer_service.get_customer_by_cnic(invoice_in.buyer_cnic)
            if existing_by_cnic:
                customer = existing_by_cnic
                # Do NOT overwrite permanent customer details
                if invoice_in.buyer_ntn: customer.ntn = (invoice_in.buyer_ntn or "").upper()
                customer.is_deleted = False
            else:
                customer = Customer(
                    cnic=invoice_in.buyer_cnic,
                    name=(invoice_in.buyer_name or "").upper(),
                    father_name=(invoice_in.buyer_father_name or "").upper(),
                    ntn=(invoice_in.buyer_ntn or "").upper(),
                    phone=invoice_in.buyer_phone,
                    address=(invoice_in.buyer_address or "").upper(),
                    # A CNIC nobody has used before is a NEW CUSTOMER, never a new dealer
                    # (dealers are created on the Dealers page), whatever the form's flag says.
                    type=CustomerType.INDIVIDUAL,
                )
                db.add(customer)
        
        db.flush() # Get customer.id

        header_discount = money(invoice_in.discount or 0)
        if header_discount < 0:
            raise ValueError("Prices, taxes, and discounts cannot be negative.")
        # A header discount is the invoice discount when lines do not each
        # carry their own. Applying both would subtract the same money twice.
        if total_item_discount <= 0 and header_discount > 0:
            if header_discount > total_amount:
                raise ValueError("Discount cannot be greater than the invoice total.")
            total_amount = money(total_amount - header_discount)
        total_sale_value = money_float(total_sale_value)
        total_tax_charged = money_float(total_tax_charged)
        total_further_tax = money_float(total_further_tax)
        total_amount = money_float(total_amount)
        header_discount = money_float(header_discount)

        # 2. Create Invoice Record Initial State (PENDING)
        # We save it first so we have a record even if FBR fails (Offline Support)
        
        # Get latest settings
        from app.services.settings_service import settings_service
        settings = settings_service.get_active_settings()

        db_invoice = Invoice(
            invoice_number=invoice_in.invoice_number,
            pos_id=settings.get("pos_id", ""),
            usin=invoice_in.invoice_number,
            datetime=invoice_in.datetime,

            customer_id=customer.id,
            
            total_sale_value=total_sale_value,
            total_tax_charged=total_tax_charged,
            total_further_tax=total_further_tax,
            total_quantity=total_quantity,
            total_amount=total_amount,
            discount=header_discount,
            payment_mode=invoice_in.payment_mode,
            # Snapshot of the buyer's type right now. Frozen for the life of the
            # invoice - a later dealer->customer conversion must not change it.
            invoice_party_type=str(getattr(customer.type, "value", customer.type) or CustomerType.INDIVIDUAL.value).upper(),
            items=db_items,

            # Initial Status
            is_fiscalized=False,
            sync_status="PENDING",
            fbr_response_message="Created locally. Waiting for upload."
        )

        try:
            db.add(db_invoice)
            db.flush() # Save to DB to ensure we have ID and items
            
            # 3. Attempt Immediate Sync
            logger.info(f"AUDIT: Attempting immediate FBR upload for {invoice_in.invoice_number}...")
            self.sync_invoice(db, db_invoice)
            
            db.commit()
            db.refresh(db_invoice)
            return db_invoice

        except IntegrityError as e:
            db.rollback()
            raise ValueError(
                "This frame is already on another invoice. Retry that invoice instead of creating a new one."
            ) from e
        except Exception as e:
            logger.error(f"Invoice creation/sync process warning: {e}")
            # If we already added it to DB, we commit what we have (Offline mode)
            # If the error was in DB adding, we rollback.
            if db_invoice in db:
                 logger.info("Saving invoice locally due to sync failure.")
                 db.commit()
                 db.refresh(db_invoice)
                 return db_invoice
            else:
                 db.rollback()
                 raise e

    def sync_invoice(self, db: Session, invoice: Invoice):
        """
        Tries to upload a single invoice to FBR.
        Updates status based on response.
        Handles both immediate and background syncs.

        A PENDING invoice is claimed as PROCESSING and that claim is saved
        before the HTTP call. A timeout or a lost response becomes UNKNOWN.
        UNKNOWN is not submitted again. FAILED is only an answer from FBR
        that refuses the invoice. The frame stays SOLD in every case.
        """
        if invoice.is_fiscalized or invoice.sync_status in ("SYNCED", "UNKNOWN", "PROCESSING", "FAILED"):
            logger.warning(
                "Not submitting invoice %s while it is %s.",
                invoice.invoice_number, invoice.sync_status,
            )
            return
        if not self._claim_submission(db, invoice):
            logger.warning("Invoice %s is already being submitted.", invoice.invoice_number)
            return
        try:
            # Prepare data for client
            # Retrieve customer details
            customer = invoice.customer
            
            invoice_data = {
                "invoice_number": invoice.invoice_number,
                "datetime": invoice.datetime,
                "buyer_name": customer.name if customer else "",
                "buyer_ntn": customer.ntn if customer else "",
                "buyer_cnic": customer.cnic if customer else "",
                "buyer_phone": customer.phone if customer else "",
                "total_sale_value": invoice.total_sale_value,
                "total_tax_charged": invoice.total_tax_charged,
                "total_further_tax": invoice.total_further_tax,
                "total_quantity": invoice.total_quantity,
                "total_amount": invoice.total_amount,
                "discount": invoice.discount or 0.0,
                "payment_mode": invoice.payment_mode,
                "ref_usin": None,
                "items": [
                    {
                        "item_code": item.item_code,
                        "item_name": item.item_name,
                        "quantity": item.quantity,
                        "tax_rate": item.tax_rate,
                        "sale_value": item.sale_value,
                        "tax_charged": item.tax_charged,
                        "further_tax": item.further_tax,
                        "total_amount": item.total_amount,
                        "pct_code": item.pct_code,
                        "discount": item.discount,
                        "invoice_type": item.invoice_type,
                        "ref_usin": None,
                    } for item in invoice.items
                ]
            }

            logger.info(f"Syncing invoice {invoice.invoice_number} to FBR...")
            
            # This might raise requests.RequestException if offline
            try:
                response = fbr_client.post_invoice(invoice_data)
                logger.info(f"FBR API Raw Response for {invoice.invoice_number}: {response}")
            except Exception as sync_err:
                logger.error(f"FBR API Call failed for {invoice.invoice_number}: {sync_err}", exc_info=True)
                raise sync_err
            
            # FBR Success is indicated by Code 100
            response_code = str(response.get("Code")) if response and response.get("Code") else None
            is_success = response_code == "100"
            
            # Determine FBR-issued identifiers robustly.
            # FBR returns multiple possible fields depending on portal version/state:
            #   - InvoiceNumber: main FBR ID (16-20 char alphanumeric, or sometimes USIN echo)
            #   - USIN:          authoritative USIN when provided
            #   - FBRInvoiceNo / FBRUSIN: alternate spellings seen in some gateway responses
            returned_fbr_id = (
                response.get("InvoiceNumber")
                or response.get("FBRInvoiceNo")
                or None
            )
            returned_usin = (
                response.get("USIN")
                or response.get("FBRUSIN")
                or None
            )
            verification_url = (
                response.get("VerificationURL")
                or response.get("VerificationUrl")
                or response.get("QrCodeUrl")
                or None
            )
            qr_code = (
                response.get("QrCode")
                or response.get("QRCode")
                or response.get("QRCodeImage")
                or None
            )
            iris_validated = response.get("IrisValidated") if response else None
            is_verified = response.get("IsVerified") if response else None
            if is_verified is None and iris_validated is None:
                # A non-empty, non-echo authoritative USIN or an InvoiceNumber != our USIN implies FBR accepted
                candidate = returned_usin or returned_fbr_id
                internal_usin_like = invoice.invoice_number
                if candidate and candidate != internal_usin_like and len(candidate) >= 10:
                    is_verified = True

            # ECHO DETECTION (relaxed):
            # FBR can legally echo USIN back in InvoiceNumber field for invoices still being processed by IRIS.
            # Only treat as echo when NO authoritative fields exist (no USIN, no VerificationURL, no IrisValidated=True)
            # AND the returned InvoiceNumber exactly matches our internal invoice number AND is short/prefix-like.
            internal_usin = invoice.invoice_number  # mapped to USIN in FBRClient
            fbr_has_verification_artifacts = bool(returned_usin or verification_url or iris_validated or is_verified or qr_code)
            looks_like_echo = (
                (not fbr_has_verification_artifacts)
                and returned_fbr_id is not None
                and returned_fbr_id == internal_usin
            )
            is_echo = looks_like_echo
            
            if is_success and returned_fbr_id and not is_echo:
                invoice.fbr_invoice_number = returned_fbr_id
                # Prefer explicit USIN from FBR > returned_fbr_id > current usin
                invoice.usin = returned_usin or returned_fbr_id or invoice.usin
                invoice.is_fiscalized = True
                invoice.sync_status = "SYNCED"
                invoice.status_updated_at = datetime.utcnow()
                invoice.fbr_response_code = response_code
                response_text = response.get("Response")
                if isinstance(is_verified, bool) and is_verified:
                    base_msg = "Verified & Fiscalized"
                elif iris_validated:
                    base_msg = "Fiscalized (IRIS Validated)"
                else:
                    base_msg = str(response_text) if response_text else "Success"
                invoice.fbr_response_message = _safe_message(base_msg)
                invoice.fbr_full_response = response
                
                logger.info(
                    f"FBR SUCCESS: Invoice {invoice.invoice_number} fiscalized as {returned_fbr_id} "
                    f"(USIN={invoice.usin}, verified={is_verified}, iris={iris_validated})"
                )

            elif is_echo:
                # Echo detected -> Treat as failure
                logger.error(f"FBR ECHO FAILURE: FBR returned echoed Invoice Number {returned_fbr_id} for {invoice.invoice_number}")
                invoice.sync_status = "FAILED"
                invoice.status_updated_at = datetime.utcnow()
                invoice.fbr_response_message = "FBR returned echoed Invoice Number (FBR Glitch)"
                invoice.fbr_full_response = response
            else:
                # API returned but with error (e.g. Logic Error)
                # Keep as FAILED so user checks it.
                invoice.sync_status = "FAILED"
                invoice.status_updated_at = datetime.utcnow()
                invoice.fbr_response_message = _safe_message(response.get("Response", "Unknown Error") if response else "No response")
                invoice.fbr_full_response = response
                logger.warning(f"FBR API Error for {invoice.invoice_number}: {invoice.fbr_response_message}")
                
            db.add(invoice)
            
        except FBRTransportError as transport_error:
            logger.warning(f"FBR result unknown for {invoice.invoice_number}: {transport_error}")
            invoice.sync_status = "UNKNOWN"
            invoice.status_updated_at = datetime.utcnow()
            invoice.fbr_response_message = _safe_message(
                f"FBR did not confirm this invoice. Reconcile before retrying. {transport_error}"
            )
            db.add(invoice)

        except FBRRejectedError as rejected:
            logger.warning(f"FBR rejected {invoice.invoice_number}: {rejected}")
            invoice.sync_status = "FAILED"
            invoice.status_updated_at = datetime.utcnow()
            invoice.fbr_response_message = _safe_message(rejected)
            db.add(invoice)

        except requests.RequestException as re:
            logger.warning(f"FBR result unknown for {invoice.invoice_number}: {re}")
            invoice.sync_status = "UNKNOWN"
            invoice.status_updated_at = datetime.utcnow()
            invoice.fbr_response_message = _safe_message(
                f"FBR did not confirm this invoice. Reconcile before retrying. {re}"
            )
            db.add(invoice)

        except RetryError as re:
            last_attempt = re.last_attempt
            try:
                original_exception = last_attempt.exception()
            except Exception:
                original_exception = re
            if isinstance(original_exception, (requests.RequestException, FBRTransportError)):
                invoice.sync_status = "UNKNOWN"
                invoice.fbr_response_message = _safe_message(
                    f"FBR did not confirm this invoice. Reconcile before retrying. {original_exception}"
                )
            else:
                invoice.sync_status = "FAILED"
                invoice.fbr_response_message = _safe_message(f"FBR rejected the invoice: {original_exception}")
            invoice.status_updated_at = datetime.utcnow()
            db.add(invoice)
            
        except Exception as e:
            logger.error(f"Invoice sync failed: {e}")
            invoice.sync_status = "FAILED"
            invoice.status_updated_at = datetime.utcnow()
            invoice.fbr_response_message = _safe_message(e)
            db.add(invoice)

        invoice.is_processing = False
        self._append_submission_log(invoice, invoice.sync_status, invoice.fbr_response_message)
        self._align_stock_with_sync_status(db, invoice)
        db.commit()

    def _claim_submission(self, db: Session, invoice: Invoice) -> bool:
        """Save PROCESSING before the HTTP call so a crash cannot look like 'not sent'."""
        now = datetime.utcnow()
        claimed = (
            db.query(Invoice)
            .filter(
                Invoice.id == invoice.id,
                Invoice.sync_status == "PENDING",
                Invoice.is_fiscalized == False,
            )
            .update(
                {
                    Invoice.sync_status: "PROCESSING",
                    Invoice.is_processing: True,
                    Invoice.status_updated_at: now,
                    Invoice.upload_attempts: (Invoice.upload_attempts or 0) + 1,
                },
                synchronize_session="fetch",
            )
        )
        if claimed != 1:
            return False
        db.commit()
        db.refresh(invoice)
        return True

    def _append_submission_log(self, invoice: Invoice, status: str, message: str) -> None:
        history = list(invoice.submission_log or [])
        history.append({
            "at": datetime.utcnow().isoformat(timespec="seconds"),
            "status": status,
            "message": _safe_message(message, 500),
        })
        invoice.submission_log = history[-50:]

    def _align_stock_with_sync_status(self, db: Session, invoice: Invoice) -> None:
        """Keep the frame SOLD for as long as the invoice exists.

        Stock is returned only by delete_invoice, and only after FBR has
        explicitly rejected the invoice or the invoice was never sent.
        """
        for item in list(invoice.items or []):
            bike = None
            if item.motorcycle_id:
                bike = db.query(Motorcycle).filter(Motorcycle.id == item.motorcycle_id).first()
            if bike is not None and bike.status != "SOLD":
                logger.info(
                    f"AUDIT: Chassis {bike.chassis_number} kept SOLD "
                    f"because invoice {invoice.invoice_number} is {invoice.sync_status}."
                )
                bike.status = "SOLD"
                db.add(bike)

    def reconcile_unknown_submission(
        self, db: Session, invoice_id: int, fbr_accepted: bool, fbr_invoice_number: Optional[str] = None,
    ) -> Invoice:
        """Record what the FBR portal shows for an UNKNOWN invoice.

        This client has no invoice-status request. The same invoice is updated
        in place. Accepted sales are marked SYNCED. Sales the portal does not
        have become PENDING so that same invoice can be sent again.
        """
        invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
        if invoice is None:
            raise ValueError("Invoice not found.")
        if invoice.sync_status != "UNKNOWN":
            raise ValueError(
                f"Invoice {invoice.invoice_number} is {invoice.sync_status}. "
                "Only an unconfirmed submission can be reconciled."
            )
        if fbr_accepted:
            number = (fbr_invoice_number or "").strip()
            if not number:
                raise ValueError("Enter the FBR invoice number shown on the portal.")
            invoice.fbr_invoice_number = number
            invoice.usin = number
            invoice.is_fiscalized = True
            invoice.sync_status = "SYNCED"
            invoice.fbr_response_code = "100"
            invoice.fbr_response_message = _safe_message("Reconciled from the FBR portal: accepted.")
        else:
            invoice.sync_status = "PENDING"
            invoice.is_processing = False
            invoice.next_upload_attempt = None
            invoice.fbr_response_message = _safe_message(
                "Reconciled from the FBR portal: not accepted. This same invoice can be sent again."
            )
        invoice.status_updated_at = datetime.utcnow()
        self._append_submission_log(invoice, invoice.sync_status, invoice.fbr_response_message)
        self._align_stock_with_sync_status(db, invoice)
        db.add(invoice)
        db.commit()
        db.refresh(invoice)
        return invoice

    def quarantine_interrupted_submissions(self, db: Optional[Session] = None) -> int:
        """A crash mid-submission leaves PROCESSING. That result is unknown."""
        owns_session = db is None
        if owns_session:
            from app.db.session import SessionLocal
            db = SessionLocal()
        try:
            rows = db.query(Invoice).filter(
                (Invoice.sync_status == "PROCESSING") | (Invoice.is_processing == True)
            ).all()
            quarantined = 0
            for invoice in rows:
                if invoice.sync_status in ("PROCESSING", "PENDING"):
                    invoice.sync_status = "UNKNOWN"
                    invoice.fbr_response_message = _safe_message(
                        "Submission was interrupted before FBR's answer was saved. Reconcile before retrying."
                    )
                    self._append_submission_log(invoice, "UNKNOWN", invoice.fbr_response_message)
                    quarantined += 1
                invoice.is_processing = False
                invoice.status_updated_at = datetime.utcnow()
                self._align_stock_with_sync_status(db, invoice)
            if rows:
                db.commit()
            return quarantined
        finally:
            if owns_session:
                db.close()

    def failed_invoice_editor_data(self, db: Session, invoice_id: int) -> dict:
        """The fields a cashier can correct on a failed invoice before retrying it."""
        invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
        if invoice is None or invoice.sync_status != "FAILED":
            raise ValueError("Only a failed invoice can be edited.")
        item = invoice.items[0] if invoice.items else None
        bike = item.motorcycle if item is not None else None
        customer = invoice.customer
        model_name = ""
        if bike is not None and bike.product_model is not None:
            model_name = bike.product_model.model_name or ""
        return {
            "invoice_id": invoice.id,
            "invoice_number": invoice.invoice_number,
            "error": invoice.fbr_response_message or "",
            "buyer_name": customer.name if customer else "",
            "buyer_father_name": customer.father_name if customer else "",
            "buyer_cnic": customer.cnic if customer else "",
            "buyer_phone": customer.phone if customer else "",
            "buyer_address": customer.address if customer else "",
            "buyer_ntn": customer.ntn if customer else "",
            "has_motorcycle": bike is not None,
            "chassis_number": bike.chassis_number if bike else "",
            "engine_number": bike.engine_number if bike else "",
            "model_name": model_name,
            "color": bike.color if bike else "",
            "sale_value": item.sale_value if item else invoice.total_sale_value,
            "tax_charged": item.tax_charged if item else invoice.total_tax_charged,
            "further_tax": item.further_tax if item else invoice.total_further_tax,
            "discount": item.discount if item else (invoice.discount or 0),
            "payment_mode": invoice.payment_mode or "Cash",
            "invoice_type": item.invoice_type if item else "",
        }

    def update_failed_invoice(self, db: Session, invoice_id: int, changes: dict) -> Invoice:
        """Save corrections on a failed invoice. The invoice number and frame stay put.

        Retry still uploads this same record. A synced, pending, or unconfirmed
        invoice is not edited here.
        """
        from app.qt_ui import form_validation

        invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
        if invoice is None or invoice.sync_status != "FAILED" or invoice.is_fiscalized:
            raise ValueError("Only a failed invoice can be edited. This invoice was not changed.")
        item = invoice.items[0] if invoice.items else None
        if item is None:
            raise ValueError("This invoice has no line to update.")
        customer = invoice.customer
        if customer is None:
            raise ValueError("This invoice has no buyer to update.")

        name = (changes.get("buyer_name") or "").strip()
        father = (changes.get("buyer_father_name") or "").strip()
        phone = (changes.get("buyer_phone") or "").strip()
        address = (changes.get("buyer_address") or "").strip()
        cnic = _format_cnic(changes.get("buyer_cnic") or "")
        problems = [
            form_validation.person_name_rule("Buyer name")(name),
            form_validation.person_name_rule("Father name")(father),
            form_validation.cnic_rule(cnic),
            form_validation.phone_rule(phone),
            form_validation.address_rule(address),
        ]
        problems = [p for p in problems if p]
        if problems:
            raise ValueError(" ".join(problems))

        other = (
            db.query(Customer)
            .filter(Customer.cnic == cnic, Customer.id != customer.id)
            .first()
        )
        if other is not None:
            raise ValueError(f"CNIC {cnic} already belongs to {other.name}.")

        ntn = form_validation.ntn_for_fbr(changes.get("buyer_ntn") or "")
        try:
            self._write_failed_invoice_changes(
                db, invoice, item, customer, changes, name, father, phone, address, cnic, ntn,
            )
            db.commit()
        except ValueError:
            db.rollback()
            raise
        except IntegrityError:
            db.rollback()
            raise ValueError("Those motorcycle details are already used on another record.")
        db.refresh(invoice)
        return invoice

    def _write_failed_invoice_changes(
        self, db, invoice, item, customer, changes, name, father, phone, address, cnic, ntn,
    ) -> None:
        customer.name = name.upper()
        customer.father_name = father.upper()
        customer.phone = phone
        customer.address = address.upper()
        customer.cnic = cnic
        customer.ntn = ntn or ""

        payment_mode = (changes.get("payment_mode") or "Cash").strip()
        if payment_mode not in ("Cash", "Card", "Gift Voucher", "Loyalty Card", "Mixed", "Cheque"):
            raise ValueError("Payment mode is not valid.")
        invoice.payment_mode = payment_mode

        sale_value = money(changes.get("sale_value"))
        tax_charged = money(changes.get("tax_charged"))
        further_tax = money(changes.get("further_tax"))
        line_discount = money(item.discount or 0)
        if min(sale_value, tax_charged, further_tax, line_discount) < 0:
            raise ValueError("Prices, taxes, and discounts cannot be negative.")
        if line_discount > sale_value + tax_charged + further_tax:
            raise ValueError("Discount cannot be greater than the sale, tax, and further tax.")
        item.sale_value = money_float(sale_value)
        item.tax_charged = money_float(tax_charged)
        item.further_tax = money_float(further_tax)
        item.total_amount = money_float(sale_value + tax_charged + further_tax - line_discount)
        if changes.get("invoice_type"):
            item.invoice_type = _stored_invoice_type(changes.get("invoice_type"))

        bike = item.motorcycle
        if bike is not None:
            self._apply_failed_invoice_motorcycle(db, invoice, item, bike, changes)

        total_sale = money(0)
        total_tax = money(0)
        total_further = money(0)
        total_amount = money(0)
        total_discount = money(0)
        for line in invoice.items:
            total_sale += money(line.sale_value)
            total_tax += money(line.tax_charged)
            total_further += money(line.further_tax)
            total_amount += money(line.total_amount)
            total_discount += money(line.discount or 0)
        invoice.total_sale_value = money_float(total_sale)
        invoice.total_tax_charged = money_float(total_tax)
        invoice.total_further_tax = money_float(total_further)
        invoice.total_amount = money_float(total_amount)
        invoice.discount = money_float(total_discount)
        invoice.sync_status = "FAILED"
        self._append_submission_log(invoice, "FAILED", "Invoice details were corrected before retry.")

    def _apply_failed_invoice_motorcycle(self, db, invoice, item, bike, changes) -> None:
        from app.qt_ui import form_validation

        chassis = (changes.get("chassis_number") or "").strip().upper()
        engine = (changes.get("engine_number") or "").strip().upper()
        model_name = (changes.get("model_name") or "").strip()
        color = (changes.get("color") or "").strip().upper()
        problems = [
            form_validation.machine_number_rule("Chassis number")(chassis),
            form_validation.machine_number_rule("Engine number")(engine),
            form_validation.required("Model is required.")(model_name),
            form_validation.required("Color is required.")(color),
        ]
        problems = [p for p in problems if p]
        if problems:
            raise ValueError(" ".join(problems))

        if chassis != (bike.chassis_number or "").upper():
            taken = (
                db.query(Motorcycle)
                .filter(Motorcycle.chassis_number == chassis, Motorcycle.id != bike.id)
                .first()
            )
            held = self.blocking_invoice_for_chassis(db, chassis)
            if held is not None and held.id != invoice.id:
                raise ValueError(
                    f"Chassis {chassis} is already on invoice {held.invoice_number}. "
                    "This invoice keeps its current frame."
                )
            if taken is not None:
                raise ValueError(
                    f"Chassis {chassis} already exists in inventory. This invoice keeps its current frame."
                )
            self._lock_motorcycle(db, bike.chassis_number)
            bike.chassis_number = chassis

        if engine != (bike.engine_number or "").upper():
            taken_engine = (
                db.query(Motorcycle)
                .filter(Motorcycle.engine_number == engine, Motorcycle.id != bike.id)
                .first()
            )
            if taken_engine is not None:
                raise ValueError(f"Engine number {engine} is already registered to chassis {taken_engine.chassis_number}.")
            bike.engine_number = engine

        old_model = bike.product_model.model_name if bike.product_model else ""
        old_color = bike.color or ""
        product_model = db.query(ProductModel).filter(ProductModel.model_name == model_name).first()
        if product_model is None:
            raise ValueError(f"Model {model_name} is not in the model list.")
        bike.product_model_id = product_model.id
        bike.color = color
        bike.status = "SOLD"
        if model_name != old_model or color != old_color:
            prefix = item.item_name or "Motorcycle"
            old_suffix = f"{old_model} {old_color}".strip()
            if old_suffix and prefix.endswith(old_suffix):
                prefix = prefix[: -len(old_suffix)].rstrip()
            item.item_name = f"{prefix} {model_name} {color}".strip()[:100]
            code = item.item_code or "MOTO"
            old_code_suffix = f"-{old_model}-{old_color}"
            if code.endswith(old_code_suffix):
                code = code[: -len(old_code_suffix)]
            item.item_code = f"{code}-{model_name}-{color}"[:50]

    def delete_invoice(self, db: Session, invoice_id: int) -> bool:
        """
        Deletes an invoice only when the frame may be sold again.

        That is a confirmed FBR rejection (FAILED), or a PENDING invoice that
        was never sent. PENDING, PROCESSING, and UNKNOWN submissions keep the
        frame. A fiscalized invoice cannot be deleted.
        """
        invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
        if not invoice:
            return False
        if invoice.is_fiscalized or invoice.sync_status == "SYNCED":
            raise ValueError(
                f"Invoice {invoice.invoice_number} is already fiscalized with FBR and cannot be deleted."
            )
        never_sent = (
            invoice.sync_status == "PENDING"
            and not invoice.is_processing
            and (invoice.upload_attempts or 0) == 0
        )
        if invoice.sync_status != "FAILED" and not never_sent:
            raise ValueError(
                f"Invoice {invoice.invoice_number} is {invoice.sync_status}. "
                "The frame stays reserved until FBR's result is known. A timeout is not a rejection."
            )

        restored_chassis = []
        for item in invoice.items:
            if item.motorcycle_id:
                bike = db.query(Motorcycle).filter(Motorcycle.id == item.motorcycle_id).first()
                if bike and bike.status != "IN_STOCK":
                    bike.status = "IN_STOCK"
                    db.add(bike)
                    restored_chassis.append(bike.chassis_number)

        logger.info(
            f"AUDIT: Deleting non-synced invoice {invoice.invoice_number} (status={invoice.sync_status}). "
            f"Restored to resale: {restored_chassis or 'none'}."
        )
        db.delete(invoice)
        db.commit()
        return True

    def delete_failed_invoices(self, db: Session, limit: Optional[int] = None) -> int:
        """
        Deletes FAILED invoices, oldest first, restoring any motorcycle each
        one sold back to resale stock (see delete_invoice). Pass limit to
        delete only the oldest N; omit it (or pass None) to delete all of
        them. Returns the number actually deleted.
        """
        query = (
            db.query(Invoice.id)
            .filter(Invoice.sync_status == "FAILED")
            .order_by(Invoice.datetime.asc(), Invoice.id.asc())
        )
        if limit is not None:
            query = query.limit(limit)
        invoice_ids = [row[0] for row in query.all()]

        deleted = 0
        for invoice_id in invoice_ids:
            if self.delete_invoice(db, invoice_id):
                deleted += 1
        return deleted

    def get_last_invoice_by_cnic(self, db: Session, cnic: str) -> Optional[Invoice]:
        """
        Finds the most recent invoice for a given CNIC to auto-populate customer details.
        """
        # Join Customer to filter by CNIC
        return db.query(Invoice).join(Customer).filter(Customer.cnic == cnic).order_by(Invoice.id.desc()).first()

    def generate_next_invoice_number(self, db: Session) -> str:
        """
        Generates the next invoice number based on FBR USIN setting.
        Format: {USIN}-{0001}
        """
        from app.services.settings_service import settings_service
        settings = settings_service.get_active_settings()
        
        usin = settings.get("usin", "")
        if usin:
            usin = usin.strip()
            
        if not usin:
            # Fallback if USIN is missing
            logger.warning("FBR_USIN not set in configuration. Using 'UNKNOWN'.")
            usin = "UNKNOWN"
            
        # Find the last invoice number that starts with this USIN
        last_invoice = db.query(Invoice).filter(
            Invoice.invoice_number.like(f"{usin}-%")
        ).order_by(Invoice.id.desc()).first()
        
        if last_invoice:
            try:
                # Extract the numeric part (last 4 digits)
                parts = last_invoice.invoice_number.split("-")
                last_seq_str = parts[-1]
                last_seq = int(last_seq_str)
                next_seq = last_seq + 1
            except (ValueError, IndexError):
                # If parsing fails, start from 1
                logger.warning(f"Failed to parse sequence from last invoice number: {last_invoice.invoice_number}. Resetting to 1.")
                next_seq = 1
        else:
            next_seq = 1
            
        return f"{usin}-{next_seq:04d}"

invoice_service = InvoiceService()
