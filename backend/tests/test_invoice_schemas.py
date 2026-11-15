import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
import pytest
from pydantic import ValidationError

from app.models.enums import (
    BillingFrequency,
    TariffChargeType,
    TaxCategory,
    InvoiceType,
    InvoiceStatus,
    BillingRunStatus,
    LedgerEntryType,
    LedgerReferenceType,
)
from app.schemas.billing import (
    InvoiceLineResponse,
    InvoiceLineRead,
    InvoiceSummaryResponse,
    InvoiceResponse,
    InvoiceDetailResponse,
    InvoiceRead,
    InvoiceListResponse,
    BillingRunApproveRequest,
    BillingRunVoidRequest,
    BillingRunRead,
    BillingRunResponse,
    CustomerLedgerEntryRead,
    CustomerLedgerEntryResponse,
)


def _make_valid_invoice_payload(
    invoice_type: InvoiceType = InvoiceType.TAX_INVOICE,
    status: InvoiceStatus = InvoiceStatus.ISSUED,
    subtotal: Decimal = Decimal("1000.00"),
    cgst_amount: Decimal = Decimal("90.00"),
    sgst_amount: Decimal = Decimal("90.00"),
    igst_amount: Decimal = Decimal("0.00"),
    total_tax_amount: Decimal = Decimal("180.00"),
    total_amount: Decimal = Decimal("1180.00"),
    paid_amount: Decimal = Decimal("0.00"),
    balance_due: Decimal = Decimal("1180.00"),
    original_invoice_id: uuid.UUID = None,
    lines: list = None,
) -> dict:
    org_id = uuid.uuid4()
    cust_id = uuid.uuid4()
    run_id = uuid.uuid4()
    inv_id = uuid.uuid4()

    return {
        "id": inv_id,
        "organization_id": org_id,
        "billing_run_id": run_id,
        "customer_id": cust_id,
        "original_invoice_id": original_invoice_id,
        "invoice_number": "INV/2026-27/0001",
        "invoice_type": invoice_type,
        "status": status,
        "invoice_date": date(2026, 4, 15),
        "due_date": date(2026, 4, 30),
        "currency": "INR",
        "period_start": date(2026, 4, 1),
        "period_end": date(2026, 4, 15),
        "subtotal": subtotal,
        "cgst_amount": cgst_amount,
        "sgst_amount": sgst_amount,
        "igst_amount": igst_amount,
        "total_tax_amount": total_tax_amount,
        "total_amount": total_amount,
        "paid_amount": paid_amount,
        "balance_due": balance_due,
        "customer_legal_name": "Agro Fresh Pvt Ltd",
        "customer_trade_name": "Agro Fresh",
        "customer_gstin": "27AABCA1234F1Z5",
        "customer_pan": "AABCA1234F",
        "customer_state_code": "27",
        "customer_billing_address": "Plot 42, Vashi APMC Market, Navi Mumbai, Maharashtra",
        "org_legal_name": "ColdChain360 Logistics LLP",
        "org_trade_name": "ColdChain360",
        "org_gstin": "27AAACL1234P1Z2",
        "org_pan": "AAACL1234P",
        "org_state_code": "27",
        "org_billing_address": "Sector 19, Turbhe Cold Complex, Navi Mumbai, Maharashtra",
        "place_of_supply_state_code": "27",
        "is_inter_state": False,
        "issued_by_user_id": uuid.uuid4(),
        "issued_at": datetime.now(timezone.utc),
        "notes": "Standard commercial cold storage tax invoice",
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
        "lines": lines or [],
    }


def _make_valid_invoice_line_payload(
    invoice_id: uuid.UUID = None,
    line_number: int = 1,
    subtotal: Decimal = Decimal("1000.00"),
    cgst_amount: Decimal = Decimal("90.00"),
    sgst_amount: Decimal = Decimal("90.00"),
    igst_amount: Decimal = Decimal("0.00"),
    tax_amount: Decimal = Decimal("180.00"),
    total_amount: Decimal = Decimal("1180.00"),
) -> dict:
    return {
        "id": uuid.uuid4(),
        "organization_id": uuid.uuid4(),
        "invoice_id": invoice_id or uuid.uuid4(),
        "charge_line_id": uuid.uuid4(),
        "line_number": line_number,
        "charge_type": TariffChargeType.STORAGE,
        "sac_code": "996721",
        "description": "Cold storage charges for apples (Batch A-101)",
        "commodity": "Apples",
        "batch_number": "A-101",
        "quantity": Decimal("100.00"),
        "unit": "BAG",
        "days_billed": 15,
        "unit_rate": Decimal("0.6667"),
        "rate_basis": BillingFrequency.DAILY,
        "subtotal": subtotal,
        "tax_category": TaxCategory.TAXABLE,
        "tax_rate": Decimal("18.00"),
        "cgst_rate": Decimal("9.00"),
        "cgst_amount": cgst_amount,
        "sgst_rate": Decimal("9.00"),
        "sgst_amount": sgst_amount,
        "igst_rate": Decimal("0.00"),
        "igst_amount": igst_amount,
        "tax_amount": tax_amount,
        "total_amount": total_amount,
    }


# ============================================================================
# Section 10: Mandatory Schema Verification Test Cases
# ============================================================================

def test_01_valid_invoice_response_serialization_from_model_like_data():
    """1. Valid invoice response serialization from model-like data."""
    payload = _make_valid_invoice_payload()
    model_obj = SimpleNamespace(**payload)

    invoice = InvoiceResponse.model_validate(model_obj)

    assert invoice.id == payload["id"]
    assert invoice.invoice_number == "INV/2026-27/0001"
    assert invoice.invoice_type == InvoiceType.TAX_INVOICE
    assert invoice.status == InvoiceStatus.ISSUED
    assert invoice.subtotal == Decimal("1000.00")
    assert invoice.total_tax_amount == Decimal("180.00")
    assert invoice.total_amount == Decimal("1180.00")
    assert invoice.paid_amount == Decimal("0.00")
    assert invoice.balance_due == Decimal("1180.00")
    assert invoice.customer_legal_name == "Agro Fresh Pvt Ltd"
    assert invoice.customer_state_code == "27"
    assert invoice.org_gstin == "27AAACL1234P1Z2"
    assert invoice.is_inter_state is False
    assert invoice.place_of_supply_state_code == "27"


def test_02_nested_invoice_line_serialization():
    """2. Nested invoice-line serialization."""
    inv_id = uuid.uuid4()
    line1 = _make_valid_invoice_line_payload(
        invoice_id=inv_id,
        line_number=1,
        subtotal=Decimal("600.00"),
        cgst_amount=Decimal("54.00"),
        sgst_amount=Decimal("54.00"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("108.00"),
        total_amount=Decimal("708.00"),
    )
    line2 = _make_valid_invoice_line_payload(
        invoice_id=inv_id,
        line_number=2,
        subtotal=Decimal("400.00"),
        cgst_amount=Decimal("36.00"),
        sgst_amount=Decimal("36.00"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("72.00"),
        total_amount=Decimal("472.00"),
    )
    line2["charge_type"] = TariffChargeType.INWARD_HANDLING
    line2["description"] = "Inward handling labor charges"

    payload = _make_valid_invoice_payload(
        subtotal=Decimal("1000.00"),
        cgst_amount=Decimal("90.00"),
        sgst_amount=Decimal("90.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
        balance_due=Decimal("1180.00"),
        lines=[SimpleNamespace(**line1), SimpleNamespace(**line2)],
    )
    payload["id"] = inv_id
    model_obj = SimpleNamespace(**payload)

    invoice = InvoiceResponse.model_validate(model_obj)

    assert len(invoice.lines) == 2
    assert invoice.lines[0].line_number == 1
    assert invoice.lines[0].charge_type == TariffChargeType.STORAGE
    assert invoice.lines[0].subtotal == Decimal("600.00")
    assert invoice.lines[0].total_amount == Decimal("708.00")

    assert invoice.lines[1].line_number == 2
    assert invoice.lines[1].charge_type == TariffChargeType.INWARD_HANDLING
    assert invoice.lines[1].subtotal == Decimal("400.00")
    assert invoice.lines[1].total_amount == Decimal("472.00")


def test_03_tax_invoice_and_credit_note_enum_handling():
    """3. TAX_INVOICE and CREDIT_NOTE enum handling."""
    # Test valid TAX_INVOICE
    payload_inv = _make_valid_invoice_payload(invoice_type=InvoiceType.TAX_INVOICE)
    assert InvoiceResponse.model_validate(payload_inv).invoice_type == InvoiceType.TAX_INVOICE

    # Test valid CREDIT_NOTE with negative values
    payload_cn = _make_valid_invoice_payload(
        invoice_type=InvoiceType.CREDIT_NOTE,
        subtotal=Decimal("-500.00"),
        cgst_amount=Decimal("-45.00"),
        sgst_amount=Decimal("-45.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("-90.00"),
        total_amount=Decimal("-590.00"),
        paid_amount=Decimal("0.00"),
        balance_due=Decimal("-590.00"),
    )
    assert InvoiceResponse.model_validate(payload_cn).invoice_type == InvoiceType.CREDIT_NOTE

    # Test invalid enum value rejected
    payload_invalid = _make_valid_invoice_payload()
    payload_invalid["invoice_type"] = "PROFORMA_INVOICE"
    with pytest.raises(ValidationError) as exc_info:
        InvoiceResponse.model_validate(payload_invalid)
    assert "Input should be 'TAX_INVOICE' or 'CREDIT_NOTE'" in str(exc_info.value)

    # Test invalid status rejected
    payload_invalid_status = _make_valid_invoice_payload()
    payload_invalid_status["status"] = "PENDING_APPROVAL"
    with pytest.raises(ValidationError) as exc_info:
        InvoiceResponse.model_validate(payload_invalid_status)
    assert "Input should be 'ISSUED', 'PAID', 'PARTIALLY_PAID' or 'CANCELLED'" in str(exc_info.value)


def test_04_negative_credit_note_totals_accepted_where_appropriate():
    """4. Negative credit-note totals accepted where appropriate."""
    # Official Credit Note with negative totals must be accepted
    parent_inv_id = uuid.uuid4()
    cn_line = _make_valid_invoice_line_payload(
        subtotal=Decimal("-1000.00"),
        cgst_amount=Decimal("-90.00"),
        sgst_amount=Decimal("-90.00"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("-180.00"),
        total_amount=Decimal("-1180.00"),
    )
    cn_line["quantity"] = Decimal("-50.00")
    cn_line["charge_type"] = TariffChargeType.OUTWARD_HANDLING
    cn_line["description"] = "Reversal of outward handling charges"

    payload_cn = _make_valid_invoice_payload(
        invoice_type=InvoiceType.CREDIT_NOTE,
        subtotal=Decimal("-1000.00"),
        cgst_amount=Decimal("-90.00"),
        sgst_amount=Decimal("-90.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("-180.00"),
        total_amount=Decimal("-1180.00"),
        paid_amount=Decimal("0.00"),
        balance_due=Decimal("-1180.00"),
        original_invoice_id=parent_inv_id,
        lines=[cn_line],
    )
    cn = InvoiceResponse.model_validate(payload_cn)
    assert cn.total_amount == Decimal("-1180.00")
    assert cn.subtotal == Decimal("-1000.00")
    assert cn.original_invoice_id == parent_inv_id

    # TAX_INVOICE cannot have negative total_amount
    payload_tax_inv = _make_valid_invoice_payload(
        invoice_type=InvoiceType.TAX_INVOICE,
        subtotal=Decimal("-500.00"),
        cgst_amount=Decimal("-45.00"),
        sgst_amount=Decimal("-45.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("-90.00"),
        total_amount=Decimal("-590.00"),
        paid_amount=Decimal("0.00"),
        balance_due=Decimal("-590.00"),
    )
    with pytest.raises(ValidationError) as exc_info:
        InvoiceResponse.model_validate(payload_tax_inv)
    assert "TAX_INVOICE cannot have negative total_amount" in str(exc_info.value)


def test_05_negative_paid_amount_rejected():
    """5. Negative paid amounts rejected."""
    payload = _make_valid_invoice_payload(
        paid_amount=Decimal("-100.00"),
        balance_due=Decimal("1280.00"),
    )
    with pytest.raises(ValidationError) as exc_info:
        InvoiceResponse.model_validate(payload)
    assert "greater than or equal to 0" in str(exc_info.value)


def test_06_balance_due_consistency_validation():
    """6. Balance-due consistency validation."""
    # total_amount is 1180.00, paid_amount is 0.00 -> balance_due must be 1180.00
    payload = _make_valid_invoice_payload(
        total_amount=Decimal("1180.00"),
        paid_amount=Decimal("0.00"),
        balance_due=Decimal("1000.00"),  # INCONSISTENT!
    )
    with pytest.raises(ValidationError) as exc_info:
        InvoiceResponse.model_validate(payload)
    assert "balance_due" in str(exc_info.value)
    assert "must equal total_amount" in str(exc_info.value)


def test_07_newly_issued_invoice_zero_paid_rule():
    """7. Newly issued invoice values consistent with the zero-paid rule."""
    # Status ISSUED must have paid_amount = Decimal("0.00")
    payload_issued_invalid = _make_valid_invoice_payload(
        status=InvoiceStatus.ISSUED,
        total_amount=Decimal("1180.00"),
        paid_amount=Decimal("500.00"),
        balance_due=Decimal("680.00"),
    )
    with pytest.raises(ValidationError) as exc_info:
        InvoiceResponse.model_validate(payload_issued_invalid)
    assert "Newly issued invoice with status 'ISSUED' must have paid_amount equal to 0.00" in str(exc_info.value)

    # Status PARTIALLY_PAID can have non-zero paid_amount
    payload_partially_paid = _make_valid_invoice_payload(
        status=InvoiceStatus.PARTIALLY_PAID,
        total_amount=Decimal("1180.00"),
        paid_amount=Decimal("500.00"),
        balance_due=Decimal("680.00"),
    )
    inv = InvoiceResponse.model_validate(payload_partially_paid)
    assert inv.status == InvoiceStatus.PARTIALLY_PAID
    assert inv.paid_amount == Decimal("500.00")
    assert inv.balance_due == Decimal("680.00")


def test_08_missing_or_invalid_required_invoice_fields_rejected():
    """8. Missing or invalid required invoice fields rejected."""
    payload = _make_valid_invoice_payload()

    # Missing invoice_number
    p1 = payload.copy()
    del p1["invoice_number"]
    with pytest.raises(ValidationError):
        InvoiceResponse.model_validate(p1)

    # Missing customer_state_code
    p2 = payload.copy()
    del p2["customer_state_code"]
    with pytest.raises(ValidationError):
        InvoiceResponse.model_validate(p2)

    # Missing place_of_supply_state_code
    p3 = payload.copy()
    del p3["place_of_supply_state_code"]
    with pytest.raises(ValidationError):
        InvoiceResponse.model_validate(p3)

    # Missing subtotal
    p4 = payload.copy()
    del p4["subtotal"]
    with pytest.raises(ValidationError):
        InvoiceResponse.model_validate(p4)


def test_09_whitespace_only_void_reason_rejected():
    """9. Whitespace-only void reason rejected."""
    # Spaces only
    with pytest.raises(ValidationError) as exc_info:
        BillingRunVoidRequest(reason="   ")
    assert "at least 3 non-whitespace characters" in str(exc_info.value)

    # Tabs and newlines only
    with pytest.raises(ValidationError) as exc_info:
        BillingRunVoidRequest(reason="\t\n  \r ")
    assert "at least 3 non-whitespace characters" in str(exc_info.value)

    # Too short after stripping
    with pytest.raises(ValidationError) as exc_info:
        BillingRunVoidRequest(reason="  ab  ")
    assert "at least 3 non-whitespace characters" in str(exc_info.value)


def test_10_excessively_long_void_reason_rejected():
    """10. Excessively long void reason rejected."""
    # 501 characters -> rejected
    with pytest.raises(ValidationError) as exc_info:
        BillingRunVoidRequest(reason="A" * 501)
    assert "at most 500 characters" in str(exc_info.value)

    # 500 characters -> accepted
    valid_req = BillingRunVoidRequest(reason="A" * 500)
    assert len(valid_req.reason) == 500

    # Trims surrounding whitespace
    req_trimmed = BillingRunVoidRequest(reason="   Billing run calculated against incorrect tariff plan   ")
    assert req_trimmed.reason == "Billing run calculated against incorrect tariff plan"


def test_11_client_supplied_protected_fields_rejected():
    """11. Client-supplied protected fields rejected according to project policy."""
    # Caller supplying voided_by_user_id to BillingRunVoidRequest must be rejected
    with pytest.raises(ValidationError) as exc_info:
        BillingRunVoidRequest(
            reason="Incorrect rates applied",
            voided_by_user_id=uuid.uuid4(),
        )
    assert "Extra inputs are not permitted" in str(exc_info.value)

    # Caller supplying organization_id to BillingRunVoidRequest must be rejected
    with pytest.raises(ValidationError) as exc_info:
        BillingRunVoidRequest(
            reason="Incorrect rates applied",
            organization_id=uuid.uuid4(),
        )
    assert "Extra inputs are not permitted" in str(exc_info.value)

    # Caller supplying approved_by_user_id to BillingRunApproveRequest must be rejected
    with pytest.raises(ValidationError) as exc_info:
        BillingRunApproveRequest(approved_by_user_id=uuid.uuid4())
    assert "Extra inputs are not permitted" in str(exc_info.value)

    # Empty BillingRunApproveRequest validates cleanly
    approve_req = BillingRunApproveRequest()
    assert isinstance(approve_req, BillingRunApproveRequest)


def test_12_decimal_precision_preserved_without_float_conversion():
    """12. Decimal precision preserved without float conversion."""
    line_payload = _make_valid_invoice_line_payload(
        subtotal=Decimal("1234.56"),
        cgst_amount=Decimal("111.11"),
        sgst_amount=Decimal("111.11"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("222.22"),
        total_amount=Decimal("1456.78"),
    )
    line_payload["unit_rate"] = Decimal("12.3456")
    line_payload["quantity"] = Decimal("99.99")

    line = InvoiceLineResponse.model_validate(line_payload)

    assert isinstance(line.unit_rate, Decimal)
    assert str(line.unit_rate) == "12.3456"
    assert isinstance(line.quantity, Decimal)
    assert str(line.quantity) == "99.99"
    assert isinstance(line.subtotal, Decimal)
    assert str(line.subtotal) == "1234.56"
    assert isinstance(line.total_amount, Decimal)
    assert str(line.total_amount) == "1456.78"


def test_13_no_accidental_exposure_of_internal_fields():
    """13. No accidental exposure of internal fields."""
    forbidden_terms = ["password", "hash", "secret", "token", "bank_account", "ifsc"]

    for field_name in InvoiceResponse.model_fields.keys():
        for term in forbidden_terms:
            assert term not in field_name.lower(), f"Forbidden field '{field_name}' exposed in InvoiceResponse"

    for field_name in InvoiceLineResponse.model_fields.keys():
        for term in forbidden_terms:
            assert term not in field_name.lower(), f"Forbidden field '{field_name}' exposed in InvoiceLineResponse"

    for field_name in InvoiceSummaryResponse.model_fields.keys():
        for term in forbidden_terms:
            assert term not in field_name.lower(), f"Forbidden field '{field_name}' exposed in InvoiceSummaryResponse"

    for field_name in BillingRunVoidRequest.model_fields.keys():
        assert field_name not in ["organization_id", "voided_by_user_id", "voided_at"]


def test_14_existing_schema_imports_and_tests_compatibility():
    """14. Existing schema imports and existing schema tests remain compatible."""
    import app.schemas as schemas
    import app.schemas.billing as billing_schemas

    # Verify new and existing exports
    assert hasattr(schemas, "InvoiceResponse")
    assert hasattr(schemas, "InvoiceDetailResponse")
    assert hasattr(schemas, "InvoiceLineResponse")
    assert hasattr(schemas, "InvoiceSummaryResponse")
    assert hasattr(schemas, "InvoiceListResponse")
    assert hasattr(schemas, "BillingRunApproveRequest")
    assert hasattr(schemas, "BillingRunVoidRequest")
    assert hasattr(schemas, "BillingRunResponse")
    assert hasattr(schemas, "CustomerLedgerEntryResponse")

    # Verify BillingRunRead structured zero-balance audit validation
    run_payload = {
        "id": uuid.uuid4(),
        "organization_id": uuid.uuid4(),
        "customer_id": uuid.uuid4(),
        "run_number": "BR/2026-27/0001",
        "status": BillingRunStatus.FINALIZED,
        "calculation_version": 1,
        "period_start": date(2026, 4, 1),
        "period_end": date(2026, 4, 15),
        "subtotal": Decimal("0.00"),
        "tax_amount": Decimal("0.00"),
        "total_amount": Decimal("0.00"),
        "zero_balance_audit": "ZERO_BALANCE_FINALIZED",
        "created_at": datetime.now(timezone.utc),
        "updated_at": datetime.now(timezone.utc),
    }
    run = BillingRunRead.model_validate(run_payload)
    assert run.zero_balance_audit == "ZERO_BALANCE_FINALIZED"

    # Reject non-canonical zero balance audit
    run_payload_invalid = run_payload.copy()
    run_payload_invalid["zero_balance_audit"] = "ARBITRARY_AUDIT_STRING"
    with pytest.raises(ValidationError) as exc_info:
        BillingRunRead.model_validate(run_payload_invalid)
    assert "zero_balance_audit must be 'ZERO_BALANCE_FINALIZED'" in str(exc_info.value)

    # Verify CustomerLedgerEntryRead
    ledger_payload = {
        "id": uuid.uuid4(),
        "organization_id": uuid.uuid4(),
        "customer_id": uuid.uuid4(),
        "entry_date": date(2026, 4, 15),
        "entry_type": LedgerEntryType.DEBIT,
        "reference_type": LedgerReferenceType.INVOICE,
        "reference_id": uuid.uuid4(),
        "amount": Decimal("1180.00"),
        "running_balance": Decimal("5000.00"),
        "description": "Invoice INV/2026-27/0001 debited to customer account",
        "created_at": datetime.now(timezone.utc),
    }
    entry = CustomerLedgerEntryRead.model_validate(ledger_payload)
    assert entry.amount == Decimal("1180.00")
    assert entry.entry_type == LedgerEntryType.DEBIT


# ============================================================================
# Step 2.1: Check A — Decimal & Float Input Behavior Verification Tests
# ============================================================================

def test_15_check_a_decimal_input_accepted():
    """Check A: Decimal inputs accepted for all financial and quantity fields."""
    line_payload = _make_valid_invoice_line_payload(
        subtotal=Decimal("500.00"),
        cgst_amount=Decimal("45.00"),
        sgst_amount=Decimal("45.00"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("90.00"),
        total_amount=Decimal("590.00"),
    )
    line_payload["quantity"] = Decimal("50.00")
    line_payload["unit_rate"] = Decimal("10.0000")
    line = InvoiceLineResponse.model_validate(line_payload)

    assert isinstance(line.quantity, Decimal)
    assert isinstance(line.unit_rate, Decimal)
    assert isinstance(line.subtotal, Decimal)
    assert isinstance(line.total_amount, Decimal)

    inv_payload = _make_valid_invoice_payload(
        subtotal=Decimal("500.00"),
        cgst_amount=Decimal("45.00"),
        sgst_amount=Decimal("45.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("90.00"),
        total_amount=Decimal("590.00"),
        paid_amount=Decimal("0.00"),
        balance_due=Decimal("590.00"),
        lines=[line],
    )
    inv = InvoiceResponse.model_validate(inv_payload)
    assert isinstance(inv.subtotal, Decimal)
    assert isinstance(inv.total_amount, Decimal)
    assert isinstance(inv.balance_due, Decimal)


def test_16_check_a_python_float_input_rejected():
    """Check A: Python float inputs are strictly rejected to prevent binary floating-point inaccuracies."""
    # 1. Float quantity in InvoiceLineResponse
    p1 = _make_valid_invoice_line_payload()
    p1["quantity"] = 100.50  # float
    with pytest.raises(ValidationError) as exc_info:
        InvoiceLineResponse.model_validate(p1)
    assert "Float inputs are not permitted" in str(exc_info.value)

    # 2. Float unit_rate in InvoiceLineResponse
    p2 = _make_valid_invoice_line_payload()
    p2["unit_rate"] = 0.6667  # float
    with pytest.raises(ValidationError) as exc_info:
        InvoiceLineResponse.model_validate(p2)
    assert "Float inputs are not permitted" in str(exc_info.value)

    # 3. Float subtotal in InvoiceLineResponse
    p3 = _make_valid_invoice_line_payload()
    p3["subtotal"] = 1000.0  # float
    with pytest.raises(ValidationError) as exc_info:
        InvoiceLineResponse.model_validate(p3)
    assert "Float inputs are not permitted" in str(exc_info.value)

    # 4. Float subtotal in InvoiceResponse
    inv_p1 = _make_valid_invoice_payload()
    inv_p1["subtotal"] = 1000.0  # float
    with pytest.raises(ValidationError) as exc_info:
        InvoiceResponse.model_validate(inv_p1)
    assert "Float inputs are not permitted" in str(exc_info.value)

    # 5. Float paid_amount in InvoiceResponse
    inv_p2 = _make_valid_invoice_payload(status=InvoiceStatus.PARTIALLY_PAID)
    inv_p2["paid_amount"] = 500.0  # float
    inv_p2["balance_due"] = Decimal("680.00")
    with pytest.raises(ValidationError) as exc_info:
        InvoiceResponse.model_validate(inv_p2)
    assert "Float inputs are not permitted" in str(exc_info.value)

    # 6. Float amount in CustomerLedgerEntryRead
    ledger_p = {
        "id": uuid.uuid4(),
        "organization_id": uuid.uuid4(),
        "customer_id": uuid.uuid4(),
        "entry_date": date(2026, 4, 15),
        "entry_type": LedgerEntryType.DEBIT,
        "reference_type": LedgerReferenceType.INVOICE,
        "amount": 1180.0,  # float
        "running_balance": Decimal("5000.00"),
        "description": "Debit",
    }
    with pytest.raises(ValidationError) as exc_info:
        CustomerLedgerEntryRead.model_validate(ledger_p)
    assert "Float inputs are not permitted" in str(exc_info.value)


def test_17_check_a_json_numeric_string_representation_accepted():
    """Check A: Exact decimal string representations in JSON payloads are parsed to Decimal."""
    line_payload = _make_valid_invoice_line_payload()
    line_payload["quantity"] = "100.50"
    line_payload["unit_rate"] = "12.3456"
    line_payload["subtotal"] = "1000.00"
    line_payload["cgst_amount"] = "90.00"
    line_payload["sgst_amount"] = "90.00"
    line_payload["igst_amount"] = "0.00"
    line_payload["tax_amount"] = "180.00"
    line_payload["total_amount"] = "1180.00"

    line = InvoiceLineResponse.model_validate(line_payload)
    assert isinstance(line.quantity, Decimal)
    assert line.quantity == Decimal("100.50")
    assert isinstance(line.unit_rate, Decimal)
    assert line.unit_rate == Decimal("12.3456")

    inv_payload = _make_valid_invoice_payload()
    inv_payload["subtotal"] = "1000.00"
    inv_payload["cgst_amount"] = "90.00"
    inv_payload["sgst_amount"] = "90.00"
    inv_payload["igst_amount"] = "0.00"
    inv_payload["total_tax_amount"] = "180.00"
    inv_payload["total_amount"] = "1180.00"
    inv_payload["paid_amount"] = "0.00"
    inv_payload["balance_due"] = "1180.00"

    inv = InvoiceResponse.model_validate(inv_payload)
    assert isinstance(inv.subtotal, Decimal)
    assert inv.subtotal == Decimal("1000.00")
    assert isinstance(inv.total_amount, Decimal)
    assert inv.total_amount == Decimal("1180.00")


def test_18_check_a_precision_preservation_rates_and_monetary():
    """Check A: 4-decimal unit rates and 2-decimal monetary values preserve exact precision."""
    line_payload = _make_valid_invoice_line_payload(
        subtotal=Decimal("123.45"),
        cgst_amount=Decimal("11.11"),
        sgst_amount=Decimal("11.11"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("22.22"),
        total_amount=Decimal("145.67"),
    )
    line_payload["unit_rate"] = Decimal("0.0123")
    line_payload["quantity"] = Decimal("10036.58")

    line = InvoiceLineResponse.model_validate(line_payload)
    assert line.unit_rate == Decimal("0.0123")
    assert str(line.unit_rate) == "0.0123"
    assert line.quantity == Decimal("10036.58")
    assert str(line.quantity) == "10036.58"
    assert line.total_amount == Decimal("145.67")


def test_19_check_a_orm_model_decimal_serialization_compatible():
    """Check A: ORM model serialization via from_attributes=True retains Decimal values."""
    raw_dict = _make_valid_invoice_payload()
    raw_dict["lines"] = [_make_valid_invoice_line_payload()]
    model_obj = SimpleNamespace(**raw_dict)
    model_obj.lines = [SimpleNamespace(**raw_dict["lines"][0])]

    inv = InvoiceResponse.model_validate(model_obj)
    assert isinstance(inv.subtotal, Decimal)
    assert isinstance(inv.lines[0].unit_rate, Decimal)
    assert inv.lines[0].unit_rate == Decimal("0.6667")


# ============================================================================
# Step 2.1: Check B — Invoice Header & Line Tax Reconciliation Tests
# ============================================================================

def test_20_check_b_valid_multi_line_invoice_reconciliation():
    """Check B: Valid multi-line invoice reconciles all tax components and subtotals perfectly."""
    inv_id = uuid.uuid4()
    # Line 1: Storage
    line1 = _make_valid_invoice_line_payload(
        invoice_id=inv_id,
        line_number=1,
        subtotal=Decimal("500.00"),
        cgst_amount=Decimal("45.00"),
        sgst_amount=Decimal("45.00"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("90.00"),
        total_amount=Decimal("590.00"),
    )
    # Line 2: Handling
    line2 = _make_valid_invoice_line_payload(
        invoice_id=inv_id,
        line_number=2,
        subtotal=Decimal("300.00"),
        cgst_amount=Decimal("27.00"),
        sgst_amount=Decimal("27.00"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("54.00"),
        total_amount=Decimal("354.00"),
    )
    line2["charge_type"] = TariffChargeType.INWARD_HANDLING
    line2["description"] = "Inward labor handling"

    # Line 3: Weighbridge
    line3 = _make_valid_invoice_line_payload(
        invoice_id=inv_id,
        line_number=3,
        subtotal=Decimal("200.00"),
        cgst_amount=Decimal("18.00"),
        sgst_amount=Decimal("18.00"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("36.00"),
        total_amount=Decimal("236.00"),
    )
    line3["charge_type"] = TariffChargeType.WEIGHBRIDGE
    line3["description"] = "Weighbridge gross scale charge"

    # Header totals exact sum of lines:
    # subtotal = 500 + 300 + 200 = 1000.00
    # cgst = 45 + 27 + 18 = 90.00
    # sgst = 45 + 27 + 18 = 90.00
    # igst = 0.00
    # total_tax = 90 + 54 + 36 = 180.00
    # total_amount = 590 + 354 + 236 = 1180.00
    payload = _make_valid_invoice_payload(
        subtotal=Decimal("1000.00"),
        cgst_amount=Decimal("90.00"),
        sgst_amount=Decimal("90.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
        paid_amount=Decimal("0.00"),
        balance_due=Decimal("1180.00"),
        lines=[line1, line2, line3],
    )
    payload["id"] = inv_id

    invoice = InvoiceResponse.model_validate(payload)
    assert len(invoice.lines) == 3
    assert invoice.subtotal == Decimal("1000.00")
    assert invoice.cgst_amount == Decimal("90.00")
    assert invoice.sgst_amount == Decimal("90.00")
    assert invoice.igst_amount == Decimal("0.00")
    assert invoice.total_tax_amount == Decimal("180.00")
    assert invoice.total_amount == Decimal("1180.00")


def test_21_check_b_header_cgst_differs_from_lines_cgst_rejected():
    """Check B: Header CGST amount differing from the sum of line CGST amounts is rejected."""
    line = _make_valid_invoice_line_payload(
        subtotal=Decimal("1000.00"),
        cgst_amount=Decimal("90.00"),
        sgst_amount=Decimal("90.00"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
    )
    # Header has CGST 80.00 instead of 90.00
    payload = _make_valid_invoice_payload(
        subtotal=Decimal("1000.00"),
        cgst_amount=Decimal("80.00"),  # MISMATCH with line CGST (90.00)
        sgst_amount=Decimal("100.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
        balance_due=Decimal("1180.00"),
        lines=[line],
    )
    with pytest.raises(ValidationError) as exc_info:
        InvoiceResponse.model_validate(payload)
    assert "Invoice CGST amount (80.00) does not match sum of line CGST amounts (90.00)" in str(exc_info.value)


def test_22_check_b_header_sgst_differs_from_lines_sgst_rejected():
    """Check B: Header SGST amount differing from the sum of line SGST amounts is rejected."""
    line = _make_valid_invoice_line_payload(
        subtotal=Decimal("1000.00"),
        cgst_amount=Decimal("90.00"),
        sgst_amount=Decimal("90.00"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
    )
    # Header has SGST 80.00 instead of 90.00
    payload = _make_valid_invoice_payload(
        subtotal=Decimal("1000.00"),
        cgst_amount=Decimal("100.00"),
        sgst_amount=Decimal("80.00"),  # MISMATCH with line SGST (90.00)
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
        balance_due=Decimal("1180.00"),
        lines=[line],
    )
    with pytest.raises(ValidationError) as exc_info:
        InvoiceResponse.model_validate(payload)
    assert "Invoice SGST amount (80.00) does not match sum of line SGST amounts (90.00)" in str(exc_info.value)


def test_23_check_b_header_igst_differs_from_lines_igst_rejected():
    """Check B: Header IGST amount differing from the sum of line IGST amounts is rejected."""
    # Inter-state supply line
    line = _make_valid_invoice_line_payload(
        subtotal=Decimal("1000.00"),
        cgst_amount=Decimal("0.00"),
        sgst_amount=Decimal("0.00"),
        igst_amount=Decimal("180.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
    )
    line["cgst_rate"] = Decimal("0.00")
    line["sgst_rate"] = Decimal("0.00")
    line["igst_rate"] = Decimal("18.00")

    # Header has IGST 150.00 instead of 180.00
    payload = _make_valid_invoice_payload(
        subtotal=Decimal("1000.00"),
        cgst_amount=Decimal("15.00"),
        sgst_amount=Decimal("15.00"),
        igst_amount=Decimal("150.00"),  # MISMATCH with line IGST (180.00)
        total_tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
        balance_due=Decimal("1180.00"),
        lines=[line],
    )
    payload["is_inter_state"] = True
    payload["place_of_supply_state_code"] = "24"  # Gujarat vs Maharashtra (inter-state)

    with pytest.raises(ValidationError) as exc_info:
        InvoiceResponse.model_validate(payload)
    assert "Invoice IGST amount" in str(exc_info.value)
    assert "does not match sum of line IGST amounts" in str(exc_info.value)


def test_24_check_b_header_total_tax_differs_from_lines_tax_rejected():
    """Check B: Header total_tax_amount differing from the sum of line tax_amount is rejected."""
    line = _make_valid_invoice_line_payload(
        subtotal=Decimal("1000.00"),
        cgst_amount=Decimal("90.00"),
        sgst_amount=Decimal("90.00"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
    )
    # Header total tax is 190.00 while line tax is 180.00
    payload = _make_valid_invoice_payload(
        subtotal=Decimal("1000.00"),
        cgst_amount=Decimal("95.00"),
        sgst_amount=Decimal("95.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("190.00"),  # MISMATCH with line total tax (180.00)
        total_amount=Decimal("1190.00"),
        balance_due=Decimal("1190.00"),
        lines=[line],
    )
    with pytest.raises(ValidationError) as exc_info:
        InvoiceResponse.model_validate(payload)
    assert "Invoice total_tax_amount" in str(exc_info.value)
    assert "does not match sum of line tax amounts" in str(exc_info.value)


def test_25_check_b_header_total_differs_from_lines_total_rejected():
    """Check B: Header total_amount differing from the sum of line total_amount is rejected."""
    line = _make_valid_invoice_line_payload(
        subtotal=Decimal("1000.00"),
        cgst_amount=Decimal("90.00"),
        sgst_amount=Decimal("90.00"),
        igst_amount=Decimal("0.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
    )
    # Header subtotal is 1050.00 while line subtotal is 1000.00
    payload = _make_valid_invoice_payload(
        subtotal=Decimal("1050.00"),  # MISMATCH with line subtotal (1000.00)
        cgst_amount=Decimal("90.00"),
        sgst_amount=Decimal("90.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("180.00"),
        total_amount=Decimal("1230.00"),
        balance_due=Decimal("1230.00"),
        lines=[line],
    )
    with pytest.raises(ValidationError) as exc_info:
        InvoiceResponse.model_validate(payload)
    assert "Invoice subtotal (1050.00) does not match sum of line subtotals (1000.00)" in str(exc_info.value)


