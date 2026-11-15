import React, { useState, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  CreditCard,
  Search,
  RefreshCw,
  Eye,
  AlertCircle,
  Building,
  CheckCircle2,
  Clock,
  Ban,
  FilterX,
  FileText,
  DollarSign,
  Layers,
  ArrowUpRight,
} from 'lucide-react';
import { useCustomerPayments } from '../../hooks/usePortal';
import { PortalPaymentModal } from '../../components/portal/PortalPaymentModal';
import { Badge } from '../../components/common/Badge';
import { formatCurrency, add, subtract } from '../../utils/decimal';
import { PaymentReceiptRead, PaymentReceiptStatus } from '../../types/portal';

export const PortalPaymentsPage: React.FC = () => {
  const navigate = useNavigate();
  const [searchReceipt, setSearchReceipt] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [modeFilter, setModeFilter] = useState<string>('ALL');
  const [fromDate, setFromDate] = useState('');
  const [toDate, setToDate] = useState('');
  const [selectedReceiptId, setSelectedReceiptId] = useState<string | null>(null);

  const queryParams = useMemo(() => {
    const params: {
      status?: string;
      from_date?: string;
      to_date?: string;
      limit: number;
      skip: number;
    } = {
      limit: 100,
      skip: 0,
    };
    if (statusFilter !== 'ALL') {
      params.status = statusFilter;
    }
    if (fromDate) {
      params.from_date = fromDate;
    }
    if (toDate) {
      params.to_date = toDate;
    }
    return params;
  }, [statusFilter, fromDate, toDate]);

  const { data: paymentsData, isLoading, error, refetch } = useCustomerPayments(queryParams);

  const filteredPayments = useMemo(() => {
    if (!paymentsData?.items) return [];
    return paymentsData.items.filter((p: PaymentReceiptRead) => {
      // Search text filter
      if (searchReceipt.trim()) {
        const q = searchReceipt.toLowerCase();
        const matchesReceipt = p.receipt_number.toLowerCase().includes(q);
        const matchesRef = p.reference_number?.toLowerCase().includes(q);
        const matchesBank = p.bank_name?.toLowerCase().includes(q);
        if (!matchesReceipt && !matchesRef && !matchesBank) {
          return false;
        }
      }

      // Client-side status filter (if not filtered by backend or fallback)
      if (statusFilter !== 'ALL' && p.status !== statusFilter) {
        return false;
      }

      // Payment mode filter
      if (modeFilter !== 'ALL' && p.payment_mode !== modeFilter) {
        return false;
      }

      return true;
    });
  }, [paymentsData, searchReceipt, statusFilter, modeFilter]);

  // Financial KPI totals calculated via scaled BigInt decimal arithmetic
  const { totalReceived, totalAllocated, totalUnallocated } = useMemo(() => {
    let recSum = '0.00';
    let allocSum = '0.00';
    let unallocSum = '0.00';

    for (const p of filteredPayments) {
      if (p.status !== 'CANCELLED') {
        recSum = add(recSum, p.amount);
        const allocatedForReceipt = subtract(p.amount, p.unallocated_amount);
        allocSum = add(allocSum, allocatedForReceipt);
        unallocSum = add(unallocSum, p.unallocated_amount);
      }
    }
    return {
      totalReceived: recSum,
      totalAllocated: allocSum,
      totalUnallocated: unallocSum,
    };
  }, [filteredPayments]);

  const handleClearFilters = () => {
    setSearchReceipt('');
    setStatusFilter('ALL');
    setModeFilter('ALL');
    setFromDate('');
    setToDate('');
  };

  const hasActiveFilters =
    searchReceipt || statusFilter !== 'ALL' || modeFilter !== 'ALL' || fromDate || toDate;

  const renderStatusBadge = (status: PaymentReceiptStatus | string) => {
    switch (status) {
      case 'ALLOCATED':
        return (
          <Badge variant="success">
            <CheckCircle2 className="h-3 w-3 mr-1" /> ALLOCATED
          </Badge>
        );
      case 'PARTIALLY_ALLOCATED':
        return (
          <Badge variant="warning">
            <Clock className="h-3 w-3 mr-1" /> PARTIALLY ALLOCATED
          </Badge>
        );
      case 'RECORDED':
        return (
          <Badge variant="info">
            <Clock className="h-3 w-3 mr-1" /> RECORDED
          </Badge>
        );
      case 'CANCELLED':
        return (
          <Badge variant="danger">
            <Ban className="h-3 w-3 mr-1" /> CANCELLED
          </Badge>
        );
      case 'ACTIVE':
        return (
          <Badge variant="success">
            <CheckCircle2 className="h-3 w-3 mr-1" /> ACTIVE
          </Badge>
        );
      default:
        return <Badge variant="neutral">{status}</Badge>;
    }
  };

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">My Payments & Receipts</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Verified bank payment vouchers, receipts, and invoice settlement allocations
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => refetch()}
            className="p-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-600 text-xs font-medium transition-colors shadow-sm"
            title="Refresh payments"
          >
            <RefreshCw className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Accounting & Settlement Workflow Notice */}
      <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200/80 flex items-start gap-3 text-xs text-slate-700 shadow-sm">
        <Building className="h-4 w-4 text-emerald-600 mt-0.5 shrink-0" />
        <div className="space-y-0.5">
          <span className="font-semibold text-slate-900">Settlement Workflow:</span> Payments are officially verified
          and reconciled by cold storage accounting staff. Any unallocated balance is automatically maintained as an
          advance credit hold and applied against upcoming billing cycles.
        </div>
      </div>

      {/* Financial KPI Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Card 1: Total Received */}
        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between text-slate-400">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">Total Received</span>
            <div className="h-7 w-7 rounded-lg bg-emerald-50 text-emerald-600 flex items-center justify-center">
              <DollarSign className="h-4 w-4" />
            </div>
          </div>
          <div className="text-xl font-bold text-slate-900 mt-2 font-mono">
            {formatCurrency(totalReceived)}
          </div>
          <div className="text-[10px] text-slate-400 mt-1">Computed from currently loaded/filtered view</div>
        </div>

        {/* Card 2: Allocated to Invoices */}
        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between text-slate-400">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">Total Allocated</span>
            <div className="h-7 w-7 rounded-lg bg-slate-100 text-slate-700 flex items-center justify-center">
              <FileText className="h-4 w-4" />
            </div>
          </div>
          <div className="text-xl font-bold text-slate-900 mt-2 font-mono">
            {formatCurrency(totalAllocated)}
          </div>
          <div className="text-[10px] text-slate-400 mt-1">Applied to settled invoices</div>
        </div>

        {/* Card 3: Unallocated Advance Hold */}
        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between text-slate-400">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">Unallocated Advance</span>
            <div className="h-7 w-7 rounded-lg bg-blue-50 text-blue-600 flex items-center justify-center">
              <Layers className="h-4 w-4" />
            </div>
          </div>
          <div className="text-xl font-bold text-blue-700 mt-2 font-mono">
            {formatCurrency(totalUnallocated)}
          </div>
          <div className="text-[10px] text-slate-400 mt-1">Advance credit on customer account</div>
        </div>

        {/* Card 4: Total Vouchers */}
        <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm">
          <div className="flex items-center justify-between text-slate-400">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">Total Vouchers</span>
            <div className="h-7 w-7 rounded-lg bg-slate-100 text-slate-600 flex items-center justify-center">
              <CreditCard className="h-4 w-4" />
            </div>
          </div>
          <div className="text-xl font-bold text-slate-900 mt-2 font-mono">
            {filteredPayments.length}
          </div>
          <div className="text-[10px] text-slate-400 mt-1">Receipt records in view</div>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>Unable to retrieve payment receipts. Please try again.</span>
        </div>
      )}

      {/* Filter Toolbar */}
      <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm space-y-3">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          {/* Search Input */}
          <div className="relative lg:col-span-2">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              placeholder="Search receipt #, UTR, or remitting bank..."
              value={searchReceipt}
              onChange={(e) => setSearchReceipt(e.target.value)}
              className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-slate-200 bg-slate-50/50 text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>

          {/* Status Filter */}
          <div>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 bg-slate-50/50 text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            >
              <option value="ALL">All Statuses</option>
              <option value="RECORDED">RECORDED (Advance)</option>
              <option value="PARTIALLY_ALLOCATED">PARTIALLY ALLOCATED</option>
              <option value="ALLOCATED">ALLOCATED (Settled)</option>
              <option value="CANCELLED">CANCELLED</option>
            </select>
          </div>

          {/* Payment Mode Filter */}
          <div>
            <select
              value={modeFilter}
              onChange={(e) => setModeFilter(e.target.value)}
              className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 bg-slate-50/50 text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            >
              <option value="ALL">All Payment Modes</option>
              <option value="BANK_TRANSFER">BANK TRANSFER</option>
              <option value="NEFT">NEFT</option>
              <option value="RTGS">RTGS</option>
              <option value="IMPS">IMPS</option>
              <option value="UPI">UPI</option>
              <option value="CHEQUE">CHEQUE</option>
              <option value="CASH">CASH</option>
              <option value="OTHER">OTHER</option>
            </select>
          </div>

          {/* Date Filter & Clear */}
          <div className="flex items-center gap-2">
            <input
              type="date"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
              title="From date"
              className="w-full py-2 px-2 text-xs rounded-xl border border-slate-200 bg-slate-50/50 text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
            {hasActiveFilters && (
              <button
                onClick={handleClearFilters}
                className="p-2 rounded-xl border border-slate-200 hover:bg-slate-100 text-slate-600 text-xs shrink-0 transition-colors"
                title="Clear all filters"
              >
                <FilterX className="h-4 w-4" />
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Payments Table */}
      <div className="rounded-2xl border border-slate-200/80 bg-white shadow-sm overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50/40">
          <div className="flex items-center gap-2">
            <CreditCard className="h-4 w-4 text-emerald-600" />
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
              Payment Vouchers ({filteredPayments.length})
            </h2>
          </div>
          <div className="text-[11px] text-slate-400">Click row or action to inspect settled invoice allocations</div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
              <tr>
                <th className="py-3 px-4">Receipt #</th>
                <th className="py-3 px-4">Payment Date</th>
                <th className="py-3 px-4">Payment Mode</th>
                <th className="py-3 px-4">Bank Ref / UTR</th>
                <th className="py-3 px-4 text-right">Total Received</th>
                <th className="py-3 px-4 text-right">Allocated</th>
                <th className="py-3 px-4 text-right">Unallocated Credit</th>
                <th className="py-3 px-4 text-center">Status</th>
                <th className="py-3 px-4 text-center">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {isLoading ? (
                <tr>
                  <td colSpan={9} className="py-12 text-center text-slate-400">
                    <div className="inline-block animate-spin rounded-full h-6 w-6 border-b-2 border-emerald-600"></div>
                    <p className="mt-2 text-xs">Loading payment receipts...</p>
                  </td>
                </tr>
              ) : filteredPayments.length > 0 ? (
                filteredPayments.map((p: PaymentReceiptRead) => {
                  const allocatedAmount = subtract(p.amount, p.unallocated_amount);
                  return (
                    <tr
                      key={p.id}
                      onClick={() => setSelectedReceiptId(p.id)}
                      className="hover:bg-slate-50/60 transition-colors cursor-pointer"
                    >
                      <td className="py-3 px-4 font-mono font-semibold text-slate-900">
                        {p.receipt_number}
                      </td>
                      <td className="py-3 px-4 text-slate-600">{p.payment_date}</td>
                      <td className="py-3 px-4">
                        <span className="font-semibold text-slate-700">{p.payment_mode}</span>
                      </td>
                      <td className="py-3 px-4 text-slate-600">
                        <div className="font-mono text-slate-800">{p.reference_number || '---'}</div>
                        {p.bank_name && <div className="text-[10px] text-slate-400">{p.bank_name}</div>}
                      </td>
                      <td className="py-3 px-4 text-right font-mono font-bold text-emerald-800 text-sm">
                        {formatCurrency(p.amount)}
                      </td>
                      <td className="py-3 px-4 text-right font-mono font-semibold text-slate-700">
                        {formatCurrency(allocatedAmount)}
                      </td>
                      <td className="py-3 px-4 text-right font-mono font-semibold text-blue-700">
                        {formatCurrency(p.unallocated_amount)}
                      </td>
                      <td className="py-3 px-4 text-center">
                        {renderStatusBadge(p.status)}
                      </td>
                      <td className="py-3 px-4 text-center" onClick={(e) => e.stopPropagation()}>
                        <div className="flex items-center justify-center gap-1.5">
                          <button
                            onClick={() => setSelectedReceiptId(p.id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100 text-[11px] font-semibold transition-colors"
                            title="Quick preview settled invoices"
                          >
                            <Eye className="h-3 w-3" />
                            <span>Allocations</span>
                          </button>
                          <button
                            onClick={() => navigate(`/portal/payments/${p.id}`)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 bg-white text-emerald-700 hover:bg-emerald-50 text-[11px] font-semibold transition-colors"
                            title="Open full printable payment voucher"
                          >
                            <ArrowUpRight className="h-3 w-3" />
                            <span>Details</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan={9} className="py-12 text-center text-slate-400">
                    <CreditCard className="h-8 w-8 mx-auto text-slate-300 mb-2" />
                    <p className="text-xs font-medium text-slate-600">No payment receipts found.</p>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      {hasActiveFilters
                        ? 'Try clearing your search query or filters.'
                        : 'No payments have been recorded for your account.'}
                    </p>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Payment Allocation Modal */}
      <PortalPaymentModal receiptId={selectedReceiptId} onClose={() => setSelectedReceiptId(null)} />
    </div>
  );
};
