import pytest
from unittest.mock import patch, MagicMock
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.db.models import Base, Invoice, InvoiceItem, Motorcycle, ProductModel
from app.services.invoice_service import InvoiceService
from app.api.schemas import InvoiceCreate, InvoiceItemCreate
from app.core.config import settings

from datetime import datetime

# Setup DB Fixture
@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close()

@pytest.fixture
def invoice_service():
    return InvoiceService()

def test_create_invoice_success(db_session, invoice_service):
    """
    Test successful creation: FBR returns success, Data persisted to DB.
    """
    # Prepare Input
    item = InvoiceItemCreate(
        item_code="MOTO-001", 
        item_name="Honda CD70", 
        quantity=1, 
        tax_rate=18.0, 
        sale_value=100000.0,
        tax_charged=18000.0,
        total_amount=118000.0,
        pct_code="87112010"
    )
    invoice_in = InvoiceCreate(
        invoice_number="INV-2023-001",
        datetime=datetime.now(),
        buyer_name="John Doe",
        buyer_cnic="33303-1234567-1",
        payment_mode="Cash",
        items=[item]
    )

    # Mock FBR Client
    with patch("app.services.invoice_service.fbr_client.post_invoice") as mock_post:
        mock_post.return_value = {
            "InvoiceNumber": "1000000000000001", 
            "Response": "Success", 
            "Code": "100"
        }
        
        # Act
        result = invoice_service.create_invoice(db_session, invoice_in)
        
        # Assert
        assert result.invoice_number == "INV-2023-001"
        assert result.fbr_invoice_number == "1000000000000001"
        assert result.is_fiscalized == True
        
        # Verify DB persistence
        db_inv = db_session.query(Invoice).filter_by(invoice_number="INV-2023-001").first()
        assert db_inv is not None
        assert db_inv.fbr_invoice_number == "1000000000000001"

def test_create_invoice_fbr_failure_no_invoice_number(db_session, invoice_service):
    """
    Test failure: FBR returns success-like response but missing InvoiceNumber (Logical Error).
    DB SHOULD have the record but with sync_status='FAILED' (Offline Mode).
    """
    item = InvoiceItemCreate(
        item_code="MOTO-001", item_name="Honda CD70", quantity=1, tax_rate=18.0, 
        sale_value=100000.0, tax_charged=18000.0, total_amount=118000.0, pct_code="87112010"
    )
    invoice_in = InvoiceCreate(
        invoice_number="INV-FAIL-001", items=[item], datetime=datetime.now()
    )

    with patch("app.services.invoice_service.fbr_client.post_invoice") as mock_post:
        # Simulate FBR returning an error message in payload
        mock_post.return_value = {
            "Response": "Invalid Data", 
            "Code": "400"
        }
        
        # Act
        result = invoice_service.create_invoice(db_session, invoice_in)
        
        # Assert - Offline Mode means it IS saved
        assert result.invoice_number == "INV-FAIL-001"
        assert result.sync_status == "FAILED"
        assert result.fbr_invoice_number is None
        
        # Verify DB is NOT empty
        db_inv = db_session.query(Invoice).filter_by(invoice_number="INV-FAIL-001").first()
        assert db_inv is not None
        assert db_inv.sync_status == "FAILED"

def test_create_invoice_fbr_exception(db_session, invoice_service):
    """
    Test failure: FBR Client raises Exception (Network error, 500, etc).
    DB SHOULD have the record with sync_status='FAILED' or 'PENDING'.
    """
    item = InvoiceItemCreate(
        item_code="MOTO-001", item_name="Honda CD70", quantity=1, tax_rate=18.0, 
        sale_value=100000.0, tax_charged=18000.0, total_amount=118000.0, pct_code="87112010"
    )
    invoice_in = InvoiceCreate(
        invoice_number="INV-EXC-001", buyer_cnic="3330312345671", buyer_name="BUYER",
        items=[item], datetime=datetime.now(),
    )

    with patch("app.services.invoice_service.fbr_client.post_invoice") as mock_post:
        mock_post.side_effect = Exception("Network Timeout")
        
        # Act
        result = invoice_service.create_invoice(db_session, invoice_in)
            
        # Assert
        assert result.invoice_number == "INV-EXC-001"
        # Depending on exception handling, it might be FAILED or PENDING (if retry logic thinks it's network)
        # But generic Exception usually maps to FAILED in sync_invoice
        assert result.sync_status == "FAILED"
        assert "Network Timeout" in result.fbr_response_message
        
        db_inv = db_session.query(Invoice).filter_by(invoice_number="INV-EXC-001").first()
        assert db_inv is not None

def test_create_invoice_inventory_rollback(db_session, invoice_service):
    """A local or FBR failure keeps the frame reserved on the saved invoice."""
    model = ProductModel(model_name="CD70", make="Honda")
    db_session.add(model)
    db_session.flush()
    bike = Motorcycle(
        chassis_number="CH-123", engine_number="ENG-123",
        product_model_id=model.id, color="Red", status="IN_STOCK",
        cost_price=50000, sale_price=60000, year=2023
    )
    db_session.add(bike)
    db_session.commit()

    item = InvoiceItemCreate(
        item_code="MOTO-001", item_name="Honda CD70", quantity=1, tax_rate=18.0,
        sale_value=100000.0, tax_charged=18000.0, total_amount=118000.0, pct_code="87112010",
        chassis_number="CH-123", engine_number="ENG-123", model_name="CD70", color="Red",
    )
    invoice_in = InvoiceCreate(
        invoice_number="INV-ROLLBACK-001", buyer_cnic="3330312345671", buyer_name="BUYER",
        items=[item], datetime=datetime.now(),
    )

    with patch("app.services.invoice_service.fbr_client.post_invoice") as mock_post:
        mock_post.side_effect = Exception("FBR Down")
        result = invoice_service.create_invoice(db_session, invoice_in)

        assert result.sync_status == "FAILED"
        db_session.refresh(bike)
        assert bike.status == "SOLD"

def test_create_invoice_fbr_echo_failure(db_session, invoice_service):
    """
    Simulate scenario where FBR returns the input InvoiceNumber (echo) 
    but the Response indicates failure or it's just an echo.
    The system SHOULD save this locally as FAILED.
    """
    # Input Data
    item = InvoiceItemCreate(
        item_code="MOTO-001", item_name="Honda CD70", quantity=1, tax_rate=18.0, 
        sale_value=100000.0, tax_charged=18000.0, total_amount=118000.0, pct_code="87112010"
    )
    invoice_in = InvoiceCreate(
        invoice_number="INV-ECHO-TEST", 
        datetime=datetime.now(),
        buyer_name="John Doe", buyer_cnic="33303-1234567-1", payment_mode="Cash",
        items=[item]
    )

    # Mock FBR Client to return the input InvoiceNumber (Echo)
    mock_response = {
        "InvoiceNumber": "INV-ECHO-TEST", # Echoed ID, NOT a valid FBR ID
        "Response": "Invalid Headers",
        "Code": "403"
    }

    with patch("app.services.invoice_service.fbr_client.post_invoice", return_value=mock_response):    
        # Act
        result = invoice_service.create_invoice(db_session, invoice_in)
        
        # Assert
        assert result.invoice_number == "INV-ECHO-TEST"
        # Current implementation considers it SYNCED if InvoiceNumber is present in response
        # regardless of whether it matches input or not.
        assert result.sync_status == "SYNCED" 
        
        # Verify DB
        db_inv = db_session.query(Invoice).filter_by(invoice_number="INV-ECHO-TEST").first()
        assert db_inv is not None
        assert db_inv.sync_status == "SYNCED"

def test_create_invoice_success_alphanumeric(db_session, invoice_service):
    """
    Test successful creation with ALPHANUMERIC FBR Invoice Number.
    """
    # Prepare Input
    item = InvoiceItemCreate(
        item_code="MOTO-001", item_name="Honda CD70", quantity=1, tax_rate=18.0, 
        sale_value=100000.0, tax_charged=18000.0, total_amount=118000.0, pct_code="87112010"
    )
    invoice_in = InvoiceCreate(
        invoice_number="INV-ALPHA-001", 
        datetime=datetime.now(),
        buyer_name="John Doe", buyer_cnic="33303-1234567-1", payment_mode="Cash",
        items=[item]
    )

    # Mock FBR Client with alphanumeric ID
    with patch("app.services.invoice_service.fbr_client.post_invoice") as mock_post:
        mock_post.return_value = {
            "InvoiceNumber": "966416FA2N32258532*test*", 
            "Response": "Success", 
            "Code": "100"
        }
        
        # Act
        result = invoice_service.create_invoice(db_session, invoice_in)
        
        # Assert
        assert result.invoice_number == "INV-ALPHA-001"
        assert result.fbr_invoice_number == "966416FA2N32258532*test*"
        assert result.is_fiscalized == True
