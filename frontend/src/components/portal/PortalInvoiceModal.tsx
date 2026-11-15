import React from 'react';
import { useNavigate } from 'react-router-dom';
import { X, Printer, FileText, AlertCircle, ExternalLink } from 'lucide-react';
import { useCustomerInvoiceDetail } from '../../hooks/usePortal';
import { Badge } from '../common/Badge';
import { formatCurrency, formatDecimal } from '../../utils/decimal';

interface PortalInvoiceModalProps {
  invoiceId: string | null;
  onClose: () => void;
}

export const PortalInvoiceModal: React.FC<PortalInvoiceModalProps> = ({ invoiceId, onClose }) => {
  const navigate = useNavigate();
  const { data: invoice, isLoading, error } = useCustomerInvoiceDetail(invoiceId || undefined);

  if (!invoiceId) return null;

  const handlePrint = () => {
    window.print();
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'PAID':
        return <Badge variant="success">PAID</Badge>;
      case 'PARTIALLY_PAID':
        return <Badge variant="warning">PARTIALLY PAID</Badge>;
      case 'ISSUED':
        return <Badge variant="neutral">ISSUED</Badge>;
      case 'VOID':
      case 'CANCELLED':
        return <Badge variant="danger">{status}</Badge>;
      default:
        return <Badge variant="neutral">{status}</Badge>;
    }
  };

  return (
    <div className="fixed inset-0 z-50 overflow-y-auto bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-white rounded-2xl shadow-2xl border border-slate-200/80 max-w-4xl w-full max-h-[90vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between bg-slate-50/50">
          <div className="flex items-center gap-3">
            <div className="h-9 w-9 rounded-xl bg-emerald-100 text-emerald-800 flex items-center justify-center">
              <FileText className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
                <span>{invoice?.invoice_number || 'Tax Invoice'}</span>
                {invoice && getStatusBadge(invoice.status)}
              </h2>
              <p className="text-xs text-slate-500">
                Official Indian GST Tax Invoice • Place of Supply: {invoice?.place_of_supply_state_code || '--'}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handlePrint}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-100 transition-colors"
            >
              <Printer className="h-3.5 w-3.5" />
              <span>Print</span>
            </button>
            <button
              onClick={onClose}
              className="p-1.5 rounded-xl text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Content */}
        <div className="p-6 overflow-y-auto flex-1 space-y-6">
          {isLoading && (
            <div className="flex items-center justify-center py-12">
              <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-emerald-600"></div>
            </div>
          )}

          {error && (
            <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>Failed to load invoice details. Please try again.</span>
            </div>
          )}

          {invoice && (
            <>
              {/* Header Details Grid */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-6 p-4 rounded-xl bg-slate-50 border border-slate-200/60 text-xs">
                <div>
                  <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-1">
                    Billed By (Cold Storage Operator)
                  </div>
                  <div className="font-bold text-slate-900 text-sm">{invoice.org_legal_name}</div>
                  {invoice.org_trade_name && <div className="text-slate-600">{invoice.org_trade_name}</div>}
                  <div className="text-slate-500 mt-1">
                    <span className="font-semibold text-slate-700">GSTIN:</span> {invoice.org_gstin}
                  </div>
                </div>

                <div>
                  <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-1">
                    Billed To (Customer)
                  </div>
                  <div className="font-bold text-slate-900 text-sm">{invoice.customer_legal_name}</div>
                  {invoice.customer_trade_name && <div className="text-slate-600">{invoice.customer_trade_name}</div>}
                  <div className="text-slate-500 mt-1">
                    <span className="font-semibold text-slate-700">GSTIN:</span> {invoice.customer_gstin || 'Unregistered'}
                  </div>
                  {invoice.customer_pan && (
                    <div className="text-slate-500">
                      <span className="font-semibold text-slate-700">PAN:</span> {invoice.customer_pan}
                    </div>
                  )}
                  <div className="text-slate-500 truncate mt-0.5">{invoice.customer_billing_address}</div>
                </div>

                <div className="pt-3 border-t border-slate-200/60">
                  <span className="text-slate-500">Invoice Date:</span>{' '}
                  <span className="font-semibold text-slate-800">{invoice.invoice_date}</span>
                </div>

                <div className="pt-3 border-t border-slate-200/60">
                  <span className="text-slate-500">Payment Due Date:</span>{' '}
                  <span className="font-semibold text-slate-800">{invoice.due_date}</span>
                </div>
              </div>

              {/* Line Items Table */}
              <div>
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-2">Itemized Services</h3>
                <div className="overflow-x-auto rounded-xl border border-slate-200/80">
                  <table className="w-full text-xs text-left">
                    <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
                      <tr>
                        <th className="py-2.5 px-3">#</th>
                        <th className="py-2.5 px-3">Description</th>
                        <th className="py-2.5 px-3">SAC</th>
                        <th className="py-2.5 px-3 text-right">Qty</th>
                        <th className="py-2.5 px-3 text-right">Rate</th>
                        <th className="py-2.5 px-3 text-right">Taxable</th>
                        <th className="py-2.5 px-3 text-right">Tax</th>
                        <th className="py-2.5 px-3 text-right">Total</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {invoice.lines && invoice.lines.length > 0 ? (
                        invoice.lines.map((line) => (
                          <tr key={line.id} className="hover:bg-slate-50/50">
                            <td className="py-2.5 px-3 text-slate-400 font-mono">{line.line_number}</td>
                            <td className="py-2.5 px-3 font-medium text-slate-900">
                              <div>{line.description}</div>
                              {line.commodity && (
                                <div className="text-[11px] text-slate-400">Commodity: {line.commodity}</div>
                              )}
                            </td>
                            <td className="py-2.5 px-3 font-mono text-slate-600">{line.sac_code}</td>
                            <td className="py-2.5 px-3 text-right font-mono text-slate-700">
                              {formatDecimal(line.quantity)} {line.unit}
                            </td>
                            <td className="py-2.5 px-3 text-right font-mono text-slate-700">
                              {formatCurrency(line.unit_rate)}
                            </td>
                            <td className="py-2.5 px-3 text-right font-mono text-slate-700">
                              {formatCurrency(line.subtotal)}
                            </td>
                            <td className="py-2.5 px-3 text-right font-mono text-slate-600">
                              {formatCurrency(line.tax_amount)}
                            </td>
                            <td className="py-2.5 px-3 text-right font-mono font-semibold text-slate-900">
                              {formatCurrency(line.total_amount)}
                            </td>
                          </tr>
                        ))
                      ) : (
                        <tr>
                          <td colSpan={8} className="py-6 text-center text-slate-400">
                            No lines itemized.
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Financial Totals Breakdown */}
              <div className="flex justify-end">
                <div className="w-full md:w-80 space-y-2 p-4 rounded-xl bg-slate-50 border border-slate-200/80 text-xs">
                  <div className="flex justify-between text-slate-600">
                    <span>Taxable Subtotal:</span>
                    <span className="font-mono font-semibold">{formatCurrency(invoice.subtotal)}</span>
                  </div>
                  {Number(invoice.cgst_amount) > 0 && (
                    <div className="flex justify-between text-slate-500 text-[11px]">
                      <span>CGST:</span>
                      <span className="font-mono">{formatCurrency(invoice.cgst_amount)}</span>
                    </div>
                  )}
                  {Number(invoice.sgst_amount) > 0 && (
                    <div className="flex justify-between text-slate-500 text-[11px]">
                      <span>SGST:</span>
                      <span className="font-mono">{formatCurrency(invoice.sgst_amount)}</span>
                    </div>
                  )}
                  {Number(invoice.igst_amount) > 0 && (
                    <div className="flex justify-between text-slate-500 text-[11px]">
                      <span>IGST:</span>
                      <span className="font-mono">{formatCurrency(invoice.igst_amount)}</span>
                    </div>
                  )}
                  <div className="flex justify-between text-slate-600">
                    <span>Total Tax:</span>
                    <span className="font-mono font-semibold">{formatCurrency(invoice.total_tax_amount)}</span>
                  </div>
                  <div className="flex justify-between text-sm font-bold text-slate-900 pt-2 border-t border-slate-200">
                    <span>Grand Total:</span>
                    <span className="font-mono text-emerald-800">{formatCurrency(invoice.total_amount)}</span>
                  </div>
                  <div className="flex justify-between text-slate-600 pt-1">
                    <span>Amount Paid:</span>
                    <span className="font-mono text-emerald-700">{formatCurrency(invoice.paid_amount)}</span>
                  </div>
                  <div className="flex justify-between text-sm font-bold text-rose-700 pt-1 border-t border-dashed border-slate-200">
                    <span>Balance Due:</span>
                    <span className="font-mono">{formatCurrency(invoice.balance_due)}</span>
                  </div>
                </div>
              </div>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3 border-t border-slate-200 bg-slate-50/50 flex items-center justify-between">
          <div>
            {invoice && (
              <button
                type="button"
                onClick={() => {
                  onClose();
                  navigate(`/portal/invoices/${invoice.id}`);
                }}
                className="text-xs font-semibold text-emerald-700 hover:text-emerald-800 transition-colors flex items-center gap-1.5"
              >
                <span>Open Full Page Document</span>
                <ExternalLink className="h-3.5 w-3.5" />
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

