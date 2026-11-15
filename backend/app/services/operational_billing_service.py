import calendar
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional
from fastapi import HTTPException, status
from sqlalchemy import select, and_, or_, func, delete, update, not_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.billing import (
    BillableEvent,
    BillingChargeLine,
    BillingRun,
)
from app.models.commercial import TariffRateItem
from app.models.customer import Customer
from app.models.enums import (
    BillableEventType,
    BillableEventStatus,
    BillingFrequency,
    BillingRunStatus,
    ChargeLineStatus,
    RateUnit,
    TariffChargeType,
    TaxCategory,
)
from app.services.storage_billing_service import storage_billing_service
from app.services.tariff_resolution_service import (
    resolve_customer_tariff,
    ResolvedTariffRate,
)


EVENT_TYPE_TO_CHARGE_TYPE: Dict[BillableEventType, TariffChargeType] = {
    BillableEventType.INWARD_HANDLING: TariffChargeType.INWARD_HANDLING,
    BillableEventType.OUTWARD_HANDLING: TariffChargeType.OUTWARD_HANDLING,
    BillableEventType.WEIGHBRIDGE_INWARD: TariffChargeType.WEIGHBRIDGE,
    BillableEventType.WEIGHBRIDGE_OUTWARD: TariffChargeType.WEIGHBRIDGE,
    BillableEventType.RESTOCKING_FEE: TariffChargeType.RESTOCKING_FEE,
    BillableEventType.OTHER: TariffChargeType.OTHER,
}


class OperationalBillingService:
    """
    Operational & Event Billing Calculation Engine.
    Transforms raw immutable operational events (BillableEvent) into itemized,
    auditable, and immutable financial charge lines (BillingChargeLine).
    
    Guarantees:
    - Customer mutex row lock acquisition before all entity locks / mutations
    - Deterministic event selection ordered by billing_date ASC, created_at ASC, id ASC
    - Exact historical rate and tax inheritance for HANDLING_REVERSAL events
    - Full reversal mathematical symmetry (reversal subtotal/tax/total exactly negate parent)
    - Rejection of reversals where parent was never billed (zero fabricated credit)
    - Partial reversals bound to eligible remaining quantity
    - Idempotent DRAFT recalculation (resets CALCULATED events back to PENDING)
    - Zero interference with daily storage charge lines or shortfall lines
    - Immutability of APPROVED and FINALIZED billing runs
    """

    async def acquire_customer_mutex(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: uuid.UUID,
    ) -> uuid.UUID:
        """
        Acquire canonical row-level mutex on Customer to serialize billing operations.
        Follows canonical lock ordering: Customer -> BillingRun -> BillableEvent -> BillingChargeLine.
        """
        stmt = (
            select(Customer.id)
            .where(
                Customer.organization_id == org_id,
                Customer.id == customer_id,
            )
            .with_for_update()
        )
        locked_id = (await db.execute(stmt)).scalar_one_or_none()
        if not locked_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Customer {customer_id} not found in this organization.",
            )
        return locked_id

    async def purge_and_reset_draft_operational_lines(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        billing_run_id: uuid.UUID,
    ) -> int:
        """
        Safely purges existing operational charge lines for a DRAFT billing run
        and resets their associated BillableEvents back to PENDING.
        Daily storage lines (billable_event_id IS NULL) and shortfall lines are untouched.
        """
        stmt_lines = select(BillingChargeLine.billable_event_id).where(
            BillingChargeLine.organization_id == org_id,
            BillingChargeLine.billing_run_id == billing_run_id,
            BillingChargeLine.billable_event_id.is_not(None),
        )
        event_ids = [eid for eid in (await db.execute(stmt_lines)).scalars().all() if eid is not None]

        if event_ids:
            stmt_reset = (
                update(BillableEvent)
                .where(
                    BillableEvent.organization_id == org_id,
                    BillableEvent.id.in_(event_ids),
                    BillableEvent.status == BillableEventStatus.CALCULATED,
                )
                .values(status=BillableEventStatus.PENDING)
            )
            await db.execute(stmt_reset)

        stmt_del = delete(BillingChargeLine).where(
            BillingChargeLine.organization_id == org_id,
            BillingChargeLine.billing_run_id == billing_run_id,
            BillingChargeLine.billable_event_id.is_not(None),
        )
        del_res = await db.execute(stmt_del)
        return del_res.rowcount

    async def update_billing_run_totals(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        billing_run: BillingRun,
    ) -> None:
        """
        Recompute and update BillingRun totals from all non-cancelled charge lines.
        """
        stmt_totals = select(
            func.coalesce(func.sum(BillingChargeLine.subtotal), Decimal("0.00")),
            func.coalesce(func.sum(BillingChargeLine.tax_amount), Decimal("0.00")),
            func.coalesce(func.sum(BillingChargeLine.total_amount), Decimal("0.00")),
        ).where(
            BillingChargeLine.organization_id == org_id,
            BillingChargeLine.billing_run_id == billing_run.id,
            BillingChargeLine.status != ChargeLineStatus.CANCELLED,
        )
        subtotal, tax, total = (await db.execute(stmt_totals)).one()
        billing_run.subtotal = subtotal
        billing_run.tax_amount = tax
        billing_run.total_amount = total
        billing_run.calculated_at = datetime.now(timezone.utc)
        await db.flush()

    async def calculate_operational_charges(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: uuid.UUID,
        billing_run_id: uuid.UUID,
        warehouse_id: Optional[uuid.UUID] = None,
        event_types: Optional[List[BillableEventType]] = None,
    ) -> List[BillingChargeLine]:
        """
        Calculate operational charge lines for candidate BillableEvent records.
        """
        # 1. Acquire canonical customer mutex
        await self.acquire_customer_mutex(db, org_id, customer_id)

        # 2. Validate BillingRun status and customer ownership
        stmt_run = select(BillingRun).where(
            BillingRun.organization_id == org_id,
            BillingRun.id == billing_run_id,
        )
        billing_run = (await db.execute(stmt_run)).scalar_one_or_none()
        if not billing_run:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Billing run {billing_run_id} not found in this organization.",
            )
        if billing_run.status != BillingRunStatus.DRAFT:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Cannot calculate operational charges for billing run {billing_run_id} "
                    f"in {billing_run.status.value} status; only DRAFT runs may be calculated."
                ),
            )
        if billing_run.customer_id != customer_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"BILLING_RUN_CUSTOMER_MISMATCH: Billing run customer {billing_run.customer_id} "
                    f"does not match target customer {customer_id}."
                ),
            )

        # 3. Idempotently purge existing DRAFT operational lines and reset events
        await self.purge_and_reset_draft_operational_lines(db, org_id, billing_run_id)

        # 4. Query eligible PENDING BillableEvents within period
        stmt_events = (
            select(BillableEvent)
            .where(
                BillableEvent.organization_id == org_id,
                BillableEvent.customer_id == customer_id,
                BillableEvent.status == BillableEventStatus.PENDING,
                BillableEvent.billing_date >= billing_run.period_start,
                BillableEvent.billing_date <= billing_run.period_end,
                BillableEvent.event_type.notin_([
                    BillableEventType.STORAGE_CLOSING_BALANCE,
                    BillableEventType.RESERVATION_HOLD,
                ]),
            )
            .order_by(
                BillableEvent.billing_date.asc(),
                BillableEvent.created_at.asc(),
                BillableEvent.id.asc(),
            )
            .with_for_update()
        )
        if warehouse_id is not None:
            stmt_events = stmt_events.where(
                or_(
                    BillableEvent.warehouse_id == warehouse_id,
                    BillableEvent.warehouse_id.is_(None),
                )
            )
        if event_types:
            stmt_events = stmt_events.where(BillableEvent.event_type.in_(event_types))

        candidate_events = list((await db.execute(stmt_events)).scalars().all())
        if not candidate_events:
            await self.update_billing_run_totals(db, org_id, billing_run)
            return []

        # Order events: standard events first, then reversals
        standard_events = [e for e in candidate_events if e.event_type != BillableEventType.HANDLING_REVERSAL]
        reversal_events = [e for e in candidate_events if e.event_type == BillableEventType.HANDLING_REVERSAL]

        created_charge_lines: List[BillingChargeLine] = []

        # 5. Process standard operational events
        for event in standard_events:
            line = await self._calculate_standard_event(db, org_id, customer_id, billing_run, event)
            if line:
                db.add(line)
                created_charge_lines.append(line)
                event.status = BillableEventStatus.CALCULATED

        # Flush to make standard charge lines visible for reversals in the same run
        await db.flush()

        # 6. Process reversal events
        for rev_event in reversal_events:
            rev_line = await self._calculate_reversal_event(db, org_id, customer_id, billing_run, rev_event)
            if rev_line:
                db.add(rev_line)
                created_charge_lines.append(rev_line)
                rev_event.status = BillableEventStatus.CALCULATED
                await db.flush()

        # 7. Update BillingRun totals
        await self.update_billing_run_totals(db, org_id, billing_run)

        return created_charge_lines

    async def _calculate_standard_event(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: uuid.UUID,
        billing_run: BillingRun,
        event: BillableEvent,
    ) -> BillingChargeLine:
        """
        Calculate a single standard operational event.
        """
        if event.event_type not in EVENT_TYPE_TO_CHARGE_TYPE:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unsupported operational billable event type '{event.event_type.value}'.",
            )

        charge_type = EVENT_TYPE_TO_CHARGE_TYPE[event.event_type]

        # For weighbridge events, verify 1.00 vehicle operation
        requested_unit = event.unit
        if event.event_type in (BillableEventType.WEIGHBRIDGE_INWARD, BillableEventType.WEIGHBRIDGE_OUTWARD):
            requested_unit = "VEHICLE"

        rate: ResolvedTariffRate = await resolve_customer_tariff(
            db=db,
            org_id=org_id,
            customer_id=customer_id,
            service_date=event.billing_date,
            charge_type=charge_type,
            requested_unit=requested_unit,
            warehouse_id=event.warehouse_id,
            commodity=event.commodity,
            contract_id=billing_run.contract_id,
        )

        # Quantity and subtotal evaluation
        if rate.rate_unit == RateUnit.FIXED:
            # Fixed rate per operation: flat charge, not multiplied by physical quantity
            billed_quantity = Decimal("1.00")
            subtotal = rate.rate_amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        else:
            billed_quantity = event.quantity
            subtotal = (event.quantity * rate.rate_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        # Minimum charge amount enforcement
        if rate.min_charge_amount is not None and subtotal < rate.min_charge_amount:
            subtotal = rate.min_charge_amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        # GST calculation
        tax_rate_val = rate.tax_rate or Decimal("0.00")
        if rate.tax_category == TaxCategory.TAXABLE and tax_rate_val > Decimal("0.00"):
            tax_amount = (subtotal * (tax_rate_val / Decimal("100.00"))).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        else:
            tax_amount = Decimal("0.00")

        total_amount = subtotal + tax_amount

        # Extract batch_id from metadata if present
        meta = event.metadata_json or {}
        batch_id_str = meta.get("batch_id")
        batch_id: Optional[uuid.UUID] = None
        if batch_id_str:
            try:
                batch_id = uuid.UUID(batch_id_str)
            except (ValueError, TypeError):
                pass

        description = (
            f"{event.event_type.value}: {event.quantity} {event.unit} @ "
            f"{rate.rate_amount} {rate.currency}/{rate.rate_unit.value}"
        )
        if rate.rate_unit == RateUnit.FIXED:
            description = (
                f"{event.event_type.value} (Fixed per operation): 1.00 @ "
                f"{rate.rate_amount} {rate.currency}"
            )

        line = BillingChargeLine(
            id=uuid.uuid4(),
            organization_id=org_id,
            billing_run_id=billing_run.id,
            billable_event_id=event.id,
            batch_id=batch_id,
            charge_type=charge_type,
            status=ChargeLineStatus.DRAFT,
            description=description,
            commodity=event.commodity,
            batch_number=meta.get("batch_number"),
            quantity=billed_quantity,
            unit=event.unit if rate.rate_unit != RateUnit.FIXED else "OPERATION",
            days_billed=0,
            unit_rate=rate.rate_amount,
            rate_basis=rate.rate_basis,
            subtotal=subtotal,
            tax_category=rate.tax_category,
            tax_rate=rate.tax_rate,
            tax_amount=tax_amount,
            total_amount=total_amount,
            tariff_rate_item_id=rate.tariff_rate_item_id,
            rate_snapshot=rate.to_rate_snapshot(),
        )
        return line

    async def _calculate_reversal_event(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: uuid.UUID,
        billing_run: BillingRun,
        rev_event: BillableEvent,
    ) -> BillingChargeLine:
        """
        Calculate a HANDLING_REVERSAL event.
        Strictly inherits the parent event's rate, basis, and tax parameters.
        Full reversals negate original monetary values exactly to ensure zero financial drift.
        Reversals where parent has never been billed are rejected with HTTP 422.
        """
        if not rev_event.parent_event_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Reversal event {rev_event.id} does not reference a parent event (parent_event_id is null).",
            )

        # 1. Locate parent event
        stmt_parent_evt = select(BillableEvent).where(
            BillableEvent.organization_id == org_id,
            BillableEvent.id == rev_event.parent_event_id,
        )
        parent_evt = (await db.execute(stmt_parent_evt)).scalar_one_or_none()
        if not parent_evt:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Parent billable event {rev_event.parent_event_id} not found in this organization.",
            )

        # 2. Locate parent's active BillingChargeLine
        stmt_parent_line = select(BillingChargeLine).where(
            BillingChargeLine.organization_id == org_id,
            BillingChargeLine.billable_event_id == parent_evt.id,
            BillingChargeLine.status != ChargeLineStatus.CANCELLED,
        )
        parent_line = (await db.execute(stmt_parent_line)).scalar_one_or_none()

        if not parent_line:
            # Parent was never billed! Reject without fabricating a standalone credit.
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"REVERSAL_PARENT_NOT_BILLED: Cannot calculate reversal event {rev_event.id} because "
                    f"original event {rev_event.parent_event_id} has not been billed and has no active charge line."
                ),
            )

        rev_qty = abs(rev_event.quantity)
        rate_snap = dict(parent_line.rate_snapshot or {})
        rate_unit_str = rate_snap.get("rate_unit", parent_line.unit)
        is_fixed_rate = (
            rate_unit_str == RateUnit.FIXED.value
            or parent_line.unit == RateUnit.FIXED.value
            or rate_snap.get("rate_unit") == RateUnit.FIXED.value
        )

        # 3. Full vs Partial Reversal Handling
        is_full_reversal = (rev_qty == parent_line.quantity)

        if is_fixed_rate:
            if not is_full_reversal:
                # Partial return under a fixed rate per operation cannot be partially credited
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        "FIXED_RATE_PARTIAL_REVERSAL_PROHIBITED: Flat per-operation charges "
                        "cannot be partially credited upon partial return."
                    ),
                )
            # Full cancellation under fixed rate negates the full charge
            subtotal = -Decimal("1.00") * parent_line.subtotal
            tax_amount = -Decimal("1.00") * parent_line.tax_amount
            total_amount = -Decimal("1.00") * parent_line.total_amount
            billed_qty = Decimal("-1.00")
            unit_str = "OPERATION"
        else:
            # Per-unit rate
            # Validate cumulative reversal bounds
            stmt_prior_revs = select(
                func.coalesce(func.sum(BillingChargeLine.quantity), Decimal("0.00"))
            ).where(
                BillingChargeLine.organization_id == org_id,
                BillingChargeLine.charge_type == parent_line.charge_type,
                BillingChargeLine.status != ChargeLineStatus.CANCELLED,
                BillingChargeLine.billable_event_id.in_(
                    select(BillableEvent.id).where(
                        BillableEvent.organization_id == org_id,
                        BillableEvent.parent_event_id == parent_evt.id,
                        BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
                    )
                ),
            )
            already_rev_qty = abs((await db.execute(stmt_prior_revs)).scalar_one() or Decimal("0.00"))
            if (already_rev_qty + rev_qty) > parent_line.quantity:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"CUMULATIVE_REVERSAL_EXCEEDED: Cumulative reversed quantity ({already_rev_qty + rev_qty}) "
                        f"exceeds original billed quantity ({parent_line.quantity}) on event {parent_evt.id}."
                    ),
                )

            if is_full_reversal:
                # Exact monetary negation for full reversal (zero rounding discrepancy)
                subtotal = -Decimal("1.00") * parent_line.subtotal
                tax_amount = -Decimal("1.00") * parent_line.tax_amount
                total_amount = -Decimal("1.00") * parent_line.total_amount
            else:
                # Proportional partial reversal
                subtotal = (-Decimal("1.00") * (rev_qty * parent_line.unit_rate)).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                tax_rate_val = parent_line.tax_rate or Decimal("0.00")
                if parent_line.tax_category == TaxCategory.TAXABLE and tax_rate_val > Decimal("0.00"):
                    tax_amount = (subtotal * (tax_rate_val / Decimal("100.00"))).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                else:
                    tax_amount = Decimal("0.00")
                total_amount = subtotal + tax_amount

            billed_qty = rev_event.quantity  # Negative quantity
            unit_str = parent_line.unit

        # Prepare inherited snapshot
        rev_rate_snap = dict(rate_snap)
        rev_rate_snap["reversal_of_event_id"] = str(parent_evt.id)
        rev_rate_snap["reversal_of_charge_line_id"] = str(parent_line.id)
        rev_rate_snap["reversal_type"] = "FULL" if is_full_reversal else "PARTIAL"

        meta = rev_event.metadata_json or {}
        description = (
            f"HANDLING_REVERSAL: {rev_event.quantity} {unit_str} @ "
            f"{parent_line.unit_rate} (Reversal of Event {parent_evt.id})"
        )

        rev_line = BillingChargeLine(
            id=uuid.uuid4(),
            organization_id=org_id,
            billing_run_id=billing_run.id,
            billable_event_id=rev_event.id,
            batch_id=parent_line.batch_id,
            charge_type=parent_line.charge_type,
            status=ChargeLineStatus.DRAFT,
            description=description,
            commodity=parent_line.commodity,
            batch_number=parent_line.batch_number,
            quantity=billed_qty,
            unit=unit_str,
            days_billed=0,
            unit_rate=parent_line.unit_rate,
            rate_basis=parent_line.rate_basis,
            subtotal=subtotal,
            tax_category=parent_line.tax_category,
            tax_rate=parent_line.tax_rate,
            tax_amount=tax_amount,
            total_amount=total_amount,
            tariff_rate_item_id=parent_line.tariff_rate_item_id,
            rate_snapshot=rev_rate_snap,
        )
        return rev_line

    async def recalculate_all_charges(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: uuid.UUID,
        billing_run_id: uuid.UUID,
        warehouse_id: Optional[uuid.UUID] = None,
    ) -> Dict[str, Any]:
        """
        Combined single-transaction recalculation for both daily storage charges
        and operational event charges under a single shared customer mutex.
        """
        # 1. Acquire customer mutex once for the entire composite recalculation
        await self.acquire_customer_mutex(db, org_id, customer_id)

        # 2. Validate billing run
        stmt_run = select(BillingRun).where(
            BillingRun.organization_id == org_id,
            BillingRun.id == billing_run_id,
        )
        billing_run = (await db.execute(stmt_run)).scalar_one_or_none()
        if not billing_run:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Billing run {billing_run_id} not found in this organization.",
            )
        if billing_run.status != BillingRunStatus.DRAFT:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Cannot recalculate billing run in {billing_run.status.value} status; only DRAFT runs may be calculated.",
            )
        if billing_run.customer_id != customer_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="BILLING_RUN_CUSTOMER_MISMATCH: Customer does not match billing run.",
            )

        # 3. Calculate daily storage charges
        storage_lines = await storage_billing_service.calculate_daily_storage_charges(
            db=db,
            org_id=org_id,
            customer_id=customer_id,
            period_start=billing_run.period_start,
            period_end=billing_run.period_end,
            billing_run_id=billing_run_id,
            warehouse_id=warehouse_id,
            contract_id=billing_run.contract_id,
        )

        # 4. Calculate operational charges
        operational_lines = await self.calculate_operational_charges(
            db=db,
            org_id=org_id,
            customer_id=customer_id,
            billing_run_id=billing_run_id,
            warehouse_id=warehouse_id,
        )

        # 5. Flush and update run totals
        await self.update_billing_run_totals(db, org_id, billing_run)

        return {
            "billing_run_id": billing_run_id,
            "status": billing_run.status.value,
            "storage_lines_count": len(storage_lines),
            "operational_lines_count": len(operational_lines),
            "subtotal": billing_run.subtotal,
            "tax_amount": billing_run.tax_amount,
            "total_amount": billing_run.total_amount,
        }


operational_billing_service = OperationalBillingService()
