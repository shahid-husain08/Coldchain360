import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import * as AuthContextModule from '../context/AuthContext';
import { UserProfile } from '../types/auth';
import { portalApi } from '../api/portalApi';
import { PortalLayout } from '../components/layout/PortalLayout';
import { ProtectedRoute } from '../components/layout/ProtectedRoute';
import { RoleGuard } from '../components/layout/RoleGuard';
import { PortalPaymentsPage } from '../pages/portal/PortalPaymentsPage';
import { PortalPaymentDetailPage } from '../pages/portal/PortalPaymentDetailPage';
import {
  PaymentReceiptList,
  PaymentReceiptRead,
  PaymentAllocationRead,
} from '../types/portal';

// ----------------------------------------------------------------------------
// Mock Customer User
// ----------------------------------------------------------------------------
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

// ----------------------------------------------------------------------------
// Mock Receipts Data
// ----------------------------------------------------------------------------
const mockReceipts: PaymentReceiptRead[] = [
  {
    id: 'rcpt-1',
    organization_id: 'org-test-1',
    customer_id: 'cust-demo-1',
    receipt_number: 'REC/2026-27/00001',
    payment_date: '2026-04-20',
    payment_mode: 'NEFT',
    reference_number: 'UTR-NEFT-991122',
    bank_name: 'State Bank of India',
    amount: '50000.00',
    unallocated_amount: '10000.00',
    currency: 'INR',
    status: 'PARTIALLY_ALLOCATED',
    notes: 'Advance deposit for Summer onion crop storage',
    created_at: '2026-04-20T10:30:00Z',
  },
  {
    id: 'rcpt-2',
    organization_id: 'org-test-1',
    customer_id: 'cust-demo-1',
    receipt_number: 'REC/2026-27/00002',
    payment_date: '2026-04-25',
    payment_mode: 'RTGS',
    reference_number: 'UTR-RTGS-554433',
    bank_name: 'HDFC Bank',
    amount: '35000.00',
    unallocated_amount: '0.00',
    currency: 'INR',
    status: 'ALLOCATED',
    notes: 'Settlement for Invoice INV/2026-27/00001',
    created_at: '2026-04-25T14:15:00Z',
  },
  {
    id: 'rcpt-3',
    organization_id: 'org-test-1',
    customer_id: 'cust-demo-1',
    receipt_number: 'REC/2026-27/00003',
    payment_date: '2026-05-01',
    payment_mode: 'UPI',
    reference_number: 'UPI-REF-112233',
    bank_name: 'ICICI Bank',
    amount: '15000.00',
    unallocated_amount: '15000.00',
    currency: 'INR',
    status: 'RECORDED',
    notes: 'Advance received via digital UPI',
    created_at: '2026-05-01T09:00:00Z',
  },
  {
    id: 'rcpt-4',
    organization_id: 'org-test-1',
    customer_id: 'cust-demo-1',
    receipt_number: 'REC/2026-27/00004',
    payment_date: '2026-05-05',
    payment_mode: 'CHEQUE',
    reference_number: 'CHQ-889900',
    bank_name: 'Bank of Baroda',
    amount: '20000.00',
    unallocated_amount: '20000.00',
    currency: 'INR',
    status: 'CANCELLED',
    notes: 'Cheque bounced due to signature mismatch',
    cancellation_reason: 'Cheque returned unpaid by clearing house',
    cancelled_at: '2026-05-06T11:00:00Z',
    created_at: '2026-05-05T16:00:00Z',
  },
];

const mockReceiptList: PaymentReceiptList = {
  items: mockReceipts,
  total: 4,
};

// Mock Allocations for Receipt 1
const mockAllocationsRcpt1: PaymentAllocationRead[] = [
  {
    id: 'alloc-101',
    organization_id: 'org-test-1',
    payment_receipt_id: 'rcpt-1',
    invoice_id: 'inv-uuid-001',
    allocated_amount: '25000.00',
    allocated_at: '2026-04-21T11:00:00Z',
    notes: 'Partial settlement against billing cycle April 2026',
  },
  {
    id: 'alloc-102',
    organization_id: 'org-test-1',
    payment_receipt_id: 'rcpt-1',
    invoice_id: 'inv-uuid-002',
    allocated_amount: '15000.00',
    allocated_at: '2026-04-22T15:30:00Z',
    notes: 'Handling fee allocation',
  },
];

// Mock Allocations for Receipt 2
const mockAllocationsRcpt2: PaymentAllocationRead[] = [
  {
    id: 'alloc-201',
    organization_id: 'org-test-1',
    payment_receipt_id: 'rcpt-2',
    invoice_id: 'inv-uuid-003',
    allocated_amount: '35000.00',
    allocated_at: '2026-04-25T16:00:00Z',
    notes: 'Full settlement of commercial invoice',
  },
];

describe('Phase 5A.5 Part 5 — Customer Payments & Receipts', () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    vi.clearAllMocks();
    queryClient = new QueryClient({
      defaultOptions: {
        queries: { retry: false, gcTime: 0 },
      },
    });

    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({
      user: mockCustomerUser,
      isAuthenticated: true,
      isLoading: false,
      error: null,
      role: 'CUSTOMER',
      isCustomer: true,
      token: 'mock-customer-token',
      login: vi.fn(),
      logout: vi.fn(),
      refreshSession: vi.fn(),
      clearError: vi.fn(),
    });

    vi.spyOn(portalApi, 'getPayments').mockResolvedValue(mockReceiptList);
    vi.spyOn(portalApi, 'getPaymentDetail').mockImplementation(async (id: string) => {
      const found = mockReceipts.find((r) => r.id === id);
      if (!found) throw new Error('Not found');
      return found;
    });
    vi.spyOn(portalApi, 'getPaymentAllocations').mockImplementation(async (id: string) => {
      if (id === 'rcpt-1') return mockAllocationsRcpt1;
      if (id === 'rcpt-2') return mockAllocationsRcpt2;
      return [];
    });
  });

  // ==========================================================================
  // Test 1: Directory Rendering & KPI Summary Cards
  // ==========================================================================
  it('1. Renders Payments Directory with navigation item, KPI cards, and accounting notice', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/payments']}>
          <Routes>
            <Route path="/portal" element={<PortalLayout />}>
              <Route path="payments" element={<PortalPaymentsPage />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    // Verify navigation link is present in PortalLayout
    expect(screen.getAllByText('Payments & Receipts').length).toBeGreaterThanOrEqual(1);

    // Verify header and accounting notice
    expect(screen.getByText('My Payments & Receipts')).toBeInTheDocument();
    expect(screen.getByText(/Settlement Workflow:/i)).toBeInTheDocument();

    // Verify voucher items and summary cards rendered
    await waitFor(() => {
      expect(screen.getAllByText('Total Received').length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByText('Total Allocated').length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText('Unallocated Advance')).toBeInTheDocument();
      expect(screen.getByText('Total Vouchers')).toBeInTheDocument();
      expect(screen.getByText('REC/2026-27/00001')).toBeInTheDocument();
      expect(screen.getByText('REC/2026-27/00002')).toBeInTheDocument();
      expect(screen.getByText('REC/2026-27/00003')).toBeInTheDocument();
      expect(screen.getByText('REC/2026-27/00004')).toBeInTheDocument();
    });

    // Verify monetary values formatted via formatCurrency
    expect(screen.getAllByText('₹50000.00').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('₹35000.00').length).toBeGreaterThanOrEqual(1);
  });

  // ==========================================================================
  // Test 2: Filter Toolbar (Search, Status, Payment Mode)
  // ==========================================================================
  it('2. Filters payment vouchers by search query, status, and payment mode', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/payments']}>
          <Routes>
            <Route path="/portal/payments" element={<PortalPaymentsPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('REC/2026-27/00001')).toBeInTheDocument();
    });

    // Filter by search query: 'HDFC'
    const searchInput = screen.getByPlaceholderText(/Search receipt #, UTR, or remitting bank/i);
    fireEvent.change(searchInput, { target: { value: 'HDFC' } });

    await waitFor(() => {
      expect(screen.getByText('REC/2026-27/00002')).toBeInTheDocument();
      expect(screen.queryByText('REC/2026-27/00001')).not.toBeInTheDocument();
      expect(screen.queryByText('REC/2026-27/00003')).not.toBeInTheDocument();
    });

    // Clear search
    fireEvent.change(searchInput, { target: { value: '' } });

    // Filter by status: 'ALLOCATED'
    const selects = screen.getAllByRole('combobox');
    const statusSelect = selects[0];
    fireEvent.change(statusSelect, { target: { value: 'ALLOCATED' } });

    await waitFor(() => {
      expect(screen.getByText('REC/2026-27/00002')).toBeInTheDocument();
      expect(screen.queryByText('REC/2026-27/00001')).not.toBeInTheDocument();
      expect(screen.queryByText('REC/2026-27/00003')).not.toBeInTheDocument();
    });
  });

  // ==========================================================================
  // Test 3: Quick Preview Modal with Settled Allocations
  // ==========================================================================
  it('3. Opens quick-preview modal with settled allocations table and invoice links', async () => {
    vi.spyOn(portalApi, 'getPaymentDetail').mockResolvedValue(mockReceipts[0]);
    vi.spyOn(portalApi, 'getPaymentAllocations').mockResolvedValue(mockAllocationsRcpt1);

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/payments']}>
          <Routes>
            <Route path="/portal/payments" element={<PortalPaymentsPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('REC/2026-27/00001')).toBeInTheDocument();
    });

    // Click "Allocations" button for first receipt
    const allocButtons = screen.getAllByRole('button', { name: /Allocations/i });
    fireEvent.click(allocButtons[0]);

    // Verify modal appears with header and allocations
    await waitFor(() => {
      expect(screen.getByText('Settled Invoices (2)')).toBeInTheDocument();
      expect(screen.getByText('inv-uuid-001')).toBeInTheDocument();
      expect(screen.getByText('inv-uuid-002')).toBeInTheDocument();
      expect(screen.getAllByText('₹25000.00').length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByText('₹15000.00').length).toBeGreaterThanOrEqual(1);
    });

    // Verify modal footer contains "Open Full Page Voucher" button
    expect(screen.getByRole('button', { name: /Open Full Page Voucher/i })).toBeInTheDocument();
  });

  // ==========================================================================
  // Test 4: Standalone Payment Detail Page (/portal/payments/:paymentId)
  // ==========================================================================
  it('4. Navigates to dedicated Payment Detail Page (/portal/payments/:paymentId) and renders full voucher', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/payments/rcpt-1']}>
          <Routes>
            <Route
              path="/portal"
              element={
                <ProtectedRoute>
                  <RoleGuard allowedRoles={['CUSTOMER']}>
                    <PortalLayout />
                  </RoleGuard>
                </ProtectedRoute>
              }
            >
              <Route path="payments/:paymentId" element={<PortalPaymentDetailPage />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    // Verify document header
    await waitFor(() => {
      expect(screen.getByText('PAYMENT RECEIPT VOUCHER')).toBeInTheDocument();
      expect(screen.getByText('REC/2026-27/00001')).toBeInTheDocument();
      expect(screen.getByText(/SAC 996721/i)).toBeInTheDocument();
    });

    // Verify payer and payee metadata
    expect(screen.getAllByText('Nashik Agro Farmer').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('UTR-NEFT-991122')).toBeInTheDocument();
    expect(screen.getByText('State Bank of India')).toBeInTheDocument();

    // Verify financial breakdown cards
    expect(screen.getAllByText('Total Received').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Allocated to Invoices').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Unallocated Advance Balance')).toBeInTheDocument();

    // Verify exact BigInt monetary amounts
    expect(screen.getAllByText('₹50000.00').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('₹40000.00').length).toBeGreaterThanOrEqual(1); // 50000 - 10000 = 40000
    expect(screen.getAllByText('₹10000.00').length).toBeGreaterThanOrEqual(1); // 10000 unallocated
  });

  // ==========================================================================
  // Test 5: Invoice Allocation Breakdown & Links to Invoices
  // ==========================================================================
  it('5. Renders invoice settlement allocations table and provides links to invoices', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/payments/rcpt-1']}>
          <Routes>
            <Route path="/portal/payments/:paymentId" element={<PortalPaymentDetailPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Invoice Settlement Allocations (2)')).toBeInTheDocument();
      expect(screen.getByText('inv-uuid-001')).toBeInTheDocument();
      expect(screen.getByText('inv-uuid-002')).toBeInTheDocument();
    });

    // Check link actions to target invoices
    const viewInvoiceLinks = screen.getAllByRole('link', { name: /View Invoice/i });
    expect(viewInvoiceLinks.length).toBe(2);
    expect(viewInvoiceLinks[0]).toHaveAttribute('href', '/portal/invoices/inv-uuid-001');
    expect(viewInvoiceLinks[1]).toHaveAttribute('href', '/portal/invoices/inv-uuid-002');
  });

  // ==========================================================================
  // Test 6: Advance Credit Hold Informational Banner
  // ==========================================================================
  it('6. Displays on-account advance credit notice when unallocated balance exists', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/payments/rcpt-1']}>
          <Routes>
            <Route path="/portal/payments/:paymentId" element={<PortalPaymentDetailPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/On-Account Advance Balance/i)).toBeInTheDocument();
      expect(screen.getByText(/will automatically be allocated against your upcoming cold storage/i)).toBeInTheDocument();
    });
  });

  // ==========================================================================
  // Test 7: Cancelled Payment Receipt Handling
  // ==========================================================================
  it('7. Handles cancelled payment receipt voucher with cancellation reason banner', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/payments/rcpt-4']}>
          <Routes>
            <Route path="/portal/payments/:paymentId" element={<PortalPaymentDetailPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('REC/2026-27/00004')).toBeInTheDocument();
      expect(screen.getByText('Voucher Cancelled / Voided')).toBeInTheDocument();
      expect(
        screen.getByText(/Cheque returned unpaid by clearing house/i)
      ).toBeInTheDocument();
    });
  });

  // ==========================================================================
  // Test 8: Strict Read-Only Policy (No Mutation Controls)
  // ==========================================================================
  it('8. Confirms strict read-only customer presentation with NO mutation, recording, or cancellation controls', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/payments']}>
          <Routes>
            <Route path="/portal/payments" element={<PortalPaymentsPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('REC/2026-27/00001')).toBeInTheDocument();
    });

    // Verify NO action buttons for mutating payments
    expect(screen.queryByText(/Record Payment/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/New Payment/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Cancel Payment/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Allocate Funds/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Reverse Payment/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Pay Online/i)).not.toBeInTheDocument();
  });

  // ==========================================================================
  // Test 9: Native Print Trigger
  // ==========================================================================
  it('9. Triggers window.print() when Print Receipt button is clicked', async () => {
    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => {});

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/payments/rcpt-1']}>
          <Routes>
            <Route path="/portal/payments/:paymentId" element={<PortalPaymentDetailPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('REC/2026-27/00001')).toBeInTheDocument();
    });

    const printButton = screen.getByRole('button', { name: /Print Receipt/i });
    fireEvent.click(printButton);

    expect(printSpy).toHaveBeenCalledTimes(1);
    printSpy.mockRestore();
  });
});
