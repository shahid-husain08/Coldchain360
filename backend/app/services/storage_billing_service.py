import calendar
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import select, and_, or_, func, delete, not_
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.billing import (
    BillingChargeLine,
    BillingRun,
    DailyStorageSnapshot,
)
from app.models.commercial import (
    CustomerContract,
    TariffRateItem,
)
from app.models.customer import Customer
from app.models.enums import (
    BillingFrequency,
    BillingRunStatus,
    CapacityUnit,
    ChargeLineStatus,
    ContractStatus,
    DispatchStatus,
    ProRataBasis,
    RateUnit,
    TariffChargeType,
    TaxCategory,
)
from app.models.inventory import InventoryBatch
from app.models.outward import OutwardDispatch, OutwardDispatchItem, OutwardDispatchReturn
from app.services.tariff_resolution_service import (
    resolve_customer_tariff,
    ResolvedTariffRate,
)


class StorageBillingService:
    """
    Daily Storage Billing Calculation Engine.
    Computes accurate, auditable, and immutable storage charges based on approved DailyStorageSnapshots.
    Enforces:
    - Customer-level serialization mutex (AUD-02)
    - Arrival-day billability and departure-day exclusion (closing_quantity = 0)
    - Dual Grace Mechanics: Temporal grace (contract free_grace_days) first, then
      Quantity grace (rate item free_grace_units) aggregated across batches per day
    - Pro-rata conventions: DAILY, MONTHLY (ACTUAL_DAYS vs FIXED_30), SEASONAL (lump-sum on arrival)
    - Anti-double-billing protections for minimum storage days and take-or-pay shortfalls
    - Full immutability via rate_snapshot JSON persistence
    """

    @staticmethod
    def normalize_to_capacity_unit(unit_val: Any) -> Optional[CapacityUnit]:
        """Normalize string or enum unit representation to CapacityUnit."""
        if not unit_val:
            return None
        val = unit_val.value if hasattr(unit_val, "value") else str(unit_val)
        val = val.strip().upper()
        if val in ("BAG", "BAGS"):
            return CapacityUnit.BAGS
        if val in ("CRATE", "CRATES"):
            return CapacityUnit.CRATES
        if val in ("KG", "KGS"):
            return CapacityUnit.KG
        if val in ("QUINTAL", "QUINTALS"):
            return CapacityUnit.QUINTAL
        if val in ("TONNE", "TONNES", "TON", "TONS"):
            return CapacityUnit.TONNE
        return None

    @classmethod
    def convert_unit_quantity(
        cls,
        quantity: Decimal,
        source_unit: Any,
        target_unit: CapacityUnit,
    ) -> Decimal:
        """
        Normalize and convert snapshot quantity to contract take-or-pay capacity unit (F-SB-05).
        Rejects incompatible units with HTTP 422 to prevent heterogeneous summation corruption.
        """
        src = cls.normalize_to_capacity_unit(source_unit)
        if not src:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Cannot normalize unrecognized storage unit '{source_unit}' for take-or-pay.",
            )
        if src == target_unit:
            return quantity

        weight_to_kg = {
            CapacityUnit.KG: Decimal("1.0"),
            CapacityUnit.QUINTAL: Decimal("100.0"),
            CapacityUnit.TONNE: Decimal("1000.0"),
        }

        if src in weight_to_kg and target_unit in weight_to_kg:
            qty_in_kg = quantity * weight_to_kg[src]
            return (qty_in_kg / weight_to_kg[target_unit]).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"Incompatible unit conversion for take-or-pay calculation: "
                f"cannot convert snapshot unit '{source_unit}' ({src.value}) to contract unit '{target_unit.value}'."
            ),
        )

    async def acquire_customer_mutex(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: uuid.UUID,
    ) -> uuid.UUID:
        """
        Acquire canonical row-level mutex on Customer to serialize billing and snapshot operations (AUD-02).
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

    async def calculate_daily_storage_charges(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: uuid.UUID,
        period_start: date,
        period_end: date,
        billing_run_id: uuid.UUID,
        warehouse_id: Optional[uuid.UUID] = None,
        contract_id: Optional[uuid.UUID] = None,
    ) -> List[BillingChargeLine]:
        """
        Calculate daily storage charge lines for candidate snapshots within the billing period.
        Enforces:
        - Customer mutex serialization (AUD-02)
        - BillingRun status protection: only DRAFT billing runs can calculate charges (F-SB-06)
        - Idempotent recalculation: purges existing DRAFT daily storage charge lines for the run (F-SB-06)
        - Arrival-day inclusion and departure-day exclusion
        - Dual Grace Mechanics (temporal grace then daily-reset quantity grace)
        """
        if period_end < period_start:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Period end date ({period_end}) cannot precede period start date ({period_start}).",
            )

        # 1. Acquire customer mutex
        await self.acquire_customer_mutex(db, org_id, customer_id)

        # 2. Validate BillingRun status & customer scoping (F-SB-06)
        stmt_run = select(BillingRun).where(
            BillingRun.organization_id == org_id,
            BillingRun.id == billing_run_id,
        )
        billing_run = (await db.execute(stmt_run)).scalar_one_or_none()
        if billing_run:
            if billing_run.status != BillingRunStatus.DRAFT:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Cannot calculate storage charges for billing run {billing_run_id} "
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

        # 3. Idempotently purge existing DRAFT daily storage lines for this run before recalculating (F-SB-06)
        stmt_del = (
            delete(BillingChargeLine)
            .where(
                BillingChargeLine.organization_id == org_id,
                BillingChargeLine.billing_run_id == billing_run_id,
                BillingChargeLine.charge_type == TariffChargeType.STORAGE,
                BillingChargeLine.billable_event_id.is_(None),
                not_(BillingChargeLine.description.like("%Shortfall%")),
            )
        )
        await db.execute(stmt_del)

        # 2. Query candidate DailyStorageSnapshot records
        # Exclude zero closing balance (departure-day exclusion / zero balance days incur no storage charge)
        stmt_snaps = (
            select(DailyStorageSnapshot)
            .options(
                selectinload(DailyStorageSnapshot.batch),
                selectinload(DailyStorageSnapshot.warehouse),
            )
            .where(
                DailyStorageSnapshot.organization_id == org_id,
                DailyStorageSnapshot.customer_id == customer_id,
                DailyStorageSnapshot.snapshot_date >= period_start,
                DailyStorageSnapshot.snapshot_date <= period_end,
                DailyStorageSnapshot.closing_quantity > Decimal("0.00"),
            )
            .order_by(
                DailyStorageSnapshot.snapshot_date.asc(),
                DailyStorageSnapshot.batch_id.asc(),
            )
        )
        if warehouse_id is not None:
            stmt_snaps = stmt_snaps.where(DailyStorageSnapshot.warehouse_id == warehouse_id)

        snapshots = list((await db.execute(stmt_snaps)).scalars().all())
        if not snapshots:
            return []

        # 3. Group snapshots by snapshot_date
        dates_map: Dict[date, List[DailyStorageSnapshot]] = {}
        for snap in snapshots:
            dates_map.setdefault(snap.snapshot_date, []).append(snap)

        charge_lines: List[BillingChargeLine] = []

        # Process each date chronologically
        for snap_date in sorted(dates_map.keys()):
            daily_snaps = dates_map[snap_date]

            # Step 3A: Resolve tariffs and evaluate Temporal Grace per batch
            # Temporal grace: CustomerContract.free_grace_days evaluated from batch.received_date
            # Stores: list of (snapshot, resolved_rate, is_temporally_waived, elapsed_days)
            evaluated_items: List[Tuple[DailyStorageSnapshot, ResolvedTariffRate, bool, int]] = []

            for snap in daily_snaps:
                rate = await resolve_customer_tariff(
                    db=db,
                    org_id=org_id,
                    customer_id=customer_id,
                    service_date=snap_date,
                    charge_type=TariffChargeType.STORAGE,
                    requested_unit=snap.unit,
                    warehouse_id=snap.warehouse_id,
                    commodity=snap.commodity,
                    contract_id=contract_id,
                )

                batch_rcv_date = snap.batch.received_date if snap.batch else snap_date
                elapsed_days = (snap_date - batch_rcv_date).days

                temporally_waived = False
                if rate.free_grace_days is not None and rate.free_grace_days > 0:
                    if elapsed_days < rate.free_grace_days:
                        temporally_waived = True

                evaluated_items.append((snap, rate, temporally_waived, elapsed_days))

            # Step 3B: Evaluate Quantity Grace (TariffRateItem.free_grace_units) - Commercial Policy (F-SB-08)
            # Quantity grace operates as a daily allowance / daily free tier: free_grace_units applies ONCE
            # to the AGGREGATED closing quantity on each billing day across non-waived batches governed
            # by the same tariff rate item. The allowance resets on every business date.
            # Group non-waived items by tariff_rate_item_id
            rate_groups: Dict[uuid.UUID, List[Tuple[DailyStorageSnapshot, ResolvedTariffRate, int]]] = {}
            for snap, rate, waived, elapsed in evaluated_items:
                if not waived:
                    rate_groups.setdefault(rate.tariff_rate_item_id, []).append((snap, rate, elapsed))

            # Compute billable quantity allocation per snapshot
            # Map snapshot.id -> allocated billable_quantity
            allocated_billable_qty: Dict[uuid.UUID, Decimal] = {}

            for rate_item_id, group in rate_groups.items():
                first_rate = group[0][1]
                free_grace_units = first_rate.free_grace_units or Decimal("0.00")
                total_group_qty = sum(item[0].closing_quantity for item in group)

                if free_grace_units > Decimal("0.00"):
                    if total_group_qty <= free_grace_units:
                        # Entire aggregate covered by quantity grace
                        for snap, _, _ in group:
                            allocated_billable_qty[snap.id] = Decimal("0.00")
                    else:
                        # Proportionally deduct grace allowance from total
                        net_billable_total = total_group_qty - free_grace_units
                        allocated_sum = Decimal("0.00")
                        for idx, (snap, _, _) in enumerate(group):
                            if idx == len(group) - 1:
                                # Assign exact remainder to last item to prevent rounding drift
                                item_billable = net_billable_total - allocated_sum
                            else:
                                share = snap.closing_quantity / total_group_qty
                                grace_share = (free_grace_units * share).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                                item_billable = (snap.closing_quantity - grace_share).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                                allocated_sum += item_billable
                            allocated_billable_qty[snap.id] = max(Decimal("0.00"), item_billable)
                else:
                    for snap, _, _ in group:
                        allocated_billable_qty[snap.id] = snap.closing_quantity

            # Step 3C: Construct BillingChargeLine for each evaluated snapshot
            for snap, rate, waived, elapsed in evaluated_items:
                batch_number = snap.batch.batch_number if snap.batch else None
                rate_snap = rate.to_rate_snapshot()

                if waived:
                    # Record line with 0 billable quantity for complete transparency and audit trail
                    billable_qty = Decimal("0.00")
                    days_billed = 0
                    unit_rate = rate.rate_amount
                    subtotal = Decimal("0.00")
                    tax_amount = Decimal("0.00")
                    total_amount = Decimal("0.00")
                    rate_snap["waived_reason"] = "TEMPORAL_GRACE"
                    rate_snap["elapsed_days"] = elapsed
                    desc = (
                        f"Daily Storage - Batch {batch_number or snap.batch_id} ({snap_date}) "
                        f"[Waived: Temporal Grace ({elapsed}/{rate.free_grace_days} days)]"
                    )
                else:
                    billable_qty = allocated_billable_qty.get(snap.id, snap.closing_quantity)

                    # Determine daily rate and days billed based on rate_basis
                    if rate.rate_basis == BillingFrequency.DAILY:
                        unit_rate = rate.rate_amount
                        days_billed = 1 if billable_qty > Decimal("0.00") else 0
                        subtotal = (billable_qty * unit_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                        desc = f"Daily Storage - Batch {batch_number or snap.batch_id} ({snap_date})"

                    elif rate.rate_basis == BillingFrequency.MONTHLY:
                        # Check contract pro_rata_basis if available
                        pro_rata = ProRataBasis.ACTUAL_DAYS
                        if rate.contract_id is not None:
                            stmt_pr = select(CustomerContract.pro_rata_basis).where(
                                CustomerContract.id == rate.contract_id,
                                CustomerContract.organization_id == org_id,
                            )
                            c_pr = (await db.execute(stmt_pr)).scalar_one_or_none()
                            if c_pr is not None:
                                pro_rata = c_pr

                        if pro_rata == ProRataBasis.FIXED_30:
                            divisor = Decimal(30)
                        else:  # ACTUAL_DAYS
                            divisor = Decimal(calendar.monthrange(snap_date.year, snap_date.month)[1])

                        daily_unit_rate = (rate.rate_amount / divisor).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
                        unit_rate = daily_unit_rate
                        days_billed = 1 if billable_qty > Decimal("0.00") else 0
                        subtotal = (billable_qty * daily_unit_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                        desc = (
                            f"Daily Storage (Monthly Pro-rata {pro_rata.value}) - Batch {batch_number or snap.batch_id} "
                            f"({snap_date}) [1/{int(divisor)} month @ {rate.rate_amount}]"
                        )

                    elif rate.rate_basis == BillingFrequency.SEASONAL:
                        # Seasonal lump-sum storage rate is billed ONCE on batch arrival date
                        batch_rcv = snap.batch.received_date if snap.batch else snap_date
                        if snap_date == batch_rcv:
                            unit_rate = rate.rate_amount
                            days_billed = 1 if billable_qty > Decimal("0.00") else 0
                            subtotal = (billable_qty * unit_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                            desc = f"Seasonal Storage Lump-Sum (Arrival) - Batch {batch_number or snap.batch_id} ({snap_date})"
                        else:
                            # Subsequent days during season incur zero daily charge
                            unit_rate = Decimal("0.0000")
                            days_billed = 0
                            subtotal = Decimal("0.00")
                            desc = f"Seasonal Storage (Covered) - Batch {batch_number or snap.batch_id} ({snap_date})"

                    else:
                        unit_rate = rate.rate_amount
                        days_billed = 1 if billable_qty > Decimal("0.00") else 0
                        subtotal = (billable_qty * unit_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                        desc = f"Daily Storage - Batch {batch_number or snap.batch_id} ({snap_date})"

                    # Compute statutory tax
                    tax_rate_val = rate.tax_rate or Decimal("0.00")
                    tax_amount = (subtotal * (tax_rate_val / Decimal("100"))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    total_amount = subtotal + tax_amount

                charge_line = BillingChargeLine(
                    id=uuid.uuid4(),
                    organization_id=org_id,
                    billing_run_id=billing_run_id,
                    billable_event_id=None,
                    batch_id=snap.batch_id,
                    charge_type=TariffChargeType.STORAGE,
                    status=ChargeLineStatus.DRAFT,
                    description=desc,
                    commodity=snap.commodity,
                    batch_number=batch_number,
                    quantity=billable_qty,
                    unit=snap.unit,
                    days_billed=days_billed,
                    unit_rate=unit_rate,
                    rate_basis=rate.rate_basis,
                    subtotal=subtotal,
                    tax_category=rate.tax_category,
                    tax_rate=rate.tax_rate,
                    tax_amount=tax_amount,
                    total_amount=total_amount,
                    tariff_rate_item_id=rate.tariff_rate_item_id,
                    rate_snapshot=rate_snap,
                )
                db.add(charge_line)
                charge_lines.append(charge_line)

        await db.flush()
        return charge_lines

    async def calculate_min_storage_shortfall(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: uuid.UUID,
        batch_id: uuid.UUID,
        departure_date: date,
        departed_quantity: Decimal,
        billing_run_id: uuid.UUID,
        warehouse_id: Optional[uuid.UUID] = None,
        contract_id: Optional[uuid.UUID] = None,
        outward_dispatch_id: Optional[uuid.UUID] = None,
    ) -> Optional[BillingChargeLine]:
        """
        Calculate minimum storage days shortfall for a departed batch (or partial dispatch).
        Guarantees zero double-billing: checks for existing non-cancelled shortfall charges for this dispatch/batch.
        Enforces:
        - Customer mutex serialization (AUD-02)
        - Departed quantity positivity and bounds validation (F-SB-02 hardening)
        - Batch, dispatch, and billing run customer ownership verification
        - Reconciles shortfall days with temporal grace (F-SB-09)
        - Rejection of seasonal lump-sum plans (F-SB-03)
        - Partial dispatch shortfall tracking keyed by outward_dispatch_id (F-SB-02)
        - Idempotent draft recalculation (F-SB-06)
        """
        # 0. Acquire canonical customer mutex to serialize with billing operations (AUD-02)
        await self.acquire_customer_mutex(db, org_id, customer_id)

        # 1. Validate departed quantity positivity
        if departed_quantity <= Decimal("0.00"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="INVALID_DEPARTED_QUANTITY: Departed quantity must be strictly greater than zero.",
            )

        # 2. Validate billing run status & customer scoping
        stmt_run = select(BillingRun).where(
            BillingRun.organization_id == org_id,
            BillingRun.id == billing_run_id,
        )
        billing_run = (await db.execute(stmt_run)).scalar_one_or_none()
        if billing_run:
            if billing_run.status != BillingRunStatus.DRAFT:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Cannot calculate minimum storage shortfall for billing run {billing_run_id} "
                        f"in {billing_run.status.value} status; only DRAFT runs may be modified."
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

        # 3. Fetch batch & validate customer ownership
        stmt_batch = select(InventoryBatch).where(
            InventoryBatch.organization_id == org_id,
            InventoryBatch.id == batch_id,
        )
        batch = (await db.execute(stmt_batch)).scalar_one_or_none()
        if not batch:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Batch {batch_id} not found in this organization.",
            )
        if batch.customer_id != customer_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"BATCH_CUSTOMER_MISMATCH: Batch customer {batch.customer_id} "
                    f"does not match target customer {customer_id}."
                ),
            )

        # 4. Anti-double-billing idempotency guard: check if already billed for this dispatch / batch (F-SB-02, AUD4C-01)
        dispatch_suffix = f" (Dispatch {outward_dispatch_id})" if outward_dispatch_id else ""
        if outward_dispatch_id is not None:
            stmt_exist = select(BillingChargeLine.id).where(
                BillingChargeLine.organization_id == org_id,
                BillingChargeLine.batch_id == batch_id,
                BillingChargeLine.charge_type == TariffChargeType.STORAGE,
                BillingChargeLine.description.like(f"%Minimum Storage Shortfall% (Dispatch {outward_dispatch_id})%"),
                BillingChargeLine.status != ChargeLineStatus.CANCELLED,
            )
        else:
            # AUD4C-01: When outward_dispatch_id is None, match only generic batch-level shortfall lines
            # and do not match dispatch-specific shortfall lines containing '(Dispatch '
            stmt_exist = select(BillingChargeLine.id).where(
                BillingChargeLine.organization_id == org_id,
                BillingChargeLine.batch_id == batch_id,
                BillingChargeLine.charge_type == TariffChargeType.STORAGE,
                BillingChargeLine.description.like("%Minimum Storage Shortfall%"),
                not_(BillingChargeLine.description.like("%(Dispatch %")),
                BillingChargeLine.status != ChargeLineStatus.CANCELLED,
            )
        existing = (await db.execute(stmt_exist)).scalars().first()
        if existing:
            # Already charged for this dispatch / batch; prevent double billing
            return None

        # 5. Outward dispatch validation (if supplied) (AUD4C-02, AUD4C-03)
        if outward_dispatch_id is not None:
            stmt_disp = select(OutwardDispatch).where(
                OutwardDispatch.organization_id == org_id,
                OutwardDispatch.id == outward_dispatch_id,
            )
            dispatch = (await db.execute(stmt_disp)).scalar_one_or_none()
            # AUD4C-02: Nonexistent or cross-tenant dispatch IDs must raise HTTP 404
            if not dispatch:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Outward dispatch {outward_dispatch_id} not found in this organization.",
                )
            if dispatch.customer_id != customer_id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"DISPATCH_CUSTOMER_MISMATCH: Outward dispatch customer {dispatch.customer_id} "
                        f"does not match target customer {customer_id}."
                    ),
                )
            # AUD4C-03: Reject dispatches in CANCELLED or RETURNED_TO_STOCK states
            if dispatch.status in (DispatchStatus.CANCELLED, DispatchStatus.RETURNED_TO_STOCK):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"INVALID_DISPATCH_STATUS: Cannot calculate minimum storage shortfall for dispatch "
                        f"{outward_dispatch_id} in {dispatch.status.value} status."
                    ),
                )
            stmt_disp_items = select(
                func.coalesce(func.sum(OutwardDispatchItem.dispatched_quantity), Decimal("0.00"))
            ).where(
                OutwardDispatchItem.organization_id == org_id,
                OutwardDispatchItem.dispatch_id == outward_dispatch_id,
                OutwardDispatchItem.batch_id == batch_id,
            )
            disp_item_qty = (await db.execute(stmt_disp_items)).scalar_one()

            # AUD4C-03: Net physical departure calculation subtracting returned_quantity
            stmt_disp_returns = select(
                func.coalesce(func.sum(OutwardDispatchReturn.returned_quantity), Decimal("0.00"))
            ).where(
                OutwardDispatchReturn.organization_id == org_id,
                OutwardDispatchReturn.dispatch_id == outward_dispatch_id,
                OutwardDispatchReturn.original_batch_id == batch_id,
            )
            returned_item_qty = (await db.execute(stmt_disp_returns)).scalar_one()
            net_departed_qty = max(Decimal("0.00"), disp_item_qty - returned_item_qty)

            stmt_any_items = select(func.count(OutwardDispatchItem.id)).where(
                OutwardDispatchItem.organization_id == org_id,
                OutwardDispatchItem.dispatch_id == outward_dispatch_id,
            )
            has_items = (await db.execute(stmt_any_items)).scalar_one() > 0

            if has_items and net_departed_qty <= Decimal("0.00"):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"INVALID_DEPARTED_QUANTITY: Dispatch {outward_dispatch_id} for batch {batch_id} "
                        f"has zero net physical departure (all dispatched items were returned to stock)."
                    ),
                )

            if has_items and departed_quantity > net_departed_qty:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"EXCESSIVE_DEPARTED_QUANTITY: Departed quantity ({departed_quantity}) exceeds "
                        f"net dispatched quantity ({net_departed_qty}) on dispatch {outward_dispatch_id} "
                        f"(dispatched: {disp_item_qty}, returned: {returned_item_qty})."
                    ),
                )

        # 6. Cumulative shortfall bounded check against original batch quantity
        stmt_prior_shortfall = select(
            func.coalesce(func.sum(BillingChargeLine.quantity), Decimal("0.00"))
        ).where(
            BillingChargeLine.organization_id == org_id,
            BillingChargeLine.batch_id == batch_id,
            BillingChargeLine.charge_type == TariffChargeType.STORAGE,
            BillingChargeLine.description.like("%Minimum Storage Shortfall%"),
            BillingChargeLine.status != ChargeLineStatus.CANCELLED,
        )
        prior_shortfall_qty = (await db.execute(stmt_prior_shortfall)).scalar_one() or Decimal("0.00")
        if (prior_shortfall_qty + departed_quantity) > batch.original_quantity:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"EXCESSIVE_DEPARTED_QUANTITY: Cumulative departed quantity "
                    f"({prior_shortfall_qty + departed_quantity}) exceeds original batch quantity ({batch.original_quantity})."
                ),
            )

        # 7. Resolve governing contract & rate
        rate = await resolve_customer_tariff(
            db=db,
            org_id=org_id,
            customer_id=customer_id,
            service_date=departure_date,
            charge_type=TariffChargeType.STORAGE,
            requested_unit=batch.unit,
            warehouse_id=warehouse_id,
            commodity=batch.commodity,
            contract_id=contract_id,
        )

        # 8. Seasonal Plan Guard (F-SB-03)
        # Seasonal storage rates are lump-sum for the whole season billed on arrival; minimum storage shortfall is invalid
        if rate.rate_basis == BillingFrequency.SEASONAL:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    "SEASONAL_MINIMUM_STORAGE_NOT_APPLICABLE: Seasonal storage plans charge "
                    "a lump-sum rate for the entire season on arrival; minimum storage shortfall "
                    "does not apply."
                ),
            )

        effective_contract_id = rate.contract_id or contract_id
        if not effective_contract_id:
            return None

        stmt_c = select(CustomerContract).where(
            CustomerContract.organization_id == org_id,
            CustomerContract.id == effective_contract_id,
        )
        contract = (await db.execute(stmt_c)).scalar_one_or_none()
        if not contract:
            return None
        if contract.customer_id != customer_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"CONTRACT_CUSTOMER_MISMATCH: Contract customer {contract.customer_id} "
                    f"does not match target customer {customer_id}."
                ),
            )
        if not contract.min_storage_days or contract.min_storage_days <= 0:
            return None

        # 9. Check elapsed days and reconcile with temporal grace (F-SB-09)
        elapsed_days = (departure_date - batch.received_date).days
        free_grace_days = rate.free_grace_days or 0

        # Formula:
        # minimum_billable_days = max(0, min_storage_days - free_grace_days)
        # actual_billable_days = max(0, elapsed_storage_days - free_grace_days)
        # shortfall_days = max(0, minimum_billable_days - actual_billable_days)
        min_billable_days = max(0, contract.min_storage_days - free_grace_days)
        actual_billable_days = max(0, elapsed_days - free_grace_days)
        shortfall_days = max(0, min_billable_days - actual_billable_days)

        if shortfall_days <= 0:
            return None

        # 6. Compute shortfall monetary value
        if rate.rate_basis == BillingFrequency.DAILY:
            daily_rate = rate.rate_amount
        elif rate.rate_basis == BillingFrequency.MONTHLY:
            divisor = (
                Decimal(30)
                if contract.pro_rata_basis == ProRataBasis.FIXED_30
                else Decimal(calendar.monthrange(departure_date.year, departure_date.month)[1])
            )
            daily_rate = (rate.rate_amount / divisor).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        else:
            daily_rate = rate.rate_amount

        subtotal = (departed_quantity * daily_rate * Decimal(shortfall_days)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        tax_rate_val = rate.tax_rate or Decimal("0.00")
        tax_amount = (subtotal * (tax_rate_val / Decimal("100"))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_amount = subtotal + tax_amount

        rate_snap = rate.to_rate_snapshot()
        rate_snap["min_storage_days"] = contract.min_storage_days
        rate_snap["elapsed_storage_days"] = elapsed_days
        rate_snap["free_grace_days"] = free_grace_days
        rate_snap["min_billable_days"] = min_billable_days
        rate_snap["actual_billable_days"] = actual_billable_days
        rate_snap["shortfall_days"] = shortfall_days
        if outward_dispatch_id:
            rate_snap["outward_dispatch_id"] = str(outward_dispatch_id)

        line = BillingChargeLine(
            id=uuid.uuid4(),
            organization_id=org_id,
            billing_run_id=billing_run_id,
            billable_event_id=None,
            batch_id=batch.id,
            charge_type=TariffChargeType.STORAGE,
            status=ChargeLineStatus.DRAFT,
            description=(
                f"Minimum Storage Shortfall - Batch {batch.batch_number}{dispatch_suffix} "
                f"({shortfall_days} shortfall days: {elapsed_days} stored vs {contract.min_storage_days} min, "
                f"{free_grace_days} grace)"
            ),
            commodity=batch.commodity,
            batch_number=batch.batch_number,
            quantity=departed_quantity,
            unit=batch.unit.value if hasattr(batch.unit, "value") else str(batch.unit),
            days_billed=shortfall_days,
            unit_rate=daily_rate,
            rate_basis=rate.rate_basis,
            subtotal=subtotal,
            tax_category=rate.tax_category,
            tax_rate=rate.tax_rate,
            tax_amount=tax_amount,
            total_amount=total_amount,
            tariff_rate_item_id=rate.tariff_rate_item_id,
            rate_snapshot=rate_snap,
        )
        db.add(line)
        await db.flush()
        return line

    async def calculate_take_or_pay_shortfall(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: uuid.UUID,
        period_start: date,
        period_end: date,
        billing_run_id: uuid.UUID,
        contract_id: uuid.UUID,
        warehouse_id: Optional[uuid.UUID] = None,
    ) -> Optional[BillingChargeLine]:
        """
        Calculate take-or-pay shortfall charge for a customer contract over a billing period.
        Compares average stored quantity across the period against take_or_pay_minimum_quantity.
        Protects against double billing within the billing run.
        Enforces:
        - Customer mutex serialization (AUD-02)
        - Billing run status & customer ownership verification
        - Contract customer ownership verification
        """
        # 0. Acquire canonical customer mutex to serialize with billing operations (AUD-02)
        await self.acquire_customer_mutex(db, org_id, customer_id)

        # 1. Validate billing run status & customer scoping
        stmt_run = select(BillingRun).where(
            BillingRun.organization_id == org_id,
            BillingRun.id == billing_run_id,
        )
        billing_run = (await db.execute(stmt_run)).scalar_one_or_none()
        if billing_run:
            if billing_run.status != BillingRunStatus.DRAFT:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Cannot calculate take-or-pay shortfall for billing run {billing_run_id} "
                        f"in {billing_run.status.value} status; only DRAFT runs may be modified."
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

        # 2. Fetch contract & validate customer ownership
        stmt_c = select(CustomerContract).where(
            CustomerContract.organization_id == org_id,
            CustomerContract.id == contract_id,
        )
        contract = (await db.execute(stmt_c)).scalar_one_or_none()
        if not contract:
            return None
        if contract.customer_id != customer_id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"CONTRACT_CUSTOMER_MISMATCH: Contract customer {contract.customer_id} "
                    f"does not match target customer {customer_id}."
                ),
            )
        if (
            not contract.take_or_pay_minimum_quantity
            or contract.take_or_pay_minimum_quantity <= Decimal("0.00")
        ):
            return None

        # Anti-double billing guard for this billing run
        stmt_exist = select(BillingChargeLine.id).where(
            BillingChargeLine.organization_id == org_id,
            BillingChargeLine.billing_run_id == billing_run_id,
            BillingChargeLine.charge_type == TariffChargeType.STORAGE,
            BillingChargeLine.description.like("%Take-or-Pay Shortfall%"),
            BillingChargeLine.status != ChargeLineStatus.CANCELLED,
        )
        existing = (await db.execute(stmt_exist)).scalars().first()
        if existing:
            return None

        period_days = (period_end - period_start).days + 1
        if period_days <= 0:
            return None

        # Query closing snapshots in the period with commodity filter (F-SB-04)
        stmt_snaps = select(
            DailyStorageSnapshot.closing_quantity,
            DailyStorageSnapshot.unit,
        ).where(
            DailyStorageSnapshot.organization_id == org_id,
            DailyStorageSnapshot.customer_id == customer_id,
            DailyStorageSnapshot.snapshot_date >= period_start,
            DailyStorageSnapshot.snapshot_date <= period_end,
        )
        if contract.commodity:
            stmt_snaps = stmt_snaps.where(
                func.lower(DailyStorageSnapshot.commodity) == contract.commodity.strip().lower()
            )
        if warehouse_id is not None:
            stmt_snaps = stmt_snaps.where(DailyStorageSnapshot.warehouse_id == warehouse_id)

        snap_rows = (await db.execute(stmt_snaps)).all()

        # Normalize and convert heterogeneous snapshot units to contract take_or_pay_unit (F-SB-05)
        target_unit = contract.take_or_pay_unit or CapacityUnit.BAGS
        total_converted_qty = Decimal("0.00")
        for qty, snap_unit in snap_rows:
            converted = self.convert_unit_quantity(
                quantity=qty,
                source_unit=snap_unit,
                target_unit=target_unit,
            )
            total_converted_qty += converted

        average_stored_qty = (total_converted_qty / Decimal(period_days)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        min_required_qty = contract.take_or_pay_minimum_quantity
        if average_stored_qty >= min_required_qty:
            return None

        shortfall_qty = min_required_qty - average_stored_qty
        unit_str = target_unit.value

        # Resolve governing storage rate on period_end
        rate = await resolve_customer_tariff(
            db=db,
            org_id=org_id,
            customer_id=customer_id,
            service_date=period_end,
            charge_type=TariffChargeType.STORAGE,
            requested_unit=unit_str,
            warehouse_id=warehouse_id,
            commodity=contract.commodity,
            contract_id=contract_id,
        )

        # Pro-rata calculation over the period
        if rate.rate_basis == BillingFrequency.DAILY:
            total_rate_for_period = rate.rate_amount * Decimal(period_days)
            unit_rate = rate.rate_amount
        elif rate.rate_basis == BillingFrequency.MONTHLY:
            divisor = (
                Decimal(30)
                if contract.pro_rata_basis == ProRataBasis.FIXED_30
                else Decimal(calendar.monthrange(period_end.year, period_end.month)[1])
            )
            daily_rate = (rate.rate_amount / divisor).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            total_rate_for_period = daily_rate * Decimal(period_days)
            unit_rate = daily_rate
        elif rate.rate_basis == BillingFrequency.SEASONAL:
            total_rate_for_period = rate.rate_amount
            unit_rate = rate.rate_amount
        else:
            total_rate_for_period = rate.rate_amount
            unit_rate = rate.rate_amount

        subtotal = (shortfall_qty * total_rate_for_period).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        tax_rate_val = rate.tax_rate or Decimal("0.00")
        tax_amount = (subtotal * (tax_rate_val / Decimal("100"))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_amount = subtotal + tax_amount

        rate_snap = rate.to_rate_snapshot()
        rate_snap["take_or_pay_minimum_quantity"] = str(min_required_qty)
        rate_snap["average_stored_quantity"] = str(average_stored_qty)
        rate_snap["shortfall_quantity"] = str(shortfall_qty)
        rate_snap["period_days"] = period_days

        line = BillingChargeLine(
            id=uuid.uuid4(),
            organization_id=org_id,
            billing_run_id=billing_run_id,
            billable_event_id=None,
            batch_id=None,
            charge_type=TariffChargeType.STORAGE,
            status=ChargeLineStatus.DRAFT,
            description=(
                f"Take-or-Pay Shortfall - Contract {contract.contract_number} "
                f"({shortfall_qty} {unit_str} shortfall: {average_stored_qty} avg vs {min_required_qty} min)"
            ),
            commodity=contract.commodity,
            batch_number=None,
            quantity=shortfall_qty,
            unit=unit_str,
            days_billed=period_days,
            unit_rate=unit_rate,
            rate_basis=rate.rate_basis,
            subtotal=subtotal,
            tax_category=rate.tax_category,
            tax_rate=rate.tax_rate,
            tax_amount=tax_amount,
            total_amount=total_amount,
            tariff_rate_item_id=rate.tariff_rate_item_id,
            rate_snapshot=rate_snap,
        )
        db.add(line)
        await db.flush()
        return line


storage_billing_service = StorageBillingService()
