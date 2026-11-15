import React from 'react';
import { ModulePlaceholder } from '../../components/common/ModulePlaceholder';

export { OperationsDashboardPage as DashboardPage } from './OperationsDashboardPage';

export const WarehousesPage: React.FC = () => (
  <ModulePlaceholder
    title="Warehouse Topology & Storage Slots"
    modulePhase="Phase 5A.3"
    description="Physical facility hierarchy management: Warehouses, Cold Chambers, Floors, and Storage Slots."
    breadcrumbs={[{ label: 'Operations' }, { label: 'Warehouses' }]}
    features={[
      'Interactive 4-level warehouse topology tree viewer',
      'Cold chamber temperature range and humidity configuration',
      'Storage slot creation with nominal capacity units (Bags, Crates, Tonnes)',
      'Slot operational status control (Available, Maintenance, Occupied)',
    ]}
  />
);

export const CustomersPage: React.FC = () => (
  <ModulePlaceholder
    title="Customer Directory & Master Data"
    modulePhase="Phase 5A.3"
    description="Customer management for farmers, traders, and corporate cold-chain accounts."
    breadcrumbs={[{ label: 'Operations' }, { label: 'Customers' }]}
    features={[
      'Customer account creation with automatic account code generation',
      'Billing profile management: GSTIN, PAN, and State Code validation',
      'Customer type categorization (Farmer, Trader, Corporate)',
      'Linked customer portal user assignments',
    ]}
  />
);

export const BookingsPage: React.FC = () => (
  <ModulePlaceholder
    title="Storage Space Bookings"
    modulePhase="Phase 5A.4"
    description="Advance cold-storage reservations and slot capacity hold management."
    breadcrumbs={[{ label: 'Operations' }, { label: 'Bookings' }]}
    features={[
      'Advance capacity booking creation with slot assignment',
      'Manager booking confirmation workflow (Pending -> Confirmed)',
      'Capacity hold locking and automated expiration',
      'Direct conversion of confirmed bookings into Inward GRNs',
    ]}
  />
);

export const InwardPage: React.FC = () => (
  <ModulePlaceholder
    title="Inward Operations & Goods Receipts (GRN)"
    modulePhase="Phase 5A.4"
    description="Dock receiving, weighbridge capture, quality inspection, and atomic stock inward."
    breadcrumbs={[{ label: 'Operations' }, { label: 'Inward' }]}
    features={[
      'Draft Goods Receipt Note (GRN) entry with weighbridge scale weights',
      'Produce line itemization with bag/crate counts and lot identification',
      'Initial cold slot assignment and staging',
      'Atomic GRN Approval: instant batch creation, stock movement logging, and billable event capture',
    ]}
  />
);

export { InventoryPage } from '../inventory/InventoryPage';
export { TemperatureMonitoringPage } from './TemperatureMonitoringPage';

export const OutwardPage: React.FC = () => (
  <ModulePlaceholder
    title="Outward Fulfillment & Gate Security"
    modulePhase="Phase 5B"
    description="Produce withdrawal orders, soft-allocation, pick sheets, weighbridge scales, and gate passes."
    breadcrumbs={[{ label: 'Operations' }, { label: 'Outward' }]}
    features={[
      'Customer outward withdrawal request confirmation',
      'FIFO soft-allocation of produce batches under 3-level lock hierarchy',
      'Printable pick sheet generation ordered by Chamber -> Floor -> Slot',
      'Dock logistics, dispatch authorization, and perimeter Gate Pass exit recording',
    ]}
  />
);

export const CommercialPage: React.FC = () => (
  <ModulePlaceholder
    title="Commercial Tariffs & Contracts"
    modulePhase="Phase 5C"
    description="Tariff plan rate builders, customer contracts, and effective-dated rate assignments."
    breadcrumbs={[{ label: 'Commercial' }, { label: 'Tariffs & Contracts' }]}
    features={[
      'Multi-tiered tariff schedules: storage charges, inward/outward handling, weighbridge fees',
      'GST tax classification rules (Taxable, Exempt, Nil-Rated)',
      'Customer contract management with space reservation minimum commitments',
      'Effective-dated customer tariff assignments with interval non-overlap validation',
    ]}
  />
);

export const BillingPage: React.FC = () => (
  <ModulePlaceholder
    title="Billing Engine & Runs"
    modulePhase="Phase 5C"
    description="Daily closing storage snapshots, operational event capture, and billing run calculation."
    breadcrumbs={[{ label: 'Commercial' }, { label: 'Billing Runs' }]}
    features={[
      'Daily physical closing snapshot generation from movement ledger',
      'Draft billing run creation for customer and billing period',
      'Composite recalculation under customer mutex row serialization',
      'Manager billing run approval, voiding, and finalization workflows',
    ]}
  />
);

export const InvoicesPage: React.FC = () => (
  <ModulePlaceholder
    title="Invoices & Statutory Credit Notes"
    modulePhase="Phase 5D"
    description="GST-compliant Tax Invoices, Section 34 Credit Notes, and non-statutory adjustments."
    breadcrumbs={[{ label: 'Finance' }, { label: 'Invoices' }]}
    features={[
      'Formal Indian GST Tax Invoice display with frozen tax rates and SAC/HSN codes',
      'Statutory Credit Notes issued under Section 34 CGST Act',
      'Internal Credit Adjustments with durable PENDING_CA_RECONCILIATION tracking',
      'Print-ready PDF / browser @media print templates',
    ]}
  />
);

export const PaymentsPage: React.FC = () => (
  <ModulePlaceholder
    title="Payment Receipts & Multi-Invoice Allocations"
    modulePhase="Phase 5D"
    description="Customer payment vouchers, invoice allocation settlements, and audited cancellations."
    breadcrumbs={[{ label: 'Finance' }, { label: 'Payments' }]}
    features={[
      'Advance and ad-hoc payment receipt vouchers (NEFT, RTGS, UPI, Cheque, Cash)',
      'Immediate customer ledger credit posting under customer mutex lock',
      'Interactive multi-invoice allocation grid with automatic balance_due recalculation',
      'Compensating payment cancellation with invoice un-allocation and ledger debit reversal',
    ]}
  />
);

