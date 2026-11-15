import uuid
from datetime import date, datetime, time, timezone, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Set, Tuple, Union
from zoneinfo import ZoneInfo
from fastapi import HTTPException, status
from sqlalchemy import select, and_, or_, func, case
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.billing import DailyStorageSnapshot, BillingRun, BillingChargeLine
from app.models.customer import Customer
from app.models.enums import BillingRunStatus, StockMovementType, CapacityUnit, BatchStatus
from app.models.inventory import InventoryBatch, BatchLocation, StockMovement
from app.models.outward import OutwardDispatchReturn
from app.models.warehouse import Warehouse, StorageSlot, Chamber, Floor


DEFAULT_BUSINESS_TIMEZONE = "Asia/Kolkata"


def ensure_utc(dt: datetime) -> datetime:
    """Ensure a datetime object is timezone-aware and in UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def get_business_date_cutoff(business_date: date, tz_name: str = DEFAULT_BUSINESS_TIMEZONE) -> datetime:
    """
    Compute the exact UTC datetime cutoff corresponding to the end of the given local business date.
    A business date D ends at 23:59:59.999999 local time.
    All stock movements created up to this UTC timestamp belong to business date D or earlier.
    """
    try:
        local_tz = ZoneInfo(tz_name)
    except Exception:
        local_tz = timezone.utc

    # Construct end of day in local timezone: 23:59:59.999999
    local_end_of_day = datetime.combine(business_date, time(23, 59, 59, 999999), tzinfo=local_tz)
    # Convert to UTC
    return local_end_of_day.astimezone(timezone.utc)


def get_business_date_start(business_date: date, tz_name: str = DEFAULT_BUSINESS_TIMEZONE) -> datetime:
    """
    Compute the exact UTC datetime corresponding to the beginning of the local business date (00:00:00).
    """
    try:
        local_tz = ZoneInfo(tz_name)
    except Exception:
        local_tz = timezone.utc

    local_start_of_day = datetime.combine(business_date, time(0, 0, 0, 0), tzinfo=local_tz)
    return local_start_of_day.astimezone(timezone.utc)


async def check_snapshot_finalized_billing_conflict(
    db: AsyncSession,
    org_id: uuid.UUID,
    customer_id: uuid.UUID,
    snapshot_date: date,
    batch_id: Optional[uuid.UUID] = None,
) -> Tuple[bool, Optional[str]]:
    """
    Determine if physical storage snapshots on snapshot_date are protected
    by an APPROVED or FINALIZED BillingRun for the customer within the organization.
    Queries BillingRun directly without requiring a BillingChargeLine join, ensuring
    the entire protected billing period is sealed even if specific batches had 0 charges.
    Returns (is_conflict, run_number).
    """
    protected_statuses = [BillingRunStatus.FINALIZED, BillingRunStatus.APPROVED]
    run_query = (
        select(BillingRun.run_number)
        .where(
            BillingRun.organization_id == org_id,
            BillingRun.customer_id == customer_id,
            BillingRun.status.in_(protected_statuses),
            BillingRun.period_start <= snapshot_date,
            BillingRun.period_end >= snapshot_date,
        )
        .order_by(BillingRun.created_at.desc())
        .limit(1)
    )
    run_number = (await db.execute(run_query)).scalar_one_or_none()
    if run_number:
        return True, run_number
    return False, None


class DailyStorageSnapshotService:
    """
    Authoritative service for generating, reconciling, and protecting daily closing physical stock snapshots.
    Reconstructs point-in-time closing balances from the append-only StockMovement ledger.
    """

    @staticmethod
    async def reconstruct_batch_closing_quantity(
        db: AsyncSession,
        org_id: uuid.UUID,
        batch_id: uuid.UUID,
        business_date: date,
        tz_name: str = DEFAULT_BUSINESS_TIMEZONE,
    ) -> Tuple[Decimal, int, Optional[datetime], bool, bool, Optional[str]]:
        """
        Reconstruct the physical closing quantity of an InventoryBatch at the end of business_date.
        Verifies historical opening balance completeness across all time (F-08).
        Returns:
            (closing_quantity, total_movements_count, last_movement_at, has_movements_on_date, is_history_complete, history_error)
        """
        start_utc = get_business_date_start(business_date, tz_name)
        cutoff_utc = get_business_date_cutoff(business_date, tz_name)

        # Completeness & Provenance Check (Scope E / F-08 / V-03):
        # Verify opening balance integrity and provenance across all time for this batch.
        # A valid batch must begin with INWARD movement(s) accounting for batch.original_quantity
        # anchored to its legitimate genesis (GRN or child return).
        # Movements sharing an exact timestamp sort INWARD before TRANSFER/ADJUSTMENT/OUTWARD.
        all_mov_stmt = (
            select(
                StockMovement.movement_type,
                StockMovement.quantity,
                StockMovement.reference_type,
                StockMovement.reference_id,
            )
            .where(
                StockMovement.organization_id == org_id,
                StockMovement.batch_id == batch_id,
            )
            .order_by(
                StockMovement.created_at.asc(),
                case(
                    (and_(StockMovement.movement_type == StockMovementType.INWARD, StockMovement.reference_type.in_(["GOODS_RECEIPT", "GRN", "MANUAL_IN", "OPENING_STOCK", "INITIAL_BALANCE"])), 1),
                    (StockMovement.movement_type == StockMovementType.TRANSFER, 2),
                    (StockMovement.movement_type == StockMovementType.ADJUSTMENT, 3),
                    (StockMovement.movement_type == StockMovementType.OUTWARD, 4),
                    (StockMovement.movement_type == StockMovementType.INWARD, 5),
                    else_=6,
                ),
                StockMovement.id.asc(),
            )
        )
        all_movements = list((await db.execute(all_mov_stmt)).all())

        if not all_movements:
            # No movements at all: flagged at movement_count == 0 guard
            return Decimal("0.00"), 0, None, False, True, None

        earliest_m_type, earliest_qty, earliest_ref_type, earliest_ref_id = all_movements[0]

        if earliest_m_type != StockMovementType.INWARD:
            return Decimal("0.00"), 0, None, False, False, (
                f"Earliest stock movement is not INWARD (found: {earliest_m_type.value}). "
                f"Physical opening stock cannot be established."
            )

        # Check batch metadata: original quantity, goods_receipt_id, parent_batch_id
        batch_meta = (await db.execute(
            select(
                InventoryBatch.original_quantity,
                InventoryBatch.goods_receipt_id,
                InventoryBatch.parent_batch_id,
            )
            .where(InventoryBatch.id == batch_id, InventoryBatch.organization_id == org_id)
        )).first()

        expected_orig_qty = batch_meta[0] if batch_meta else None
        batch_grn_id = batch_meta[1] if batch_meta else None
        batch_parent_id = batch_meta[2] if batch_meta else None

        # Provenance verification (V-03):
        if batch_grn_id is not None:
            # Batch was created by a Goods Receipt Note: opening movement MUST reference this GRN
            if earliest_ref_type not in {"GOODS_RECEIPT", "GRN"} or earliest_ref_id != batch_grn_id:
                return Decimal("0.00"), 0, None, False, False, (
                    f"Opening movement provenance mismatch for GRN batch: expected reference_type in ('GOODS_RECEIPT', 'GRN') "
                    f"referencing '{batch_grn_id}', found reference_type '{earliest_ref_type}' "
                    f"referencing '{earliest_ref_id}'."
                )
        elif batch_parent_id is not None:
            # Child batch was created from a dispatch return: opening movement MUST reference a valid return record (AUD-01)
            if earliest_ref_type != "DISPATCH_RETURN":
                return Decimal("0.00"), 0, None, False, False, (
                    f"Opening movement provenance mismatch for return child batch: expected reference_type 'DISPATCH_RETURN', "
                    f"found '{earliest_ref_type}'."
                )
            if earliest_ref_id is None:
                return Decimal("0.00"), 0, None, False, False, (
                    f"Missing return reference ID for child return batch '{batch_id}'. "
                    f"Opening movement must reference an OutwardDispatchReturn record."
                )
            ret_rec = (await db.execute(
                select(OutwardDispatchReturn.id)
                .where(
                    OutwardDispatchReturn.id == earliest_ref_id,
                    OutwardDispatchReturn.organization_id == org_id,
                    OutwardDispatchReturn.receiving_batch_id == batch_id,
                    OutwardDispatchReturn.original_batch_id == batch_parent_id,
                )
            )).scalar_one_or_none()
            if not ret_rec:
                return Decimal("0.00"), 0, None, False, False, (
                    f"Opening movement provenance mismatch for return child batch '{batch_id}': return record '{earliest_ref_id}' "
                    f"does not exist, belongs to another organization, or does not link to receiving child batch '{batch_id}' and parent batch '{batch_parent_id}'."
                )
        else:
            # Standalone batch without formal GRN or parent return link (e.g. legacy/manual opening stock)
            disallowed_opening_refs = {"ADJUSTMENT", "TRANSFER", "OUTWARD", "GATE_PASS_CANCEL", "DISPATCH_RETURN"}
            if earliest_ref_type in disallowed_opening_refs:
                return Decimal("0.00"), 0, None, False, False, (
                    f"Invalid opening movement reference_type '{earliest_ref_type}' for standalone batch '{batch_id}'. "
                    f"Secondary movements (adjustments, transfers, returns, cancellations) cannot establish opening stock provenance."
                )

        # Verify initial consecutive inward movements account for batch.original_quantity
        if expected_orig_qty is not None:
            initial_inward_sum = Decimal("0.00")
            for m_type, m_qty, _, _ in all_movements:
                if m_type == StockMovementType.INWARD:
                    initial_inward_sum += m_qty
                else:
                    break
            if initial_inward_sum < expected_orig_qty:
                return Decimal("0.00"), 0, None, False, False, (
                    f"Initial inward movements ({initial_inward_sum}) do not account for "
                    f"batch original quantity ({expected_orig_qty}). Incomplete opening history."
                )

        is_history_complete = True
        history_error = None

        # Query all movements up to cutoff_utc for this batch
        stmt = (
            select(
                StockMovement.movement_type,
                StockMovement.quantity,
                StockMovement.source_slot_id,
                StockMovement.destination_slot_id,
                StockMovement.created_at,
            )
            .where(
                StockMovement.organization_id == org_id,
                StockMovement.batch_id == batch_id,
                StockMovement.created_at <= cutoff_utc,
            )
            .order_by(
                StockMovement.created_at.asc(),
                case(
                    (and_(StockMovement.movement_type == StockMovementType.INWARD, StockMovement.reference_type.in_(["GOODS_RECEIPT", "GRN", "MANUAL_IN", "OPENING_STOCK", "INITIAL_BALANCE"])), 1),
                    (StockMovement.movement_type == StockMovementType.TRANSFER, 2),
                    (StockMovement.movement_type == StockMovementType.ADJUSTMENT, 3),
                    (StockMovement.movement_type == StockMovementType.OUTWARD, 4),
                    (StockMovement.movement_type == StockMovementType.INWARD, 5),
                    else_=6,
                ),
                StockMovement.id.asc(),
            )
        )
        movements = list((await db.execute(stmt)).all())

        if not movements:
            return Decimal("0.00"), 0, None, False, is_history_complete, history_error

        closing_qty = Decimal("0.00")
        has_movements_on_date = False

        for m_type, m_qty, src_slot, dst_slot, created_at in movements:
            # Check if this movement occurred within business_date
            c_utc = ensure_utc(created_at)
            if start_utc <= c_utc <= cutoff_utc:
                has_movements_on_date = True

            if m_type == StockMovementType.INWARD:
                closing_qty += m_qty
            elif m_type == StockMovementType.OUTWARD:
                closing_qty -= m_qty
            elif m_type == StockMovementType.TRANSFER:
                # Slot transfers move stock between slots of the same batch; total batch quantity is unchanged
                pass
            elif m_type == StockMovementType.ADJUSTMENT:
                if dst_slot is not None and src_slot is None:
                    # Positive stock gain
                    closing_qty += m_qty
                elif src_slot is not None and dst_slot is None:
                    # Negative stock loss / shrinkage
                    closing_qty -= m_qty

        last_movement_at = movements[-1].created_at if movements else None
        return closing_qty, len(movements), last_movement_at, has_movements_on_date, is_history_complete, history_error

    @staticmethod
    async def generate_snapshots_for_date(
        db: AsyncSession,
        org_id: uuid.UUID,
        business_date: date,
        user_id: Optional[uuid.UUID] = None,
        warehouse_id: Optional[uuid.UUID] = None,
        customer_id: Optional[uuid.UUID] = None,
        batch_id: Optional[uuid.UUID] = None,
        tz_name: str = DEFAULT_BUSINESS_TIMEZONE,
        force_recalculate: bool = False,
    ) -> Dict[str, Any]:
        """
        Generate or update closing physical storage snapshots for business_date across all eligible batches.
        Enforces:
        - Bounded deterministic batch locking (id ascending)
        - Rejection of negative physical balances
        - Zero closing balance recorded on depletion date only (no unlimited future zero snapshots)
        - Protection against mutating snapshots used by FINALIZED billing runs
        - Strict tenant and customer scoping
        - Canonical customer mutex serialization (AUD-02 / F-SB-07)
        """
        # 0. Acquire canonical customer mutex to serialize with billing operations (AUD-02 / F-SB-07)
        if customer_id:
            stmt_cust_lock = (
                select(Customer.id)
                .where(
                    Customer.organization_id == org_id,
                    Customer.id == customer_id,
                )
                .with_for_update()
            )
            locked_cust = (await db.execute(stmt_cust_lock)).scalar_one_or_none()
            if not locked_cust:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Customer {customer_id} not found in this organization.",
                )
        else:
            stmt_all_custs = (
                select(Customer.id)
                .where(Customer.organization_id == org_id)
                .order_by(Customer.id.asc())
                .with_for_update()
            )
            await db.execute(stmt_all_custs)

        cutoff_utc = get_business_date_cutoff(business_date, tz_name)

        # 1. Locate candidate batches received on or before business_date
        batch_filters = [
            InventoryBatch.organization_id == org_id,
            InventoryBatch.received_date <= business_date,
        ]
        if customer_id:
            batch_filters.append(InventoryBatch.customer_id == customer_id)
        if batch_id:
            batch_filters.append(InventoryBatch.id == batch_id)

        # Fetch candidate batches ordered by ID ascending for deterministic locking
        batch_query = (
            select(InventoryBatch)
            .options(
                selectinload(InventoryBatch.goods_receipt),
                selectinload(InventoryBatch.locations).selectinload(BatchLocation.storage_slot),
            )
            .where(and_(*batch_filters))
            .order_by(InventoryBatch.id.asc())
            .with_for_update()
        )
        candidate_batches = list((await db.execute(batch_query)).scalars().all())

        created_count = 0
        updated_count = 0
        unchanged_count = 0
        depleted_count = 0
        skipped_count = 0
        discrepancies: List[Dict[str, Any]] = []

        for batch in candidate_batches:
            # Reconstruct closing quantity up to the end of business_date
            closing_qty, movement_count, last_movement_at, has_movements_on_date, is_history_complete, history_err = (
                await DailyStorageSnapshotService.reconstruct_batch_closing_quantity(
                    db=db,
                    org_id=org_id,
                    batch_id=batch.id,
                    business_date=business_date,
                    tz_name=tz_name,
                )
            )

            # Historical completeness guard (Scope E / F-08):
            # Refuse to generate a misleading snapshot if batch opening movements are missing/invalid
            if not is_history_complete:
                discrepancies.append({
                    "batch_id": str(batch.id),
                    "batch_number": batch.batch_number,
                    "snapshot_date": business_date.isoformat(),
                    "severity": "ERROR",
                    "code": "INSUFFICIENT_MOVEMENT_HISTORY",
                    "message": f"Batch {batch.batch_number} history incomplete: {history_err}",
                    "reconstructed_quantity": "0.00",
                })
                skipped_count += 1
                continue

            # Insufficient movement history guard: batch arrived on/before business_date but has zero movements
            if movement_count == 0:
                discrepancies.append({
                    "batch_id": str(batch.id),
                    "batch_number": batch.batch_number,
                    "snapshot_date": business_date.isoformat(),
                    "severity": "WARNING",
                    "code": "INSUFFICIENT_MOVEMENT_HISTORY",
                    "message": f"Batch {batch.batch_number} has no stock movements up to {business_date}.",
                    "reconstructed_quantity": "0.00",
                })
                skipped_count += 1
                continue

            # Negative balance guard: physical stock cannot be negative
            if closing_qty < Decimal("0.00"):
                discrepancies.append({
                    "batch_id": str(batch.id),
                    "batch_number": batch.batch_number,
                    "snapshot_date": business_date.isoformat(),
                    "severity": "ERROR",
                    "code": "NEGATIVE_PHYSICAL_BALANCE",
                    "message": f"Reconstructed balance for batch {batch.batch_number} is negative ({closing_qty} {batch.unit.value}).",
                    "reconstructed_quantity": str(closing_qty),
                })
                skipped_count += 1
                continue

            # Depleted batch handling:
            # If closing_qty == 0, only record a snapshot on the depletion date itself (or if movements occurred on this date)
            # Do NOT generate unlimited zero snapshots for historical depleted batches!
            if closing_qty == Decimal("0.00"):
                # Check prior day's closing quantity to determine if it depleted on business_date
                prior_date = business_date - timedelta(days=1)
                prior_qty, _, _, _, _, _ = await DailyStorageSnapshotService.reconstruct_batch_closing_quantity(
                    db=db,
                    org_id=org_id,
                    batch_id=batch.id,
                    business_date=prior_date,
                    tz_name=tz_name,
                )

                # Batch was already at zero before business_date and had no movements on business_date -> skip
                if prior_qty == Decimal("0.00") and not has_movements_on_date:
                    skipped_count += 1
                    continue

                # Otherwise, this is the depletion date! Record closing_quantity = 0.00
                is_depletion_event = True
            else:
                is_depletion_event = False

            # Resolve warehouse_id for the batch
            resolved_wh_id: Optional[uuid.UUID] = None
            if batch.goods_receipt and batch.goods_receipt.warehouse_id:
                resolved_wh_id = batch.goods_receipt.warehouse_id
            elif batch.locations:
                slot_ids = [loc.storage_slot_id for loc in batch.locations if loc.storage_slot_id]
                if slot_ids:
                    wh_stmt = (
                        select(Chamber.warehouse_id)
                        .join(Floor, Floor.chamber_id == Chamber.id)
                        .join(StorageSlot, StorageSlot.floor_id == Floor.id)
                        .where(StorageSlot.id == slot_ids[0])
                        .limit(1)
                    )
                    resolved_wh_id = (await db.execute(wh_stmt)).scalar_one_or_none()

            # If warehouse filter was specified, skip batches not belonging to warehouse
            if warehouse_id and resolved_wh_id and resolved_wh_id != warehouse_id:
                skipped_count += 1
                continue

            # Check existing snapshot
            snap_query = (
                select(DailyStorageSnapshot)
                .where(
                    DailyStorageSnapshot.organization_id == org_id,
                    DailyStorageSnapshot.batch_id == batch.id,
                    DailyStorageSnapshot.snapshot_date == business_date,
                )
                .with_for_update()
            )
            existing_snap = (await db.execute(snap_query)).scalar_one_or_none()

            meta = {
                "batch_number": batch.batch_number,
                "received_date": batch.received_date.isoformat(),
                "is_depleted": is_depletion_event,
                "movement_count_to_date": movement_count,
                "last_movement_at": last_movement_at.isoformat() if last_movement_at else None,
                "timezone": tz_name,
                "cutoff_iso": cutoff_utc.isoformat(),
            }

            # Idempotent match check: if snapshot already matches closing_qty and recalculation is not forced, skip
            is_idempotent_match = (
                existing_snap is not None
                and existing_snap.closing_quantity == closing_qty
                and not force_recalculate
            )
            if is_idempotent_match:
                unchanged_count += 1
                continue

            # Conflict Check (Scope A / F-01 & F-03):
            # Check BEFORE both insertion and update branches!
            # A finalized billing run seals the entire customer billing period against retroactive mutation.
            is_conflict, run_num = await check_snapshot_finalized_billing_conflict(
                db=db,
                org_id=org_id,
                customer_id=batch.customer_id,
                snapshot_date=business_date,
            )
            if is_conflict:
                discrepancies.append({
                    "batch_id": str(batch.id),
                    "batch_number": batch.batch_number,
                    "snapshot_date": business_date.isoformat(),
                    "severity": "ERROR",
                    "code": "FINALIZED_RUN_CONFLICT",
                    "message": (
                        f"Snapshot on {business_date} falls within finalized billing run '{run_num}'. "
                        f"Refusing to alter finalized financial history. "
                        f"Existing: {existing_snap.closing_quantity if existing_snap else 'None'}, Reconstructed: {closing_qty}."
                    ),
                    "reconstructed_quantity": str(closing_qty),
                    "recorded_quantity": str(existing_snap.closing_quantity) if existing_snap else None,
                })
                skipped_count += 1
                continue

            if existing_snap:
                # Safe update for unfinalized snapshot
                existing_snap.closing_quantity = closing_qty
                existing_snap.reconciled_from_movements = True
                existing_snap.metadata_json = meta
                if resolved_wh_id:
                    existing_snap.warehouse_id = resolved_wh_id
                updated_count += 1
                if is_depletion_event:
                    depleted_count += 1
            else:
                new_snap = DailyStorageSnapshot(
                    organization_id=org_id,
                    customer_id=batch.customer_id,
                    warehouse_id=resolved_wh_id,
                    batch_id=batch.id,
                    snapshot_date=business_date,
                    closing_quantity=closing_qty,
                    unit=batch.unit.value,
                    commodity=batch.commodity,
                    reconciled_from_movements=True,
                    metadata_json=meta,
                )
                db.add(new_snap)
                created_count += 1
                if is_depletion_event:
                    depleted_count += 1

        await db.flush()

        return {
            "business_date": business_date.isoformat(),
            "total_batches_evaluated": len(candidate_batches),
            "snapshots_created": created_count,
            "snapshots_updated": updated_count,
            "snapshots_unchanged": unchanged_count,
            "depleted_snapshots_created": depleted_count,
            "batches_skipped": skipped_count,
            "discrepancies": discrepancies,
        }

    @staticmethod
    async def generate_snapshots_for_range(
        db: AsyncSession,
        org_id: uuid.UUID,
        start_date: date,
        end_date: date,
        user_id: Optional[uuid.UUID] = None,
        warehouse_id: Optional[uuid.UUID] = None,
        customer_id: Optional[uuid.UUID] = None,
        tz_name: str = DEFAULT_BUSINESS_TIMEZONE,
        force_recalculate: bool = False,
        commit_per_date: bool = False,
    ) -> Dict[str, Any]:
        """
        Generate daily storage snapshots over a bounded date range [start_date, end_date].
        Processes strictly day-by-day in chronological order.
        When commit_per_date=True, commits per business date to release batch row locks immediately
        and prevent lock bloat / starvation across long ranges (F-05).
        """
        if end_date < start_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="end_date must be greater than or equal to start_date.",
            )

        # Enforce maximum range ceiling (e.g. 366 days) to prevent runaway memory/transactions
        max_days = 366
        delta_days = (end_date - start_date).days + 1
        if delta_days > max_days:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Requested date range ({delta_days} days) exceeds maximum allowable ceiling of {max_days} days.",
            )

        daily_summaries: List[Dict[str, Any]] = []
        total_created = 0
        total_updated = 0
        total_unchanged = 0
        total_discrepancies: List[Dict[str, Any]] = []
        days_processed = 0

        curr = start_date
        while curr <= end_date:
            try:
                res = await DailyStorageSnapshotService.generate_snapshots_for_date(
                    db=db,
                    org_id=org_id,
                    business_date=curr,
                    user_id=user_id,
                    warehouse_id=warehouse_id,
                    customer_id=customer_id,
                    tz_name=tz_name,
                    force_recalculate=force_recalculate,
                )
                if commit_per_date:
                    await db.commit()
                daily_summaries.append(res)
                total_created += res["snapshots_created"]
                total_updated += res["snapshots_updated"]
                total_unchanged += res["snapshots_unchanged"]
                total_discrepancies.extend(res["discrepancies"])
                days_processed += 1
            except Exception as exc:
                if commit_per_date:
                    await db.rollback()
                total_discrepancies.append({
                    "batch_id": None,
                    "batch_number": None,
                    "snapshot_date": curr.isoformat(),
                    "severity": "CRITICAL",
                    "code": "RANGE_GENERATION_FAILED",
                    "message": f"Snapshot generation failed on {curr}: {str(exc)}",
                })
                break
            curr += timedelta(days=1)

        return {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "days_processed": days_processed,
            "total_snapshots_created": total_created,
            "total_snapshots_updated": total_updated,
            "total_snapshots_unchanged": total_unchanged,
            "total_discrepancies_count": len(total_discrepancies),
            "discrepancies": total_discrepancies,
            "daily_summaries": daily_summaries,
        }

    @staticmethod
    async def reconcile_current_inventory(
        db: AsyncSession,
        org_id: uuid.UUID,
        business_date: Optional[date] = None,
        warehouse_id: Optional[uuid.UUID] = None,
        customer_id: Optional[uuid.UUID] = None,
        tz_name: str = DEFAULT_BUSINESS_TIMEZONE,
    ) -> Dict[str, Any]:
        """
        Reconcile current physical inventory balances against reconstructed stock movement quantities.
        Verifies that for every batch:
            batch.current_quantity == sum(locations.current_quantity) == reconstructed_closing_qty
        """
        eval_date = business_date or date.today()

        filters = [
            InventoryBatch.organization_id == org_id,
            InventoryBatch.received_date <= eval_date,
        ]
        if customer_id:
            filters.append(InventoryBatch.customer_id == customer_id)

        stmt = (
            select(InventoryBatch)
            .options(
                selectinload(InventoryBatch.goods_receipt),
                selectinload(InventoryBatch.locations).selectinload(BatchLocation.storage_slot),
            )
            .where(and_(*filters))
            .order_by(InventoryBatch.batch_number.asc())
        )
        batches = list((await db.execute(stmt)).scalars().all())

        matched_count = 0
        discrepancy_count = 0
        discrepancies: List[Dict[str, Any]] = []

        for batch in batches:
            # Reconstruct from movements up to current eval_date
            reconstructed_qty, mov_count, last_mov_at, _, is_hist_complete, hist_err = (
                await DailyStorageSnapshotService.reconstruct_batch_closing_quantity(
                    db=db,
                    org_id=org_id,
                    batch_id=batch.id,
                    business_date=eval_date,
                    tz_name=tz_name,
                )
            )

            # Sum across physical locations
            loc_sum = sum(loc.current_quantity for loc in batch.locations)

            # If eval_date is today, compare against batch.current_quantity
            batch_qty = batch.current_quantity

            # Check three-way invariant and opening balance completeness
            is_match = (is_hist_complete and reconstructed_qty == batch_qty == loc_sum)

            if is_match:
                matched_count += 1
            else:
                discrepancy_count += 1
                discrepancies.append({
                    "batch_id": str(batch.id),
                    "batch_number": batch.batch_number,
                    "customer_id": str(batch.customer_id),
                    "status": batch.status.value,
                    "unit": batch.unit.value,
                    "reconstructed_movement_quantity": str(reconstructed_qty),
                    "batch_current_quantity": str(batch_qty),
                    "locations_sum_quantity": str(loc_sum),
                    "variance": str(reconstructed_qty - batch_qty),
                    "is_history_complete": is_hist_complete,
                    "history_error": hist_err,
                })

        return {
            "evaluation_date": eval_date.isoformat(),
            "total_batches_checked": len(batches),
            "matched_count": matched_count,
            "discrepancy_count": discrepancy_count,
            "discrepancies": discrepancies,
        }

    @staticmethod
    async def list_daily_storage_snapshots(
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: Optional[uuid.UUID] = None,
        warehouse_id: Optional[uuid.UUID] = None,
        batch_id: Optional[uuid.UUID] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Dict[str, Any]:
        """
        Query stored daily snapshots with filtering and pagination.
        """
        filters = [DailyStorageSnapshot.organization_id == org_id]
        if customer_id:
            filters.append(DailyStorageSnapshot.customer_id == customer_id)
        if warehouse_id:
            filters.append(DailyStorageSnapshot.warehouse_id == warehouse_id)
        if batch_id:
            filters.append(DailyStorageSnapshot.batch_id == batch_id)
        if start_date:
            filters.append(DailyStorageSnapshot.snapshot_date >= start_date)
        if end_date:
            filters.append(DailyStorageSnapshot.snapshot_date <= end_date)

        count_query = select(func.count(DailyStorageSnapshot.id)).where(and_(*filters))
        total = (await db.execute(count_query)).scalar_one()

        query = (
            select(DailyStorageSnapshot)
            .where(and_(*filters))
            .order_by(DailyStorageSnapshot.snapshot_date.desc(), DailyStorageSnapshot.created_at.desc())
            .offset(skip)
            .limit(limit)
        )
        items = list((await db.execute(query)).scalars().all())

        return {"items": items, "total": total}
