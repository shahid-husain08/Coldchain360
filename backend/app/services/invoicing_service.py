"""
Phase 4C.3.3: Invoicing Engine, Ledger Posting & Finalization Service.

Implements official commercial Tax Invoice and Credit Note generation,
atomic Indian Fiscal Year document numbering, place-of-supply resolution,
exact completing reversal reconciliation (F-OB-01), customer ledger posting,
and canonical lock ordering across approval, voiding, and finalization.
"""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Set, Tuple

from fastapi import HTTPException, status
from sqlalchemy import (
    select,
    update,
    func,
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models.billing import (
    BillableEvent,
    BillingChargeLine,
    BillingRun,
    CustomerLedgerEntry,
    Invoice,
    InvoiceLine,
    InvoiceSequence,
    InternalCreditAdjustment,
)
from app.models.customer import Customer
from app.models.organization import Organization
from app.models.enums import (
    BillableEventStatus,
    BillableEventType,
    BillingRunStatus,
    ChargeLineStatus,
    InvoiceStatus,
    InvoiceType,
    InternalAdjustmentStatus,
    LedgerEntryType,
    LedgerReferenceType,
    UserRole,
)


def compute_indian_fiscal_year(service_date: date) -> str:
    """
    Determine Indian Fiscal Year (April 1 to March 31).
    For example:
      2026-04-01 -> "2026-27"
      2027-03-31 -> "2026-27"
      2026-03-31 -> "2025-26"
    """
    cal_year = service_date.year
    if service_date.month >= 4:
        return f"{cal_year}-{(cal_year + 1) % 100:02d}"
    else:
        return f"{cal_year - 1}-{cal_year % 100:02d}"


class InvoicingService:
    """
    Invoicing Engine, Reversal Reconciliation & Customer Ledger Posting.
    Enforces canonical lock ordering:
      Customer -> BillingRun -> BillableEvent -> BillingChargeLine -> InvoiceSequence
    """

    @staticmethod
    def check_billing_write_permission(user_role: Optional[UserRole]) -> None:
        """
        Enforce RBAC write access: only OWNER and WAREHOUSE_MANAGER are permitted.
        """
        if user_role is not None and user_role not in (UserRole.OWNER, UserRole.WAREHOUSE_MANAGER):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="INSUFFICIENT_PERMISSIONS: Only OWNER or WAREHOUSE_MANAGER can approve, finalize, or void billing runs.",
            )

    async def acquire_customer_mutex(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: uuid.UUID,
    ) -> uuid.UUID:
        """
        Acquire canonical row-level mutex on Customer to serialize billing operations.
        Canonical Lock 1.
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

    async def allocate_next_invoice_number(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        invoice_type: InvoiceType,
        service_date: date,
    ) -> str:
        """
        Atomically allocate the next gap-free document number scoped by organization,
        fiscal year, and document type. Uses UPSERT (ON CONFLICT DO NOTHING) followed by
        SELECT ... FOR UPDATE to eliminate first-row initialization race conditions (C-01).
        """
        fy_str = compute_indian_fiscal_year(service_date)
        bind = db.get_bind()
        dialect_name = bind.dialect.name if bind is not None else "postgresql"
        insert_fn = sqlite_insert if dialect_name == "sqlite" else pg_insert

        # Step 1: Atomic UPSERT with ON CONFLICT DO NOTHING
        insert_stmt = (
            insert_fn(InvoiceSequence)
            .values(
                id=uuid.uuid4(),
                organization_id=org_id,
                fiscal_year=fy_str,
                invoice_type=invoice_type,
                last_number=0,
            )
            .on_conflict_do_nothing(
                index_elements=["organization_id", "fiscal_year", "invoice_type"]
            )
        )
        await db.execute(insert_stmt)

        # Step 2: Row-level lock FOR UPDATE
        select_stmt = (
            select(InvoiceSequence)
            .where(
                InvoiceSequence.organization_id == org_id,
                InvoiceSequence.fiscal_year == fy_str,
                InvoiceSequence.invoice_type == invoice_type,
            )
            .with_for_update()
        )
        seq = (await db.execute(select_stmt)).scalar_one()

        # Step 3: Increment counter
        seq.last_number += 1
        next_num = seq.last_number
        await db.flush()

        prefix = "INV" if invoice_type == InvoiceType.TAX_INVOICE else "CN"
        return f"{prefix}/{fy_str}/{next_num:04d}"

    def resolve_place_of_supply(
        self,
        org: Organization,
        customer: Customer,
        warehouse_state_code: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Determine Place of Supply under Section 12(3) IGST Act (Immovable Property Rule).
        Enforces fail-closed profile validation: raises 422 if tax profiles are incomplete (C-03).
        """
        # 1. Organization Profile Validation
        org_legal_name = (org.legal_name or org.name or "").strip()
        org_billing_address = (org.billing_address or org.registered_address or "").strip()
        org_state_code = (org.state_code or "").strip()
        org_gstin = (org.gstin or "").strip()

        if not org_legal_name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="ORGANIZATION_TAX_PROFILE_INCOMPLETE: Legal name is required for organization.",
            )
        if not org_billing_address:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="ORGANIZATION_TAX_PROFILE_INCOMPLETE: Billing address is required for organization.",
            )
        if not org_state_code or len(org_state_code) != 2:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="ORGANIZATION_TAX_PROFILE_INCOMPLETE: 2-digit state_code is required for organization.",
            )
        if not org_gstin or len(org_gstin) != 15:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="ORGANIZATION_TAX_PROFILE_INCOMPLETE: Valid 15-character GSTIN is required for organization.",
            )
        if org_gstin[:2] != org_state_code:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="ORGANIZATION_TAX_PROFILE_INCOMPLETE: Organization GSTIN state prefix does not match state_code.",
            )

        # 2. Customer Profile Validation
        customer_legal_name = (customer.legal_name or customer.name or "").strip()
        customer_billing_address = (customer.billing_address or customer.address or "").strip()
        customer_state_code = (customer.state_code or "").strip()
        customer_gstin = (customer.gstin or "").strip() if customer.gstin else None

        if not customer_legal_name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="CUSTOMER_TAX_PROFILE_INCOMPLETE: Legal name is required for customer.",
            )
        if not customer_billing_address:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="CUSTOMER_TAX_PROFILE_INCOMPLETE: Billing address is required for customer.",
            )
        if not customer_state_code or len(customer_state_code) != 2:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="CUSTOMER_TAX_PROFILE_INCOMPLETE: 2-digit state_code is required for customer.",
            )
        if customer_gstin:
            if len(customer_gstin) != 15 or customer_gstin[:2] != customer_state_code:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="CUSTOMER_TAX_PROFILE_INCOMPLETE: Customer GSTIN state prefix does not match state_code.",
                )

        # 3. Warehouse Location & Place of Supply
        pos_state_code = (warehouse_state_code or org_state_code).strip()
        is_inter_state = (pos_state_code != customer_state_code)

        return {
            "org_legal_name": org_legal_name,
            "org_trade_name": org.trade_name,
            "org_gstin": org_gstin,
            "org_pan": org.pan,
            "org_state_code": org_state_code,
            "org_billing_address": org_billing_address,
            "customer_legal_name": customer_legal_name,
            "customer_trade_name": customer.trade_name,
            "customer_gstin": customer_gstin,
            "customer_pan": customer.pan,
            "customer_state_code": customer_state_code,
            "customer_billing_address": customer_billing_address,
            "place_of_supply_state_code": pos_state_code,
            "is_inter_state": is_inter_state,
        }

    async def reconcile_completing_reversals(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        run_id: uuid.UUID,
    ) -> None:
        """
        Lineage-based reversal reconciliation algorithm (AUD-3-02 / C-04 / F-OB-01).
        When the cumulative returned quantity of an event equals the original parent
        line quantity, absorbs residual rounding discrepancies so cumulative credit
        exactly negates the parent charge (zero paisa leakage).

        Strictly separates:
          A. Prior finalized reversals (status == BILLED, billing_run_id != run_id)
          B. Current-run reversal lines (grouped by parent event, with stable sibling ordering)
        """
        # Fetch all reversal charge lines in the current run
        stmt = (
            select(BillingChargeLine)
            .join(BillableEvent, BillableEvent.id == BillingChargeLine.billable_event_id)
            .where(
                BillingChargeLine.organization_id == org_id,
                BillingChargeLine.billing_run_id == run_id,
                BillingChargeLine.status != ChargeLineStatus.CANCELLED,
                BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
            )
            .order_by(BillingChargeLine.created_at.asc(), BillingChargeLine.id.asc())
            .with_for_update()
        )
        reversal_lines = (await db.execute(stmt)).scalars().all()
        if not reversal_lines:
            return

        # Group current-run reversal lines by parent_event_id
        lines_by_parent: Dict[uuid.UUID, List[BillingChargeLine]] = {}
        for rev_line in reversal_lines:
            rev_event = (await db.execute(
                select(BillableEvent).where(BillableEvent.id == rev_line.billable_event_id)
            )).scalar_one()

            if not rev_event.parent_event_id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"PARENT_CHARGE_NOT_FOUND: Reversal event {rev_event.id} missing parent_event_id.",
                )
            lines_by_parent.setdefault(rev_event.parent_event_id, []).append(rev_line)

        for parent_event_id, current_sibling_lines in lines_by_parent.items():
            # Sort sibling lines deterministically (created_at, then id)
            current_sibling_lines.sort(
                key=lambda l: (l.created_at or datetime.min.replace(tzinfo=timezone.utc), str(l.id))
            )
            # Lock and fetch parent charge line
            parent_line = (await db.execute(
                select(BillingChargeLine)
                .where(
                    BillingChargeLine.organization_id == org_id,
                    BillingChargeLine.billable_event_id == parent_event_id,
                    BillingChargeLine.status != ChargeLineStatus.CANCELLED,
                )
                .with_for_update()
            )).scalar_one_or_none()

            if not parent_line:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"PARENT_CHARGE_NOT_FOUND: Parent charge line not found for parent event {parent_event_id}.",
                )

            # Query PRIOR FINALIZED reversals strictly (status == BILLED, billing_run_id != run_id)
            stmt_prior = (
                select(
                    func.coalesce(func.sum(func.abs(BillingChargeLine.quantity)), Decimal("0.00")),
                    func.coalesce(func.sum(BillingChargeLine.subtotal), Decimal("0.00")),
                    func.coalesce(func.sum(BillingChargeLine.tax_amount), Decimal("0.00")),
                    func.coalesce(func.sum(BillingChargeLine.total_amount), Decimal("0.00")),
                )
                .join(BillableEvent, BillableEvent.id == BillingChargeLine.billable_event_id)
                .where(
                    BillingChargeLine.organization_id == org_id,
                    BillingChargeLine.status == ChargeLineStatus.BILLED,  # Strictly finalized
                    BillingChargeLine.billing_run_id != run_id,          # Strictly prior runs
                    BillableEvent.parent_event_id == parent_event_id,
                    BillableEvent.event_type == BillableEventType.HANDLING_REVERSAL,
                )
            )
            prior_res = (await db.execute(stmt_prior)).one()
            prior_qty = Decimal(str(prior_res[0]))
            prior_subtotal = Decimal(str(prior_res[1]))
            prior_tax = Decimal(str(prior_res[2]))
            prior_total = Decimal(str(prior_res[3]))

            current_qty_sum = sum(abs(Decimal(str(l.quantity))) for l in current_sibling_lines)
            total_reversed_qty = prior_qty + current_qty_sum

            # Strict Over-Return Guard
            if total_reversed_qty > Decimal(str(parent_line.quantity)):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"CUMULATIVE_REVERSAL_EXCEEDED: Cumulative reversed quantity ({total_reversed_qty}) "
                        f"exceeds original billed quantity ({parent_line.quantity}) on parent line {parent_line.id}."
                    ),
                )

            # Completing Reversal Exact Monetary Absorption
            if total_reversed_qty == Decimal(str(parent_line.quantity)):
                target_subtotal = -parent_line.subtotal
                target_tax = -parent_line.tax_amount
                target_total = -parent_line.total_amount

                rem_subtotal = target_subtotal - prior_subtotal
                rem_tax = target_tax - prior_tax
                rem_total = target_total - prior_total

                if len(current_sibling_lines) == 1:
                    only_line = current_sibling_lines[0]
                    only_line.subtotal = rem_subtotal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    only_line.tax_amount = rem_tax.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    only_line.total_amount = rem_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                else:
                    # Sibling lines: lines 0 .. k-2 keep their standard calculations;
                    # final sibling line absorbs the remaining residual
                    sum_sibling_sub = sum((l.subtotal for l in current_sibling_lines[:-1]), Decimal("0.00"))
                    sum_sibling_tax = sum((l.tax_amount for l in current_sibling_lines[:-1]), Decimal("0.00"))
                    sum_sibling_tot = sum((l.total_amount for l in current_sibling_lines[:-1]), Decimal("0.00"))

                    final_line = current_sibling_lines[-1]
                    final_line.subtotal = (rem_subtotal - sum_sibling_sub).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    final_line.tax_amount = (rem_tax - sum_sibling_tax).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    final_line.total_amount = (rem_total - sum_sibling_tot).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

                # Assert invariant: prior + current exactly negates parent
                cur_sub = sum((l.subtotal for l in current_sibling_lines), Decimal("0.00"))
                cur_tax = sum((l.tax_amount for l in current_sibling_lines), Decimal("0.00"))
                cur_tot = sum((l.total_amount for l in current_sibling_lines), Decimal("0.00"))
                assert (prior_subtotal + cur_sub) == target_subtotal, "Subtotal residual discrepancy"
                assert (prior_tax + cur_tax) == target_tax, "Tax residual discrepancy"
                assert (prior_total + cur_tot) == target_total, "Total residual discrepancy"

        await db.flush()

    async def post_customer_ledger_entry(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: uuid.UUID,
        entry_type: LedgerEntryType,
        reference_type: LedgerReferenceType,
        reference_id: Optional[uuid.UUID],
        amount: Decimal,
        description: str,
        user_id: Optional[uuid.UUID] = None,
        entry_date: Optional[date] = None,
    ) -> CustomerLedgerEntry:
        """
        Append an immutable row to customer_ledger_entries.
        Strictly enforces:
          - amount > 0 (strictly positive magnitude)
          - running_balance serialization under customer mutex
        """
        amount_dec = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if amount_dec <= Decimal("0.00"):
            raise ValueError("Ledger entry amount must be strictly positive.")

        # Query latest running balance for this customer
        stmt_latest = (
            select(CustomerLedgerEntry)
            .where(
                CustomerLedgerEntry.organization_id == org_id,
                CustomerLedgerEntry.customer_id == customer_id,
            )
            .order_by(CustomerLedgerEntry.created_at.desc(), CustomerLedgerEntry.id.desc())
            .limit(1)
        )
        latest_entry = (await db.execute(stmt_latest)).scalar_one_or_none()
        prev_balance = latest_entry.running_balance if latest_entry else Decimal("0.00")

        if entry_type == LedgerEntryType.DEBIT:
            new_balance = prev_balance + amount_dec
        else:
            new_balance = prev_balance - amount_dec

        new_balance = new_balance.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        entry = CustomerLedgerEntry(
            id=uuid.uuid4(),
            organization_id=org_id,
            customer_id=customer_id,
            entry_date=entry_date or date.today(),
            entry_type=entry_type,
            reference_type=reference_type,
            reference_id=reference_id,
            amount=amount_dec,
            running_balance=new_balance,
            description=description,
            created_by_user_id=user_id,
            created_at=datetime.now(timezone.utc),
        )
        db.add(entry)
        await db.flush()
        return entry

    async def approve_billing_run(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        run_id: uuid.UUID,
        user_id: uuid.UUID,
        user_role: Optional[UserRole] = None,
    ) -> BillingRun:
        """
        Approve a CALCULATED billing run under canonical lock hierarchy:
          1. Customer mutex
          2. BillingRun FOR UPDATE
        """
        self.check_billing_write_permission(user_role)

        # 1. Unlocked metadata lookup
        stmt_meta = select(BillingRun.customer_id, BillingRun.status).where(
            BillingRun.organization_id == org_id,
            BillingRun.id == run_id,
        )
        meta = (await db.execute(stmt_meta)).one_or_none()
        if not meta:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="BILLING_RUN_NOT_FOUND",
            )
        customer_id, run_status = meta

        if run_status == BillingRunStatus.FINALIZED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="BILLING_RUN_IMMUTABLE: Cannot approve an already FINALIZED run.",
            )
        if run_status == BillingRunStatus.VOIDED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="BILLING_RUN_VOIDED: Cannot approve a VOIDED run.",
            )
        if run_status not in (BillingRunStatus.CALCULATED, BillingRunStatus.APPROVED):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"INVALID_STATUS_FOR_APPROVAL: Run status must be CALCULATED to approve (current: {run_status.value}).",
            )

        # 2. Lock 1: Customer mutex
        await self.acquire_customer_mutex(db, org_id, customer_id)

        # 3. Lock 2: BillingRun FOR UPDATE
        stmt_run = (
            select(BillingRun)
            .where(
                BillingRun.organization_id == org_id,
                BillingRun.id == run_id,
            )
            .with_for_update()
        )
        run = (await db.execute(stmt_run)).scalar_one()

        # Re-verify under lock
        if run.status == BillingRunStatus.FINALIZED:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="BILLING_RUN_IMMUTABLE")
        if run.status == BillingRunStatus.VOIDED:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="BILLING_RUN_VOIDED")

        run.status = BillingRunStatus.APPROVED
        run.approved_by_user_id = user_id
        run.approved_at = datetime.now(timezone.utc)
        await db.flush()
        return run

    async def void_billing_run(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        run_id: uuid.UUID,
        user_id: uuid.UUID,
        reason: str,
        user_role: Optional[UserRole] = None,
    ) -> BillingRun:
        """
        Void a billing run with canonical lock order:
          Customer -> BillingRun -> BillableEvent -> BillingChargeLine
        Cancels active charge lines, resets eligible BillableEvents from CALCULATED to PENDING,
        and liberates the partial unique index uq_charge_lines_active_event (C-02 / F-OB-02).
        """
        self.check_billing_write_permission(user_role)

        # Step 1: Unlocked Metadata Lookup
        pre_query = select(BillingRun.customer_id, BillingRun.status).where(
            BillingRun.organization_id == org_id,
            BillingRun.id == run_id,
        )
        run_meta = (await db.execute(pre_query)).one_or_none()
        if not run_meta:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="BILLING_RUN_NOT_FOUND")

        customer_id, run_status = run_meta
        if run_status == BillingRunStatus.FINALIZED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="FINALIZED_RUN_CANNOT_BE_VOIDED: Finalized runs have issued tax invoices and ledger postings. Issue a Credit Note instead.",
            )
        if run_status == BillingRunStatus.VOIDED:
            return (await db.execute(select(BillingRun).where(BillingRun.id == run_id))).scalar_one()

        # Step 2: Lock 1 — Customer Mutex (Acquired First)
        await self.acquire_customer_mutex(db, org_id, customer_id)

        # Step 3: Lock 2 — BillingRun (Acquired Second)
        run = (await db.execute(
            select(BillingRun).where(
                BillingRun.organization_id == org_id,
                BillingRun.id == run_id,
            ).with_for_update()
        )).scalar_one()

        # Re-verify status under lock
        if run.status == BillingRunStatus.FINALIZED:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="BILLING_RUN_IMMUTABLE")
        if run.status == BillingRunStatus.VOIDED:
            return run

        # Step 4: Lock 3 & 4 — Cancel Charge Lines & Identify Events
        charge_stmt = (
            update(BillingChargeLine)
            .where(
                BillingChargeLine.organization_id == org_id,
                BillingChargeLine.billing_run_id == run_id,
                BillingChargeLine.status != ChargeLineStatus.CANCELLED,
            )
            .values(status=ChargeLineStatus.CANCELLED)
            .returning(BillingChargeLine.billable_event_id)
        )
        res = await db.execute(charge_stmt)
        affected_event_ids = [r[0] for r in res.fetchall() if r[0] is not None]

        # Step 5: Reset Linked Events from CALCULATED to PENDING
        if affected_event_ids:
            await db.execute(
                update(BillableEvent)
                .where(
                    BillableEvent.organization_id == org_id,
                    BillableEvent.id.in_(affected_event_ids),
                    BillableEvent.status == BillableEventStatus.CALCULATED,
                )
                .values(status=BillableEventStatus.PENDING)
            )

        # Step 6: Update Run Header with Structured Audit Fields
        run.status = BillingRunStatus.VOIDED
        run.voided_by_user_id = user_id
        run.voided_at = datetime.now(timezone.utc)
        run.void_reason = reason

        await db.flush()
        return run

    async def finalize_billing_run(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        run_id: uuid.UUID,
        user_id: uuid.UUID,
        warehouse_state_code: Optional[str] = None,
        user_role: Optional[UserRole] = None,
    ) -> Dict[str, Any]:
        """
        Finalize an APPROVED billing run.
        Enforces canonical lock order:
          Customer -> BillingRun -> BillableEvent -> BillingChargeLine -> InvoiceSequence

        Decision tree:
          - total_amount == 0: ZERO_BALANCE_FINALIZED, no invoice, no ledger entry.
          - total_amount > 0: TAX_INVOICE, snapshots, ledger DEBIT.
          - total_amount < 0:
              - Single parent invoice linkage: CREDIT_NOTE, snapshots, ledger CREDIT.
              - Multi-invoice/unlinked: Internal ledger CREDIT [PENDING_CA_RECONCILIATION].
        """
        self.check_billing_write_permission(user_role)

        # Step 1: Unlocked metadata lookup
        stmt_meta = select(BillingRun.customer_id, BillingRun.status).where(
            BillingRun.organization_id == org_id,
            BillingRun.id == run_id,
        )
        meta = (await db.execute(stmt_meta)).one_or_none()
        if not meta:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="BILLING_RUN_NOT_FOUND")

        customer_id, run_status = meta
        if run_status == BillingRunStatus.FINALIZED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="BILLING_RUN_ALREADY_FINALIZED: Run has already been finalized and issued.",
            )
        if run_status == BillingRunStatus.VOIDED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="BILLING_RUN_VOIDED: Cannot finalize a voided run.",
            )
        if run_status != BillingRunStatus.APPROVED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"INVALID_STATUS_FOR_FINALIZATION: Run status must be APPROVED to finalize (current: {run_status.value}).",
            )

        # Step 2: Lock 1 — Customer Mutex (Acquired First)
        await self.acquire_customer_mutex(db, org_id, customer_id)

        # Step 3: Lock 2 — BillingRun (Acquired Second)
        run = (await db.execute(
            select(BillingRun).where(
                BillingRun.organization_id == org_id,
                BillingRun.id == run_id,
            ).with_for_update()
        )).scalar_one()

        # Re-verify under lock
        if run.status == BillingRunStatus.FINALIZED:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="BILLING_RUN_ALREADY_FINALIZED")
        if run.status != BillingRunStatus.APPROVED:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="INVALID_STATUS_FOR_FINALIZATION")

        # Step 4: Lock 3 & 4 — Reconcile Reversals & Lock Charge Lines
        await self.reconcile_completing_reversals(db, org_id, run_id)

        charge_lines = (await db.execute(
            select(BillingChargeLine)
            .where(
                BillingChargeLine.organization_id == org_id,
                BillingChargeLine.billing_run_id == run_id,
                BillingChargeLine.status != ChargeLineStatus.CANCELLED,
            )
            .order_by(BillingChargeLine.created_at.asc(), BillingChargeLine.id.asc())
            .with_for_update()
        )).scalars().all()

        # Recalculate run header sums from active lines
        run_subtotal = sum((l.subtotal for l in charge_lines), Decimal("0.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        run_tax_amount = sum((l.tax_amount for l in charge_lines), Decimal("0.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        run_total_amount = sum((l.total_amount for l in charge_lines), Decimal("0.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        run.subtotal = run_subtotal
        run.tax_amount = run_tax_amount
        run.total_amount = run_total_amount

        # Step 5: Fetch Organization and Customer profiles for validation and freezing
        org = (await db.execute(select(Organization).where(Organization.id == org_id))).scalar_one_or_none()
        if not org:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ORGANIZATION_NOT_FOUND")

        customer = (await db.execute(
            select(Customer).where(
                Customer.organization_id == org_id,
                Customer.id == customer_id,
            )
        )).scalar_one_or_none()
        if not customer:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="CUSTOMER_NOT_FOUND")

        tax_meta = self.resolve_place_of_supply(org, customer, warehouse_state_code)

        # Step 6: Branch Evaluation
        # --- Branch 1: Zero-Balance Run ---
        if run.total_amount == Decimal("0.00"):
            for cl in charge_lines:
                cl.status = ChargeLineStatus.BILLED

            event_ids = [cl.billable_event_id for cl in charge_lines if cl.billable_event_id is not None]
            if event_ids:
                await db.execute(
                    update(BillableEvent)
                    .where(
                        BillableEvent.organization_id == org_id,
                        BillableEvent.id.in_(event_ids),
                    )
                    .values(status=BillableEventStatus.BILLED)
                )

            run.status = BillingRunStatus.FINALIZED
            run.finalized_by_user_id = user_id
            run.finalized_at = datetime.now(timezone.utc)
            run.zero_balance_audit = "ZERO_BALANCE_FINALIZED"

            await db.flush()
            return {
                "billing_run": run,
                "invoice": None,
                "ledger_entry": None,
                "zero_balance": True,
            }

        # --- Branch 2: Positive Run (TAX_INVOICE) ---
        elif run.total_amount > Decimal("0.00"):
            # Lock 5: Allocate invoice number
            inv_number = await self.allocate_next_invoice_number(
                db=db,
                org_id=org_id,
                invoice_type=InvoiceType.TAX_INVOICE,
                service_date=run.period_end,
            )

            is_inter_state = tax_meta["is_inter_state"]
            line_records = []
            tot_cgst = Decimal("0.00")
            tot_sgst = Decimal("0.00")
            tot_igst = Decimal("0.00")

            for idx, cl in enumerate(charge_lines, start=1):
                if is_inter_state:
                    l_cgst_rate = Decimal("0.00")
                    l_cgst_amt = Decimal("0.00")
                    l_sgst_rate = Decimal("0.00")
                    l_sgst_amt = Decimal("0.00")
                    l_igst_rate = (cl.tax_rate or Decimal("0.00")).quantize(Decimal("0.01"))
                    l_igst_amt = cl.tax_amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                else:
                    base_tax_rate = cl.tax_rate or Decimal("0.00")
                    l_cgst_rate = (base_tax_rate / Decimal("2.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    l_sgst_rate = (base_tax_rate - l_cgst_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    l_cgst_amt = (cl.tax_amount / Decimal("2.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    l_sgst_amt = (cl.tax_amount - l_cgst_amt).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    l_igst_rate = Decimal("0.00")
                    l_igst_amt = Decimal("0.00")

                tot_cgst += l_cgst_amt
                tot_sgst += l_sgst_amt
                tot_igst += l_igst_amt

                line_records.append((idx, cl, l_cgst_rate, l_cgst_amt, l_sgst_rate, l_sgst_amt, l_igst_rate, l_igst_amt))

            total_tax_amount = tot_cgst + tot_sgst + tot_igst
            total_invoice_amount = run_subtotal + total_tax_amount

            invoice_date = date.today()
            credit_days = customer.credit_period_days if (customer.credit_period_days and customer.credit_period_days > 0) else 15
            due_date = invoice_date + timedelta(days=credit_days)

            invoice = Invoice(
                id=uuid.uuid4(),
                organization_id=org_id,
                billing_run_id=run_id,
                customer_id=customer_id,
                original_invoice_id=None,
                invoice_number=inv_number,
                invoice_type=InvoiceType.TAX_INVOICE,
                status=InvoiceStatus.ISSUED,
                invoice_date=invoice_date,
                due_date=due_date,
                currency="INR",
                period_start=run.period_start,
                period_end=run.period_end,
                subtotal=run_subtotal,
                cgst_amount=tot_cgst,
                sgst_amount=tot_sgst,
                igst_amount=tot_igst,
                total_tax_amount=total_tax_amount,
                total_amount=total_invoice_amount,
                paid_amount=Decimal("0.00"),
                balance_due=total_invoice_amount,
                customer_legal_name=tax_meta["customer_legal_name"],
                customer_trade_name=tax_meta["customer_trade_name"],
                customer_gstin=tax_meta["customer_gstin"],
                customer_pan=tax_meta["customer_pan"],
                customer_state_code=tax_meta["customer_state_code"],
                customer_billing_address=tax_meta["customer_billing_address"],
                org_legal_name=tax_meta["org_legal_name"],
                org_trade_name=tax_meta["org_trade_name"],
                org_gstin=tax_meta["org_gstin"],
                org_pan=tax_meta["org_pan"],
                org_state_code=tax_meta["org_state_code"],
                org_billing_address=tax_meta["org_billing_address"],
                place_of_supply_state_code=tax_meta["place_of_supply_state_code"],
                is_inter_state=tax_meta["is_inter_state"],
                issued_by_user_id=user_id,
                issued_at=datetime.now(timezone.utc),
                notes=run.notes,
            )
            db.add(invoice)
            await db.flush()

            # Add invoice lines
            for idx, cl, cgst_r, cgst_a, sgst_r, sgst_a, igst_r, igst_a in line_records:
                inv_line = InvoiceLine(
                    id=uuid.uuid4(),
                    organization_id=org_id,
                    invoice_id=invoice.id,
                    charge_line_id=cl.id,
                    line_number=idx,
                    charge_type=cl.charge_type,
                    sac_code="996721",
                    description=cl.description,
                    commodity=cl.commodity,
                    batch_number=cl.batch_number,
                    quantity=cl.quantity,
                    unit=cl.unit,
                    days_billed=cl.days_billed,
                    unit_rate=cl.unit_rate,
                    rate_basis=cl.rate_basis,
                    subtotal=cl.subtotal,
                    tax_category=cl.tax_category,
                    tax_rate=cl.tax_rate,
                    cgst_rate=cgst_r,
                    cgst_amount=cgst_a,
                    sgst_rate=sgst_r,
                    sgst_amount=sgst_a,
                    igst_rate=igst_r,
                    igst_amount=igst_a,
                    tax_amount=cl.tax_amount,
                    total_amount=cl.total_amount,
                )
                db.add(inv_line)
                cl.status = ChargeLineStatus.BILLED

            # Mark billable events BILLED
            event_ids = [cl.billable_event_id for cl in charge_lines if cl.billable_event_id is not None]
            if event_ids:
                await db.execute(
                    update(BillableEvent)
                    .where(
                        BillableEvent.organization_id == org_id,
                        BillableEvent.id.in_(event_ids),
                    )
                    .values(status=BillableEventStatus.BILLED)
                )

            # Post Customer Ledger Entry (DEBIT)
            ledger_entry = await self.post_customer_ledger_entry(
                db=db,
                org_id=org_id,
                customer_id=customer_id,
                entry_type=LedgerEntryType.DEBIT,
                reference_type=LedgerReferenceType.INVOICE,
                reference_id=invoice.id,
                amount=invoice.total_amount,
                description=f"Tax Invoice {invoice.invoice_number}",
                user_id=user_id,
                entry_date=invoice.invoice_date,
            )

            run.status = BillingRunStatus.FINALIZED
            run.finalized_by_user_id = user_id
            run.finalized_at = datetime.now(timezone.utc)
            await db.flush()

            return {
                "billing_run": run,
                "invoice": invoice,
                "ledger_entry": ledger_entry,
                "zero_balance": False,
            }

        # --- Branch 3: Negative Run (total_amount < 0.00) ---
        else:
            # AUD-3-03: Strict Statutory Credit Note Eligibility Evaluation
            # A statutory Credit Note may be issued ONLY when:
            # 1. Every active charge line contributing to the negative run is a valid reversal line.
            # 2. Every such reversal line traces through its event and parent charge line to an issued invoice.
            # 3. All lines in the run trace to the EXACT SAME original invoice.
            # 4. No manual, unlinked, unrelated, or otherwise ineligible credit line is present.
            # 5. The original invoice belongs to the same organization, customer, and currency.
            eligible_for_statutory_cn = True
            target_original_invoice_id: Optional[uuid.UUID] = None

            if not charge_lines:
                eligible_for_statutory_cn = False

            for cl in charge_lines:
                # Must be linked to a billable event
                if not cl.billable_event_id:
                    eligible_for_statutory_cn = False
                    break

                # Must be a HANDLING_REVERSAL event with parent_event_id
                rev_ev = (await db.execute(
                    select(BillableEvent).where(
                        BillableEvent.organization_id == org_id,
                        BillableEvent.id == cl.billable_event_id,
                    )
                )).scalar_one_or_none()

                if not rev_ev or rev_ev.event_type != BillableEventType.HANDLING_REVERSAL or not rev_ev.parent_event_id:
                    eligible_for_statutory_cn = False
                    break

                # Must find parent charge line
                p_line = (await db.execute(
                    select(BillingChargeLine).where(
                        BillingChargeLine.organization_id == org_id,
                        BillingChargeLine.billable_event_id == rev_ev.parent_event_id,
                        BillingChargeLine.status != ChargeLineStatus.CANCELLED,
                    )
                )).scalar_one_or_none()

                if not p_line:
                    eligible_for_statutory_cn = False
                    break

                # Parent charge line must have been invoiced
                p_inv_line = (await db.execute(
                    select(InvoiceLine).where(
                        InvoiceLine.organization_id == org_id,
                        InvoiceLine.charge_line_id == p_line.id,
                    )
                )).scalar_one_or_none()

                if not p_inv_line or not p_inv_line.invoice_id:
                    eligible_for_statutory_cn = False
                    break

                # All lines must trace to the identical original invoice id
                if target_original_invoice_id is None:
                    target_original_invoice_id = p_inv_line.invoice_id
                elif target_original_invoice_id != p_inv_line.invoice_id:
                    eligible_for_statutory_cn = False
                    break

            # Verify target original invoice tenant, customer, currency
            if eligible_for_statutory_cn and target_original_invoice_id:
                orig_inv = (await db.execute(
                    select(Invoice).where(
                        Invoice.organization_id == org_id,
                        Invoice.customer_id == customer_id,
                        Invoice.id == target_original_invoice_id,
                    )
                )).scalar_one_or_none()
                if not orig_inv or orig_inv.currency != "INR":
                    eligible_for_statutory_cn = False

            # Case A: 100% of negative charge lines validly trace to the exact same original invoice
            if eligible_for_statutory_cn and target_original_invoice_id:
                original_invoice_id = target_original_invoice_id

                inv_number = await self.allocate_next_invoice_number(
                    db=db,
                    org_id=org_id,
                    invoice_type=InvoiceType.CREDIT_NOTE,
                    service_date=run.period_end,
                )

                is_inter_state = tax_meta["is_inter_state"]
                line_records = []
                tot_cgst = Decimal("0.00")
                tot_sgst = Decimal("0.00")
                tot_igst = Decimal("0.00")

                for idx, cl in enumerate(charge_lines, start=1):
                    if is_inter_state:
                        l_cgst_rate = Decimal("0.00")
                        l_cgst_amt = Decimal("0.00")
                        l_sgst_rate = Decimal("0.00")
                        l_sgst_amt = Decimal("0.00")
                        l_igst_rate = (cl.tax_rate or Decimal("0.00")).quantize(Decimal("0.01"))
                        l_igst_amt = cl.tax_amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    else:
                        base_tax_rate = cl.tax_rate or Decimal("0.00")
                        l_cgst_rate = (base_tax_rate / Decimal("2.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                        l_sgst_rate = (base_tax_rate - l_cgst_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                        l_cgst_amt = (cl.tax_amount / Decimal("2.00")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                        l_sgst_amt = (cl.tax_amount - l_cgst_amt).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                        l_igst_rate = Decimal("0.00")
                        l_igst_amt = Decimal("0.00")

                    tot_cgst += l_cgst_amt
                    tot_sgst += l_sgst_amt
                    tot_igst += l_igst_amt

                    line_records.append((idx, cl, l_cgst_rate, l_cgst_amt, l_sgst_rate, l_sgst_amt, l_igst_rate, l_igst_amt))

                total_tax_amount = tot_cgst + tot_sgst + tot_igst
                total_invoice_amount = run_subtotal + total_tax_amount

                invoice_date = date.today()
                due_date = invoice_date

                invoice = Invoice(
                    id=uuid.uuid4(),
                    organization_id=org_id,
                    billing_run_id=run_id,
                    customer_id=customer_id,
                    original_invoice_id=original_invoice_id,
                    invoice_number=inv_number,
                    invoice_type=InvoiceType.CREDIT_NOTE,
                    status=InvoiceStatus.ISSUED,
                    invoice_date=invoice_date,
                    due_date=due_date,
                    currency="INR",
                    period_start=run.period_start,
                    period_end=run.period_end,
                    subtotal=run_subtotal,
                    cgst_amount=tot_cgst,
                    sgst_amount=tot_sgst,
                    igst_amount=tot_igst,
                    total_tax_amount=total_tax_amount,
                    total_amount=total_invoice_amount,
                    paid_amount=Decimal("0.00"),
                    balance_due=total_invoice_amount,
                    customer_legal_name=tax_meta["customer_legal_name"],
                    customer_trade_name=tax_meta["customer_trade_name"],
                    customer_gstin=tax_meta["customer_gstin"],
                    customer_pan=tax_meta["customer_pan"],
                    customer_state_code=tax_meta["customer_state_code"],
                    customer_billing_address=tax_meta["customer_billing_address"],
                    org_legal_name=tax_meta["org_legal_name"],
                    org_trade_name=tax_meta["org_trade_name"],
                    org_gstin=tax_meta["org_gstin"],
                    org_pan=tax_meta["org_pan"],
                    org_state_code=tax_meta["org_state_code"],
                    org_billing_address=tax_meta["org_billing_address"],
                    place_of_supply_state_code=tax_meta["place_of_supply_state_code"],
                    is_inter_state=tax_meta["is_inter_state"],
                    issued_by_user_id=user_id,
                    issued_at=datetime.now(timezone.utc),
                    notes=run.notes,
                )
                db.add(invoice)
                await db.flush()

                for idx, cl, cgst_r, cgst_a, sgst_r, sgst_a, igst_r, igst_a in line_records:
                    inv_line = InvoiceLine(
                        id=uuid.uuid4(),
                        organization_id=org_id,
                        invoice_id=invoice.id,
                        charge_line_id=cl.id,
                        line_number=idx,
                        charge_type=cl.charge_type,
                        sac_code="996721",
                        description=cl.description,
                        commodity=cl.commodity,
                        batch_number=cl.batch_number,
                        quantity=cl.quantity,
                        unit=cl.unit,
                        days_billed=cl.days_billed,
                        unit_rate=cl.unit_rate,
                        rate_basis=cl.rate_basis,
                        subtotal=cl.subtotal,
                        tax_category=cl.tax_category,
                        tax_rate=cl.tax_rate,
                        cgst_rate=cgst_r,
                        cgst_amount=cgst_a,
                        sgst_rate=sgst_r,
                        sgst_amount=sgst_a,
                        igst_rate=igst_r,
                        igst_amount=igst_a,
                        tax_amount=cl.tax_amount,
                        total_amount=cl.total_amount,
                    )
                    db.add(inv_line)
                    cl.status = ChargeLineStatus.BILLED

                event_ids = [cl.billable_event_id for cl in charge_lines if cl.billable_event_id is not None]
                if event_ids:
                    await db.execute(
                        update(BillableEvent)
                        .where(
                            BillableEvent.organization_id == org_id,
                            BillableEvent.id.in_(event_ids),
                        )
                        .values(status=BillableEventStatus.BILLED)
                    )

                # Post Customer Ledger Entry (CREDIT) with abs(invoice.total_amount)
                ledger_entry = await self.post_customer_ledger_entry(
                    db=db,
                    org_id=org_id,
                    customer_id=customer_id,
                    entry_type=LedgerEntryType.CREDIT,
                    reference_type=LedgerReferenceType.CREDIT_NOTE,
                    reference_id=invoice.id,
                    amount=abs(invoice.total_amount),
                    description=f"Credit Note {invoice.invoice_number}",
                    user_id=user_id,
                    entry_date=invoice.invoice_date,
                )

                run.status = BillingRunStatus.FINALIZED
                run.finalized_by_user_id = user_id
                run.finalized_at = datetime.now(timezone.utc)
                await db.flush()

                return {
                    "billing_run": run,
                    "invoice": invoice,
                    "internal_credit_adjustment": None,
                    "ledger_entry": ledger_entry,
                    "zero_balance": False,
                }

            # Case B: Multi-invoice, unlinked, or mixed reversals (AUD-3-01 Structured Persistence)
            else:
                for cl in charge_lines:
                    cl.status = ChargeLineStatus.BILLED

                event_ids = [cl.billable_event_id for cl in charge_lines if cl.billable_event_id is not None]
                if event_ids:
                    await db.execute(
                        update(BillableEvent)
                        .where(
                            BillableEvent.organization_id == org_id,
                            BillableEvent.id.in_(event_ids),
                        )
                        .values(status=BillableEventStatus.BILLED)
                    )

                fy_str = compute_indian_fiscal_year(run.period_end)
                adj_number = f"ICA/{fy_str}/{run.run_number}"
                adj_amount = abs(run.total_amount)

                # 1. Create durable InternalCreditAdjustment record (AUD-3-01)
                ica = InternalCreditAdjustment(
                    id=uuid.uuid4(),
                    organization_id=org_id,
                    customer_id=customer_id,
                    billing_run_id=run.id,
                    adjustment_number=adj_number,
                    status=InternalAdjustmentStatus.PENDING_CA_RECONCILIATION,
                    amount=adj_amount,
                    currency="INR",
                    reason="Multi-invoice, unlinked, or mixed reversals exceeding statutory credit note criteria",
                    notes=run.notes,
                    created_by_user_id=user_id,
                    created_at=datetime.now(timezone.utc),
                )
                db.add(ica)
                await db.flush()

                # 2. Post Customer Ledger Entry (CREDIT) for internal credit adjustment linked to ica.id
                ledger_entry = await self.post_customer_ledger_entry(
                    db=db,
                    org_id=org_id,
                    customer_id=customer_id,
                    entry_type=LedgerEntryType.CREDIT,
                    reference_type=LedgerReferenceType.ADJUSTMENT,
                    reference_id=ica.id,
                    amount=adj_amount,
                    description=f"Internal credit adjustment {ica.adjustment_number} [PENDING_CA_RECONCILIATION]",
                    user_id=user_id,
                    entry_date=date.today(),
                )

                # 3. Link ledger entry to internal credit adjustment
                ica.ledger_entry_id = ledger_entry.id

                run.notes = f"{run.notes or ''} [PENDING_CA_RECONCILIATION]".strip()
                run.status = BillingRunStatus.FINALIZED
                run.finalized_by_user_id = user_id
                run.finalized_at = datetime.now(timezone.utc)
                await db.flush()

                return {
                    "billing_run": run,
                    "invoice": None,
                    "internal_credit_adjustment": ica,
                    "ledger_entry": ledger_entry,
                    "zero_balance": False,
                    "pending_ca_reconciliation": True,
                }


invoicing_service = InvoicingService()
