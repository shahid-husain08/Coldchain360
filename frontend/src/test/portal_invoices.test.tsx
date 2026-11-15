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
import { PortalInvoicesPage } from '../pages/portal/PortalInvoicesPage';
import { PortalInvoiceDetailPage } from '../pages/portal/PortalInvoiceDetailPage';
import {
  InvoiceListResponse,
  InvoiceResponse,
  InternalCreditAdjustmentList,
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
// Mock Invoices & Credit Notes
// ----------------------------------------------------------------------------
const mockTaxInvoice: InvoiceResponse = {
  id: 'inv-uuid-1',
  organization_id: 'org-test-1',
  billing_run_id: 'run-uuid-1',
  customer_id: 'cust-demo-1',
  original_invoice_id: null,
  invoice_number: 'INV/2026-27/00001',
  invoice_type: 'TAX_INVOICE',
  status: 'PARTIALLY_PAID',
  invoice_date: '2026-11-01',
  due_date: '2026-11-15',
  currency: 'INR',
  subtotal: '10000.00',
  cgst_amount: '900.00',
  sgst_amount: '900.00',
  igst_amount: '0.00',
  total_tax_amount: '1800.00',
  total_amount: '11800.00',
  paid_amount: '5000.00',
  balance_due: '6800.00',
  customer_legal_name: 'Nashik Agro FPO Ltd',
  customer_trade_name: 'Nashik Agro',
  customer_gstin: '27AABCN1234F1Z1',
  customer_pan: 'AABCN1234F',
  customer_state_code: '27',
  customer_billing_address: 'Plot 42, MIDC Ambad, Nashik, Maharashtra 422010',
  place_of_supply_state_code: '27',
  is_inter_state: false,
  issued_at: '2026-11-01T10:00:00Z',
  period_start: '2026-10-01',
  period_end: '2026-10-31',
  org_legal_name: 'MahaCold Logistics Pvt Ltd',
  org_trade_name: 'MahaCold Ambad Facility',
  org_gstin: '27AAACM1234A1Z5',
  org_pan: 'AAACM1234A',
  org_state_code: '27',
  org_billing_address: 'Survey 108, Ambad Cold Corridor, Nashik 422010',
  notes: 'Payment terms: 15 days from issuance via NEFT/RTGS.',
  created_at: '2026-11-01T10:00:00Z',
  updated_at: '2026-11-01T10:00:00Z',
  lines: [
    {
      id: 'line-uuid-1',
      organization_id: 'org-test-1',
      invoice_id: 'inv-uuid-1',
      charge_line_id: 'chg-uuid-1',
      line_number: 1,
      charge_type: 'STORAGE',
      sac_code: '996721',
      description: 'Cold Room Storage - Potato Kufri Jyoti (Batch BATCH-2026-001)',
      commodity: 'Potato',
      batch_number: 'BATCH-2026-001',
      quantity: '500.00',
      unit: 'BAGS',
      days_billed: 30,
      unit_rate: '20.0000',
      rate_basis: 'MONTHLY',
      subtotal: '10000.00',
      tax_category: 'TAXABLE',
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

const mockCreditNote: InvoiceResponse = {
  id: 'cn-uuid-1',
  organization_id: 'org-test-1',
  billing_run_id: 'run-uuid-2',
  customer_id: 'cust-demo-1',
  original_invoice_id: 'inv-uuid-1',
  invoice_number: 'CN/2026-27/00001',
  invoice_type: 'CREDIT_NOTE',
  status: 'PAID',
  invoice_date: '2026-11-05',
  due_date: '2026-11-05',
  currency: 'INR',
  subtotal: '-1000.00',
  cgst_amount: '-90.00',
  sgst_amount: '-90.00',
  igst_amount: '0.00',
  total_tax_amount: '-180.00',
  total_amount: '-1180.00',
  paid_amount: '0.00',
  balance_due: '-1180.00',
  customer_legal_name: 'Nashik Agro FPO Ltd',
  customer_trade_name: 'Nashik Agro',
  customer_gstin: '27AABCN1234F1Z1',
  customer_pan: 'AABCN1234F',
  customer_state_code: '27',
  customer_billing_address: 'Plot 42, MIDC Ambad, Nashik, Maharashtra 422010',
  place_of_supply_state_code: '27',
  is_inter_state: false,
  issued_at: '2026-11-05T12:00:00Z',
  period_start: '2026-10-01',
  period_end: '2026-10-31',
  org_legal_name: 'MahaCold Logistics Pvt Ltd',
  org_trade_name: 'MahaCold Ambad Facility',
  org_gstin: '27AAACM1234A1Z5',
  org_pan: 'AAACM1234A',
  org_state_code: '27',
  org_billing_address: 'Survey 108, Ambad Cold Corridor, Nashik 422010',
  notes: 'Statutory GST credit note for temperature adjustment on Chamber C.',
  created_at: '2026-11-05T12:00:00Z',
  updated_at: '2026-11-05T12:00:00Z',
  lines: [
    {
      id: 'line-uuid-cn-1',
      organization_id: 'org-test-1',
      invoice_id: 'cn-uuid-1',
      charge_line_id: 'chg-uuid-2',
      line_number: 1,
      charge_type: 'STORAGE',
      sac_code: '996721',
      description: 'Tariff Rebate - Chamber C Temperature Fluctuation Credit',
      commodity: 'Potato',
      batch_number: 'BATCH-2026-001',
      quantity: '500.00',
      unit: 'BAGS',
      days_billed: 30,
      unit_rate: '-2.0000',
      rate_basis: 'MONTHLY',
      subtotal: '-1000.00',
      tax_category: 'TAXABLE',
      tax_rate: '18.00',
      cgst_rate: '9.00',
      cgst_amount: '-90.00',
      sgst_rate: '9.00',
      sgst_amount: '-90.00',
      igst_rate: '0.00',
      igst_amount: '0.00',
      tax_amount: '-180.00',
      total_amount: '-1180.00',
    },
  ],
};

const mockInvoicesList: InvoiceListResponse = {
  items: [mockTaxInvoice, mockCreditNote],
  total: 2,
};

const mockCreditNotesList: InvoiceListResponse = {
  items: [mockCreditNote],
  total: 1,
};

const mockInternalAdjustmentsList: InternalCreditAdjustmentList = {
  items: [
    {
      id: 'adj-uuid-1',
      organization_id: 'org-test-1',
      customer_id: 'cust-demo-1',
      billing_run_id: 'run-uuid-3',
      adjustment_number: 'ICA-2026-0001',
      amount: '500.00',
      currency: 'INR',
      reason: 'Quality assessment moisture loss allowance',
      notes: 'Pending CA reconciliation at month-end closing.',
      status: 'PENDING_CA_RECONCILIATION',
      created_at: '2026-11-07T14:30:00Z',
      reconciled_at: null,
      resolution_notes: null,
    },
  ],
  total: 1,
};

// ----------------------------------------------------------------------------
// Test Setup Helper
// ----------------------------------------------------------------------------
const createTestQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });

describe('Phase 5A.5 Part 4 — Customer Invoices & Credit Notes', () => {
  let queryClient: QueryClient;

  beforeEach(() => {
    queryClient = createTestQueryClient();
    vi.clearAllMocks();

    // Mock authenticated customer session
    vi.spyOn(AuthContextModule, 'useAuth').mockReturnValue({
      user: mockCustomerUser,
      token: 'jwt-customer-token',
      isAuthenticated: true,
      isLoading: false,
      error: null,
      role: 'CUSTOMER',
      isCustomer: true,
      login: vi.fn(),
      logout: vi.fn(),
      refreshSession: vi.fn().mockResolvedValue(true),
      clearError: vi.fn(),
    });

    // Default API mocks
    vi.spyOn(portalApi, 'getInvoices').mockResolvedValue(mockInvoicesList);
    vi.spyOn(portalApi, 'getInvoiceDetail').mockImplementation(async (id: string) => {
      if (id === 'inv-uuid-1') return mockTaxInvoice;
      if (id === 'cn-uuid-1') return mockCreditNote;
      throw new Error('Invoice not found');
    });
    vi.spyOn(portalApi, 'getInvoiceLines').mockImplementation(async (id: string) => {
      if (id === 'inv-uuid-1') return mockTaxInvoice.lines;
      if (id === 'cn-uuid-1') return mockCreditNote.lines;
      return [];
    });
    vi.spyOn(portalApi, 'getCreditNotes').mockResolvedValue(mockCreditNotesList);
    vi.spyOn(portalApi, 'getInternalAdjustments').mockResolvedValue(mockInternalAdjustmentsList);
  });

  const renderPortalWithRoute = (initialPath: string = '/portal/invoices') => {
    return render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={[initialPath]}>
          <Routes>
            <Route path="/login" element={<div>Login Page</div>} />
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
              <Route path="invoices" element={<PortalInvoicesPage />} />
              <Route path="invoices/:invoiceId" element={<PortalInvoiceDetailPage />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>
    );
  };

  it('1. Renders Invoices Directory with navigation item, KPI cards, and statutory notice', async () => {
    renderPortalWithRoute('/portal/invoices');

    // 1. Navigation Item
    expect(screen.getAllByText('Invoices & Credits').length).toBeGreaterThanOrEqual(1);

    // 2. Page Header & Invariant Notice
    expect(screen.getByText('My Invoices & Credit Notes')).toBeInTheDocument();
    expect(screen.getByText(/GST Compliance Invariant:/i)).toBeInTheDocument();
    expect(screen.getAllByText('996721').length).toBeGreaterThanOrEqual(1);

    // 3. Wait for API invoices to load
    await waitFor(() => {
      expect(screen.getByText('INV/2026-27/00001')).toBeInTheDocument();
      expect(screen.getByText('CN/2026-27/00001')).toBeInTheDocument();
    });

    // 4. KPI Summary Cards with Accurate View Labels
    expect(screen.getByText('Total Invoiced')).toBeInTheDocument();
    expect(screen.getByText('Outstanding Balance')).toBeInTheDocument();
    expect(screen.getByText('Total Paid Amount')).toBeInTheDocument();
    expect(screen.getByText('Credit Adjustments')).toBeInTheDocument();

    // 5. Status Badges
    expect(screen.getAllByText('PARTIALLY PAID').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('PAID').length).toBeGreaterThanOrEqual(1);
  });

  it('2. Filters invoices by search query, document type, and status', async () => {
    renderPortalWithRoute('/portal/invoices');

    await waitFor(() => {
      expect(screen.getAllByText('INV/2026-27/00001').length).toBeGreaterThanOrEqual(1);
    });

    // Search by invoice sequence
    const searchInput = screen.getByPlaceholderText(/Search invoice sequence/i);
    fireEvent.change(searchInput, { target: { value: 'INV/2026-27/00001' } });

    // Should filter locally and call API
    expect(screen.getByText('INV/2026-27/00001')).toBeInTheDocument();
    expect(screen.queryByText('CN/2026-27/00001')).not.toBeInTheDocument();

    // Filter by type
    const typeSelect = screen.getByTitle(/Filter by document type/i);
    fireEvent.change(typeSelect, { target: { value: 'TAX_INVOICE' } });

    await waitFor(() => {
      expect(portalApi.getInvoices).toHaveBeenCalledWith(
        expect.objectContaining({
          invoice_type: 'TAX_INVOICE',
        })
      );
    });

    // Clear filters
    const clearBtn = screen.getByTitle('Clear all filters');
    fireEvent.click(clearBtn);

    await waitFor(() => {
      expect(searchInput).toHaveValue('');
    });
  });

  it('3. Switches between Tax Invoices, Statutory Credit Notes, and Internal Adjustments tabs', async () => {
    renderPortalWithRoute('/portal/invoices');

    await waitFor(() => {
      expect(screen.getAllByText('INV/2026-27/00001').length).toBeGreaterThanOrEqual(1);
    });

    // Switch to Tab 2: Statutory Credit Notes
    const creditNotesTab = screen.getByRole('button', { name: /Statutory Credit Notes/i });
    fireEvent.click(creditNotesTab);

    await waitFor(() => {
      expect(portalApi.getCreditNotes).toHaveBeenCalled();
      expect(screen.getByText('CN/2026-27/00001')).toBeInTheDocument();
    });

    // Switch to Tab 3: Internal Adjustments
    const adjustmentsTab = screen.getByRole('button', { name: /Internal Adjustments/i });
    fireEvent.click(adjustmentsTab);

    await waitFor(() => {
      expect(portalApi.getInternalAdjustments).toHaveBeenCalled();
      expect(screen.getByText('ICA-2026-0001')).toBeInTheDocument();
      expect(screen.getByText('PENDING CA RECON')).toBeInTheDocument();
      expect(screen.getByText('Quality assessment moisture loss allowance')).toBeInTheDocument();
    });
  });

  it('4. Opens Quick-Preview Modal with itemized lines, SAC 996721, and frozen tax breakdown', async () => {
    renderPortalWithRoute('/portal/invoices');

    await waitFor(() => {
      expect(screen.getAllByText('INV/2026-27/00001').length).toBeGreaterThanOrEqual(1);
    });

    // Click "View" on the first invoice row
    const viewButtons = screen.getAllByRole('button', { name: /View/i });
    fireEvent.click(viewButtons[0]);

    // Modal dialog opens
    await waitFor(() => {
      expect(screen.getByText('Billed By (Cold Storage Operator)')).toBeInTheDocument();
      expect(screen.getByText('MahaCold Logistics Pvt Ltd')).toBeInTheDocument();
      expect(screen.getByText('Nashik Agro FPO Ltd')).toBeInTheDocument();
    });

    // Itemized lines
    expect(screen.getByText(/Cold Room Storage - Potato/i)).toBeInTheDocument();
    expect(screen.getAllByText('996721').length).toBeGreaterThanOrEqual(1);

    // Tax Totals
    expect(screen.getByText('Taxable Subtotal:')).toBeInTheDocument();
    expect(screen.getByText('Total Tax:')).toBeInTheDocument();
    expect(screen.getByText('Balance Due:')).toBeInTheDocument();

    // Close modal
    const closeBtn = screen.getByRole('button', { name: 'Close' });
    fireEvent.click(closeBtn);
  });

  it('5. Navigates to dedicated Invoice Detail Page (/portal/invoices/:invoiceId) and renders full official tax invoice', async () => {
    renderPortalWithRoute('/portal/invoices/inv-uuid-1');

    // Official Document Header
    await waitFor(() => {
      expect(screen.getByText('TAX INVOICE')).toBeInTheDocument();
      expect(screen.getAllByText('INV/2026-27/00001').length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText('Section 31 CGST Act, 2017')).toBeInTheDocument();
    });

    // Billed By & Billed To Profile Snapshots
    expect(screen.getByText('MahaCold Logistics Pvt Ltd')).toBeInTheDocument();
    expect(screen.getByText('27AAACM1234A1Z5')).toBeInTheDocument();
    expect(screen.getByText('Nashik Agro FPO Ltd')).toBeInTheDocument();
    expect(screen.getByText('27AABCN1234F1Z1')).toBeInTheDocument();

    // Itemized Services Table
    expect(screen.getByText('Cold Room Storage - Potato Kufri Jyoti (Batch BATCH-2026-001)')).toBeInTheDocument();
    expect(screen.getByText('500.00 BAGS')).toBeInTheDocument();
    expect(screen.getAllByText('₹10000.00').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('₹1800.00').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('₹11800.00').length).toBeGreaterThanOrEqual(1);

    // GST Component Breakdown
    expect(screen.getByText('Central GST (CGST):')).toBeInTheDocument();
    expect(screen.getByText('State GST (SGST):')).toBeInTheDocument();
    expect(screen.getByText('Integrated GST (IGST):')).toBeInTheDocument();
    expect(screen.getAllByText('₹900.00').length).toBeGreaterThanOrEqual(2);

    // Financial Totals
    expect(screen.getByText('₹5000.00')).toBeInTheDocument();
    expect(screen.getByText('₹6800.00')).toBeInTheDocument();

    // Linked Credit Note
    expect(screen.getByText('Linked Statutory Credit Notes (1)')).toBeInTheDocument();
    expect(screen.getByText('CN/2026-27/00001')).toBeInTheDocument();

    // Print button exists
    expect(screen.getByRole('button', { name: /Print Invoice/i })).toBeInTheDocument();
  });

  it('6. Renders Statutory Credit Note details with reference to original Tax Invoice', async () => {
    renderPortalWithRoute('/portal/invoices/cn-uuid-1');

    await waitFor(() => {
      expect(screen.getByText('STATUTORY CREDIT NOTE')).toBeInTheDocument();
      expect(screen.getAllByText('CN/2026-27/00001').length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText('Section 34 CGST Act, 2017')).toBeInTheDocument();
    });

    // Linked Tax Invoice Banner
    expect(screen.getByText(/Linked Tax Invoice:/i)).toBeInTheDocument();
    expect(screen.getByText('inv-uuid-1')).toBeInTheDocument();
    expect(screen.getByText(/View Original Invoice/i)).toBeInTheDocument();
  });

  it('7. Handles restricted invoice access and 404 error states gracefully', async () => {
    vi.spyOn(portalApi, 'getInvoiceDetail').mockRejectedValueOnce(new Error('Access forbidden: 404 Not Found'));

    renderPortalWithRoute('/portal/invoices/foreign-invoice-999');

    await waitFor(() => {
      expect(screen.getByText(/Invoice Access Restricted or Not Found/i)).toBeInTheDocument();
      expect(screen.getByText(/foreign-invoice-999/i)).toBeInTheDocument();
    });

    expect(screen.getByRole('button', { name: /Return to Invoices/i })).toBeInTheDocument();
  });

  it('8. Confirms strict read-only customer presentation with NO mutation or cancellation controls', async () => {
    renderPortalWithRoute('/portal/invoices');

    await waitFor(() => {
      expect(screen.getAllByText('INV/2026-27/00001').length).toBeGreaterThanOrEqual(1);
    });

    // Confirm absence of internal staff controls
    expect(screen.queryByRole('button', { name: /Generate Invoice/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Create Credit Note/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Create Adjustment/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Void Invoice/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Cancel Invoice/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Record Payment/i })).not.toBeInTheDocument();
  });

  it('9. Triggers window.print() on print button click without runtime error', async () => {
    const printSpy = vi.spyOn(window, 'print').mockImplementation(() => {});

    renderPortalWithRoute('/portal/invoices/inv-uuid-1');

    await waitFor(() => {
      expect(screen.getAllByText('INV/2026-27/00001').length).toBeGreaterThanOrEqual(1);
    });

    const printBtn = screen.getByRole('button', { name: /Print Invoice/i });
    fireEvent.click(printBtn);

    expect(printSpy).toHaveBeenCalled();
  });
});
