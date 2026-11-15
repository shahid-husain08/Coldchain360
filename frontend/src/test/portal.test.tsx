import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as AuthContextModule from '../context/AuthContext';
import { UserProfile } from '../types/auth';
import { portalApi } from '../api/portalApi';
import {
  PortalOverviewPage,
  PortalStockPage,
  PortalBookingsPage,
  PortalInwardPage,
  PortalOrdersPage,
  PortalInvoicesPage,
  PortalPaymentsPage,
  PortalStatementPage,
} from '../pages/portal';
import {
  CustomerDashboardResponse,
  CustomerStockItem,
  BookingReportItem,
  InwardHistoryItem,
  InvoiceSummaryResponse,
  InvoiceResponse,
  PaymentReceiptRead,
  CustomerStatementResponse,
  CustomerReceivablesResponse,
} from '../types/portal';
import { OutwardOrderResponse } from '../types/outward';

const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });

// Mock Data
const mockCustomerUser: UserProfile = {
  id: 'user-cust-1',
  organization_id: 'org-test-1',
  email: 'customer@coldchain360.demo',
  full_name: 'Nashik Agro Farmer',
  role: 'CUSTOMER',
  is_active: true,
  customer_id: 'cust-demo-1',
  created_at: '2026-01-01T00:00:00Z',
};

const mockDashboardData: CustomerDashboardResponse = {
  customer_id: 'cust-demo-1',
  customer_name: 'Nashik Agro FPO',
  customer_code: 'CUST-0001',
  customer_type: 'FARMER',
  as_of: '2026-11-08T12:00:00Z',
  physical_stock: [
    { unit: 'BAGS', quantity: '500.00', batch_count: 2 },
    { unit: 'CRATES', quantity: '200.00', batch_count: 1 },
  ],
  active_batches_count: 3,
  booking_counts: {
    pending: 1,
    confirmed: 2,
    partially_received: 0,
    completed: 4,
    cancelled: 0,
  },
  recent_activity: [
    {
      id: 'act-1',
      activity_type: 'INWARD',
      reference_number: 'BAT-2026-001',
      timestamp: '2026-11-08T10:30:00Z',
      commodity: 'Potato',
      quantity: '300.00',
      unit: 'BAGS',
      status: 'APPROVED',
    },
  ],
};

const mockStockItems: CustomerStockItem[] = [
  {
    customer_id: 'cust-demo-1',
    customer_name: 'Nashik Agro FPO',
    customer_code: 'CUST-0001',
    customer_type: 'FARMER',
    batch_id: 'batch-1',
    batch_number: 'BAT-POT-001',
    commodity: 'Potato',
    variety: 'Kufri Jyoti',
    grade: 'A',
    warehouse_name: 'Ambad Central Facility',
    slot_codes: null, // masked for customer
    original_quantity: '500.00',
    current_quantity: '450.00',
    unit: 'BAGS',
    received_date: '2026-10-15',
    days_in_storage: 24,
    status: 'ACTIVE',
  },
];

const mockBookings: BookingReportItem[] = [
  {
    booking_id: 'bk-1',
    booking_number: 'BK-2026-0010',
    booking_date: '2026-11-01',
    expected_arrival_date: '2026-11-15',
    expires_at: '2026-11-20T23:59:59Z',
    status: 'CONFIRMED',
    customer_id: 'cust-demo-1',
    customer_name: 'Nashik Agro FPO',
    customer_code: 'CUST-0001',
    warehouse_id: 'wh-1',
    warehouse_name: 'Ambad Central Facility',
    commodity: 'Potato',
    variety: 'Kufri Jyoti',
    requested_quantity: '600.00',
    received_quantity: '0.00',
    allocated_reserved_quantity: '600.00',
    allocated_received_quantity: '0.00',
    allocated_remaining_reserved_quantity: '600.00',
    capacity_unit: 'BAGS',
    allocated_slots_count: 2,
    is_active_reservation: true,
  },
];

const mockInwardItems: InwardHistoryItem[] = [
  {
    grn_id: 'grn-1',
    grn_number: 'GRN-2026-0045',
    status: 'APPROVED',
    received_at: '2026-11-05T08:30:00Z',
    approved_at: '2026-11-05T09:15:00Z',
    customer_id: 'cust-demo-1',
    customer_name: 'Nashik Agro FPO',
    customer_code: 'CUST-0001',
    warehouse_id: 'wh-1',
    warehouse_name: 'Ambad Central Facility',
    booking_id: 'bk-1',
    booking_number: 'BK-2026-0010',
    vehicle_number: 'MH-15-AB-1234',
    driver_name: 'Ramesh Patil',
    weighbridge_slip_number: 'WB-9988',
    gross_weight: '12500.00',
    tare_weight: '4500.00',
    net_weight: '8000.00',
    weight_unit: 'KG',
    total_produce_quantity: '400.00',
    produce_unit: 'BAGS',
    lines_count: 1,
  },
];

const mockOutwardOrders: OutwardOrderResponse[] = [
  {
    id: 'ord-1',
    organization_id: 'org-test-1',
    order_number: 'ORD-2026-0001',
    customer_id: 'cust-demo-1',
    warehouse_id: 'wh-1',
    order_date: '2026-11-08',
    status: 'CONFIRMED',
    requested_dispatch_date: '2026-11-10',
    notes: 'Urgent wholesale dispatch',
    created_by_user_id: 'user-cust-1',
    created_at: '2026-11-08T08:00:00Z',
    updated_at: '2026-11-08T08:00:00Z',
    lines: [
      {
        id: 'ord-line-1',
        organization_id: 'org-test-1',
        order_id: 'ord-1',
        commodity: 'Potato',
        variety: 'Kufri Jyoti',
        grade: 'A',
        batch_id: null,
        requested_quantity: '100.00' as any,
        allocated_quantity: '100.00' as any,
        dispatched_quantity: '0.00' as any,
        unit: 'BAGS',
        created_at: '2026-11-08T08:00:00Z',
        updated_at: '2026-11-08T08:00:00Z',
      },
    ],
  },
];

const mockInvoices: InvoiceSummaryResponse[] = [
  {
    id: 'inv-1',
    organization_id: 'org-test-1',
    customer_id: 'cust-demo-1',
    invoice_number: 'INV-2026-001',
    invoice_type: 'TAX_INVOICE',
    status: 'ISSUED',
    invoice_date: '2026-11-01',
    due_date: '2026-11-15',
    currency: 'INR',
    subtotal: '10000.00',
    cgst_amount: '900.00',
    sgst_amount: '900.00',
    igst_amount: '0.00',
    total_tax_amount: '1800.00',
    total_amount: '11800.00',
    paid_amount: '0.00',
    balance_due: '11800.00',
    customer_legal_name: 'Nashik Agro FPO Ltd',
    customer_state_code: '27',
    place_of_supply_state_code: '27',
    is_inter_state: false,
    issued_at: '2026-11-01T10:00:00Z',
  },
];

const mockInvoiceDetail: InvoiceResponse = {
  ...mockInvoices[0],
  period_start: '2026-10-01',
  period_end: '2026-10-31',
  customer_billing_address: 'Gat No. 12, Ambad, Nashik 422010',
  org_legal_name: 'ColdChain360 Logistics Private Limited',
  org_gstin: '27AABCC1234D1Z5',
  lines: [
    {
      id: 'inv-line-1',
      organization_id: 'org-test-1',
      invoice_id: 'inv-1',
      line_number: 1,
      charge_type: 'STORAGE',
      sac_code: '996721',
      description: 'Cold storage space charges for Potato lots',
      quantity: '500.00',
      unit: 'BAGS',
      days_billed: 30,
      unit_rate: '20.00',
      rate_basis: 'MONTHLY',
      subtotal: '10000.00',
      tax_category: 'STANDARD',
      tax_rate: '18.00',
      cgst_rate: '9.00',
      cgst_amount: '900.00',
      sgst_rate: '9.00',
      sgst_amount: '900.00',
      igst_rate: '0.00',
      igst_amount: '0.00',
      tax_amount: '1800.00',
      total_amount: '11800.00',
    },
  ],
};

const mockPayments: PaymentReceiptRead[] = [
  {
    id: 'pay-1',
    organization_id: 'org-test-1',
    customer_id: 'cust-demo-1',
    receipt_number: 'REC-2026-0001',
    payment_date: '2026-11-05',
    payment_mode: 'NEFT',
    reference_number: 'UTR9988776655',
    bank_name: 'State Bank of India',
    amount: '5000.00',
    unallocated_amount: '0.00',
    currency: 'INR',
    status: 'ACTIVE',
    created_at: '2026-11-05T12:00:00Z',
  },
];

const mockStatement: CustomerStatementResponse = {
  customer_id: 'cust-demo-1',
  customer_name: 'Nashik Agro FPO',
  from_date: '2026-10-01',
  to_date: '2026-11-08',
  opening_balance: '0.00',
  total_debits: '11800.00',
  total_credits: '5000.00',
  closing_balance: '6800.00',
  currency: 'INR',
  transactions: [
    {
      id: 'tx-1',
      entry_date: '2026-11-01',
      entry_type: 'DEBIT',
      reference_type: 'INVOICE',
      reference_number: 'INV-2026-001',
      description: 'Storage billing run October 2026',
      debit_amount: '11800.00',
      credit_amount: '0.00',
      running_balance: '11800.00',
      created_at: '2026-11-01T10:00:00Z',
    },
    {
      id: 'tx-2',
      entry_date: '2026-11-05',
      entry_type: 'CREDIT',
      reference_type: 'PAYMENT_RECEIPT',
      reference_number: 'REC-2026-0001',
      description: 'Bank NEFT receipt settlement',
      debit_amount: '0.00',
      credit_amount: '5000.00',
      running_balance: '6800.00',
      created_at: '2026-11-05T12:00:00Z',
    },
  ],
};

const mockReceivables: CustomerReceivablesResponse = {
  customer_id: 'cust-demo-1',
  customer_name: 'Nashik Agro FPO',
  as_of_date: '2026-11-08',
  total_outstanding: '6800.00',
  total_unallocated_payments: '0.00',
  net_receivable: '6800.00',
  bucket_current: '6800.00',
  bucket_1_30: '0.00',
  bucket_31_60: '0.00',
  bucket_61_90: '0.00',
  bucket_90_plus: '0.00',
  currency: 'INR',
  invoices: [],
};

const setupAuthMock = (user: UserProfile | null = mockCustomerUser) => {
  vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({
    user,
    isAuthenticated: !!user,
    isLoading: false,
    error: null,
    role: user?.role ?? null,
    isCustomer: user?.role === 'CUSTOMER',
    token: 'mock-jwt-token',
    login: vi.fn(),
    logout: vi.fn(),
    refreshSession: vi.fn().mockResolvedValue(true),
    clearError: vi.fn(),
  });
};

describe('Phase 5A.5: Customer Portal UI Verification Suite', () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    vi.clearAllMocks();
    queryClient = createTestQueryClient();
    setupAuthMock();

    // Setup Default API Mocks
    vi.spyOn(portalApi, 'getDashboardSummary').mockResolvedValue(mockDashboardData);
    vi.spyOn(portalApi, 'getCustomerStock').mockResolvedValue({
      items: mockStockItems,
      total: 1,
      limit: 50,
      offset: 0,
    });
    vi.spyOn(portalApi, 'getCustomerBookings').mockResolvedValue({
      items: mockBookings,
      total: 1,
      limit: 50,
      offset: 0,
    });
    vi.spyOn(portalApi, 'getCustomerInward').mockResolvedValue({
      items: mockInwardItems,
      total: 1,
      limit: 50,
      offset: 0,
    });
    vi.spyOn(portalApi, 'getOutwardOrders').mockResolvedValue({
      items: mockOutwardOrders,
      total: 1,
      limit: 50,
      offset: 0,
    });
    vi.spyOn(portalApi, 'getOutwardHistory').mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    });
    vi.spyOn(portalApi, 'getInvoices').mockResolvedValue({
      items: mockInvoices,
      total: 1,
    });
    vi.spyOn(portalApi, 'getInvoiceDetail').mockResolvedValue(mockInvoiceDetail);
    vi.spyOn(portalApi, 'getInvoiceLines').mockResolvedValue(mockInvoiceDetail.lines);
    vi.spyOn(portalApi, 'getPayments').mockResolvedValue({
      items: mockPayments,
      total: 1,
    });
    vi.spyOn(portalApi, 'getPaymentDetail').mockResolvedValue(mockPayments[0]);
    vi.spyOn(portalApi, 'getStatement').mockResolvedValue(mockStatement);
    vi.spyOn(portalApi, 'getReceivables').mockResolvedValue(mockReceivables);
    vi.spyOn(portalApi, 'getBillingProfile').mockResolvedValue({
      customer_id: 'cust-demo-1',
      legal_name: 'Nashik Agro FPO Ltd',
      gstin: '27AABCN1234F1Z1',
      credit_days: 15,
      is_tax_exempt: false,
    });
    vi.spyOn(portalApi, 'getContracts').mockResolvedValue({
      items: [
        {
          id: 'contract-1',
          organization_id: 'org-test-1',
          contract_number: 'CNT-2026-01',
          customer_id: 'cust-demo-1',
          warehouse_id: 'wh-1',
          warehouse_name: 'Ambad Central Facility',
          tariff_plan_id: 'tp-1',
          status: 'ACTIVE',
          start_date: '2026-01-01',
          created_at: '2026-01-01T00:00:00Z',
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    });
  });

  // ==========================================================================
  // Test 1: Customer Overview Dashboard
  // ==========================================================================
  it('renders Customer Overview Page with real stock figures, active holds, and balance', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <PortalOverviewPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText('Customer Portal Overview')).toBeInTheDocument();

    // Verify Real Physical Stock aggregation rendered
    await waitFor(() => {
      expect(screen.getByText('500.00 BAGS • 200.00 CRATES')).toBeInTheDocument();
      expect(screen.getByText('3 active produce lot(s)')).toBeInTheDocument();
    });

    // Verify Active Bookings and Batches
    expect(screen.getAllByText('3').length).toBeGreaterThanOrEqual(2); // 1 pending + 2 confirmed = 3 reservations, plus 3 active batches
    expect(screen.getByText('2 confirmed holds')).toBeInTheDocument();

    // Verify Customer metadata
    expect(screen.getByText('CUST-0001')).toBeInTheDocument();
    expect(screen.getByText('FARMER')).toBeInTheDocument();

    // Verify Recent Movements
    expect(screen.getByText('Potato')).toBeInTheDocument();
    expect(screen.getByText('300.00 BAGS')).toBeInTheDocument();
    expect(screen.getByText('BAT-2026-001')).toBeInTheDocument();
  });

  // ==========================================================================
  // Test 2: My Produce Stock Table & Masking Invariant
  // ==========================================================================
  it('renders My Produce Stock Page with batch tracking, quality badge, and slot masking notice', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <PortalStockPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText('My Produce Stock')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('BAT-POT-001')).toBeInTheDocument();
      expect(screen.getByText('Potato')).toBeInTheDocument();
      expect(screen.getByText(/Kufri Jyoti • Grade A/)).toBeInTheDocument();
      expect(screen.getByText('450.00 BAGS')).toBeInTheDocument();
      expect(screen.getByText('24 d')).toBeInTheDocument();
      expect(screen.getAllByText('ACTIVE').length).toBeGreaterThanOrEqual(1);
    });

    // Verify masking invariant text
    expect(
      screen.getByText(/Internal storage slot coordinates are masked for facility confidentiality/)
    ).toBeInTheDocument();
  });

  // ==========================================================================
  // Test 3: My Bookings & Space Hold History
  // ==========================================================================
  it('renders My Bookings Page with reservations and admin management notice', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <PortalBookingsPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText('My Space Bookings')).toBeInTheDocument();
    expect(screen.getByText(/Capacity Reservation Policy:/)).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('BK-2026-0010')).toBeInTheDocument();
      expect(screen.getAllByText('600.00 BAGS').length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByText('CONFIRMED').length).toBeGreaterThanOrEqual(1);
    });
  });

  // ==========================================================================
  // Test 4: Inward Goods Receipts (GRN) & Weighbridge Scales
  // ==========================================================================
  it('renders Inward Goods Receipts Page with weighbridge gross/tare/net scale data', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <PortalInwardPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText('Inward Goods Receipt History')).toBeInTheDocument();
    expect(screen.getByText(/Dock & Weighbridge Invariant:/)).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('GRN-2026-0045')).toBeInTheDocument();
      expect(screen.getByText('MH-15-AB-1234')).toBeInTheDocument();
      expect(screen.getByText('400.00 BAGS')).toBeInTheDocument();
      expect(screen.getByText('8000.00 KG')).toBeInTheDocument();
      expect(screen.getByText('#BK-2026-0010')).toBeInTheDocument();
      expect(screen.getAllByText('APPROVED').length).toBeGreaterThanOrEqual(1);
    });
  });

  // ==========================================================================
  // Test 5: Outward Orders Placement & Query Invalidation
  // ==========================================================================
  it('renders Outward Orders, validates withdrawal dialog, and triggers submission', async () => {
    const createSpy = vi.spyOn(portalApi, 'createOutwardOrder').mockResolvedValue({
      id: 'new-ord-2',
      organization_id: 'org-test-1',
      order_number: 'ORD-2026-0002',
      customer_id: 'cust-demo-1',
      warehouse_id: 'wh-1',
      order_date: '2026-11-08',
      status: 'DRAFT',
      lines: [],
    } as any);

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <PortalOrdersPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText('Produce Withdrawal & Dispatches')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('ORD-2026-0001')).toBeInTheDocument();
      expect(screen.getByText('CONFIRMED (PICKING)')).toBeInTheDocument();
    });

    // Open Modal
    const newOrderBtn = screen.getByRole('button', { name: /Place Withdrawal Order/i });
    fireEvent.click(newOrderBtn);

    expect(screen.getByText('Place Produce Withdrawal Order')).toBeInTheDocument();

    // Fill form
    const commodityInput = screen.getByPlaceholderText('e.g. Potato');
    const varietyInput = screen.getByPlaceholderText('e.g. Kufri Jyoti');
    const qtyInput = screen.getByPlaceholderText('0.00');

    fireEvent.change(commodityInput, { target: { value: 'Apple' } });
    fireEvent.change(varietyInput, { target: { value: 'Royal Gala' } });
    fireEvent.change(qtyInput, { target: { value: '50' } });

    // Review & Confirm Submission
    const reviewBtn = screen.getByRole('button', { name: /Review & Submit Order/i });
    fireEvent.click(reviewBtn);

    const confirmBtn = screen.getByRole('button', { name: /Confirm & Submit Request/i });
    fireEvent.click(confirmBtn);

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          customer_id: 'cust-demo-1',
          warehouse_id: 'wh-1',
          lines: [
            expect.objectContaining({
              commodity: 'Apple',
              variety: 'Royal Gala',
              requested_quantity: '50.00',
              unit: 'BAGS',
            }),
          ],
        })
      );
    });
  });

  // ==========================================================================
  // Test 6: Tax Invoices & Modal with SAC Code 996721
  // ==========================================================================
  it('renders Tax Invoices Page and inspects invoice details with frozen GST breakdown', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <PortalInvoicesPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText('My Invoices & Credit Notes')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('INV-2026-001')).toBeInTheDocument();
      expect(screen.getAllByText('₹11800.00').length).toBeGreaterThanOrEqual(1);
    });

    // Click View Button
    const viewBtn = screen.getByRole('button', { name: /View/i });
    fireEvent.click(viewBtn);

    // Modal renders
    await waitFor(() => {
      expect(screen.getByText('ColdChain360 Logistics Private Limited')).toBeInTheDocument();
      expect(screen.getAllByText(/996721/).length).toBeGreaterThanOrEqual(1); // SAC Code
      expect(screen.getByText('Cold storage space charges for Potato lots')).toBeInTheDocument();
      expect(screen.getByText(/Balance Due:/)).toBeInTheDocument();
    });
  });

  // ==========================================================================
  // Test 7: Payment Receipts & Allocations Modal
  // ==========================================================================
  it('renders Payments Page and opens payment voucher modal with settled allocations', async () => {
    vi.spyOn(portalApi, 'getPaymentAllocations').mockResolvedValue([
      {
        id: 'alloc-1',
        organization_id: 'org-test-1',
        payment_receipt_id: 'pay-1',
        invoice_id: 'inv-1',
        allocated_amount: '5000.00',
        allocated_at: '2026-11-05T12:00:00Z',
      },
    ]);

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <PortalPaymentsPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText('My Payments & Receipts')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('REC-2026-0001')).toBeInTheDocument();
      expect(screen.getAllByText('₹5000.00').length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText('UTR9988776655')).toBeInTheDocument();
    });

    // Open Allocations modal
    const allocBtn = screen.getByRole('button', { name: /Allocations/i });
    fireEvent.click(allocBtn);

    await waitFor(() => {
      expect(screen.getByText('Settled Invoices (1)')).toBeInTheDocument();
      expect(screen.getByText('inv-1')).toBeInTheDocument();
    });
  });

  // ==========================================================================
  // Test 8: Account Statement Ledger & Aging Buckets
  // ==========================================================================
  it('renders Account Statement Page with running balances and aging receivables', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <PortalStatementPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    expect(screen.getByText('Account Statement of Ledger')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('Closing Ledger Balance')).toBeInTheDocument();
      expect(screen.getByText('Storage billing run October 2026')).toBeInTheDocument();
      expect(screen.getByText('Bank NEFT receipt settlement')).toBeInTheDocument();
      expect(screen.getByText('Accounts Receivable Aging Breakdown')).toBeInTheDocument();
      expect(screen.getByText(/Net Outstanding: ₹6800.00/)).toBeInTheDocument();
    });
  });
});

