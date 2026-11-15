import React from 'react';
import { useNavigate } from 'react-router-dom';
import { X, CreditCard, AlertCircle, ArrowUpRight, ExternalLink, ShieldCheck } from 'lucide-react';
import { useCustomerPaymentDetail, useCustomerPaymentAllocations } from '../../hooks/usePortal';
import { Badge } from '../common/Badge';
import { formatCurrency, subtract } from '../../utils/decimal';

interface PortalPaymentModalProps {
  receiptId: string | null;
  onClose: () => void;
}

export const PortalPaymentModal: React.FC<PortalPaymentModalProps> = ({ receiptId, onClose }) => {
  const navigate = useNavigate();
  const { data: receipt, isLoading: loadingReceipt, error: receiptError } = useCustomerPaymentDetail(
    receiptId || undefined
  );
  const { data: allocations, isLoading: loadingAllocations } = useCustomerPaymentAllocations(receiptId || undefined);

  if (!receiptId) return null;

  const renderStatusBadge = (status?: string) => {
    switch (status) {
      case 'ALLOCATED':
        return <Badge variant="success">ALLOCATED</Badge>;
      case 'PARTIALLY_ALLOCATED':
        return <Badge variant="warning">PARTIALLY ALLOCATED</Badge>;
      case 'RECORDED':
        return <Badge variant="info">RECORDED</Badge>;
      case 'CANCELLED':
        return <Badge variant="danger">CANCELLED</Badge>;
      case 'ACTIVE':
        return <Badge variant="success">ACTIVE</Badge>;
      default:
        return <Badge variant="neutral">{status || 'UNKNOWN'}</Badge>;
    }
  };

  const allocatedAmount = receipt ? subtract(receipt.amount, receipt.unallocated_amount) : '0.00';

  return (
    <div className="fixed inset-0 z-50 overflow-y-auto bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl shadow-2xl border border-slate-200/80 max-w-2xl w-full max-h-[90vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between bg-slate-50/50">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-xl bg-blue-100 text-blue-800 flex items-center justify-center">
              <CreditCard className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-base font-bold text-slate-900">
                  {receipt?.receipt_number || 'Payment Receipt'}
                </h2>
                {receipt && renderStatusBadge(receipt.status)}
              </div>
              <p className="text-xs text-slate-500">
                Official Payment Receipt & Invoice Settlement Allocations
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-xl text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors"
            title="Close dialog"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Content */}
        <div className="p-6 overflow-y-auto flex-1 space-y-6">
          {(loadingReceipt || loadingAllocations) && (
            <div className="flex items-center justify-center py-12">
              <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-emerald-600"></div>
            </div>
          )}

          {receiptError && (
            <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>Failed to load payment details.</span>
            </div>
          )}

          {receipt && (
            <>
              {/* Receipt Summary Grid */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 p-4 rounded-xl bg-slate-50 border border-slate-200/60 text-xs">
                <div>
                  <div className="text-[10px] uppercase font-bold text-slate-400">Payment Date</div>
                  <div className="font-semibold text-slate-800 mt-0.5">{receipt.payment_date}</div>
                </div>
                <div>
                  <div className="text-[10px] uppercase font-bold text-slate-400">Payment Mode</div>
                  <div className="font-semibold text-slate-800 mt-0.5">{receipt.payment_mode}</div>
                </div>
                <div>
                  <div className="text-[10px] uppercase font-bold text-slate-400">Total Received</div>
                  <div className="font-bold text-emerald-800 text-sm mt-0.5 font-mono">
                    {formatCurrency(receipt.amount)}
                  </div>
                </div>
                <div>
                  <div className="text-[10px] uppercase font-bold text-slate-400">Unallocated Balance</div>
                  <div className="font-bold text-blue-800 text-sm mt-0.5 font-mono">
                    {formatCurrency(receipt.unallocated_amount)}
                  </div>
                </div>

                <div className="col-span-2 pt-2 border-t border-slate-200/60">
                  <span className="text-slate-500">Allocated to Invoices:</span>{' '}
                  <span className="font-mono font-bold text-slate-800">{formatCurrency(allocatedAmount)}</span>
                </div>

                {receipt.reference_number && (
                  <div className="col-span-2 pt-2 border-t border-slate-200/60">
                    <span className="text-slate-500">Ref / UTR:</span>{' '}
                    <span className="font-mono font-medium text-slate-800">{receipt.reference_number}</span>
                  </div>
                )}
                {receipt.bank_name && (
                  <div className="col-span-2 pt-2 border-t border-slate-200/60">
                    <span className="text-slate-500">Bank:</span>{' '}
                    <span className="font-medium text-slate-800">{receipt.bank_name}</span>
                  </div>
                )}
              </div>

              {/* Cancellation Notice if Cancelled */}
              {receipt.status === 'CANCELLED' && (
                <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800">
                  <div className="font-bold flex items-center gap-1.5">
                    <AlertCircle className="h-4 w-4 text-rose-600" />
                    <span>Payment Receipt Cancelled / Reversed</span>
                  </div>
                  {receipt.cancellation_reason && (
                    <p className="mt-1 text-rose-700">Reason: {receipt.cancellation_reason}</p>
                  )}
                  {receipt.cancelled_at && (
                    <p className="text-[11px] text-rose-500 mt-0.5">
                      Cancelled At: {new Date(receipt.cancelled_at).toLocaleString()}
                    </p>
                  )}
                </div>
              )}

              {/* Settlement Allocations Table */}
              <div>
                <div className="flex items-center justify-between mb-2">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                    Settled Invoices ({allocations?.length || 0})
                  </h3>
                  <span className="text-[11px] text-slate-400">Click invoice to view billing details</span>
                </div>
                <div className="overflow-x-auto rounded-xl border border-slate-200/80">
                  <table className="w-full text-xs text-left">
                    <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
                      <tr>
                        <th className="py-2.5 px-3">Invoice UUID</th>
                        <th className="py-2.5 px-3">Settlement Date</th>
                        <th className="py-2.5 px-3 text-right">Allocated Amount</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {allocations && allocations.length > 0 ? (
                        allocations.map((alloc) => (
                          <tr
                            key={alloc.id}
                            className="hover:bg-slate-50/70 transition-colors cursor-pointer"
                            onClick={() => {
                              onClose();
                              navigate(`/portal/invoices/${alloc.invoice_id}`);
                            }}
                          >
                            <td className="py-2.5 px-3 font-mono text-emerald-700 flex items-center gap-1.5 font-medium hover:underline">
                              <ArrowUpRight className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
                              <span>{alloc.invoice_id}</span>
                            </td>
                            <td className="py-2.5 px-3 text-slate-500">
                              {new Date(alloc.allocated_at).toLocaleDateString()}
                            </td>
                            <td className="py-2.5 px-3 text-right font-mono font-bold text-emerald-800">
                              {formatCurrency(alloc.allocated_amount)}
                            </td>
                          </tr>
                        ))
                      ) : (
                        <tr>
                          <td colSpan={3} className="py-6 text-center text-slate-400">
                            {Number(receipt.unallocated_amount) === Number(receipt.amount)
                              ? 'This receipt has not yet been allocated to specific invoices (held as advance credit balance).'
                              : 'No settlement records found.'}
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Informational Policy Banner */}
              <div className="flex items-center gap-2 text-[11px] text-slate-500 bg-slate-50 p-2.5 rounded-xl border border-slate-200/60">
                <ShieldCheck className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
                <span>
                  Payments are reconciled directly against customer ledgers. Invoice status is updated to PAID only upon complete allocation.
                </span>
              </div>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3 border-t border-slate-200 bg-slate-50/50 flex items-center justify-between">
          <div>
            {receipt && (
              <button
                onClick={() => {
                  onClose();
                  navigate(`/portal/payments/${receipt.id}`);
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold shadow-sm transition-colors"
              >
                <ExternalLink className="h-3.5 w-3.5 text-emerald-600" />
                <span>Open Full Page Voucher</span>
              </button>
            )}
          </div>
          <button
            onClick={onClose}
            className="px-4 py-2 rounded-xl bg-slate-200 hover:bg-slate-300 text-xs font-semibold text-slate-800 transition-colors"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
};
