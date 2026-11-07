import hashlib
import uuid
from datetime import datetime, timezone, date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Union
from fastapi import HTTPException, status
from sqlalchemy import select, and_, or_, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.billing import (
    BillableEvent,
    DailyStorageSnapshot,
    BillingRun,
    BillingChargeLine,
    CustomerLedgerEntry,
)
from app.models.commercial import (
    CustomerContract,
    CustomerTariffAssignment,
    TariffPlan,
    TariffRateItem,
)
from app.models.enums import (
    BillableEventType,
    BillableEventStatus,
    CapacityUnit,
    ContractStatus,
    GoodsReceiptStatus,
    DispatchStatus,
    RateUnit,
    TariffChargeType,
)
from app.models.goods_receipt import GoodsReceipt
from app.models.inventory import InventoryBatch
from app.models.outward import OutwardDispatch, OutwardDispatchReturn, GatePass


CAPACITY_TO_RATE_UNIT: Dict[CapacityUnit, RateUnit] = {
    CapacityUnit.BAGS: RateUnit.BAG,
    CapacityUnit.CRATES: RateUnit.CRATE,
    CapacityUnit.KG: RateUnit.KG,
    CapacityUnit.QUINTAL: RateUnit.QUINTAL,
    CapacityUnit.TONNE: RateUnit.TONNE,
}


def compute_event_idempotency_key(
    organization_id: uuid.UUID,
    event_type: str,
    source_entity_type: str,
    source_entity_id: uuid.UUID,
    source_line_id: Optional[uuid.UUID] = None,
    qualifier: Optional[str] = None,
) -> str:
    """
    Compute a deterministic SHA-256 idempotency key for a billable event.
    Guarantees that operational retries cannot produce duplicate commercial events.
    """
    raw_str = (
        f"{organization_id}:"
        f"{event_type}:"
        f"{source_entity_type}:"
        f"{source_entity_id}:"
        f"{source_line_id or ''}:"
        f"{qualifier or ''}"
    )
    return hashlib.sha256(raw_str.encode("utf-8")).hexdigest()


async def record_grn_approved_events(
    db: AsyncSession,
    receipt: GoodsReceipt,
    user_id: uuid.UUID,
) -> List[BillableEvent]:
    """
    Transactional event ingestion for an APPROVED Goods Receipt Note (GRN):
    - Generates one INWARD_HANDLING event per receipt line.
    - Generates one WEIGHBRIDGE_INWARD event if weighbridge slip is present.
    Executes within the parent GRN approval transaction.
    """
    events: List[BillableEvent] = []
    billing_date = receipt.received_at.date() if receipt.received_at else date.today()
    event_timestamp = receipt.received_at if receipt.received_at else datetime.now(timezone.utc)

    # 1. Inward handling event per receipt line
    for line in receipt.lines:
        idem_key = compute_event_idempotency_key(
            organization_id=receipt.organization_id,
            event_type=BillableEventType.INWARD_HANDLING.value,
            source_entity_type="GOODS_RECEIPT",
            source_entity_id=receipt.id,
            source_line_id=line.id,
        )

        # Check existing to prevent duplicate insert during retry
        existing = (await db.execute(
            select(BillableEvent).where(
                BillableEvent.organization_id == receipt.organization_id,
                BillableEvent.idempotency_key == idem_key,
            )
        )).scalar_one_or_none()

        if existing:
            events.append(existing)
            continue

        handling_event = BillableEvent(
            organization_id=receipt.organization_id,
            customer_id=receipt.customer_id,
            warehouse_id=receipt.warehouse_id,
            event_type=BillableEventType.INWARD_HANDLING,
            source_entity_type="GOODS_RECEIPT",
            source_entity_id=receipt.id,
            source_line_id=line.id,
            event_timestamp=event_timestamp,
            billing_date=billing_date,
            quantity=line.quantity,
            unit=line.unit.value,
            commodity=line.commodity,
            variety=line.variety,
            idempotency_key=idem_key,
            status=BillableEventStatus.PENDING,
            parent_event_id=None,
            metadata_json={
                "grn_number": receipt.grn_number,
                "vehicle_number": receipt.vehicle_number,
                "grade": line.grade,
                "storage_slot_id": str(line.storage_slot_id) if line.storage_slot_id else None,
            },
            created_by_user_id=user_id,
        )
        db.add(handling_event)
        events.append(handling_event)

    # 2. Inward weighbridge event if slip is present
    if receipt.weighbridge_slip_number:
        wb_key = compute_event_idempotency_key(
            organization_id=receipt.organization_id,
            event_type=BillableEventType.WEIGHBRIDGE_INWARD.value,
            source_entity_type="GOODS_RECEIPT",
            source_entity_id=receipt.id,
            source_line_id=None,
        )

        existing_wb = (await db.execute(
            select(BillableEvent).where(
                BillableEvent.organization_id == receipt.organization_id,
                BillableEvent.idempotency_key == wb_key,
            )
        )).scalar_one_or_none()

        if existing_wb:
            events.append(existing_wb)
        else:
            wb_event = BillableEvent(
                organization_id=receipt.organization_id,
                customer_id=receipt.customer_id,
                warehouse_id=receipt.warehouse_id,
                event_type=BillableEventType.WEIGHBRIDGE_INWARD,
                source_entity_type="GOODS_RECEIPT",
                source_entity_id=receipt.id,
                source_line_id=None,
                event_timestamp=event_timestamp,
                billing_date=billing_date,
                quantity=Decimal("1.00"),
                unit="VEHICLE",
                commodity=None,
                variety=None,
                idempotency_key=wb_key,
                status=BillableEventStatus.PENDING,
                parent_event_id=None,
                metadata_json={
                    "grn_number": receipt.grn_number,
                    "weighbridge_slip_number": receipt.weighbridge_slip_number,
                    "vehicle_number": receipt.vehicle_number,
                    "gross_weight": str(receipt.gross_weight),
                    "tare_weight": str(receipt.tare_weight),
                    "net_weight": str(receipt.net_weight),
                    "weight_unit": receipt.weight_unit,
                },
                created_by_user_id=user_id,
            )
            db.add(wb_event)
            events.append(wb_event)

    await db.flush()
    return events


async def record_dispatch_authorized_events(
    db: AsyncSession,
    dispatch: OutwardDispatch,
    user_id: uuid.UUID,
) -> List[BillableEvent]:
    """
    Transactional event ingestion for an AUTHORIZED Outward Dispatch:
    - Generates one OUTWARD_HANDLING event per dispatched line item.
    - Generates one WEIGHBRIDGE_OUTWARD event if weighbridge slip is present.
    Executes within the parent authorize_dispatch transaction.
    """
    events: List[BillableEvent] = []
    ts = dispatch.dispatched_at or datetime.now(timezone.utc)
    billing_date = ts.date()

    # 1. Outward handling event per item with dispatched quantity > 0
    for item in dispatch.items:
        if item.dispatched_quantity <= Decimal("0.00"):
            continue

        idem_key = compute_event_idempotency_key(
            organization_id=dispatch.organization_id,
            event_type=BillableEventType.OUTWARD_HANDLING.value,
            source_entity_type="OUTWARD_DISPATCH",
            source_entity_id=dispatch.id,
            source_line_id=item.id,
        )

        existing = (await db.execute(
            select(BillableEvent).where(
                BillableEvent.organization_id == dispatch.organization_id,
                BillableEvent.idempotency_key == idem_key,
            )
        )).scalar_one_or_none()

        if existing:
            events.append(existing)
            continue

        # Look up batch to capture commodity and variety if available
        batch = (await db.execute(
            select(InventoryBatch).where(
                InventoryBatch.organization_id == dispatch.organization_id,
                InventoryBatch.id == item.batch_id,
            )
        )).scalar_one_or_none()

        handling_event = BillableEvent(
            organization_id=dispatch.organization_id,
            customer_id=dispatch.customer_id,
            warehouse_id=dispatch.warehouse_id,
            event_type=BillableEventType.OUTWARD_HANDLING,
            source_entity_type="OUTWARD_DISPATCH",
            source_entity_id=dispatch.id,
            source_line_id=item.id,
            event_timestamp=ts,
            billing_date=billing_date,
            quantity=item.dispatched_quantity,
            unit=item.unit.value,
            commodity=batch.commodity if batch else None,
            variety=batch.variety if batch else None,
            idempotency_key=idem_key,
            status=BillableEventStatus.PENDING,
            parent_event_id=None,
            metadata_json={
                "dispatch_number": dispatch.dispatch_number,
                "vehicle_number": dispatch.vehicle_number,
                "batch_id": str(item.batch_id),
                "storage_slot_id": str(item.storage_slot_id),
            },
            created_by_user_id=user_id,
        )
        db.add(handling_event)
        events.append(handling_event)

    # 2. Outward weighbridge event if slip is present
    if dispatch.weighbridge_slip_number:
        wb_key = compute_event_idempotency_key(
            organization_id=dispatch.organization_id,
            event_type=BillableEventType.WEIGHBRIDGE_OUTWARD.value,
            source_entity_type="OUTWARD_DISPATCH",
            source_entity_id=dispatch.id,
            source_line_id=None,
        )

        existing_wb = (await db.execute(
            select(BillableEvent).where(
                BillableEvent.organization_id == dispatch.organization_id,
                BillableEvent.idempotency_key == wb_key,
            )
        )).scalar_one_or_none()

        if existing_wb:
            events.append(existing_wb)
        else:
            wb_event = BillableEvent(
                organization_id=dispatch.organization_id,
                customer_id=dispatch.customer_id,
                warehouse_id=dispatch.warehouse_id,
                event_type=BillableEventType.WEIGHBRIDGE_OUTWARD,
                source_entity_type="OUTWARD_DISPATCH",
                source_entity_id=dispatch.id,
                source_line_id=None,
                event_timestamp=ts,
                billing_date=billing_date,
                quantity=Decimal("1.00"),
                unit="VEHICLE",
                commodity=None,
                variety=None,
                idempotency_key=wb_key,
                status=BillableEventStatus.PENDING,
                parent_event_id=None,
                metadata_json={
                    "dispatch_number": dispatch.dispatch_number,
                    "weighbridge_slip_number": dispatch.weighbridge_slip_number,
                    "vehicle_number": dispatch.vehicle_number,
                    "gross_weight": str(dispatch.gross_weight) if dispatch.gross_weight else None,
                    "tare_weight": str(dispatch.tare_weight) if dispatch.tare_weight else None,
                    "net_weight": str(dispatch.net_weight) if dispatch.net_weight else None,
                    "weight_unit": dispatch.weight_unit,
                },
                created_by_user_id=user_id,
            )
            db.add(wb_event)
            events.append(wb_event)

    await db.flush()
    return events


async def resolve_applicable_restocking_fee_rate(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    warehouse_id: Optional[uuid.UUID],
    commodity: Optional[str],
    as_of_date: date,
    return_unit: Optional[Union[CapacityUnit, str]] = None,
) -> Optional[TariffRateItem]:
    """
    Resolve whether a RESTOCKING_FEE rate item applies to this customer/warehouse/commodity
    as of the given date, following standard commercial precedence:
    1. Active CustomerContract matching warehouse and commodity (with date validity).
    2. Active CustomerTariffAssignment matching warehouse and commodity (with date validity).
    3. Organization Default TariffPlan (with date validity).
    Once a TariffPlan is identified, query for active TariffRateItem(s) with
    charge_type = RESTOCKING_FEE effective on as_of_date that match the return_unit or are FIXED.

    Precedence and Ambiguity Rules:
    - Never fall back to lower precedence tiers (e.g. default plan) if a higher tier (contract/assignment)
      was identified, even if the higher tier has no compatible rate.
    - If return_unit is provided, only rate items with compatible units (e.g. BAGS -> BAG, or FIXED)
      are considered.
    - If commodity is provided, commodity-specific rates take precedence over plan-level global rates.
    - If multiple compatible rate items remain on the resolved plan (e.g. both BAG and FIXED, or multiple
      active rates for the same unit), raise HTTP 409 Conflict (no arbitrary limit(1)).
    - If no compatible rate item is found, returns None (no fee applied).
    """
    resolved_plan_id: Optional[uuid.UUID] = None

    # 1. CustomerContract (status=ACTIVE, date validity)
    contract_filters = [
        CustomerContract.organization_id == org_id,
        CustomerContract.customer_id == customer_id,
        CustomerContract.status == ContractStatus.ACTIVE,
        CustomerContract.start_date <= as_of_date,
        or_(
            CustomerContract.end_date.is_(None),
            CustomerContract.end_date >= as_of_date,
        ),
    ]
    if warehouse_id is not None:
        contract_filters.append(
            or_(CustomerContract.warehouse_id.is_(None), CustomerContract.warehouse_id == warehouse_id)
        )
    if commodity:
        contract_filters.append(
            or_(CustomerContract.commodity.is_(None), CustomerContract.commodity == commodity)
        )

    contract_stmt = (
        select(CustomerContract)
        .where(and_(*contract_filters))
        .order_by(
            CustomerContract.warehouse_id.is_not(None).desc(),
            CustomerContract.commodity.is_not(None).desc(),
            CustomerContract.created_at.desc(),
        )
        .limit(1)
    )
    contract = (await db.execute(contract_stmt)).scalar_one_or_none()
    if contract:
        resolved_plan_id = contract.tariff_plan_id

    # 2. CustomerTariffAssignment (if no contract resolved)
    if not resolved_plan_id:
        assignment_filters = [
            CustomerTariffAssignment.organization_id == org_id,
            CustomerTariffAssignment.customer_id == customer_id,
            CustomerTariffAssignment.is_active.is_(True),
            CustomerTariffAssignment.effective_from <= as_of_date,
            or_(
                CustomerTariffAssignment.effective_to.is_(None),
                CustomerTariffAssignment.effective_to >= as_of_date,
            ),
        ]
        if warehouse_id is not None:
            assignment_filters.append(
                or_(CustomerTariffAssignment.warehouse_id.is_(None), CustomerTariffAssignment.warehouse_id == warehouse_id)
            )
        if commodity:
            assignment_filters.append(
                or_(CustomerTariffAssignment.commodity.is_(None), CustomerTariffAssignment.commodity == commodity)
            )

        assignment_stmt = (
            select(CustomerTariffAssignment)
            .where(and_(*assignment_filters))
            .order_by(
                CustomerTariffAssignment.warehouse_id.is_not(None).desc(),
                CustomerTariffAssignment.commodity.is_not(None).desc(),
                CustomerTariffAssignment.effective_from.desc(),
            )
            .limit(1)
        )
        assignment = (await db.execute(assignment_stmt)).scalar_one_or_none()
        if assignment:
            resolved_plan_id = assignment.tariff_plan_id

    # 3. Default TariffPlan (if neither contract nor assignment resolved)
    if not resolved_plan_id:
        plan_filters = [
            TariffPlan.organization_id == org_id,
            TariffPlan.is_default.is_(True),
            TariffPlan.is_active.is_(True),
            TariffPlan.effective_from <= as_of_date,
            or_(
                TariffPlan.effective_to.is_(None),
                TariffPlan.effective_to >= as_of_date,
            ),
        ]
        if warehouse_id is not None:
            plan_filters.append(
                or_(TariffPlan.warehouse_id.is_(None), TariffPlan.warehouse_id == warehouse_id)
            )
        if commodity:
            plan_filters.append(
                or_(TariffPlan.commodity.is_(None), TariffPlan.commodity == commodity)
            )

        plan_stmt = (
            select(TariffPlan)
            .where(and_(*plan_filters))
            .order_by(
                TariffPlan.warehouse_id.is_not(None).desc(),
                TariffPlan.commodity.is_not(None).desc(),
                TariffPlan.created_at.desc(),
            )
            .limit(1)
        )
        plan = (await db.execute(plan_stmt)).scalar_one_or_none()
        if plan:
            resolved_plan_id = plan.id

    if not resolved_plan_id:
        return None

    # 4. Find TariffRateItem with charge_type=RESTOCKING_FEE on the resolved plan
    rate_filters = [
        TariffRateItem.organization_id == org_id,
        TariffRateItem.tariff_plan_id == resolved_plan_id,
        TariffRateItem.charge_type == TariffChargeType.RESTOCKING_FEE,
        TariffRateItem.is_active.is_(True),
        TariffRateItem.effective_from <= as_of_date,
        or_(
            TariffRateItem.effective_to.is_(None),
            TariffRateItem.effective_to >= as_of_date,
        ),
    ]
    if commodity:
        rate_filters.append(
            or_(TariffRateItem.commodity.is_(None), TariffRateItem.commodity == commodity)
        )

    # Unit compatibility filtering
    if return_unit is not None:
        target_cap_unit: Optional[CapacityUnit] = None
        if isinstance(return_unit, CapacityUnit):
            target_cap_unit = return_unit
        elif isinstance(return_unit, str):
            try:
                target_cap_unit = CapacityUnit(return_unit)
            except ValueError:
                pass

        compatible_rate_units: List[RateUnit] = [RateUnit.FIXED]
        if target_cap_unit and target_cap_unit in CAPACITY_TO_RATE_UNIT:
            compatible_rate_units.append(CAPACITY_TO_RATE_UNIT[target_cap_unit])

        rate_filters.append(TariffRateItem.rate_unit.in_(compatible_rate_units))

    rate_stmt = (
        select(TariffRateItem)
        .where(and_(*rate_filters))
        .order_by(
            TariffRateItem.commodity.is_not(None).desc(),
            TariffRateItem.effective_from.desc(),
        )
    )
    rates = list((await db.execute(rate_stmt)).scalars().all())

    if not rates:
        return None

    # Specificity: prefer commodity-specific rate item over generic
    if commodity:
        commodity_specific = [r for r in rates if r.commodity == commodity]
        if commodity_specific:
            rates = commodity_specific

    if len(rates) == 1:
        return rates[0]

    # Ambiguity check: multiple compatible rates remain on the resolved plan
    unit_str = getattr(return_unit, "value", str(return_unit)) if return_unit is not None else "ANY"
    rate_summaries = ", ".join(f"[{r.rate_unit.value}: {r.rate_amount}]" for r in rates)
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            f"Ambiguous restocking fee tariff configuration: multiple compatible rate items "
            f"({rate_summaries}) found on plan {resolved_plan_id} for return unit '{unit_str}'."
        ),
    )


async def record_dispatch_return_events(
    db: AsyncSession,
    dispatch_return: OutwardDispatchReturn,
    customer_id: uuid.UUID,
    warehouse_id: Optional[uuid.UUID],
    user_id: uuid.UUID,
) -> List[BillableEvent]:
    """
    Transactional event ingestion for an Outward Dispatch Return (return_to_stock):
    - Locates the original OUTWARD_HANDLING event.
    - Requires original event exists; raises HTTP 409 if missing (prevents phantom reversals).
    - Validates customer and unit match between return and original event.
    - Validates cumulative reversals do not exceed original event quantity.
    - Generates a HANDLING_REVERSAL event with negative quantity referencing original event.
    - Conditionally generates a RESTOCKING_FEE event ONLY when an applicable rate item exists (BD-5).
    Executes within the parent return_to_stock transaction.
    """
    events: List[BillableEvent] = []
    ts = dispatch_return.created_at or datetime.now(timezone.utc)
    billing_date = ts.date()

    # 1. Locate the original outward handling event
    orig_query = select(BillableEvent).where(
        BillableEvent.organization_id == dispatch_return.organization_id,
        BillableEvent.source_entity_type == "OUTWARD_DISPATCH",
        BillableEvent.source_entity_id == dispatch_return.dispatch_id,
        BillableEvent.source_line_id == dispatch_return.dispatch_item_id,
        BillableEvent.event_type == BillableEventType.OUTWARD_HANDLING,
    )
    orig_event = (await db.execute(orig_query)).scalar_one_or_none()

    if not orig_event:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot reverse outward handling: original billable event not found "
                f"for dispatch {dispatch_return.dispatch_id} item {dispatch_return.dispatch_item_id}."
            ),
        )

    # 2. Validate customer and unit match
    if orig_event.customer_id != customer_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Return customer does not match original event customer.",
        )
    if orig_event.unit != dispatch_return.unit.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Return unit does not match original event unit.",
        )

    # 3. Check existing reversals for this parent event
    existing_revs_query = select(BillableEvent).where(
        BillableEvent.organization_id == dispatch_return.organization_id,
        BillableEvent.parent_event_id == orig_event.id,
        BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
    )
    existing_reversals = list((await db.execute(existing_revs_query)).scalars().all())

    rev_key = compute_event_idempotency_key(
        organization_id=dispatch_return.organization_id,
        event_type=BillableEventType.HANDLING_REVERSAL.value,
        source_entity_type="OUTWARD_DISPATCH_RETURN",
        source_entity_id=dispatch_return.id,
        source_line_id=dispatch_return.dispatch_item_id,
    )

    existing_rev = next((r for r in existing_reversals if r.idempotency_key == rev_key), None)
    if existing_rev:
        events.append(existing_rev)
    else:
        # Calculate cumulative already reversed quantity excluding this return
        already_reversed = sum(abs(r.quantity) for r in existing_reversals)
        remaining_reversible = orig_event.quantity - already_reversed

        if dispatch_return.returned_quantity > remaining_reversible:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Return quantity {dispatch_return.returned_quantity} exceeds "
                    f"remaining reversible quantity {remaining_reversible}."
                ),
            )

        reversal_event = BillableEvent(
            organization_id=dispatch_return.organization_id,
            customer_id=customer_id,
            warehouse_id=warehouse_id,
            event_type=BillableEventType.HANDLING_REVERSAL,
            source_entity_type="OUTWARD_DISPATCH_RETURN",
            source_entity_id=dispatch_return.id,
            source_line_id=dispatch_return.dispatch_item_id,
            event_timestamp=ts,
            billing_date=billing_date,
            quantity=Decimal("-1.00") * dispatch_return.returned_quantity,
            unit=dispatch_return.unit.value,
            commodity=orig_event.commodity,
            variety=orig_event.variety,
            idempotency_key=rev_key,
            status=BillableEventStatus.PENDING,
            parent_event_id=orig_event.id,
            metadata_json={
                "return_number": dispatch_return.return_number,
                "condition": dispatch_return.condition.value,
                "reason": dispatch_return.reason,
                "original_event_id": str(orig_event.id),
                "receiving_batch_id": str(dispatch_return.receiving_batch_id),
            },
            created_by_user_id=user_id,
        )
        db.add(reversal_event)
        events.append(reversal_event)

    # 4. Conditionally create Restocking Fee event only if configured (BD-5)
    restocking_rate = await resolve_applicable_restocking_fee_rate(
        db=db,
        org_id=dispatch_return.organization_id,
        customer_id=customer_id,
        warehouse_id=warehouse_id,
        commodity=orig_event.commodity,
        as_of_date=billing_date,
        return_unit=dispatch_return.unit,
    )

    if restocking_rate:
        restock_key = compute_event_idempotency_key(
            organization_id=dispatch_return.organization_id,
            event_type=BillableEventType.RESTOCKING_FEE.value,
            source_entity_type="OUTWARD_DISPATCH_RETURN",
            source_entity_id=dispatch_return.id,
            source_line_id=dispatch_return.dispatch_item_id,
        )

        existing_restock = (await db.execute(
            select(BillableEvent).where(
                BillableEvent.organization_id == dispatch_return.organization_id,
                BillableEvent.idempotency_key == restock_key,
            )
        )).scalar_one_or_none()

        if existing_restock:
            events.append(existing_restock)
        else:
            if restocking_rate.rate_unit == RateUnit.FIXED:
                fee_quantity = Decimal("1.00")
                fee_unit = "OPERATION"
                quantity_basis = "FIXED_PER_OPERATION"
            else:
                fee_quantity = dispatch_return.returned_quantity
                fee_unit = dispatch_return.unit.value
                quantity_basis = "PER_RETURNED_UNIT"

            restock_event = BillableEvent(
                organization_id=dispatch_return.organization_id,
                customer_id=customer_id,
                warehouse_id=warehouse_id,
                event_type=BillableEventType.RESTOCKING_FEE,
                source_entity_type="OUTWARD_DISPATCH_RETURN",
                source_entity_id=dispatch_return.id,
                source_line_id=dispatch_return.dispatch_item_id,
                event_timestamp=ts,
                billing_date=billing_date,
                quantity=fee_quantity,
                unit=fee_unit,
                commodity=orig_event.commodity,
                variety=orig_event.variety,
                idempotency_key=restock_key,
                status=BillableEventStatus.PENDING,
                parent_event_id=orig_event.id,
                metadata_json={
                    "return_number": dispatch_return.return_number,
                    "condition": dispatch_return.condition.value,
                    "reason": dispatch_return.reason,
                    "tariff_plan_id": str(restocking_rate.tariff_plan_id),
                    "tariff_rate_item_id": str(restocking_rate.id),
                    "rate_amount": str(restocking_rate.rate_amount),
                    "rate_unit": restocking_rate.rate_unit.value,
                    "quantity_basis": quantity_basis,
                },
                created_by_user_id=user_id,
            )
            db.add(restock_event)
            events.append(restock_event)

    await db.flush()
    return events


async def record_gate_pass_cancelled_events(
    db: AsyncSession,
    gate_pass: GatePass,
    user_id: uuid.UUID,
) -> List[BillableEvent]:
    """
    Transactional event ingestion for a CANCELLED Gate Pass:
    - Locates all OUTWARD_HANDLING events for the associated dispatch.
    - Raises HTTP 409 if no outward handling events exist.
    - Generates compensating HANDLING_REVERSAL events for any unreturned quantity.
    - Does NOT reverse WEIGHBRIDGE_OUTWARD (weighing was an executed operational fact).
    Executes within the parent cancel_gate_pass transaction.
    """
    events: List[BillableEvent] = []
    ts = datetime.now(timezone.utc)
    billing_date = ts.date()

    # Find outward handling events for this dispatch
    outward_events_query = select(BillableEvent).where(
        BillableEvent.organization_id == gate_pass.organization_id,
        BillableEvent.source_entity_type == "OUTWARD_DISPATCH",
        BillableEvent.source_entity_id == gate_pass.dispatch_id,
        BillableEvent.event_type == BillableEventType.OUTWARD_HANDLING,
    )
    outward_events = list((await db.execute(outward_events_query)).scalars().all())

    if not outward_events:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot reverse outward handling: no outward handling events found "
                f"for dispatch {gate_pass.dispatch_id}."
            ),
        )

    for orig_event in outward_events:
        cancel_key = compute_event_idempotency_key(
            organization_id=gate_pass.organization_id,
            event_type=BillableEventType.HANDLING_REVERSAL.value,
            source_entity_type="GATE_PASS",
            source_entity_id=gate_pass.id,
            source_line_id=orig_event.source_line_id,
            qualifier="CANCEL",
        )

        existing_cancel = (await db.execute(
            select(BillableEvent).where(
                BillableEvent.organization_id == gate_pass.organization_id,
                BillableEvent.idempotency_key == cancel_key,
            )
        )).scalar_one_or_none()

        if existing_cancel:
            events.append(existing_cancel)
            continue

        # Check existing reversals (e.g. from prior partial returns to stock)
        existing_revs_query = select(BillableEvent).where(
            BillableEvent.organization_id == gate_pass.organization_id,
            BillableEvent.parent_event_id == orig_event.id,
            BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
        )
        existing_revs = list((await db.execute(existing_revs_query)).scalars().all())
        already_reversed = sum(abs(r.quantity) for r in existing_revs)
        remaining = orig_event.quantity - already_reversed

        if remaining > Decimal("0.00"):
            reversal = BillableEvent(
                organization_id=gate_pass.organization_id,
                customer_id=orig_event.customer_id,
                warehouse_id=gate_pass.warehouse_id,
                event_type=BillableEventType.HANDLING_REVERSAL,
                source_entity_type="GATE_PASS",
                source_entity_id=gate_pass.id,
                source_line_id=orig_event.source_line_id,
                event_timestamp=ts,
                billing_date=billing_date,
                quantity=Decimal("-1.00") * remaining,
                unit=orig_event.unit,
                commodity=orig_event.commodity,
                variety=orig_event.variety,
                idempotency_key=cancel_key,
                status=BillableEventStatus.PENDING,
                parent_event_id=orig_event.id,
                metadata_json={
                    "gate_pass_number": gate_pass.gate_pass_number,
                    "cancellation_reason": gate_pass.cancellation_reason,
                    "original_event_id": str(orig_event.id),
                    "reversed_remaining_quantity": str(remaining),
                    "already_reversed_quantity": str(already_reversed),
                },
                created_by_user_id=user_id,
            )
            db.add(reversal)
            events.append(reversal)

    await db.flush()
    return events

    await db.flush()
    return events


async def list_billable_events(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: Optional[uuid.UUID] = None,
    event_type: Optional[BillableEventType] = None,
    status: Optional[BillableEventStatus] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    skip: int = 0,
    limit: int = 50,
) -> Dict[str, Any]:
    """
    Query billable events within an organization with optional filtering.
    """
    filters = [BillableEvent.organization_id == org_id]
    if customer_id:
        filters.append(BillableEvent.customer_id == customer_id)
    if event_type:
        filters.append(BillableEvent.event_type == event_type)
    if status:
        filters.append(BillableEvent.status == status)
    if start_date:
        filters.append(BillableEvent.billing_date >= start_date)
    if end_date:
        filters.append(BillableEvent.billing_date <= end_date)

    count_query = select(func.count(BillableEvent.id)).where(and_(*filters))
    total = (await db.execute(count_query)).scalar_one()

    query = (
        select(BillableEvent)
        .where(and_(*filters))
        .order_by(BillableEvent.billing_date.desc(), BillableEvent.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    items = list((await db.execute(query)).scalars().all())

    return {"items": items, "total": total}


async def get_billable_event(
    db: AsyncSession,
    org_id: uuid.UUID,
    event_id: uuid.UUID,
) -> BillableEvent:
    """
    Fetch a single billable event with strict tenant scoping.
    """
    query = select(BillableEvent).where(
        BillableEvent.organization_id == org_id,
        BillableEvent.id == event_id,
    )
    event = (await db.execute(query)).scalar_one_or_none()
    if not event:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Billable event not found.",
        )
    return event
