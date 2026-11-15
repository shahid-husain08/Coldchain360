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
import { PortalStatementPage } from '../pages/portal/PortalStatementPage';
import {
  CustomerStatementResponse,
  CustomerReceivablesResponse,
} from '../types/portal';

// ----------------------------------------------------------------------------
// Mock Customer User Profile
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
// Mock Statement Data
// ----------------------------------------------------------------------------
const mockStatement: CustomerStatementResponse = {
  customer_id: 'cust-demo-1',
  customer_name: 'Nashik Agro Farmer Producer Co',
  from_date: '2026-04-01',
  to_date: '2026-04-30',
  opening_balance: '10000.00',
  total_debits: '35000.00',
  total_credits: '20000.00',
  closing_balance: '25000.00',
  currency: 'INR',
  transactions: [
    {
      id: 'tx-1',
      entry_date: '2026-04-10',
      entry_type: 'DEBIT',
      reference_type: 'INVOICE',
      reference_id: 'inv-uuid-1',
      reference_number: 'INV/2026-27/00010',
      description: 'Monthly cold storage charges April 2026',
      debit_amount: '35000.00',
      credit_amount: '0.00',
      running_balance: '45000.00',
      created_at: '2026-04-10T10:00:00Z',
    },
    {
      id: 'tx-2',
      entry_date: '2026-04-20',
      entry_type: 'CREDIT',
      reference_type: 'PAYMENT_RECEIPT',
      reference_id: 'rcpt-uuid-1',
      reference_number: 'REC/2026-27/00001',
      description: 'Bank NEFT receipt allocation',
      debit_amount: '0.00',
      credit_amount: '20000.00',
      running_balance: '25000.00',
      created_at: '2026-04-20T12:00:00Z',
    },
  ],
};

// ----------------------------------------------------------------------------
// Mock Receivables Aging Data
// ----------------------------------------------------------------------------
const mockReceivables: CustomerReceivablesResponse = {
  customer_id: 'cust-demo-1',
  customer_name: 'Nashik Agro Farmer Producer Co',
  as_of_date: '2026-04-30',
  total_outstanding: '35000.00',
  total_unallocated_payments: '10000.00',
  net_receivable: '25000.00',
  bucket_current: '10000.00',
  bucket_1_30: '15000.00',
  bucket_31_60: '5000.00',
  bucket_61_90: '3000.00',
  bucket_90_plus: '2000.00',
  currency: 'INR',
  invoices: [
    {
      invoice_id: 'inv-uuid-1',
      invoice_number: 'INV/2026-27/00010',
      invoice_date: '2026-04-10',
      due_date: '2026-04-25',
      total_amount: '35000.00',
      paid_amount: '10000.00',
      balance_due: '25000.00',
      days_past_due: 5,
      aging_bucket: '1-30',
    },
  ],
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

const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
      mutations: { retry: false },
    },
  });

describe('Phase 5A.5 Part 6 — Customer Account Statement & Receivables UI', () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    vi.clearAllMocks();
    queryClient = createTestQueryClient();
    setupAuthMock(mockCustomerUser);

    vi.spyOn(portalApi, 'getStatement').mockResolvedValue(mockStatement);
    vi.spyOn(portalApi, 'getReceivables').mockResolvedValue(mockReceivables);
    vi.spyOn(portalApi, 'exportStatementCsv').mockResolvedValue(undefined);
  });

  // --------------------------------------------------------------------------
  // 1. Navigation & Route Presence
  // --------------------------------------------------------------------------
  it('renders navigation link for Account Statement in PortalLayout and loads statement view', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/statement']}>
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
              <Route path="statement" element={<PortalStatementPage />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );

    // Verify navigation link exists
    expect(screen.getAllByText('Account Statement').length).toBeGreaterThanOrEqual(1);

    // Verify page header
    expect(screen.getByText('Account Statement of Ledger')).toBeInTheDocument();
  });

  // --------------------------------------------------------------------------
  // 2. Customer Metadata & Date Range Selector
  // --------------------------------------------------------------------------
  it('renders customer account details, evaluation window, and handles date range presets', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/statement']}>
          <PortalStatementPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getAllByText('Nashik Agro Farmer Producer Co').length).toBeGreaterThanOrEqual(1);
      expect(screen.getAllByText('INR').length).toBeGreaterThanOrEqual(1);
    });

    // Check presets exist
    const last30Btn = screen.getByRole('button', { name: 'Last 30 Days' });
    const thisMonthBtn = screen.getByRole('button', { name: 'This Month' });
    const last90Btn = screen.getByRole('button', { name: 'Last 90 Days' });
    const fyBtn = screen.getByRole('button', { name: 'Current FY' });

    expect(last30Btn).toBeInTheDocument();
    expect(thisMonthBtn).toBeInTheDocument();
    expect(last90Btn).toBeInTheDocument();
    expect(fyBtn).toBeInTheDocument();

    // Click 'Last 30 Days' preset
    fireEvent.click(last30Btn);

    // Click 'Current FY' preset
    fireEvent.click(fyBtn);

    // Manual date inputs
    const fromInput = screen.getByLabelText('Statement start date') as HTMLInputElement;
    const toInput = screen.getByLabelText('Statement end date') as HTMLInputElement;

    fireEvent.change(fromInput, { target: { value: '2026-01-01' } });
    fireEvent.change(toInput, { target: { value: '2026-03-31' } });

    expect(fromInput.value).toBe('2026-01-01');
    expect(toInput.value).toBe('2026-03-31');
  });

  // --------------------------------------------------------------------------
  // 3. Financial KPI Summary Cards & Reconciliation Invariant
  // --------------------------------------------------------------------------
  it('displays financial KPI summary cards with BigInt decimal precision and reconciliation invariant', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/statement']}>
          <PortalStatementPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Opening Balance')).toBeInTheDocument();
      expect(screen.getAllByText('₹10000.00').length).toBeGreaterThanOrEqual(1);

      expect(screen.getByText('Total Debits (Billed)')).toBeInTheDocument();
      expect(screen.getAllByText('₹35000.00').length).toBeGreaterThanOrEqual(1);

      expect(screen.getByText('Total Credits (Paid)')).toBeInTheDocument();
      expect(screen.getAllByText('₹20000.00').length).toBeGreaterThanOrEqual(1);

      expect(screen.getByText('Closing Ledger Balance')).toBeInTheDocument();
      expect(screen.getAllByText('₹25000.00').length).toBeGreaterThanOrEqual(1);
    });

    // Verify reconciliation invariant message
    expect(screen.getByText(/Double-Entry Ledger Invariant/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Closing Balance = Opening Balance \+ Total Debits - Total Credits/i)
    ).toBeInTheDocument();
  });

  // --------------------------------------------------------------------------
  // 4. Receivables Aging Analysis & Overdue Invoices
  // --------------------------------------------------------------------------
  it('renders accounts receivable aging breakdown with net outstanding and unpaid invoices drilldown', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/statement']}>
          <PortalStatementPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Accounts Receivable Aging Breakdown')).toBeInTheDocument();
      expect(screen.getByText(/Net Outstanding: ₹25000.00/)).toBeInTheDocument();
      expect(screen.getByText(/Unallocated Advance: -₹10000.00/)).toBeInTheDocument();

      // Aging bucket amounts
      expect(screen.getAllByText('₹15000.00').length).toBeGreaterThanOrEqual(1); // 1-30 Days
      expect(screen.getAllByText('₹5000.00').length).toBeGreaterThanOrEqual(1);  // 31-60 Days
      expect(screen.getAllByText('₹3000.00').length).toBeGreaterThanOrEqual(1);  // 61-90 Days
      expect(screen.getAllByText('₹2000.00').length).toBeGreaterThanOrEqual(1);  // > 90 Days
    });

    // Expand unpaid invoices drilldown
    const toggleInvoicesBtn = screen.getByRole('button', {
      name: /Show Itemized Unpaid Invoices \(1\)/i,
    });
    expect(toggleInvoicesBtn).toBeInTheDocument();
    fireEvent.click(toggleInvoicesBtn);

    // Verify invoice row appears
    await waitFor(() => {
      expect(screen.getAllByText('INV/2026-27/00010').length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText('2026-04-25')).toBeInTheDocument();
    });
  });

  // --------------------------------------------------------------------------
  // 5. Chronological Ledger Table & Document Reference Links
  // --------------------------------------------------------------------------
  it('renders chronological ledger entries table with clickable reference links to invoice and payment details', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/statement']}>
          <PortalStatementPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Chronological Ledger Entries \(2\)/)).toBeInTheDocument();
      expect(screen.getByText('Monthly cold storage charges April 2026')).toBeInTheDocument();
      expect(screen.getByText('Bank NEFT receipt allocation')).toBeInTheDocument();
      expect(screen.getByText('₹45000.00')).toBeInTheDocument(); // running balance after debit
    });

    // Check link to invoice detail
    const invoiceLink = screen.getByRole('link', { name: /INV\/2026-27\/00010/ });
    expect(invoiceLink).toBeInTheDocument();
    expect(invoiceLink.getAttribute('href')).toBe('/portal/invoices/inv-uuid-1');

    // Check link to payment receipt detail
    const paymentLink = screen.getByRole('link', { name: /REC\/2026-27\/00001/ });
    expect(paymentLink).toBeInTheDocument();
    expect(paymentLink.getAttribute('href')).toBe('/portal/payments/rcpt-uuid-1');
  });

  // --------------------------------------------------------------------------
  // 6. CSV Export Trigger
  // --------------------------------------------------------------------------
  it('triggers statement CSV streaming export with selected date range', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/statement']}>
          <PortalStatementPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getAllByText('Nashik Agro Farmer Producer Co').length).toBeGreaterThanOrEqual(1);
    });

    const exportBtn = screen.getByRole('button', { name: /Export Statement CSV/ });
    expect(exportBtn).not.toBeDisabled();
    fireEvent.click(exportBtn);

    await waitFor(() => {
      expect(portalApi.exportStatementCsv).toHaveBeenCalledTimes(1);
      expect(portalApi.exportStatementCsv).toHaveBeenCalledWith({
        from_date: expect.any(String),
        to_date: expect.any(String),
      });
    });
  });

  // --------------------------------------------------------------------------
  // 7. Native Browser Print Trigger
  // --------------------------------------------------------------------------
  it('triggers native browser print on Print Statement click', async () => {
    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => {});

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/statement']}>
          <PortalStatementPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    const printBtn = screen.getByRole('button', { name: /Print Statement/ });
    expect(printBtn).toBeInTheDocument();

    fireEvent.click(printBtn);
    expect(printSpy).toHaveBeenCalledTimes(1);

    printSpy.mockRestore();
  });

  // --------------------------------------------------------------------------
  // 8. Strict Read-Only Security Invariant
  // --------------------------------------------------------------------------
  it('strictly enforces read-only presentation with no mutation controls for CUSTOMER role', async () => {
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/statement']}>
          <PortalStatementPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText('Account Statement of Ledger')).toBeInTheDocument();
    });

    // Ensure NO mutation buttons exist
    expect(screen.queryByRole('button', { name: /Create Invoice/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Record Payment/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Post Entry/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Reconcile/i })).not.toBeInTheDocument();

    // Verify informational read-only audit notice
    expect(screen.getByText('Audit-Grade Read-Only Ledger')).toBeInTheDocument();
    expect(
      screen.getByText(/Customer financial ledger entries are automatically posted by system billing runs/i)
    ).toBeInTheDocument();
  });

  // --------------------------------------------------------------------------
  // 9. Empty State Handling
  // --------------------------------------------------------------------------
  it('handles empty statement state gracefully when no transactions exist in the date window', async () => {
    vi.spyOn(portalApi, 'getStatement').mockResolvedValueOnce({
      ...mockStatement,
      opening_balance: '0.00',
      total_debits: '0.00',
      total_credits: '0.00',
      closing_balance: '0.00',
      transactions: [],
    });

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/statement']}>
          <PortalStatementPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(
        screen.getByText('No ledger transactions in this date window.')
      ).toBeInTheDocument();
    });
  });

  // --------------------------------------------------------------------------
  // 10. Error State Handling & Retry
  // --------------------------------------------------------------------------
  it('handles statement API error state gracefully with retry button', async () => {
    vi.spyOn(portalApi, 'getStatement')
      .mockRejectedValueOnce(new Error('Failed to load statement ledger'))
      .mockResolvedValueOnce(mockStatement);

    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={['/portal/statement']}>
          <PortalStatementPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(
        screen.getByText('Unable to generate account statement for the requested period.')
      ).toBeInTheDocument();
    });

    const retryBtn = screen.getByRole('button', { name: 'Retry' });
    expect(retryBtn).toBeInTheDocument();

    fireEvent.click(retryBtn);

    await waitFor(() => {
      expect(screen.getAllByText('Nashik Agro Farmer Producer Co').length).toBeGreaterThanOrEqual(1);
    });
  });
});
