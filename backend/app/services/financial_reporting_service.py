"""
Phase 4C.3.4 & Stage D: Customer Financial Experience & Reconciliation Service.

Provides:
1. Customer financial statement generation with chronological running balances.
2. Outstanding receivables and multi-bracket aging reports.
3. Automated end-to-end financial integrity reconciliation engine.
4. Memory-bounded CSV streaming exports for statements and aging analysis.
"""

import io
import csv
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import AsyncGenerator, Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.billing import (
    Invoice,
    InvoiceLine,
    CustomerLedgerEntry,
    PaymentReceipt,
    PaymentAllocation,
    InternalCreditAdjustment,
)
from app.models.enums import (
    UserRole,
    InvoiceStatus,
    InvoiceType,
    LedgerEntryType,
    LedgerReferenceType,
    PaymentReceiptStatus,
)
from app.schemas.billing import (
    CustomerStatementItem,
    CustomerStatementResponse,
    ReceivableAgingItem,
    CustomerReceivablesResponse,
    OrganizationReceivablesSummary,
    FinancialReconciliationReport,
)
from app.core.config import settings


class FinancialReportingService:
    @staticmethod
    def verify_customer_access(
        target_customer_id: uuid.UUID,
        user_role: UserRole,
        user_customer_id: Optional[uuid.UUID],
    ) -> None:
        """
        Enforce tenant and customer role boundary:
        Customer users can only access their own customer account.
        """
        if user_role == UserRole.CUSTOMER and user_customer_id != target_customer_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ACCESS_FORBIDDEN: You cannot access financial records of other customers.",
            )

    @staticmethod
    def verify_staff_access(user_role: UserRole) -> None:
        if user_role not in (UserRole.OWNER, UserRole.WAREHOUSE_MANAGER, UserRole.STAFF):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="ACCESS_FORBIDDEN: Insufficient permissions for financial reporting.",
            )

    async def get_customer_statement(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: uuid.UUID,
        from_date: date,
        to_date: date,
        user_role: UserRole,
        user_customer_id: Optional[uuid.UUID],
    ) -> CustomerStatementResponse:
        """
        Generate chronological customer ledger statement for a date range:
        - Opening balance computed from all prior ledger records.
        - Transactions during period with itemized debits, credits, and running balance.
        - Closing balance as of to_date.
        """
        self.verify_customer_access(customer_id, user_role, user_customer_id)

        # Date Range Validation (SEC-03)
        if to_date < from_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid date range: to_date ({to_date}) cannot be earlier than from_date ({from_date}).",
            )
        calendar_days = (to_date - from_date).days + 1
        if calendar_days > settings.MAX_FINANCIAL_STATEMENT_DAYS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Date range exceeds maximum allowed window of {settings.MAX_FINANCIAL_STATEMENT_DAYS} "
                    f"calendar days for financial statements. Requested: {calendar_days} calendar days "
                    f"({from_date} to {to_date})."
                ),
            )

        # 1. Fetch customer details
        cust_stmt = select(Customer).where(
            Customer.organization_id == org_id,
            Customer.id == customer_id,
        )
        customer = (await db.execute(cust_stmt)).scalar_one_or_none()
        if not customer:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Customer {customer_id} not found.",
            )

        # 2. Compute Opening Balance (prior to from_date)
        prior_stmt = select(CustomerLedgerEntry).where(
            CustomerLedgerEntry.organization_id == org_id,
            CustomerLedgerEntry.customer_id == customer_id,
            CustomerLedgerEntry.entry_date < from_date,
        ).order_by(CustomerLedgerEntry.entry_date.desc(), CustomerLedgerEntry.created_at.desc(), CustomerLedgerEntry.id.desc()).limit(1)
        prior_entry = (await db.execute(prior_stmt)).scalar_one_or_none()
        opening_balance = prior_entry.running_balance if prior_entry else Decimal("0.00")

        # 3. Query ledger entries in range [from_date, to_date]
        entries_stmt = select(CustomerLedgerEntry).where(
            CustomerLedgerEntry.organization_id == org_id,
            CustomerLedgerEntry.customer_id == customer_id,
            CustomerLedgerEntry.entry_date >= from_date,
            CustomerLedgerEntry.entry_date <= to_date,
        ).order_by(CustomerLedgerEntry.entry_date.asc(), CustomerLedgerEntry.created_at.asc(), CustomerLedgerEntry.id.asc())
        entries = (await db.execute(entries_stmt)).scalars().all()

        # 4. Resolve reference numbers for transactions (Invoices, Receipts, Adjustments)
        ref_invoices: Dict[uuid.UUID, str] = {}
        ref_receipts: Dict[uuid.UUID, str] = {}
        ref_adjustments: Dict[uuid.UUID, str] = {}

        inv_ids = [e.reference_id for e in entries if e.reference_type in (LedgerReferenceType.INVOICE, LedgerReferenceType.CREDIT_NOTE) and e.reference_id]
        rcpt_ids = [e.reference_id for e in entries if e.reference_type == LedgerReferenceType.PAYMENT and e.reference_id]
        adj_ids = [e.reference_id for e in entries if e.reference_type == LedgerReferenceType.ADJUSTMENT and e.reference_id]

        if inv_ids:
            inv_res = await db.execute(select(Invoice.id, Invoice.invoice_number).where(Invoice.id.in_(inv_ids)))
            ref_invoices = dict(inv_res.all())
        if rcpt_ids:
            rcpt_res = await db.execute(select(PaymentReceipt.id, PaymentReceipt.receipt_number).where(PaymentReceipt.id.in_(rcpt_ids)))
            ref_receipts = dict(rcpt_res.all())
        if adj_ids:
            adj_res = await db.execute(select(InternalCreditAdjustment.id, InternalCreditAdjustment.adjustment_number).where(InternalCreditAdjustment.id.in_(adj_ids)))
            ref_adjustments = dict(adj_res.all())

        statement_items: List[CustomerStatementItem] = []
        total_debits = Decimal("0.00")
        total_credits = Decimal("0.00")

        for entry in entries:
            ref_num = None
            if entry.reference_type in (LedgerReferenceType.INVOICE, LedgerReferenceType.CREDIT_NOTE):
                ref_num = ref_invoices.get(entry.reference_id)
            elif entry.reference_type == LedgerReferenceType.PAYMENT:
                ref_num = ref_receipts.get(entry.reference_id)
            elif entry.reference_type == LedgerReferenceType.ADJUSTMENT:
                ref_num = ref_adjustments.get(entry.reference_id)

            debit_amt = entry.amount if entry.entry_type == LedgerEntryType.DEBIT else Decimal("0.00")
            credit_amt = entry.amount if entry.entry_type == LedgerEntryType.CREDIT else Decimal("0.00")
            total_debits += debit_amt
            total_credits += credit_amt

            statement_items.append(
                CustomerStatementItem(
                    id=entry.id,
                    entry_date=entry.entry_date,
                    entry_type=entry.entry_type,
                    reference_type=entry.reference_type,
                    reference_id=entry.reference_id,
                    reference_number=ref_num,
                    description=entry.description,
                    debit_amount=debit_amt,
                    credit_amount=credit_amt,
                    running_balance=entry.running_balance,
                    created_at=entry.created_at,
                )
            )

        closing_balance = opening_balance + total_debits - total_credits

        return CustomerStatementResponse(
            customer_id=customer.id,
            customer_name=customer.name,
            from_date=from_date,
            to_date=to_date,
            opening_balance=opening_balance,
            total_debits=total_debits,
            total_credits=total_credits,
            closing_balance=closing_balance,
            currency="INR",
            transactions=statement_items,
        )

    async def get_customer_receivables(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        customer_id: uuid.UUID,
        as_of_date: date,
        user_role: UserRole,
        user_customer_id: Optional[uuid.UUID],
    ) -> CustomerReceivablesResponse:
        """
        Calculate outstanding receivables and aging buckets for a customer:
        - Current (not yet due)
        - 1-30 days past due
        - 31-60 days past due
        - 61-90 days past due
        - 90+ days past due
        Also tallies unallocated payments / advance credits.
        """
        self.verify_customer_access(customer_id, user_role, user_customer_id)

        # 1. Verify customer
        cust_stmt = select(Customer).where(
            Customer.organization_id == org_id,
            Customer.id == customer_id,
        )
        customer = (await db.execute(cust_stmt)).scalar_one_or_none()
        if not customer:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Customer {customer_id} not found.",
            )

        # 2. Query unpaid or partially paid invoices as of date
        inv_stmt = (
            select(Invoice)
            .where(
                Invoice.organization_id == org_id,
                Invoice.customer_id == customer_id,
                Invoice.status.in_([InvoiceStatus.ISSUED, InvoiceStatus.PARTIALLY_PAID]),
                Invoice.balance_due > Decimal("0.00"),
                Invoice.invoice_date <= as_of_date,
            )
            .order_by(Invoice.due_date.asc(), Invoice.invoice_date.asc())
        )
        invoices = (await db.execute(inv_stmt)).scalars().all()

        total_outstanding = Decimal("0.00")
        b_current = Decimal("0.00")
        b_1_30 = Decimal("0.00")
        b_31_60 = Decimal("0.00")
        b_61_90 = Decimal("0.00")
        b_90_plus = Decimal("0.00")

        aging_items: List[ReceivableAgingItem] = []

        for inv in invoices:
            total_outstanding += inv.balance_due
            days_past = (as_of_date - inv.due_date).days

            if days_past <= 0:
                bucket = "CURRENT"
                b_current += inv.balance_due
                days_past_val = 0
            elif 1 <= days_past <= 30:
                bucket = "1-30_DAYS"
                b_1_30 += inv.balance_due
                days_past_val = days_past
            elif 31 <= days_past <= 60:
                bucket = "31-60_DAYS"
                b_31_60 += inv.balance_due
                days_past_val = days_past
            elif 61 <= days_past <= 90:
                bucket = "61-90_DAYS"
                b_61_90 += inv.balance_due
                days_past_val = days_past
            else:
                bucket = "90+_DAYS"
                b_90_plus += inv.balance_due
                days_past_val = days_past

            aging_items.append(
                ReceivableAgingItem(
                    invoice_id=inv.id,
                    invoice_number=inv.invoice_number,
                    invoice_date=inv.invoice_date,
                    due_date=inv.due_date,
                    total_amount=inv.total_amount,
                    paid_amount=inv.paid_amount,
                    balance_due=inv.balance_due,
                    days_past_due=days_past_val,
                    aging_bucket=bucket,
                )
            )

        # 3. Query unallocated payment receipts as of date
        rcpt_stmt = select(func.coalesce(func.sum(PaymentReceipt.unallocated_amount), Decimal("0.00"))).where(
            PaymentReceipt.organization_id == org_id,
            PaymentReceipt.customer_id == customer_id,
            PaymentReceipt.status.in_([PaymentReceiptStatus.RECORDED, PaymentReceiptStatus.PARTIALLY_ALLOCATED]),
            PaymentReceipt.payment_date <= as_of_date,
        )
        total_unallocated = (await db.execute(rcpt_stmt)).scalar() or Decimal("0.00")

        net_receivable = max(Decimal("0.00"), total_outstanding - total_unallocated)

        return CustomerReceivablesResponse(
            customer_id=customer.id,
            customer_name=customer.name,
            as_of_date=as_of_date,
            total_outstanding=total_outstanding,
            total_unallocated_payments=total_unallocated,
            net_receivable=net_receivable,
            bucket_current=b_current,
            bucket_1_30=b_1_30,
            bucket_31_60=b_31_60,
            bucket_61_90=b_61_90,
            bucket_90_plus=b_90_plus,
            currency="INR",
            invoices=aging_items,
        )

    async def get_organization_receivables_summary(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        as_of_date: date,
        user_role: UserRole,
    ) -> OrganizationReceivablesSummary:
        """
        Produce consolidated organization-wide Accounts Receivable Aging report.
        Restricted to OWNER, WAREHOUSE_MANAGER, and STAFF.
        """
        self.verify_staff_access(user_role)

        # Find distinct customer IDs having outstanding invoices or unallocated receipts
        inv_custs = select(Invoice.customer_id).where(
            Invoice.organization_id == org_id,
            Invoice.status.in_([InvoiceStatus.ISSUED, InvoiceStatus.PARTIALLY_PAID]),
            Invoice.balance_due > Decimal("0.00"),
            Invoice.invoice_date <= as_of_date,
        )
        rcpt_custs = select(PaymentReceipt.customer_id).where(
            PaymentReceipt.organization_id == org_id,
            PaymentReceipt.status.in_([PaymentReceiptStatus.RECORDED, PaymentReceiptStatus.PARTIALLY_ALLOCATED]),
            PaymentReceipt.unallocated_amount > Decimal("0.00"),
            PaymentReceipt.payment_date <= as_of_date,
        )
        all_cust_ids_stmt = inv_custs.union(rcpt_custs)
        cust_ids = (await db.execute(all_cust_ids_stmt)).scalars().all()

        customer_summaries: List[CustomerReceivablesResponse] = []
        tot_outstanding = Decimal("0.00")
        tot_unallocated = Decimal("0.00")
        tot_current = Decimal("0.00")
        tot_1_30 = Decimal("0.00")
        tot_31_60 = Decimal("0.00")
        tot_61_90 = Decimal("0.00")
        tot_90_plus = Decimal("0.00")

        for c_id in cust_ids:
            c_resp = await self.get_customer_receivables(
                db=db,
                org_id=org_id,
                customer_id=c_id,
                as_of_date=as_of_date,
                user_role=user_role,
                user_customer_id=None,
            )
            customer_summaries.append(c_resp)
            tot_outstanding += c_resp.total_outstanding
            tot_unallocated += c_resp.total_unallocated_payments
            tot_current += c_resp.bucket_current
            tot_1_30 += c_resp.bucket_1_30
            tot_31_60 += c_resp.bucket_31_60
            tot_61_90 += c_resp.bucket_61_90
            tot_90_plus += c_resp.bucket_90_plus

        net_receivable = max(Decimal("0.00"), tot_outstanding - tot_unallocated)

        return OrganizationReceivablesSummary(
            as_of_date=as_of_date,
            total_outstanding=tot_outstanding,
            total_unallocated_payments=tot_unallocated,
            net_receivable=net_receivable,
            bucket_current=tot_current,
            bucket_1_30=tot_1_30,
            bucket_31_60=tot_31_60,
            bucket_61_90=tot_61_90,
            bucket_90_plus=tot_90_plus,
            customers_count=len(customer_summaries),
            customer_summaries=customer_summaries,
        )

    async def run_financial_reconciliation(
        self,
        db: AsyncSession,
        org_id: uuid.UUID,
        user_role: Optional[UserRole] = None,
    ) -> FinancialReconciliationReport:
        """
        Automated comprehensive audit & financial reconciliation engine.
        Verifies:
        1. Invoices tax reconciliation: subtotal + cgst + sgst + igst == total_amount == subtotal + total_tax_amount.
        2. Invoice lines sum matches invoice header exactly.
        3. Invoice balance_due == total_amount - paid_amount.
        4. Payment receipts: unallocated_amount == amount - sum(allocations).
        5. Customer ledger integrity: running balance equals cumulative debits minus cumulative credits.
        """
        if user_role:
            self.verify_staff_access(user_role)

        discrepancies: List[str] = []
        now_utc = datetime.now(timezone.utc)

        # --- 1. Audit Invoices ---
        invoices_stmt = select(Invoice).options(selectinload(Invoice.lines)).where(Invoice.organization_id == org_id)
        invoices = (await db.execute(invoices_stmt)).scalars().all()
        invoices_count = len(invoices)
        invoice_tax_passed = True

        for inv in invoices:
            expected_tax = inv.cgst_amount + inv.sgst_amount + inv.igst_amount
            if inv.total_tax_amount != expected_tax:
                discrepancies.append(
                    f"Invoice {inv.invoice_number}: total_tax_amount ({inv.total_tax_amount}) != sum of components ({expected_tax})"
                )
                invoice_tax_passed = False

            if inv.total_amount != (inv.subtotal + inv.total_tax_amount):
                discrepancies.append(
                    f"Invoice {inv.invoice_number}: total_amount ({inv.total_amount}) != subtotal + tax ({inv.subtotal + inv.total_tax_amount})"
                )
                invoice_tax_passed = False

            expected_balance = inv.total_amount - inv.paid_amount
            if inv.balance_due != expected_balance:
                discrepancies.append(
                    f"Invoice {inv.invoice_number}: balance_due ({inv.balance_due}) != total - paid ({expected_balance})"
                )
                invoice_tax_passed = False

            # Check lines if lines exist
            if inv.lines:
                lines_subtotal = sum((l.subtotal for l in inv.lines), Decimal("0.00"))
                lines_tax = sum((l.tax_amount for l in inv.lines), Decimal("0.00"))
                lines_total = sum((l.total_amount for l in inv.lines), Decimal("0.00"))
                if inv.subtotal != lines_subtotal:
                    discrepancies.append(
                        f"Invoice {inv.invoice_number}: subtotal ({inv.subtotal}) != lines subtotal ({lines_subtotal})"
                    )
                    invoice_tax_passed = False
                if inv.total_amount != lines_total:
                    discrepancies.append(
                        f"Invoice {inv.invoice_number}: total_amount ({inv.total_amount}) != lines total ({lines_total})"
                    )
                    invoice_tax_passed = False

        # --- 2. Audit Payment Receipts & Allocations ---
        rcpt_stmt = select(PaymentReceipt).options(selectinload(PaymentReceipt.allocations)).where(PaymentReceipt.organization_id == org_id)
        receipts = (await db.execute(rcpt_stmt)).scalars().all()
        receipts_count = len(receipts)
        total_allocations_count = 0
        receipt_alloc_passed = True

        for rcpt in receipts:
            alloc_sum = sum((a.allocated_amount for a in rcpt.allocations), Decimal("0.00"))
            total_allocations_count += len(rcpt.allocations)
            if rcpt.status != PaymentReceiptStatus.CANCELLED:
                expected_unallocated = rcpt.amount - alloc_sum
                if rcpt.unallocated_amount != expected_unallocated:
                    discrepancies.append(
                        f"PaymentReceipt {rcpt.receipt_number}: unallocated_amount ({rcpt.unallocated_amount}) != amount - allocations ({expected_unallocated})"
                    )
                    receipt_alloc_passed = False

        # --- 3. Audit Customer Ledger Integrity ---
        ledger_stmt = (
            select(CustomerLedgerEntry)
            .where(CustomerLedgerEntry.organization_id == org_id)
            .order_by(CustomerLedgerEntry.customer_id, CustomerLedgerEntry.entry_date.asc(), CustomerLedgerEntry.created_at.asc(), CustomerLedgerEntry.id.asc())
        )
        ledger_entries = (await db.execute(ledger_stmt)).scalars().all()
        ledger_entries_count = len(ledger_entries)
        ledger_passed = True

        # Group by customer and check running balance sequentially
        customer_ledger_map: Dict[uuid.UUID, List[CustomerLedgerEntry]] = {}
        for entry in ledger_entries:
            customer_ledger_map.setdefault(entry.customer_id, []).append(entry)

        for c_id, c_entries in customer_ledger_map.items():
            running = Decimal("0.00")
            for entry in c_entries:
                if entry.entry_type == LedgerEntryType.DEBIT:
                    running += entry.amount
                elif entry.entry_type == LedgerEntryType.CREDIT:
                    running -= entry.amount
                if entry.running_balance != running:
                    discrepancies.append(
                        f"Customer {c_id} Ledger Entry {entry.id}: recorded balance ({entry.running_balance}) != calculated running balance ({running})"
                    )
                    ledger_passed = False

        status_str = "RECONCILED" if not discrepancies else "DISCREPANCIES_FOUND"

        return FinancialReconciliationReport(
            organization_id=org_id,
            reconciled_at=now_utc,
            status=status_str,
            total_invoices_checked=invoices_count,
            total_ledger_entries_checked=ledger_entries_count,
            total_receipts_checked=receipts_count,
            total_allocations_checked=total_allocations_count,
            ledger_integrity_passed=ledger_passed,
            invoice_tax_reconciliation_passed=invoice_tax_passed,
            receipt_allocation_passed=receipt_alloc_passed,
            discrepancies=discrepancies,
        )

    # --- CSV Export Helpers ---
    @staticmethod
    async def stream_customer_statement_csv(statement: CustomerStatementResponse) -> AsyncGenerator[str, None]:
        output = io.StringIO()
        writer = csv.writer(output)

        # Header metadata
        writer.writerow(["COLDCHAIN360 - CUSTOMER FINANCIAL STATEMENT"])
        writer.writerow(["Customer Name", statement.customer_name])
        writer.writerow(["Customer ID", str(statement.customer_id)])
        writer.writerow(["Period", f"{statement.from_date.isoformat()} to {statement.to_date.isoformat()}"])
        writer.writerow(["Currency", statement.currency])
        writer.writerow(["Opening Balance", f"{statement.opening_balance:.2f}"])
        writer.writerow(["Total Debits", f"{statement.total_debits:.2f}"])
        writer.writerow(["Total Credits", f"{statement.total_credits:.2f}"])
        writer.writerow(["Closing Balance", f"{statement.closing_balance:.2f}"])
        writer.writerow([])

        # Table header
        writer.writerow([
            "Date",
            "Type",
            "Reference Type",
            "Reference Number",
            "Description",
            "Debit (INR)",
            "Credit (INR)",
            "Running Balance (INR)",
        ])
        yield output.getvalue()
        output.seek(0)
        output.truncate(0)

        for txn in statement.transactions:
            writer.writerow([
                txn.entry_date.isoformat(),
                txn.entry_type.value,
                txn.reference_type.value,
                txn.reference_number or "N/A",
                txn.description,
                f"{txn.debit_amount:.2f}",
                f"{txn.credit_amount:.2f}",
                f"{txn.running_balance:.2f}",
            ])
            yield output.getvalue()
            output.seek(0)
            output.truncate(0)

    @staticmethod
    async def stream_receivables_csv(receivables: OrganizationReceivablesSummary) -> AsyncGenerator[str, None]:
        output = io.StringIO()
        writer = csv.writer(output)

        writer.writerow(["COLDCHAIN360 - ACCOUNTS RECEIVABLE AGING SUMMARY"])
        writer.writerow(["As of Date", receivables.as_of_date.isoformat()])
        writer.writerow(["Total Outstanding", f"{receivables.total_outstanding:.2f}"])
        writer.writerow(["Total Unallocated Payments", f"{receivables.total_unallocated_payments:.2f}"])
        writer.writerow(["Net Receivable", f"{receivables.net_receivable:.2f}"])
        writer.writerow([])

        writer.writerow([
            "Customer ID",
            "Customer Name",
            "Current (Not Due)",
            "1-30 Days",
            "31-60 Days",
            "61-90 Days",
            "90+ Days",
            "Total Outstanding",
            "Unallocated Credits",
            "Net Receivable",
        ])
        yield output.getvalue()
        output.seek(0)
        output.truncate(0)

        for c in receivables.customer_summaries:
            writer.writerow([
                str(c.customer_id),
                c.customer_name,
                f"{c.bucket_current:.2f}",
                f"{c.bucket_1_30:.2f}",
                f"{c.bucket_31_60:.2f}",
                f"{c.bucket_61_90:.2f}",
                f"{c.bucket_90_plus:.2f}",
                f"{c.total_outstanding:.2f}",
                f"{c.total_unallocated_payments:.2f}",
                f"{c.net_receivable:.2f}",
            ])
            yield output.getvalue()
            output.seek(0)
            output.truncate(0)


financial_reporting_service = FinancialReportingService()

