import React, { useState, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  FileText,
  Search,
  RefreshCw,
  Eye,
  AlertCircle,
  ShieldCheck,
  Receipt,
  Scale,
  DollarSign,
  ChevronRight,
  X,
} from 'lucide-react';
import { useCustomerInvoices, useCustomerCreditNotes, useCustomerAdjustments } from '../../hooks/usePortal';
import { PortalInvoiceModal } from '../../components/portal/PortalInvoiceModal';
import { Badge } from '../../components/common/Badge';
import { formatCurrency, addDecimals } from '../../utils/decimal';

export const PortalInvoicesPage: React.FC = () => {
  const navigate = useNavigate();

  // Tab state: 'ALL' | 'CREDIT_NOTES' | 'ADJUSTMENTS'
  const [activeTab, setActiveTab] = useState<'ALL' | 'CREDIT_NOTES' | 'ADJUSTMENTS'>('ALL');

  // Filters state
  const [searchInvoice, setSearchInvoice] = useState('');
  const [typeFilter, setTypeFilter] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [fromDate, setFromDate] = useState<string>('');
  const [toDate, setToDate] = useState<string>('');
  const [selectedInvoiceId, setSelectedInvoiceId] = useState<string | null>(null);

  // Queries
  const {
    data: invoicesData,
    isLoading: loadingInvoices,
    error: invoicesError,
    refetch: refetchInvoices,
  } = useCustomerInvoices({
    invoice_type: typeFilter || undefined,
    status: statusFilter || undefined,
    from_date: fromDate || undefined,
    to_date: toDate || undefined,
    limit: 100,
    skip: 0,
  });

  const {
    data: creditNotesData,
    isLoading: loadingCreditNotes,
    error: creditNotesError,
    refetch: refetchCreditNotes,
  } = useCustomerCreditNotes({
    status: statusFilter || undefined,
    limit: 100,
    skip: 0,
  });

  const {
    data: adjustmentsData,
    isLoading: loadingAdjustments,
    error: adjustmentsError,
    refetch: refetchAdjustments,
  } = useCustomerAdjustments({
    status: statusFilter || undefined,
    from_date: fromDate || undefined,
    to_date: toDate || undefined,
    limit: 100,
    skip: 0,
  });

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'PAID':
        return <Badge variant="success">PAID</Badge>;
      case 'PARTIALLY_PAID':
        return <Badge variant="warning">PARTIALLY PAID</Badge>;
      case 'ISSUED':
        return <Badge variant="accent">ISSUED</Badge>;
      case 'VOID':
      case 'CANCELLED':
        return <Badge variant="danger">{status}</Badge>;
      case 'PENDING_CA_RECONCILIATION':
        return <Badge variant="warning">PENDING CA RECON</Badge>;
      case 'RECONCILED':
        return <Badge variant="success">RECONCILED</Badge>;
      case 'WRITTEN_OFF':
        return <Badge variant="neutral">WRITTEN OFF</Badge>;
      case 'REJECTED':
        return <Badge variant="danger">REJECTED</Badge>;
      default:
        return <Badge variant="neutral">{status}</Badge>;
    }
  };

  // Filtered Invoices (Tab 1)
  const filteredInvoices = useMemo(() => {
    if (!invoicesData?.items) return [];
    if (!searchInvoice.trim()) return invoicesData.items;
    const q = searchInvoice.toLowerCase();
    return invoicesData.items.filter(
      (inv) =>
        inv.invoice_number.toLowerCase().includes(q) ||
        (inv.customer_legal_name && inv.customer_legal_name.toLowerCase().includes(q))
    );
  }, [invoicesData, searchInvoice]);

  // Filtered Credit Notes (Tab 2)
  const filteredCreditNotes = useMemo(() => {
    if (!creditNotesData?.items) return [];
    if (!searchInvoice.trim()) return creditNotesData.items;
    const q = searchInvoice.toLowerCase();
    return creditNotesData.items.filter((cn) => cn.invoice_number.toLowerCase().includes(q));
  }, [creditNotesData, searchInvoice]);

  // Filtered Adjustments (Tab 3)
  const filteredAdjustments = useMemo(() => {
    if (!adjustmentsData?.items) return [];
    if (!searchInvoice.trim()) return adjustmentsData.items;
    const q = searchInvoice.toLowerCase();
    return adjustmentsData.items.filter(
      (adj) =>
        (adj.adjustment_number && adj.adjustment_number.toLowerCase().includes(q)) ||
        (adj.reason && adj.reason.toLowerCase().includes(q))
    );
  }, [adjustmentsData, searchInvoice]);

  // KPI Calculations (Page-View Labeled)
  const kpiStats = useMemo(() => {
    let totalInvoiced = '0.00';
    let totalBalanceDue = '0.00';
    let totalPaid = '0.00';
    let activeCount = 0;

    const list = activeTab === 'CREDIT_NOTES' ? filteredCreditNotes : filteredInvoices;

    for (const inv of list) {
      if (inv.invoice_type === 'TAX_INVOICE') {
        totalInvoiced = addDecimals(totalInvoiced, inv.total_amount);
      }
      totalBalanceDue = addDecimals(totalBalanceDue, inv.balance_due);
      totalPaid = addDecimals(totalPaid, inv.paid_amount);
      if (inv.status === 'ISSUED' || inv.status === 'PARTIALLY_PAID') {
        activeCount += 1;
      }
    }

    return {
      totalInvoiced,
      totalBalanceDue,
      totalPaid,
      activeCount,
      totalRecords: list.length,
      creditAdjustmentsCount: filteredAdjustments.length,
    };
  }, [filteredInvoices, filteredCreditNotes, filteredAdjustments, activeTab]);

  const handleClearFilters = () => {
    setSearchInvoice('');
    setTypeFilter('');
    setStatusFilter('');
    setFromDate('');
    setToDate('');
  };

  const handleRefreshCurrentTab = () => {
    if (activeTab === 'ALL') refetchInvoices();
    else if (activeTab === 'CREDIT_NOTES') refetchCreditNotes();
    else refetchAdjustments();
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">My Invoices & Credit Notes</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Official Indian GST commercial tax invoices, statutory credit notes, and tax breakdowns
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={handleRefreshCurrentTab}
            className="p-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-600 text-xs font-medium transition-colors"
            title="Refresh records"
          >
            <RefreshCw className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Statutory GST Compliance Notice */}
      <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200/80 flex items-start gap-3 text-xs text-slate-700">
        <ShieldCheck className="h-4 w-4 text-emerald-600 mt-0.5 shrink-0" />
        <div className="space-y-0.5">
          <span className="font-semibold text-slate-900">GST Compliance Invariant:</span>
          <p className="text-slate-600">
            Cold storage invoices are issued under SAC <span className="font-mono font-bold text-slate-800">996721</span>{' '}
            (Storage & Warehousing of Perishable Agricultural Goods) governed by Section 31 (Tax Invoices) and Section
            34 (Credit Notes) of the CGST Act, 2017. Financial documents are read-only and immutable once finalized by
            warehouse operations.
          </p>
        </div>
      </div>

      {/* Accurately Labeled KPI Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Total Invoiced</span>
            <div className="h-8 w-8 rounded-xl bg-purple-50 text-purple-700 flex items-center justify-center">
              <FileText className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-xl font-bold font-mono text-slate-900">
              {formatCurrency(kpiStats.totalInvoiced)}
            </span>
          </div>
          <div className="text-[10px] text-slate-400 mt-0.5">Sum of invoices on current view</div>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Outstanding Balance</span>
            <div className="h-8 w-8 rounded-xl bg-rose-50 text-rose-700 flex items-center justify-center">
              <Scale className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-xl font-bold font-mono text-rose-700">
              {formatCurrency(kpiStats.totalBalanceDue)}
            </span>
            <span className="text-xs font-semibold text-rose-700">{kpiStats.activeCount} due</span>
          </div>
          <div className="text-[10px] text-slate-400 mt-0.5">Unsettled balance on current view</div>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Total Paid Amount</span>
            <div className="h-8 w-8 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center">
              <DollarSign className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-xl font-bold font-mono text-emerald-700">
              {formatCurrency(kpiStats.totalPaid)}
            </span>
          </div>
          <div className="text-[10px] text-slate-400 mt-0.5">Settled funds on current view</div>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500">Credit Adjustments</span>
            <div className="h-8 w-8 rounded-xl bg-amber-50 text-amber-700 flex items-center justify-center">
              <Receipt className="h-4 w-4" />
            </div>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-xl font-bold font-mono text-slate-900">
              {kpiStats.creditAdjustmentsCount}
            </span>
            <span className="text-xs font-semibold text-amber-700">Non-statutory</span>
          </div>
          <div className="text-[10px] text-slate-400 mt-0.5">Commercial adjustments logged</div>
        </div>
      </div>

      {/* Tabs Navigation */}
      <div className="flex items-center gap-2 border-b border-slate-200 pb-2">
        <button
          onClick={() => setActiveTab('ALL')}
          className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition-colors ${
            activeTab === 'ALL'
              ? 'bg-emerald-600 text-white shadow-sm'
              : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
          }`}
        >
          <FileText className="h-3.5 w-3.5" />
          <span>Tax Invoices ({invoicesData?.total || 0})</span>
        </button>

        <button
          onClick={() => setActiveTab('CREDIT_NOTES')}
          className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition-colors ${
            activeTab === 'CREDIT_NOTES'
              ? 'bg-emerald-600 text-white shadow-sm'
              : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
          }`}
        >
          <Receipt className="h-3.5 w-3.5" />
          <span>Statutory Credit Notes ({creditNotesData?.total || 0})</span>
        </button>

        <button
          onClick={() => setActiveTab('ADJUSTMENTS')}
          className={`flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold transition-colors ${
            activeTab === 'ADJUSTMENTS'
              ? 'bg-emerald-600 text-white shadow-sm'
              : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
          }`}
        >
          <Scale className="h-3.5 w-3.5" />
          <span>Internal Adjustments ({adjustmentsData?.total || 0})</span>
        </button>
      </div>

      {/* Errors */}
      {(invoicesError || creditNotesError || adjustmentsError) && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>Unable to retrieve invoice or credit adjustment records. Please try again.</span>
        </div>
      )}

      {/* Filter Toolbar */}
      <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm space-y-3">
        <div className="flex flex-col sm:flex-row items-center gap-3">
          <div className="relative flex-1 w-full">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              placeholder={
                activeTab === 'ADJUSTMENTS'
                  ? 'Search adjustment number or reason...'
                  : 'Search invoice sequence or fiscal year (e.g. 2026-27)...'
              }
              value={searchInvoice}
              onChange={(e) => setSearchInvoice(e.target.value)}
              className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-slate-200 bg-slate-50/50 text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>

          {activeTab === 'ALL' && (
            <div className="w-full sm:w-44">
              <select
                value={typeFilter}
                onChange={(e) => setTypeFilter(e.target.value)}
                title="Filter by document type"
                className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-emerald-500"
              >
                <option value="">All Document Types</option>
                <option value="TAX_INVOICE">Tax Invoices</option>
                <option value="CREDIT_NOTE">Credit Notes</option>
              </select>
            </div>
          )}

          <div className="w-full sm:w-44">
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              title="Filter by status"
              className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            >
              <option value="">All Statuses</option>
              {activeTab === 'ADJUSTMENTS' ? (
                <>
                  <option value="PENDING_CA_RECONCILIATION">Pending CA Recon</option>
                  <option value="RECONCILED">Reconciled</option>
                  <option value="WRITTEN_OFF">Written Off</option>
                  <option value="REJECTED">Rejected</option>
                </>
              ) : (
                <>
                  <option value="ISSUED">ISSUED</option>
                  <option value="PARTIALLY_PAID">PARTIALLY PAID</option>
                  <option value="PAID">PAID</option>
                  <option value="CANCELLED">CANCELLED</option>
                  <option value="VOID">VOID</option>
                </>
              )}
            </select>
          </div>

          <div className="flex items-center gap-2 w-full sm:w-auto">
            <input
              type="date"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
              title="Invoice date from"
              className="py-2 px-2.5 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
            <span className="text-slate-400 text-xs">to</span>
            <input
              type="date"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
              title="Invoice date to"
              className="py-2 px-2.5 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>

          {(searchInvoice || typeFilter || statusFilter || fromDate || toDate) && (
            <button
              onClick={handleClearFilters}
              className="px-3 py-2 rounded-xl border border-slate-200 hover:bg-slate-100 text-slate-600 text-xs font-semibold transition-colors flex items-center gap-1 shrink-0"
              title="Clear all filters"
            >
              <X className="h-3.5 w-3.5" />
              <span>Clear</span>
            </button>
          )}
        </div>
      </div>

      {/* Main Table Container */}
      <div className="rounded-2xl border border-slate-200/80 bg-white shadow-sm overflow-hidden">
        {activeTab === 'ADJUSTMENTS' ? (
          /* ================================================================= */
          /* Tab 3: Internal Credit Adjustments Table                          */
          /* ================================================================= */
          <div>
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50/40">
              <div className="flex items-center gap-2">
                <Scale className="h-4 w-4 text-emerald-600" />
                <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                  Internal Credit Adjustments ({filteredAdjustments.length})
                </h2>
              </div>
              <div className="text-[11px] text-slate-400">
                Non-statutory accounting adjustments pending CA reconciliation
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
                  <tr>
                    <th className="py-3 px-4">Adjustment #</th>
                    <th className="py-3 px-4">Created Date</th>
                    <th className="py-3 px-4">Reconciled Date</th>
                    <th className="py-3 px-4 text-right">Credit Amount</th>
                    <th className="py-3 px-4">Reason / Notes</th>
                    <th className="py-3 px-4 text-center">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {loadingAdjustments ? (
                    <tr>
                      <td colSpan={6} className="py-12 text-center text-slate-400">
                        <div className="inline-block animate-spin rounded-full h-6 w-6 border-b-2 border-emerald-600"></div>
                        <p className="mt-2 text-xs">Loading internal credit adjustments...</p>
                      </td>
                    </tr>
                  ) : filteredAdjustments.length > 0 ? (
                    filteredAdjustments.map((adj) => (
                      <tr key={adj.id} className="hover:bg-slate-50/60 transition-colors">
                        <td className="py-3 px-4 font-mono font-semibold text-slate-900">
                          {adj.adjustment_number || adj.id.slice(0, 8)}
                        </td>
                        <td className="py-3 px-4 text-slate-600">
                          {adj.created_at ? adj.created_at.split('T')[0] : '--'}
                        </td>
                        <td className="py-3 px-4 text-slate-600">
                          {adj.reconciled_at ? adj.reconciled_at.split('T')[0] : 'Pending'}
                        </td>
                        <td className="py-3 px-4 text-right font-mono font-bold text-amber-700">
                          {formatCurrency(adj.amount)}
                        </td>
                        <td className="py-3 px-4 text-slate-700">
                          <div>{adj.reason || 'Commercial Adjustment'}</div>
                          {adj.resolution_notes && (
                            <div className="text-[10px] text-slate-400">Notes: {adj.resolution_notes}</div>
                          )}
                        </td>
                        <td className="py-3 px-4 text-center">{getStatusBadge(adj.status)}</td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={6} className="py-12 text-center text-slate-400">
                        <Scale className="h-8 w-8 mx-auto text-slate-300 mb-2" />
                        <p className="text-xs font-medium text-slate-600">No internal adjustments found.</p>
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          /* ================================================================= */
          /* Tab 1 & Tab 2: Tax Invoices & Statutory Credit Notes Table        */
          /* ================================================================= */
          <div>
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50/40">
              <div className="flex items-center gap-2">
                <FileText className="h-4 w-4 text-emerald-600" />
                <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                  {activeTab === 'CREDIT_NOTES'
                    ? `Statutory Credit Notes (${filteredCreditNotes.length})`
                    : `Invoices & Credit Notes (${filteredInvoices.length})`}
                </h2>
              </div>
              <div className="text-[11px] text-slate-400">Click any row or action to inspect lines & tax breakdown</div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
                  <tr>
                    <th className="py-3 px-4">Invoice #</th>
                    <th className="py-3 px-4">Document Type</th>
                    <th className="py-3 px-4">Invoice Date</th>
                    <th className="py-3 px-4">Due Date</th>
                    <th className="py-3 px-4 text-right">Taxable Subtotal</th>
                    <th className="py-3 px-4 text-right">Tax Amount</th>
                    <th className="py-3 px-4 text-right">Grand Total</th>
                    <th className="py-3 px-4 text-right">Paid Amount</th>
                    <th className="py-3 px-4 text-right">Balance Due</th>
                    <th className="py-3 px-4 text-center">Status</th>
                    <th className="py-3 px-4 text-center">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {(activeTab === 'CREDIT_NOTES' ? loadingCreditNotes : loadingInvoices) ? (
                    <tr>
                      <td colSpan={11} className="py-12 text-center text-slate-400">
                        <div className="inline-block animate-spin rounded-full h-6 w-6 border-b-2 border-emerald-600"></div>
                        <p className="mt-2 text-xs">Loading invoice records...</p>
                      </td>
                    </tr>
                  ) : (activeTab === 'CREDIT_NOTES' ? filteredCreditNotes : filteredInvoices).length > 0 ? (
                    (activeTab === 'CREDIT_NOTES' ? filteredCreditNotes : filteredInvoices).map((inv) => (
                      <tr
                        key={inv.id}
                        onClick={() => setSelectedInvoiceId(inv.id)}
                        className="hover:bg-slate-50/60 transition-colors cursor-pointer"
                      >
                        <td className="py-3 px-4 font-mono font-semibold text-slate-900">
                          {inv.invoice_number}
                        </td>
                        <td className="py-3 px-4">
                          <span
                            className={`px-2 py-0.5 rounded-md text-[10px] font-bold ${
                              inv.invoice_type === 'CREDIT_NOTE'
                                ? 'bg-purple-100 text-purple-800'
                                : 'bg-slate-100 text-slate-800'
                            }`}
                          >
                            {inv.invoice_type === 'TAX_INVOICE' ? 'Tax Invoice' : 'Credit Note'}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-slate-600">{inv.invoice_date}</td>
                        <td className="py-3 px-4 text-slate-600">{inv.due_date}</td>
                        <td className="py-3 px-4 text-right font-mono text-slate-700">
                          {formatCurrency(inv.subtotal)}
                        </td>
                        <td className="py-3 px-4 text-right font-mono text-slate-600">
                          {formatCurrency(inv.total_tax_amount)}
                        </td>
                        <td className="py-3 px-4 text-right font-mono font-bold text-slate-900">
                          {formatCurrency(inv.total_amount)}
                        </td>
                        <td className="py-3 px-4 text-right font-mono text-emerald-700">
                          {formatCurrency(inv.paid_amount)}
                        </td>
                        <td className="py-3 px-4 text-right font-mono font-bold">
                          <span
                            className={
                              Number(inv.balance_due) > 0 ? 'text-rose-700' : 'text-slate-500 font-normal'
                            }
                          >
                            {formatCurrency(inv.balance_due)}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-center">{getStatusBadge(inv.status)}</td>
                        <td className="py-3 px-4 text-center" onClick={(e) => e.stopPropagation()}>
                          <div className="flex items-center justify-center gap-1.5">
                            <button
                              onClick={() => setSelectedInvoiceId(inv.id)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100 text-[11px] font-semibold transition-colors"
                              title="Quick Preview Modal"
                            >
                              <Eye className="h-3 w-3" />
                              <span>View</span>
                            </button>
                            <button
                              onClick={() => navigate(`/portal/invoices/${inv.id}`)}
                              className="inline-flex items-center gap-0.5 px-2.5 py-1 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-emerald-800 text-[11px] font-semibold transition-colors"
                              title="Full Page Invoice View"
                            >
                              <span>Details</span>
                              <ChevronRight className="h-3 w-3" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={11} className="py-12 text-center text-slate-400">
                        <FileText className="h-8 w-8 mx-auto text-slate-300 mb-2" />
                        <p className="text-xs font-medium text-slate-600">No invoices found matching criteria.</p>
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      {/* Invoice Quick-Preview Modal */}
      <PortalInvoiceModal invoiceId={selectedInvoiceId} onClose={() => setSelectedInvoiceId(null)} />
    </div>
  );
};
