import React from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import {
  CreditCard,
  Printer,
  AlertCircle,
  Building,
  CheckCircle2,
  Clock,
  Ban,
  FileText,
  ExternalLink,
  ShieldCheck,
  ArrowLeft,
} from 'lucide-react';
import { useCustomerPaymentDetail, useCustomerPaymentAllocations } from '../../hooks/usePortal';
import { useAuth } from '../../context/AuthContext';
import { Badge } from '../../components/common/Badge';
import { formatCurrency, subtract } from '../../utils/decimal';

export const PortalPaymentDetailPage: React.FC = () => {
  const { paymentId } = useParams<{ paymentId: string }>();
  const navigate = useNavigate();
  const { user } = useAuth();

  const {
    data: receipt,
    isLoading: loadingReceipt,
    error: receiptError,
  } = useCustomerPaymentDetail(paymentId);

  const {
    data: allocations,
    isLoading: loadingAllocations,
  } = useCustomerPaymentAllocations(paymentId);

  const handlePrint = () => {
    window.print();
  };

  const renderStatusBadge = (status?: string) => {
    switch (status) {
      case 'ALLOCATED':
        return (
          <Badge variant="success" size="md">
            <CheckCircle2 className="h-3.5 w-3.5 mr-1" /> ALLOCATED
          </Badge>
        );
      case 'PARTIALLY_ALLOCATED':
        return (
          <Badge variant="warning" size="md">
            <Clock className="h-3.5 w-3.5 mr-1" /> PARTIALLY ALLOCATED
          </Badge>
        );
      case 'RECORDED':
        return (
          <Badge variant="info" size="md">
            <Clock className="h-3.5 w-3.5 mr-1" /> RECORDED (ADVANCE)
          </Badge>
        );
      case 'CANCELLED':
        return (
          <Badge variant="danger" size="md">
            <Ban className="h-3.5 w-3.5 mr-1" /> CANCELLED
          </Badge>
        );
      case 'ACTIVE':
        return (
          <Badge variant="success" size="md">
            <CheckCircle2 className="h-3.5 w-3.5 mr-1" /> ACTIVE
          </Badge>
        );
      default:
        return <Badge variant="neutral" size="md">{status || 'UNKNOWN'}</Badge>;
    }
  };

  if (loadingReceipt || loadingAllocations) {
    return (
      <div className="flex flex-col items-center justify-center py-24">
        <div className="animate-spin rounded-full h-10 w-10 border-b-2 border-emerald-600"></div>
        <p className="mt-4 text-xs font-medium text-slate-500">Loading payment voucher details...</p>
      </div>
    );
  }

  if (receiptError || !receipt) {
    return (
      <div className="max-w-3xl mx-auto space-y-6">
        <button
          onClick={() => navigate('/portal/payments')}
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Back to Payments</span>
        </button>
        <div className="p-8 rounded-2xl bg-rose-50 border border-rose-200 text-center space-y-3">
          <AlertCircle className="h-8 w-8 text-rose-600 mx-auto" />
          <h2 className="text-sm font-bold text-rose-900">Payment Voucher Not Found</h2>
          <p className="text-xs text-rose-700 max-w-md mx-auto">
            The requested payment receipt does not exist or you do not have permission to view it.
          </p>
          <button
            onClick={() => navigate('/portal/payments')}
            className="mt-2 px-4 py-2 rounded-xl bg-rose-600 text-white text-xs font-semibold hover:bg-rose-700"
          >
            Return to Payment Vouchers
          </button>
        </div>
      </div>
    );
  }

  const allocatedAmount = subtract(receipt.amount, receipt.unallocated_amount);

  return (
    <div className="space-y-6 max-w-5xl mx-auto pb-12">
      {/* Top Action Bar (Hidden during print) */}
      <div className="print:hidden flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <Link
          to="/portal/payments"
          className="inline-flex items-center gap-2 text-xs font-semibold text-slate-600 hover:text-slate-900 transition-colors"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Back to Payment Vouchers</span>
        </Link>
        <div className="flex items-center gap-2">
          <button
            onClick={handlePrint}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 shadow-sm transition-colors"
          >
            <Printer className="h-4 w-4" />
            <span>Print Receipt</span>
          </button>
        </div>
      </div>

      {/* Official Payment Receipt Sheet */}
      <div className="bg-white rounded-2xl border border-slate-200/90 shadow-md overflow-hidden print:border-none print:shadow-none print:rounded-none">
        {/* Document Header */}
        <div className="p-6 sm:p-8 border-b border-slate-200 bg-slate-50/60 print:bg-white print:border-b-2 print:border-slate-800">
          <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-6">
            <div>
              <div className="flex items-center gap-2.5">
                <div className="h-10 w-10 rounded-xl bg-emerald-600 text-white flex items-center justify-center font-bold text-lg print:border print:border-emerald-700">
                  <CreditCard className="h-5 w-5" />
                </div>
                <div>
                  <h1 className="text-xl font-black text-slate-900 tracking-tight">
                    PAYMENT RECEIPT VOUCHER
                  </h1>
                  <p className="text-[11px] font-semibold text-emerald-800 uppercase tracking-wider">
                    ColdChain360 Post-Harvest Agri Cold Storage
                  </p>
                </div>
              </div>
              <div className="mt-3 text-xs text-slate-500 space-y-0.5">
                <p>Service Accounting Code: <span className="font-semibold text-slate-700">SAC 996721</span> (Cold Storage & Preservation)</p>
                <p>Official Statutory Cash & Banking Settlement Voucher</p>
              </div>
            </div>

            <div className="text-right sm:border-l sm:pl-6 border-slate-200">
              <div className="inline-block">{renderStatusBadge(receipt.status)}</div>
              <div className="mt-2">
                <div className="text-[10px] uppercase font-bold text-slate-400">Receipt Number</div>
                <div className="text-base font-mono font-black text-slate-900">{receipt.receipt_number}</div>
              </div>
              <div className="mt-1">
                <div className="text-[10px] uppercase font-bold text-slate-400">Payment Date</div>
                <div className="text-xs font-semibold text-slate-800">{receipt.payment_date}</div>
              </div>
            </div>
          </div>
        </div>

        {/* Cancellation Notice Banner (If cancelled) */}
        {receipt.status === 'CANCELLED' && (
          <div className="mx-6 sm:mx-8 mt-6 p-4 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800">
            <div className="font-bold flex items-center gap-1.5 text-sm">
              <Ban className="h-4 w-4 text-rose-600" />
              <span>Voucher Cancelled / Voided</span>
            </div>
            {receipt.cancellation_reason && (
              <p className="mt-1 font-medium text-rose-700">
                Cancellation Reason: {receipt.cancellation_reason}
              </p>
            )}
            {receipt.cancelled_at && (
              <p className="text-[11px] text-rose-500 mt-0.5">
                Cancelled At: {new Date(receipt.cancelled_at).toLocaleString()}
              </p>
            )}
          </div>
        )}

        {/* Payer and Payee Metadata Grid */}
        <div className="p-6 sm:p-8 grid grid-cols-1 md:grid-cols-2 gap-6 border-b border-slate-200">
          {/* Depositor / Customer */}
          <div className="p-4 rounded-xl bg-slate-50 border border-slate-200/70 text-xs">
            <div className="flex items-center gap-2 mb-2 pb-2 border-b border-slate-200/80">
              <Building className="h-4 w-4 text-emerald-600" />
              <span className="font-bold uppercase tracking-wider text-slate-700 text-[10px]">
                Received From (Customer)
              </span>
            </div>
            <div className="font-bold text-slate-900 text-sm">
              {user?.full_name || 'Customer Account'}
            </div>
            <div className="text-slate-600 mt-1 space-y-0.5">
              <p><span className="text-slate-400">Customer ID:</span> <span className="font-mono text-slate-700">{receipt.customer_id}</span></p>
              <p><span className="text-slate-400">Email:</span> {user?.email || 'N/A'}</p>
              <p><span className="text-slate-400">Account Type:</span> Registered Agri Producer / Cold Storage Client</p>
            </div>
          </div>

          {/* Payment & Banking Mode Details */}
          <div className="p-4 rounded-xl bg-slate-50 border border-slate-200/70 text-xs">
            <div className="flex items-center gap-2 mb-2 pb-2 border-b border-slate-200/80">
              <CreditCard className="h-4 w-4 text-emerald-600" />
              <span className="font-bold uppercase tracking-wider text-slate-700 text-[10px]">
                Banking & Transaction Details
              </span>
            </div>
            <div className="space-y-1.5 text-slate-700">
              <div className="flex justify-between">
                <span className="text-slate-500">Payment Mode:</span>
                <span className="font-bold text-slate-900">{receipt.payment_mode}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Bank Reference / UTR:</span>
                <span className="font-mono font-semibold text-slate-900">
                  {receipt.reference_number || 'N/A (Direct Voucher)'}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Remitting Bank:</span>
                <span className="font-medium text-slate-900">{receipt.bank_name || 'Direct Deposit / Cash'}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Currency:</span>
                <span className="font-semibold text-slate-900">{receipt.currency}</span>
              </div>
            </div>
          </div>
        </div>

        {/* Financial Summary KPI Cards */}
        <div className="p-6 sm:p-8 bg-slate-50/40 border-b border-slate-200">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-sm">
              <div className="text-[10px] uppercase font-bold text-slate-400">Total Received</div>
              <div className="text-xl font-mono font-black text-emerald-700 mt-1">
                {formatCurrency(receipt.amount)}
              </div>
              <div className="text-[10px] text-slate-400 mt-1">Verified Banking Inward</div>
            </div>

            <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-sm">
              <div className="text-[10px] uppercase font-bold text-slate-400">Allocated to Invoices</div>
              <div className="text-xl font-mono font-black text-slate-900 mt-1">
                {formatCurrency(allocatedAmount)}
              </div>
              <div className="text-[10px] text-slate-400 mt-1">Settled Against Invoices</div>
            </div>

            <div className="p-4 rounded-xl bg-white border border-slate-200 shadow-sm">
              <div className="text-[10px] uppercase font-bold text-slate-400">Unallocated Advance Balance</div>
              <div className="text-xl font-mono font-black text-blue-700 mt-1">
                {formatCurrency(receipt.unallocated_amount)}
              </div>
              <div className="text-[10px] text-slate-400 mt-1">Held On-Account</div>
            </div>
          </div>
        </div>

        {/* Invoice Settlement Allocations Breakdown */}
        <div className="p-6 sm:p-8 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
            <div>
              <h2 className="text-sm font-bold uppercase tracking-wider text-slate-900 flex items-center gap-2">
                <FileText className="h-4 w-4 text-emerald-600" />
                <span>Invoice Settlement Allocations ({allocations?.length || 0})</span>
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Exact balance reductions applied to commercial tax invoices from this payment receipt
              </p>
            </div>
            <div className="text-xs text-slate-400">Click any row to open the full tax invoice</div>
          </div>

          <div className="overflow-x-auto rounded-xl border border-slate-200/90 shadow-sm">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-600 uppercase tracking-wider text-[10px] border-b border-slate-200">
                <tr>
                  <th className="py-3 px-4">#</th>
                  <th className="py-3 px-4">Target Invoice</th>
                  <th className="py-3 px-4">Settlement Date</th>
                  <th className="py-3 px-4 text-right">Allocated Amount</th>
                  <th className="py-3 px-4 text-center print:hidden">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {allocations && allocations.length > 0 ? (
                  allocations.map((alloc, idx) => (
                    <tr
                      key={alloc.id}
                      onClick={() => navigate(`/portal/invoices/${alloc.invoice_id}`)}
                      className="hover:bg-slate-50/80 transition-colors cursor-pointer group"
                    >
                      <td className="py-3.5 px-4 text-slate-400 font-mono">{idx + 1}</td>
                      <td className="py-3.5 px-4 font-mono font-semibold text-emerald-700 group-hover:underline">
                        <div className="flex items-center gap-1.5">
                          <ExternalLink className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
                          <span>{alloc.invoice_id}</span>
                        </div>
                        {alloc.notes && (
                          <div className="text-[11px] text-slate-400 font-normal mt-0.5">{alloc.notes}</div>
                        )}
                      </td>
                      <td className="py-3.5 px-4 text-slate-600">
                        {new Date(alloc.allocated_at).toLocaleString()}
                      </td>
                      <td className="py-3.5 px-4 text-right font-mono font-bold text-slate-900 text-sm">
                        {formatCurrency(alloc.allocated_amount)}
                      </td>
                      <td className="py-3.5 px-4 text-center print:hidden" onClick={(e) => e.stopPropagation()}>
                        <Link
                          to={`/portal/invoices/${alloc.invoice_id}`}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100 text-[11px] font-semibold transition-colors"
                        >
                          <span>View Invoice</span>
                        </Link>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={5} className="py-10 text-center text-slate-400">
                      <CreditCard className="h-7 w-7 text-slate-300 mx-auto mb-2" />
                      <p className="text-xs font-semibold text-slate-600">No invoice allocations recorded.</p>
                      <p className="text-[11px] text-slate-400 mt-0.5">
                        {Number(receipt.unallocated_amount) === Number(receipt.amount)
                          ? 'The entire payment amount is currently held as unallocated advance credit balance on your account.'
                          : 'No settled invoices found for this receipt.'}
                      </p>
                    </td>
                  </tr>
                )}
              </tbody>
              {allocations && allocations.length > 0 && (
                <tfoot className="bg-slate-50/80 font-bold border-t border-slate-200 text-slate-900">
                  <tr>
                    <td colSpan={3} className="py-3 px-4 text-right uppercase text-[10px] tracking-wider text-slate-500">
                      Total Allocated:
                    </td>
                    <td className="py-3 px-4 text-right font-mono text-sm text-emerald-800">
                      {formatCurrency(allocatedAmount)}
                    </td>
                    <td className="print:hidden"></td>
                  </tr>
                </tfoot>
              )}
            </table>
          </div>

          {/* Advance Hold Policy Banner */}
          {Number(receipt.unallocated_amount) > 0 && (
            <div className="p-4 rounded-xl bg-blue-50/80 border border-blue-200 text-xs text-blue-900 flex items-start gap-3">
              <ShieldCheck className="h-5 w-5 text-blue-600 mt-0.5 shrink-0" />
              <div>
                <span className="font-bold">On-Account Advance Balance ({formatCurrency(receipt.unallocated_amount)}):</span>
                <p className="mt-0.5 text-blue-800 text-[11px]">
                  This balance is securely credited to your customer ledger and will automatically be allocated against your upcoming cold storage and handling invoices during billing run finalization.
                </p>
              </div>
            </div>
          )}
        </div>

        {/* Voucher Notes if present */}
        {receipt.notes && (
          <div className="px-6 sm:px-8 pb-6">
            <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/70 text-xs text-slate-600">
              <span className="font-semibold text-slate-800">Voucher Notes:</span> {receipt.notes}
            </div>
          </div>
        )}

        {/* Document Footer */}
        <div className="p-6 sm:p-8 bg-slate-50 border-t border-slate-200 text-[11px] text-slate-500 space-y-2 print:bg-white">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 border-b border-slate-200/80 pb-3">
            <div>
              <p className="font-semibold text-slate-700">Computer-Generated Official Receipt Voucher</p>
              <p>Issued by ColdChain360 Accounts & Financial Settlement Engine</p>
            </div>
            <div className="text-right sm:text-right font-mono text-[10px] text-slate-400">
              Generated: {new Date().toLocaleString()}
            </div>
          </div>
          <p className="text-[10px] text-slate-400 leading-relaxed">
            Note: Payment receipts reflect verified inward bank remittances credited to your account. Invoices are marked PAID or PARTIALLY PAID only upon execution of formal settlement allocations. For billing inquiries, contact the warehouse accounts desk.
          </p>
        </div>
      </div>
    </div>
  );
};

