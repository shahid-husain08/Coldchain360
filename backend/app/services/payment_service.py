"""
Phase 4C.3.4: Payment Receipts, Invoice Allocation & Accounts Receivable Ledger Service.

Handles manual payment recording, customer ledger integration, atomic invoice
settlement allocations, and audited compensating cancellation workflows.
All financial balance mutations serialize on the Customer row lock (customer mutex).
"""

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.billing import PaymentReceipt, PaymentAllocation, Invoice, CustomerLedgerEntry
from app.models.customer import Customer
from app.models.enums import (
    UserRole,
    PaymentMode,
    PaymentReceiptStatus,
    InvoiceStatus,
    LedgerEntryType,
    LedgerReferenceType,
)
from app.schemas.billing import (
    PaymentReceiptCreate,
    PaymentAllocationRequest,
)
from app.services.invoicing_service import invoicing_service, compute_indian_fiscal_year


class PaymentService:
    @staticmethod
    def check_manager_role(role: Optional[UserRole]) -> None:
        if role not in (UserRole.OWNER, UserRole.WAREHOUSE_MANAGER):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ACCESS_FORBIDDEN: Operation requires OWNER or WAREHOUSE_MANAGER role.",
            )

    @staticmethod
    def check_staff_or_manager_role(role: Optional[UserRole]) -> None:
        if role not in (UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ACCESS_FORBIDDEN: Operation requires STAFF, WAREHOUSE_MANAGER, or OWNER role.",
            )

    async def record_payment_receipt(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        payload: PaymentReceiptCreate,
        user_id: uuid.UUID,
        user_role: Optional[UserRole] = None,
    ) -> PaymentReceipt:
        """
        Record a payment receipt and post a CREDIT entry to the Customer Ledger.
        Serializes on the Customer mutex row lock.
        """
        self.check_staff_or_manager_role(user_role)

        # 1. Verify Customer exists in organization and acquire row lock
        await invoicing_service.acquire_customer_mutex(db, org_id, payload.customer_id)

        # 2. Generate sequential receipt number: REC/YYYY-YY/NNNN
        fy_str = compute_indian_fiscal_year(payload.payment_date)
        count_stmt = select(func.count(PaymentReceipt.id)).where(
            PaymentReceipt.organization_id == org_id,
            PaymentReceipt.receipt_number.like(f"REC/{fy_str}/%"),
        )
        existing_count = (await db.execute(count_stmt)).scalar() or 0
        receipt_number = f"REC/{fy_str}/{existing_count + 1:05d}"

        # 3. Create PaymentReceipt record
        receipt = PaymentReceipt(
            id=uuid.uuid4(),
            organization_id=org_id,
            customer_id=payload.customer_id,
            receipt_number=receipt_number,
            payment_date=payload.payment_date,
            payment_mode=payload.payment_mode,
            reference_number=payload.reference_number,
            bank_name=payload.bank_name,
            amount=payload.amount,
            unallocated_amount=payload.amount,
            currency="INR",
            status=PaymentReceiptStatus.RECORDED,
            notes=payload.notes,
            recorded_by_user_id=user_id,
            created_at=datetime.now(timezone.utc),
        )
        db.add(receipt)
        await db.flush()

        # 4. Post Customer Ledger CREDIT entry
        ledger_desc = (
            f"Payment Receipt {receipt.receipt_number} ({receipt.payment_mode.value}) - "
            f"Ref: {receipt.reference_number or 'N/A'}"
        )
        ledger_entry = await invoicing_service.post_customer_ledger_entry(
            db=db,
            org_id=org_id,
            customer_id=payload.customer_id,
            entry_type=LedgerEntryType.CREDIT,
            reference_type=LedgerReferenceType.PAYMENT,
            reference_id=receipt.id,
            amount=receipt.amount,
            description=ledger_desc,
            user_id=user_id,
            entry_date=payload.payment_date,
        )

        receipt.ledger_entry_id = ledger_entry.id
        await db.flush()
        return receipt

    async def allocate_payment_receipt(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        receipt_id: uuid.UUID,
        payload: PaymentAllocationRequest,
        user_id: uuid.UUID,
        user_role: Optional[UserRole] = None,
    ) -> Tuple[PaymentReceipt, List[PaymentAllocation]]:
        """
        Allocate a payment receipt across one or more outstanding invoices.
        Atomically updates invoice paid_amount, balance_due, invoice status,
        and receipt unallocated_amount under the customer mutex.
        """
        self.check_staff_or_manager_role(user_role)

        # 1. Fetch and lock PaymentReceipt
        stmt_rcpt = (
            select(PaymentReceipt)
            .where(
                PaymentReceipt.organization_id == org_id,
                PaymentReceipt.id == receipt_id,
            )
            .with_for_update()
        )
        receipt = (await db.execute(stmt_rcpt)).scalar_one_or_none()
        if not receipt:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Payment receipt {receipt_id} not found in this organization.",
            )

        if receipt.status == PaymentReceiptStatus.CANCELLED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="PAYMENT_RECEIPT_CANCELLED: Cannot allocate a cancelled payment receipt.",
            )

        # 2. Acquire Customer Mutex
        await invoicing_service.acquire_customer_mutex(db, org_id, receipt.customer_id)

        # 3. Validate Total Allocation Limit against Receipt unallocated_amount
        total_requested = sum(item.amount for item in payload.allocations)
        if total_requested > receipt.unallocated_amount:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"INSUFFICIENT_UNALLOCATED_AMOUNT: Total requested allocation ({total_requested}) "
                    f"exceeds receipt unallocated balance ({receipt.unallocated_amount})."
                ),
            )

        # 4. Check for duplicate invoices in the same request
        invoice_ids = [item.invoice_id for item in payload.allocations]
        if len(invoice_ids) != len(set(invoice_ids)):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="DUPLICATE_INVOICE_IN_ALLOCATION: Each invoice may only appear once per allocation request.",
            )

        created_allocations: List[PaymentAllocation] = []

        # 5. Lock and apply allocation to each target invoice
        for item in payload.allocations:
            stmt_inv = (
                select(Invoice)
                .where(
                    Invoice.organization_id == org_id,
                    Invoice.id == item.invoice_id,
                )
                .with_for_update()
            )
            invoice = (await db.execute(stmt_inv)).scalar_one_or_none()
            if not invoice:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Invoice {item.invoice_id} not found in this organization.",
                )

            # Prevent Cross-Customer Allocation
            if invoice.customer_id != receipt.customer_id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"CROSS_CUSTOMER_ALLOCATION_PROHIBITED: Invoice {invoice.invoice_number} belongs "
                        f"to customer {invoice.customer_id}, but receipt belongs to {receipt.customer_id}."
                    ),
                )

            # Prevent allocation on non-payable status
            if invoice.status == InvoiceStatus.PAID:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"INVOICE_ALREADY_PAID: Invoice {invoice.invoice_number} is already fully paid.",
                )
            if invoice.status == InvoiceStatus.CANCELLED:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"INVOICE_CANCELLED: Cannot allocate payments to a cancelled invoice ({invoice.invoice_number}).",
                )

            # Prevent over-allocation on invoice balance
            if item.amount > invoice.balance_due:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"ALLOCATION_EXCEEDS_INVOICE_BALANCE: Allocation amount ({item.amount}) exceeds "
                        f"outstanding balance ({invoice.balance_due}) on invoice {invoice.invoice_number}."
                    ),
                )

            # Create allocation record
            allocation = PaymentAllocation(
                id=uuid.uuid4(),
                organization_id=org_id,
                payment_receipt_id=receipt.id,
                invoice_id=invoice.id,
                allocated_amount=item.amount,
                allocated_at=datetime.now(timezone.utc),
                allocated_by_user_id=user_id,
                notes=payload.notes,
            )
            db.add(allocation)
            created_allocations.append(allocation)

            # Update Invoice paid_amount and balance_due
            invoice.paid_amount += item.amount
            invoice.balance_due = invoice.total_amount - invoice.paid_amount
            if invoice.balance_due == Decimal("0.00"):
                invoice.status = InvoiceStatus.PAID
            else:
                invoice.status = InvoiceStatus.PARTIALLY_PAID

        # 6. Update Receipt unallocated_amount and status
        receipt.unallocated_amount -= total_requested
        if receipt.unallocated_amount == Decimal("0.00"):
            receipt.status = PaymentReceiptStatus.ALLOCATED
        else:
            receipt.status = PaymentReceiptStatus.PARTIALLY_ALLOCATED

        await db.flush()
        return receipt, created_allocations

    async def cancel_payment_receipt(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        receipt_id: uuid.UUID,
        reason: str,
        user_id: uuid.UUID,
        user_role: Optional[UserRole] = None,
    ) -> PaymentReceipt:
        """
        Cancel a PaymentReceipt via an audited compensating workflow:
        1. Serializes on Customer Mutex.
        2. Reverses all invoice allocations and restores invoice balance_due.
        3. Posts a compensating DEBIT CustomerLedgerEntry.
        4. Marks receipt status = CANCELLED.
        Restricted to OWNER and WAREHOUSE_MANAGER.
        """
        self.check_manager_role(user_role)

        # 1. Fetch PaymentReceipt FOR UPDATE
        stmt_rcpt = (
            select(PaymentReceipt)
            .options(selectinload(PaymentReceipt.allocations))
            .where(
                PaymentReceipt.organization_id == org_id,
                PaymentReceipt.id == receipt_id,
            )
            .with_for_update()
        )
        receipt = (await db.execute(stmt_rcpt)).scalar_one_or_none()
        if not receipt:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Payment receipt {receipt_id} not found in this organization.",
            )

        if receipt.status == PaymentReceiptStatus.CANCELLED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="PAYMENT_RECEIPT_ALREADY_CANCELLED: This receipt has already been cancelled.",
            )

        # 2. Acquire Customer Mutex
        await invoicing_service.acquire_customer_mutex(db, org_id, receipt.customer_id)

        # 3. Reverse each allocation on its respective invoice
        for alloc in receipt.allocations:
            stmt_inv = (
                select(Invoice)
                .where(
                    Invoice.organization_id == org_id,
                    Invoice.id == alloc.invoice_id,
                )
                .with_for_update()
            )
            invoice = (await db.execute(stmt_inv)).scalar_one()

            # Restore invoice paid_amount and balance_due
            invoice.paid_amount -= alloc.allocated_amount
            invoice.balance_due = invoice.total_amount - invoice.paid_amount
            if invoice.paid_amount == Decimal("0.00"):
                invoice.status = InvoiceStatus.ISSUED
            else:
                invoice.status = InvoiceStatus.PARTIALLY_PAID

            # Remove allocation record
            await db.delete(alloc)

        # 4. Post Compensating DEBIT entry to restore customer ledger liability
        compensating_desc = (
            f"Compensating Debit: Cancelled Receipt {receipt.receipt_number} - "
            f"Reason: {reason.strip()}"
        )
        await invoicing_service.post_customer_ledger_entry(
            db=db,
            org_id=org_id,
            customer_id=receipt.customer_id,
            entry_type=LedgerEntryType.DEBIT,
            reference_type=LedgerReferenceType.PAYMENT,
            reference_id=receipt.id,
            amount=receipt.amount,
            description=compensating_desc,
            user_id=user_id,
            entry_date=date.today(),
        )

        # 5. Mark receipt CANCELLED with audit trail
        receipt.status = PaymentReceiptStatus.CANCELLED
        receipt.unallocated_amount = Decimal("0.00")
        receipt.cancelled_by_user_id = user_id
        receipt.cancelled_at = datetime.now(timezone.utc)
        receipt.cancellation_reason = reason.strip()

        await db.flush()
        return receipt


payment_service = PaymentService()

