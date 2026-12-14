import pytest
from unittest.mock import MagicMock, patch
from datetime import datetime
from app.api.fbr_client import FBRClient
from app.api.schemas import InvoiceCreate, InvoiceItemCreate

@pytest.fixture
def invoice_data():
    return {
        "invoice_number": "INV-001",
        "datetime": datetime.now(), 
        "buyer_name": "John Doe",
        "total_amount": 117.0, # Added missing field
        "total_quantity": 1,   # Added missing field
        "total_sale_value": 100.0, # Added missing field
        "total_tax_charged": 17.0, # Added missing field
        "payment_mode": "Cash", # Added missing field
        "buyer_cnic": "33303-1234567-1",
        "items": [
            {
                "item_code": "1",
                "item_name": "Test Item",
                "quantity": 1,
                "tax_rate": 17.0,
                "sale_value": 100.0,
                "total_amount": 117.0,
                "tax_charged": 17.0,
                "pct_code": "11001010"
            }
        ]
    }

def test_transform_to_fbr_format_with_further_tax():
    invoice_data = {
        "invoice_number": "INV-001",
        "datetime": datetime.now(), 
        "buyer_name": "John Doe",
        "total_amount": 120.0,
        "total_quantity": 1,
        "total_sale_value": 100.0,
        "total_tax_charged": 17.0,
        "total_further_tax": 3.0,
        "payment_mode": "Cash",
        "buyer_cnic": "3330312345671",
        "items": [
            {
                "item_code": "1",
                "item_name": "Test Item",
                "quantity": 1,
                "tax_rate": 17.0,
                "sale_value": 100.0,
                "total_amount": 120.0,
                "tax_charged": 17.0,
                "further_tax": 3.0,
                "pct_code": "11001010"
            }
        ]
    }
    client = FBRClient()
    settings = {"pos_id": 123, "pct_code": "11001010"}
    fbr_data = client._transform_to_fbr_format(invoice_data, settings)

    assert "FurtherTax" not in fbr_data
    assert "FurtherTax" not in fbr_data["Items"][0]
    assert "FurtherTaxCharged" not in fbr_data
    assert "AdditionalTax" not in fbr_data["Items"][0]
    assert "PoSFee" not in fbr_data
    # Further tax is folded into SaleValue (100 + 3), not sent as FurtherTax.
    assert fbr_data["Items"][0]["SaleValue"] == 103.0
    assert fbr_data["TotalSaleValue"] == 103.0
    assert fbr_data["Items"][0]["TotalAmount"] == 120.0  # 103 + 17
    assert fbr_data["TotalBillAmount"] == 120.0
    assert fbr_data["TotalBillAmount"] == round(
        fbr_data["TotalSaleValue"] + fbr_data["TotalTaxCharged"] - fbr_data["Discount"],
        2,
    )

def test_transform_to_fbr_format_with_business_rules():
    """Verify that settings from the business rules image are applied correctly."""
    invoice_data = {
        "invoice_number": "INV-1001",
        "datetime": datetime.now(), 
        "buyer_name": "John Doe",
        "total_amount": 118.0,
        "total_quantity": 1,
        "total_sale_value": 100.0,
        "total_tax_charged": 18.0,
        "total_further_tax": 0.0,
        "payment_mode": "Cash",
        "buyer_ntn": "1234567-8",
        "items": [
            {
                "item_code": "ITEMCODE-MOTO",
                "item_name": "Honda Motorcycle",
                "quantity": 1,
                "tax_rate": 18.0,
                "sale_value": 100.0,
                "total_amount": 118.0,
                "tax_charged": 18.0,
                "further_tax": 0.0,
                "pct_code": "8711.2010"
            }
        ]
    }
    
    # Settings as per the provided image
    settings = {
        "pos_id": 123,
        "business_name": "Ehsan Trader Kamalia Pakistan",
        "tax_rate": 18.0,
        "pct_code": "8711.2010",
        "item_code": "ITEMCODE",
        "item_name": "Honda",
        "invoice_type": "Standard",
        "discount": 0.0
    }
    
    client = FBRClient()
    fbr_data = client._transform_to_fbr_format(invoice_data, settings)
    
    assert fbr_data["InvoiceType"] == 1 # Standard
    assert fbr_data["Items"][0]["InvoiceType"] == 1
    assert fbr_data["Items"][0]["TaxRate"] == 18.0
    assert fbr_data["Items"][0]["Discount"] == 0.0
    assert fbr_data["Items"][0]["PCTCode"] == "87112010" # Stripped format

def test_transform_to_fbr_format(invoice_data):
    client = FBRClient()
    settings = {"pos_id": 123, "pct_code": "11001010"}
    fbr_data = client._transform_to_fbr_format(invoice_data, settings)
    
    assert fbr_data["InvoiceNumber"] == ""
    assert fbr_data["USIN"] == "INV-001"
    assert len(fbr_data["Items"]) == 1 # Was "items"
    assert fbr_data["Items"][0]["ItemCode"] == "1" # Was "items"

@patch("app.services.settings_service.settings_service.get_active_settings")
@patch("requests.post")
def test_post_invoice_success(mock_post, mock_settings, invoice_data):
    mock_settings.return_value = {
        "pos_id": 123456,
        "token": "MOCK_TOKEN",
        "base_url": "https://esp.fbr.gov.pk:8243/PT/v1",
        "env": "SANDBOX"
    }
    
    # Ensure invoice data has required fields for validation
    invoice_data["buyer_cnic"] = "33303-1234567-1"
    
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"InvoiceNumber": "FBR-123456", "Code": "100", "Response": "Success"}
    mock_post.return_value = mock_response

    client = FBRClient()
    response = client.post_invoice(invoice_data)
    
    assert response["InvoiceNumber"] == "FBR-123456"
    sent = mock_post.call_args.kwargs["json"]
    assert "FurtherTax" not in sent
    assert "FurtherTax" not in sent["Items"][0]
    assert sent["TotalBillAmount"] == round(
        sent["TotalSaleValue"] + sent["TotalTaxCharged"] - sent["Discount"],
        2,
    )
    mock_post.assert_called_once()


def test_invalid_pct_code_is_rejected():
    client = FBRClient()
    with pytest.raises(ValueError, match="8 digits"):
        client._validate_pct_code("not-a-code")
    with pytest.raises(ValueError, match="8 digits"):
        client._validate_pct_code("")


def test_buyer_cnic_is_not_silently_truncated():
    client = FBRClient()
    with pytest.raises(ValueError, match="13 digits"):
        client._normalize_buyer_cnic("33303-1234567-1999")
    assert client._normalize_buyer_cnic("33303-1234567-1") == "3330312345671"


def test_discount_is_part_of_the_bill_identity():
    client = FBRClient()
    payload = client._transform_to_fbr_format(
        {
            "invoice_number": "INV-DISC",
            "datetime": datetime.now(),
            "buyer_name": "A Buyer",
            "buyer_cnic": "3330312345671",
            "total_amount": 110.0,
            "total_quantity": 1,
            "total_sale_value": 100.0,
            "total_tax_charged": 18.0,
            "total_further_tax": 2.0,
            "discount": 10.0,
            "payment_mode": "Cash",
            "items": [
                {
                    "item_code": "1",
                    "item_name": "Bike",
                    "quantity": 1,
                    "tax_rate": 18.0,
                    "sale_value": 100.0,
                    "tax_charged": 18.0,
                    "further_tax": 2.0,
                    "discount": 10.0,
                    "total_amount": 110.0,
                    "pct_code": "8711.2010",
                }
            ],
        },
        {"pos_id": 123},
    )
    assert payload["Discount"] == 10.0
    assert "FurtherTax" not in payload
    assert "FurtherTax" not in payload["Items"][0]
    # Further tax (2) is folded into SaleValue: (100 + 2) + 18 - 10 = 110
    assert payload["Items"][0]["SaleValue"] == 102.0
    assert payload["TotalSaleValue"] == 102.0
    assert payload["TotalBillAmount"] == 110.0
    assert payload["Items"][0]["TotalAmount"] == 110.0
    assert payload["Items"][0]["PCTCode"] == "87112010"


def test_mismatched_invoice_total_is_rejected():
    client = FBRClient()
    with pytest.raises(ValueError, match="does not equal"):
        client._transform_to_fbr_format(
            {
                "invoice_number": "INV-BAD",
                "datetime": datetime.now(),
                "buyer_cnic": "3330312345671",
                "total_amount": 1.0,
                "total_quantity": 1,
                "total_sale_value": 100.0,
                "total_tax_charged": 18.0,
                "total_further_tax": 0.0,
                "payment_mode": "Cash",
                "items": [
                    {
                        "item_code": "1",
                        "item_name": "Bike",
                        "quantity": 1,
                        "tax_rate": 18.0,
                        "sale_value": 100.0,
                        "tax_charged": 18.0,
                        "further_tax": 0.0,
                        "total_amount": 118.0,
                        "pct_code": "87112010",
                    }
                ],
            },
            {"pos_id": 123},
        )
