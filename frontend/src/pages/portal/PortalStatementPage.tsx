import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  FileSpreadsheet,
  Download,
  Calendar,
  RefreshCw,
  TrendingDown,
  TrendingUp,
  AlertCircle,
  FileText,
  Clock,
  Printer,
  ExternalLink,
  ShieldCheck,
  ChevronDown,
  ChevronUp,
  Landmark,
} from 'lucide-react';
import { useCustomerStatement, useCustomerReceivables } from '../../hooks/usePortal';
import { portalApi } from '../../api/portalApi';
import { useAuth } from '../../context/AuthContext';
import { PortalMetricCard } from '../../components/portal/PortalMetricCard';
import { formatCurrency } from '../../utils/decimal';

export const PortalStatementPage: React.FC = () => {
  const { user } = useAuth();

  // Default date window: past 90 days to today
  const defaultToDate = new Date().toISOString().split('T')[0];
  const defaultFromDate = new Date(Date.now() - 90 * 86400000).toISOString().split('T')[0];

  const [fromDate, setFromDate] = useState<string>(defaultFromDate);
  const [toDate, setToDate] = useState<string>(defaultToDate);
  const [isExporting, setIsExporting] = useState(false);
  const [showUnpaidInvoices, setShowUnpaidInvoices] = useState(false);

  const {
    data: statement,
    isLoading: loadingStatement,
    error: statementError,
    refetch: refetchStatement,
  } = useCustomerStatement({
    from_date: fromDate,
    to_date: toDate,
  });

  const {
    data: receivables,
    refetch: refetchReceivables,
  } = useCustomerReceivables();

  const handleExport = async () => {
    setIsExporting(true);
    try {
      await portalApi.exportStatementCsv({
        from_date: fromDate,
        to_date: toDate,
      });
    } catch {
      // Handled in downloadBlob
    } finally {
      setIsExporting(false);
    }
  };

  const handleRefresh = () => {
    refetchStatement();
    refetchReceivables();
  };

  const setDatePreset = (preset: 'last30' | 'thisMonth' | 'last90' | 'fy') => {
    const now = new Date();
    const toStr = now.toISOString().split('T')[0];
    let fromStr = toStr;

    if (preset === 'last30') {
      fromStr = new Date(Date.now() - 30 * 86400000).toISOString().split('T')[0];
    } else if (preset === 'thisMonth') {
      const startOfMonth = new Date(now.getFullYear(), now.getMonth(), 1);
      fromStr = startOfMonth.toISOString().split('T')[0];
    } else if (preset === 'last90') {
      fromStr = new Date(Date.now() - 90 * 86400000).toISOString().split('T')[0];
    } else if (preset === 'fy') {
      const fyYear = now.getMonth() >= 3 ? now.getFullYear() : now.getFullYear() - 1;
      fromStr = `${fyYear}-04-01`;
    }
    setFromDate(fromStr);
    setToDate(toStr);
  };

  const transactions = statement?.transactions || [];
  const unpaidInvoices = receivables?.invoices || [];

  return (
    <div className="space-y-6">
      {/* Print-only Header */}
      <div className="hidden print:block mb-6 border-b border-slate-300 pb-4">
        <div className="flex justify-between items-start">
          <div>
            <h1 className="text-xl font-bold text-slate-900">ColdChain360 Logistics</h1>
            <p className="text-xs text-slate-600">Official Customer Account Statement</p>
          </div>
          <div className="text-right text-xs text-slate-600">
            <div>Generated: {new Date().toLocaleDateString()}</div>
            <div>Period: {fromDate} to {toDate}</div>
          </div>
        </div>
        <div className="mt-3 text-xs">
          <span className="font-semibold text-slate-700">Customer Account: </span>
          <span className="text-slate-900">{statement?.customer_name || user?.full_name}</span>
        </div>
      </div>

      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 print:hidden">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">Account Statement of Ledger</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Audit-grade double-entry chronological customer ledger, running balances, and aging receivables
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={handleRefresh}
            className="p-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-600 text-xs font-medium transition-colors"
            title="Refresh statement"
          >
            <RefreshCw className="h-4 w-4" />
          </button>
          <button
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold shadow-sm transition-colors"
            title="Print statement"
          >
            <Printer className="h-4 w-4" />
            <span>Print Statement</span>
          </button>
          <button
            onClick={handleExport}
            disabled={isExporting || transactions.length === 0}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold shadow-sm transition-colors disabled:opacity-50"
          >
            <Download className="h-4 w-4" />
            <span>{isExporting ? 'Exporting...' : 'Export Statement CSV'}</span>
          </button>
        </div>
      </div>

      {statementError && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>Unable to generate account statement for the requested period.</span>
          </div>
          <button
            onClick={handleRefresh}
            className="px-2.5 py-1 bg-white border border-rose-300 rounded-lg text-rose-700 font-semibold hover:bg-rose-50"
          >
            Retry
          </button>
        </div>
      )}

      {/* Customer Metadata Card */}
      <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm flex flex-col md:flex-row items-start md:items-center justify-between gap-4 print:border-slate-300 print:shadow-none">
        <div className="flex items-center gap-3">
          <div className="h-10 w-10 rounded-xl bg-emerald-50 border border-emerald-100 flex items-center justify-center text-emerald-600 shrink-0">
            <Landmark className="h-5 w-5" />
          </div>
          <div>
            <div className="text-[11px] text-slate-400 uppercase font-semibold tracking-wider">Account Holder</div>
            <div className="text-sm font-bold text-slate-900">
              {statement?.customer_name || user?.full_name || 'Customer Account'}
            </div>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <div className="bg-slate-50 px-3 py-1.5 rounded-xl border border-slate-100 text-slate-600">
            <span className="text-slate-400">Statement Window: </span>
            <span className="font-mono font-semibold text-slate-900">{fromDate} to {toDate}</span>
          </div>
          <div className="bg-slate-50 px-3 py-1.5 rounded-xl border border-slate-100 text-slate-600">
            <span className="text-slate-400">Currency: </span>
            <span className="font-semibold text-slate-900">{statement?.currency || 'INR (₹)'}</span>
          </div>
        </div>
      </div>

      {/* Date Range Selector Card */}
      <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm flex flex-col lg:flex-row items-start lg:items-center justify-between gap-4 print:hidden">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-700 mr-2">
            <Calendar className="h-4 w-4 text-emerald-600" />
            <span>Window Presets:</span>
          </div>
          <button
            onClick={() => setDatePreset('last30')}
            className="px-2.5 py-1 text-xs rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-700 font-medium transition-colors"
          >
            Last 30 Days
          </button>
          <button
            onClick={() => setDatePreset('thisMonth')}
            className="px-2.5 py-1 text-xs rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-700 font-medium transition-colors"
          >
            This Month
          </button>
          <button
            onClick={() => setDatePreset('last90')}
            className="px-2.5 py-1 text-xs rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-700 font-medium transition-colors"
          >
            Last 90 Days
          </button>
          <button
            onClick={() => setDatePreset('fy')}
            className="px-2.5 py-1 text-xs rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-700 font-medium transition-colors"
          >
            Current FY
          </button>
        </div>

        <div className="flex items-center gap-3 w-full sm:w-auto">
          <div className="flex items-center gap-2">
            <span className="text-[11px] text-slate-500 font-medium">From:</span>
            <input
              type="date"
              aria-label="Statement start date"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
              className="text-xs rounded-xl border border-slate-200 p-2 text-slate-800 bg-slate-50/50 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[11px] text-slate-500 font-medium">To:</span>
            <input
              type="date"
              aria-label="Statement end date"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
              className="text-xs rounded-xl border border-slate-200 p-2 text-slate-800 bg-slate-50/50 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>
        </div>
      </div>

      {/* Financial KPI Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <PortalMetricCard
          label="Opening Balance"
          value={loadingStatement ? '...' : formatCurrency(statement?.opening_balance || '0.00')}
          subtext={`As of ${fromDate}`}
          icon={FileText}
          variant="default"
        />

        <PortalMetricCard
          label="Total Debits (Billed)"
          value={loadingStatement ? '...' : formatCurrency(statement?.total_debits || '0.00')}
          subtext="Invoices & charges"
          icon={TrendingUp}
          variant="amber"
        />

        <PortalMetricCard
          label="Total Credits (Paid)"
          value={loadingStatement ? '...' : formatCurrency(statement?.total_credits || '0.00')}
          subtext="Receipts & credit notes"
          icon={TrendingDown}
          variant="emerald"
        />

        <PortalMetricCard
          label="Closing Ledger Balance"
          value={loadingStatement ? '...' : formatCurrency(statement?.closing_balance || '0.00')}
          subtext={`As of ${toDate}`}
          icon={FileSpreadsheet}
          variant="purple"
        />
      </div>

      {/* Reconciliation Equation Banner */}
      <div className="text-[11px] text-slate-500 bg-slate-50/80 rounded-xl px-4 py-2 border border-slate-200/60 flex items-center gap-2 print:border-slate-300">
        <ShieldCheck className="h-4 w-4 text-emerald-600 shrink-0" />
        <span>
          <strong>Double-Entry Ledger Invariant:</strong> Closing Balance = Opening Balance + Total Debits - Total Credits.
          Positive balance represents outstanding dues payable; zero or negative represents account in good standing or advance credit.
        </span>
      </div>

      {/* Aging Receivables Breakdown Card */}
      {receivables && (
        <div className="p-5 rounded-2xl bg-white border border-slate-200/80 shadow-sm print:border-slate-300 print:shadow-none space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <div className="flex items-center gap-2">
              <Clock className="h-4 w-4 text-slate-500" />
              <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                Accounts Receivable Aging Breakdown
              </h2>
            </div>
            <div className="flex flex-wrap items-center gap-3 text-xs font-mono">
              <span className="text-slate-500">
                Total Billed: <span className="font-semibold text-slate-800">{formatCurrency(receivables.total_outstanding)}</span>
              </span>
              {Number(receivables.total_unallocated_payments) > 0 && (
                <span className="text-emerald-700 font-semibold">
                  Unallocated Advance: -{formatCurrency(receivables.total_unallocated_payments)}
                </span>
              )}
              <span className="text-xs font-bold text-slate-900 font-mono bg-slate-50 px-2.5 py-1 rounded-lg border border-slate-200">
                Net Outstanding: {formatCurrency(receivables.net_receivable)}
              </span>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-100 text-center">
              <div className="text-[10px] font-semibold text-slate-400 uppercase">Current (Not Due)</div>
              <div className="text-xs font-bold font-mono text-emerald-800 mt-1">
                {formatCurrency(receivables.bucket_current)}
              </div>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-100 text-center">
              <div className="text-[10px] font-semibold text-slate-400 uppercase">1 - 30 Days</div>
              <div className="text-xs font-bold font-mono text-slate-800 mt-1">
                {formatCurrency(receivables.bucket_1_30)}
              </div>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-100 text-center">
              <div className="text-[10px] font-semibold text-slate-400 uppercase">31 - 60 Days</div>
              <div className="text-xs font-bold font-mono text-amber-700 mt-1">
                {formatCurrency(receivables.bucket_31_60)}
              </div>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 border border-slate-100 text-center">
              <div className="text-[10px] font-semibold text-slate-400 uppercase">61 - 90 Days</div>
              <div className="text-xs font-bold font-mono text-rose-600 mt-1">
                {formatCurrency(receivables.bucket_61_90)}
              </div>
            </div>
            <div className="p-3 rounded-xl bg-rose-50/50 border border-rose-100 text-center col-span-2 sm:col-span-1">
              <div className="text-[10px] font-semibold text-rose-700 uppercase">&gt; 90 Days (Overdue)</div>
              <div className="text-xs font-bold font-mono text-rose-700 mt-1">
                {formatCurrency(receivables.bucket_90_plus)}
              </div>
            </div>
          </div>

          {/* Optional Unpaid Invoices Drilldown */}
          {unpaidInvoices.length > 0 && (
            <div className="pt-2">
              <button
                onClick={() => setShowUnpaidInvoices(!showUnpaidInvoices)}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-600 hover:text-emerald-700 print:hidden"
              >
                <span>{showUnpaidInvoices ? 'Hide' : 'Show'} Itemized Unpaid Invoices ({unpaidInvoices.length})</span>
                {showUnpaidInvoices ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
              </button>

              {(showUnpaidInvoices || window.matchMedia?.('print')?.matches) && (
                <div className="mt-3 overflow-x-auto rounded-xl border border-slate-200">
                  <table className="w-full text-xs text-left">
                    <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
                      <tr>
                        <th className="py-2.5 px-3">Invoice Number</th>
                        <th className="py-2.5 px-3">Invoice Date</th>
                        <th className="py-2.5 px-3">Due Date</th>
                        <th className="py-2.5 px-3 text-right">Total Amount</th>
                        <th className="py-2.5 px-3 text-right">Balance Due</th>
                        <th className="py-2.5 px-3 text-center">Aging Bucket</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {unpaidInvoices.map((inv) => (
                        <tr key={inv.invoice_id} className="hover:bg-slate-50/60">
                          <td className="py-2 px-3 font-mono font-semibold">
                            <Link
                              to={`/portal/invoices/${inv.invoice_id}`}
                              className="text-emerald-600 hover:text-emerald-700 hover:underline inline-flex items-center gap-1"
                            >
                              <span>{inv.invoice_number}</span>
                              <ExternalLink className="h-3 w-3 print:hidden" />
                            </Link>
                          </td>
                          <td className="py-2 px-3 font-mono text-slate-600">{inv.invoice_date}</td>
                          <td className="py-2 px-3 font-mono text-slate-600">{inv.due_date}</td>
                          <td className="py-2 px-3 text-right font-mono text-slate-700">
                            {formatCurrency(inv.total_amount)}
                          </td>
                          <td className="py-2 px-3 text-right font-mono font-bold text-rose-700">
                            {formatCurrency(inv.balance_due)}
                          </td>
                          <td className="py-2 px-3 text-center">
                            <span className="inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-100 text-slate-700">
                              {inv.aging_bucket}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Chronological Ledger Transactions Table */}
      <div className="rounded-2xl border border-slate-200/80 bg-white shadow-sm overflow-hidden print:border-slate-300 print:shadow-none">
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50/40 print:bg-white">
          <div className="flex items-center gap-2">
            <FileSpreadsheet className="h-4 w-4 text-emerald-600" />
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
              Chronological Ledger Entries ({transactions.length})
            </h2>
          </div>
          <div className="text-[11px] text-slate-400">Strict running balance auditing</div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
              <tr>
                <th className="py-3 px-4">Date</th>
                <th className="py-3 px-4">Transaction Ref</th>
                <th className="py-3 px-4">Entry Description</th>
                <th className="py-3 px-4 text-right">Debit (₹)</th>
                <th className="py-3 px-4 text-right">Credit (₹)</th>
                <th className="py-3 px-4 text-right">Running Balance (₹)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loadingStatement ? (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-slate-400">
                    <div className="inline-block animate-spin rounded-full h-6 w-6 border-b-2 border-emerald-600"></div>
                    <p className="mt-2 text-xs">Computing statement ledger...</p>
                  </td>
                </tr>
              ) : transactions.length > 0 ? (
                transactions.map((tx) => {
                  const isInvoiceRef =
                    (tx.reference_type === 'INVOICE' || tx.reference_type === 'CREDIT_NOTE') && tx.reference_id;
                  const isPaymentRef =
                    (tx.reference_type === 'PAYMENT_RECEIPT' || tx.reference_type === 'PAYMENT') && tx.reference_id;

                  return (
                    <tr key={tx.id} className="hover:bg-slate-50/60 transition-colors">
                      <td className="py-3 px-4 font-mono text-slate-700 whitespace-nowrap">
                        {tx.entry_date}
                      </td>
                      <td className="py-3 px-4 font-mono font-semibold text-slate-900 whitespace-nowrap">
                        {isInvoiceRef ? (
                          <Link
                            to={`/portal/invoices/${tx.reference_id}`}
                            className="inline-flex items-center gap-1 text-emerald-600 hover:text-emerald-700 hover:underline"
                          >
                            <span>{tx.reference_number || tx.reference_type}</span>
                            <ExternalLink className="h-3 w-3 print:hidden" />
                          </Link>
                        ) : isPaymentRef ? (
                          <Link
                            to={`/portal/payments/${tx.reference_id}`}
                            className="inline-flex items-center gap-1 text-emerald-600 hover:text-emerald-700 hover:underline"
                          >
                            <span>{tx.reference_number || tx.reference_type}</span>
                            <ExternalLink className="h-3 w-3 print:hidden" />
                          </Link>
                        ) : (
                          <span>{tx.reference_number || tx.reference_type}</span>
                        )}
                      </td>
                      <td className="py-3 px-4 text-slate-700 max-w-sm">
                        {tx.description}
                      </td>
                      <td className="py-3 px-4 text-right font-mono font-medium text-amber-800">
                        {Number(tx.debit_amount) > 0 ? formatCurrency(tx.debit_amount) : '---'}
                      </td>
                      <td className="py-3 px-4 text-right font-mono font-medium text-emerald-800">
                        {Number(tx.credit_amount) > 0 ? formatCurrency(tx.credit_amount) : '---'}
                      </td>
                      <td className="py-3 px-4 text-right font-mono font-bold text-slate-900">
                        {formatCurrency(tx.running_balance)}
                      </td>
                    </tr>
                  );
                })
              ) : (
                <tr>
                  <td colSpan={6} className="py-12 text-center text-slate-400">
                    <FileSpreadsheet className="h-8 w-8 mx-auto text-slate-300 mb-2" />
                    <p className="text-xs font-medium text-slate-600">No ledger transactions in this date window.</p>
                  </td>
                </tr>
              )}
            </tbody>
            {transactions.length > 0 && (
              <tfoot className="bg-slate-50/80 font-mono font-bold text-slate-900 border-t-2 border-slate-200">
                <tr>
                  <td colSpan={3} className="py-3 px-4 text-right uppercase text-[10px] tracking-wider text-slate-600">
                    Period Totals ({transactions.length} entries)
                  </td>
                  <td className="py-3 px-4 text-right text-amber-800">
                    {formatCurrency(statement?.total_debits || '0.00')}
                  </td>
                  <td className="py-3 px-4 text-right text-emerald-800">
                    {formatCurrency(statement?.total_credits || '0.00')}
                  </td>
                  <td className="py-3 px-4 text-right text-slate-900">
                    {formatCurrency(statement?.closing_balance || '0.00')}
                  </td>
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      </div>

      {/* Audit & Read-Only Notice */}
      <div className="p-4 rounded-xl bg-slate-50 border border-slate-200/80 text-xs text-slate-600 flex items-start gap-3 print:hidden">
        <ShieldCheck className="h-5 w-5 text-emerald-600 shrink-0 mt-0.5" />
        <div className="space-y-1">
          <div className="font-semibold text-slate-800">Audit-Grade Read-Only Ledger</div>
          <p>
            Customer financial ledger entries are automatically posted by system billing runs and payment allocations.
            Customers have strict read-only access. For invoice disputes, credit notes, or payment allocation inquiries,
            please contact ColdChain360 warehouse administration.
          </p>
        </div>
      </div>
    </div>
  );
};
