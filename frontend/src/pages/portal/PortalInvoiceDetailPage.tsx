import React from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import {
  Printer,
  ArrowLeft,
  AlertCircle,
  Building2,
  User,
  ShieldCheck,
  Calendar,
  Receipt,
} from 'lucide-react';
import { useCustomerInvoiceDetail, useCustomerInvoices } from '../../hooks/usePortal';
import { Badge } from '../../components/common/Badge';
import { formatCurrency, formatDecimal } from '../../utils/decimal';

export const PortalInvoiceDetailPage: React.FC = () => {
  const { invoiceId } = useParams<{ invoiceId: string }>();
  const navigate = useNavigate();

  // Load detailed invoice record (includes preloaded lines and frozen snapshots)
  const { data: invoice, isLoading, error } = useCustomerInvoiceDetail(invoiceId);

  // If viewing a Tax Invoice, fetch potential linked credit notes
  const { data: creditNotesData } = useCustomerInvoices({
    invoice_type: 'CREDIT_NOTE',
    limit: 100,
  });

  const linkedCreditNotes = React.useMemo(() => {
    if (!invoice || !creditNotesData?.items) return [];
    return creditNotesData.items.filter((cn) => cn.original_invoice_id === invoice.id);
  }, [invoice, creditNotesData]);

  const handlePrint = () => {
    window.print();
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'PAID':
        return (
          <Badge variant="success" className="px-3 py-1 text-xs">
            PAID
          </Badge>
        );
      case 'PARTIALLY_PAID':
        return (
          <Badge variant="warning" className="px-3 py-1 text-xs">
            PARTIALLY PAID
          </Badge>
        );
      case 'ISSUED':
        return (
          <Badge variant="accent" className="px-3 py-1 text-xs">
            ISSUED (UNPAID)
          </Badge>
        );
      case 'VOID':
      case 'CANCELLED':
        return (
          <Badge variant="danger" className="px-3 py-1 text-xs">
            {status}
          </Badge>
        );
      default:
        return (
          <Badge variant="neutral" className="px-3 py-1 text-xs">
            {status}
          </Badge>
        );
    }
  };

  if (isLoading) {
    return (
      <div className="py-24 text-center text-slate-400">
        <div className="inline-block animate-spin rounded-full h-8 w-8 border-b-2 border-emerald-600"></div>
        <p className="mt-3 text-sm font-medium text-slate-600">Retrieving official invoice snapshot...</p>
      </div>
    );
  }

  if (error || !invoice) {
    return (
      <div className="max-w-3xl mx-auto py-12 space-y-4">
        <button
          onClick={() => navigate('/portal/invoices')}
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600 hover:text-slate-900 transition-colors"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Back to Invoices Directory</span>
        </button>

        <div className="p-6 rounded-2xl bg-rose-50 border border-rose-200 text-rose-800 space-y-2">
          <div className="flex items-center gap-2 font-bold text-sm">
            <AlertCircle className="h-5 w-5 text-rose-600" />
            <span>Invoice Access Restricted or Not Found</span>
          </div>
          <p className="text-xs text-rose-700 leading-relaxed">
            Invoice identifier <code className="font-mono">{invoiceId}</code> could not be found or does not belong to
            your authenticated customer account. Customer access is strictly scoped to authorized organization billing
            records.
          </p>
          <div className="pt-2">
            <button
              onClick={() => navigate('/portal/invoices')}
              className="px-4 py-2 rounded-xl bg-white border border-rose-300 text-xs font-semibold text-rose-700 hover:bg-rose-100 transition-colors"
            >
              Return to Invoices
            </button>
          </div>
        </div>
      </div>
    );
  }

  const isCreditNote = invoice.invoice_type === 'CREDIT_NOTE';

  return (
    <div className="max-w-5xl mx-auto space-y-6 pb-12 print:max-w-none print:p-0 print:space-y-4">
      {/* Top Action Bar (Hidden when printing) */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 print:hidden">
        <div className="flex items-center gap-3">
          <button
            onClick={() => navigate('/portal/invoices')}
            className="p-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-100 text-slate-600 transition-colors"
            title="Back to Invoices Directory"
          >
            <ArrowLeft className="h-4 w-4" />
          </button>
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className="text-xl font-bold font-mono text-slate-900 tracking-tight">{invoice.invoice_number}</h1>
              {getStatusBadge(invoice.status)}
            </div>
            <p className="text-xs text-slate-500 mt-0.5">
              {isCreditNote
                ? 'Statutory GST Credit Note • Section 34 CGST Act'
                : 'Official GST Commercial Tax Invoice • Section 31 CGST Act'}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={handlePrint}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold shadow-sm transition-colors"
            title="Print Official Document"
          >
            <Printer className="h-4 w-4" />
            <span>Print Invoice</span>
          </button>
        </div>
      </div>

      {/* Read-Only Statutory Invariant Banner (Hidden on print) */}
      <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200/80 flex items-start gap-3 text-xs text-slate-700 print:hidden">
        <ShieldCheck className="h-4 w-4 text-emerald-600 mt-0.5 shrink-0" />
        <div className="space-y-0.5">
          <span className="font-semibold text-slate-900">Statutory Document Integrity:</span>
          <p className="text-slate-600">
            This document is an immutable financial record finalized by warehouse operations. Customers cannot create,
            modify, void, or delete tax invoices or statutory credit notes. All monetary values represent verified
            backend-calculated ledgers without estimated calculations.
          </p>
        </div>
      </div>

      {/* Linked Original Tax Invoice Banner (Only for Credit Notes) */}
      {isCreditNote && invoice.original_invoice_id && (
        <div className="p-4 rounded-2xl bg-amber-50 border border-amber-200 flex items-center justify-between text-xs text-amber-900">
          <div className="flex items-center gap-2">
            <Receipt className="h-4 w-4 text-amber-700 shrink-0" />
            <div>
              <span className="font-semibold">Linked Tax Invoice: </span>
              <span>This credit note references original Tax Invoice ID: </span>
              <code className="font-mono font-bold">{invoice.original_invoice_id}</code>
            </div>
          </div>
          <Link
            to={`/portal/invoices/${invoice.original_invoice_id}`}
            className="px-3 py-1 rounded-lg bg-amber-100 hover:bg-amber-200 text-amber-900 font-semibold text-xs transition-colors"
          >
            View Original Invoice &rarr;
          </Link>
        </div>
      )}

      {/* ===================================================================== */}
      {/* Official Tax Invoice / Credit Note Document Sheet (Prints Cleanly)    */}
      {/* ===================================================================== */}
      <div className="rounded-2xl border border-slate-200/90 bg-white shadow-sm overflow-hidden print:border-none print:shadow-none">
        {/* Document Header */}
        <div className="p-6 md:p-8 border-b border-slate-200 bg-gradient-to-b from-slate-50/70 to-white">
          <div className="flex flex-col md:flex-row justify-between items-start gap-6">
            <div>
              <div className="flex items-center gap-2">
                <span className="inline-block h-3 w-3 rounded-full bg-emerald-600"></span>
                <span className="text-xs font-bold uppercase tracking-wider text-emerald-800">
                  Cold Storage Commercial Billing
                </span>
              </div>
              <h2 className="text-2xl font-black text-slate-900 mt-1">
                {isCreditNote ? 'STATUTORY CREDIT NOTE' : 'TAX INVOICE'}
              </h2>
              <div className="text-xs text-slate-500 mt-1 space-y-0.5">
                <div>SAC Code: <span className="font-mono font-bold text-slate-700">996721</span> (Storage & Warehousing of Perishable Agricultural Goods)</div>
                <div>Issued Under: <span className="font-medium text-slate-700">{isCreditNote ? 'Section 34 CGST Act, 2017' : 'Section 31 CGST Act, 2017'}</span></div>
              </div>
            </div>

            <div className="w-full md:w-auto p-4 rounded-xl bg-slate-50 border border-slate-200/80 text-xs space-y-1.5 min-w-[240px]">
              <div className="flex justify-between gap-4">
                <span className="text-slate-500">Document No:</span>
                <span className="font-mono font-bold text-slate-900">{invoice.invoice_number}</span>
              </div>
              <div className="flex justify-between gap-4">
                <span className="text-slate-500">Invoice Date:</span>
                <span className="font-medium text-slate-800">{invoice.invoice_date}</span>
              </div>
              <div className="flex justify-between gap-4">
                <span className="text-slate-500">Payment Due Date:</span>
                <span className="font-medium text-slate-800">{invoice.due_date}</span>
              </div>
              <div className="flex justify-between gap-4 pt-1 border-t border-slate-200/60">
                <span className="text-slate-500">Place of Supply:</span>
                <span className="font-mono font-bold text-slate-800">State {invoice.place_of_supply_state_code}</span>
              </div>
              <div className="flex justify-between gap-4">
                <span className="text-slate-500">Supply Type:</span>
                <span className="font-semibold text-slate-800">
                  {invoice.is_inter_state ? 'Inter-State (IGST)' : 'Intra-State (CGST + SGST)'}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Operator & Customer Entity Profiles Grid */}
        <div className="p-6 md:p-8 grid grid-cols-1 md:grid-cols-2 gap-8 border-b border-slate-200 text-xs">
          {/* Supplier / Billed By */}
          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-400">
              <Building2 className="h-3.5 w-3.5 text-slate-500" />
              <span>Billed By (Cold Storage Operator)</span>
            </div>
            <div className="text-sm font-bold text-slate-900">{invoice.org_legal_name}</div>
            {invoice.org_trade_name && (
              <div className="text-xs font-semibold text-slate-600">{invoice.org_trade_name}</div>
            )}
            <div className="text-slate-600 space-y-0.5 pt-1">
              <div>
                <span className="font-semibold text-slate-700">GSTIN:</span>{' '}
                <span className="font-mono font-bold text-slate-900">{invoice.org_gstin}</span>
              </div>
              {invoice.org_pan && (
                <div>
                  <span className="font-semibold text-slate-700">PAN:</span>{' '}
                  <span className="font-mono text-slate-800">{invoice.org_pan}</span>
                </div>
              )}
              <div>
                <span className="font-semibold text-slate-700">State Code:</span>{' '}
                <span className="font-mono">{invoice.org_state_code}</span>
              </div>
              <div className="text-slate-500 leading-relaxed pt-1">{invoice.org_billing_address}</div>
            </div>
          </div>

          {/* Recipient / Billed To */}
          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-400">
              <User className="h-3.5 w-3.5 text-slate-500" />
              <span>Billed To (Customer)</span>
            </div>
            <div className="text-sm font-bold text-slate-900">{invoice.customer_legal_name}</div>
            {invoice.customer_trade_name && (
              <div className="text-xs font-semibold text-slate-600">{invoice.customer_trade_name}</div>
            )}
            <div className="text-slate-600 space-y-0.5 pt-1">
              <div>
                <span className="font-semibold text-slate-700">GSTIN:</span>{' '}
                <span className="font-mono font-bold text-slate-900">
                  {invoice.customer_gstin || 'Unregistered / Consumer'}
                </span>
              </div>
              {invoice.customer_pan && (
                <div>
                  <span className="font-semibold text-slate-700">PAN:</span>{' '}
                  <span className="font-mono text-slate-800">{invoice.customer_pan}</span>
                </div>
              )}
              <div>
                <span className="font-semibold text-slate-700">State Code:</span>{' '}
                <span className="font-mono">{invoice.customer_state_code}</span>
              </div>
              <div className="text-slate-500 leading-relaxed pt-1">{invoice.customer_billing_address}</div>
              <div className="pt-2 text-slate-500 flex items-center gap-2">
                <Calendar className="h-3.5 w-3.5 text-slate-400" />
                <span>
                  Billing Period: <span className="font-semibold text-slate-800">{invoice.period_start}</span> to{' '}
                  <span className="font-semibold text-slate-800">{invoice.period_end}</span>
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Itemized Line Items Table */}
        <div className="p-6 md:p-8 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
              Itemized Cold Storage & Handling Services ({invoice.lines?.length || 0})
            </h3>
            <span className="text-[11px] text-slate-400">SAC Code: 996721</span>
          </div>

          <div className="overflow-x-auto rounded-xl border border-slate-200">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-600 uppercase tracking-wider text-[10px] border-b border-slate-200">
                <tr>
                  <th className="py-3 px-3 w-10 text-center">#</th>
                  <th className="py-3 px-4">Service Description</th>
                  <th className="py-3 px-3 text-center">SAC</th>
                  <th className="py-3 px-3 text-right">Qty & Unit</th>
                  <th className="py-3 px-3 text-right">Days</th>
                  <th className="py-3 px-3 text-right">Unit Rate</th>
                  <th className="py-3 px-4 text-right">Taxable Subtotal</th>
                  <th className="py-3 px-3 text-right">GST %</th>
                  <th className="py-3 px-4 text-right">GST Amount</th>
                  <th className="py-3 px-4 text-right">Total Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {invoice.lines && invoice.lines.length > 0 ? (
                  invoice.lines.map((line) => (
                    <tr key={line.id} className="hover:bg-slate-50/50">
                      <td className="py-3 px-3 text-center font-mono text-slate-400">{line.line_number}</td>
                      <td className="py-3 px-4">
                        <div className="font-semibold text-slate-900">{line.description}</div>
                        {(line.commodity || line.batch_number) && (
                          <div className="text-[11px] text-slate-500 mt-0.5">
                            {line.commodity && <span>Produce: {line.commodity}</span>}
                            {line.batch_number && <span> • Batch: {line.batch_number}</span>}
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-3 text-center font-mono text-slate-600">{line.sac_code}</td>
                      <td className="py-3 px-3 text-right font-mono text-slate-700">
                        {formatDecimal(line.quantity)} {line.unit}
                      </td>
                      <td className="py-3 px-3 text-right font-mono text-slate-600">{line.days_billed}</td>
                      <td className="py-3 px-3 text-right font-mono text-slate-700">
                        {formatCurrency(line.unit_rate)}/{line.rate_basis || 'mo'}
                      </td>
                      <td className="py-3 px-4 text-right font-mono font-medium text-slate-800">
                        {formatCurrency(line.subtotal)}
                      </td>
                      <td className="py-3 px-3 text-right font-mono text-slate-600">
                        {line.tax_rate ? `${line.tax_rate}%` : '0%'}
                      </td>
                      <td className="py-3 px-4 text-right font-mono text-slate-600">
                        {formatCurrency(line.tax_amount)}
                      </td>
                      <td className="py-3 px-4 text-right font-mono font-bold text-slate-900">
                        {formatCurrency(line.total_amount)}
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={10} className="py-8 text-center text-slate-400">
                      No itemized lines recorded for this document.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          {/* Tax Breakdown & Financial Totals Summary */}
          <div className="pt-4 grid grid-cols-1 md:grid-cols-2 gap-6 items-start">
            {/* GST Tax Breakdown */}
            <div className="p-4 rounded-xl bg-slate-50 border border-slate-200/80 space-y-2 text-xs">
              <h4 className="font-bold text-slate-700 uppercase tracking-wider text-[10px]">
                Statutory GST Component Breakdown
              </h4>
              <div className="space-y-1.5 pt-1">
                <div className="flex justify-between text-slate-600">
                  <span>Central GST (CGST):</span>
                  <span className="font-mono font-medium text-slate-900">{formatCurrency(invoice.cgst_amount)}</span>
                </div>
                <div className="flex justify-between text-slate-600">
                  <span>State GST (SGST):</span>
                  <span className="font-mono font-medium text-slate-900">{formatCurrency(invoice.sgst_amount)}</span>
                </div>
                <div className="flex justify-between text-slate-600">
                  <span>Integrated GST (IGST):</span>
                  <span className="font-mono font-medium text-slate-900">{formatCurrency(invoice.igst_amount)}</span>
                </div>
                <div className="flex justify-between text-slate-900 font-bold pt-2 border-t border-slate-200">
                  <span>Total Tax Assessed:</span>
                  <span className="font-mono text-emerald-800">{formatCurrency(invoice.total_tax_amount)}</span>
                </div>
              </div>
            </div>

            {/* Financial Balance Summary */}
            <div className="p-4 rounded-xl bg-slate-50 border border-slate-200/80 space-y-2 text-xs">
              <h4 className="font-bold text-slate-700 uppercase tracking-wider text-[10px]">
                Invoice Settlement & Balance
              </h4>
              <div className="space-y-1.5 pt-1">
                <div className="flex justify-between text-slate-600">
                  <span>Taxable Subtotal:</span>
                  <span className="font-mono font-semibold text-slate-900">{formatCurrency(invoice.subtotal)}</span>
                </div>
                <div className="flex justify-between text-slate-600">
                  <span>Tax Amount:</span>
                  <span className="font-mono font-semibold text-slate-900">
                    {formatCurrency(invoice.total_tax_amount)}
                  </span>
                </div>
                <div className="flex justify-between text-sm font-bold text-slate-900 pt-2 border-t border-slate-200">
                  <span>Grand Total ({invoice.currency}):</span>
                  <span className="font-mono text-emerald-800">{formatCurrency(invoice.total_amount)}</span>
                </div>
                <div className="flex justify-between text-slate-600 pt-1">
                  <span>Total Amount Paid:</span>
                  <span className="font-mono font-bold text-emerald-700">{formatCurrency(invoice.paid_amount)}</span>
                </div>
                <div className="flex justify-between text-sm font-bold text-rose-700 pt-1 border-t border-dashed border-slate-200">
                  <span>Outstanding Balance Due:</span>
                  <span className="font-mono">{formatCurrency(invoice.balance_due)}</span>
                </div>
              </div>
            </div>
          </div>

          {/* Linked Statutory Credit Notes Section (if Tax Invoice has credit notes) */}
          {!isCreditNote && linkedCreditNotes.length > 0 && (
            <div className="pt-6 border-t border-slate-200 space-y-3">
              <div className="flex items-center gap-2">
                <Receipt className="h-4 w-4 text-purple-600" />
                <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                  Linked Statutory Credit Notes ({linkedCreditNotes.length})
                </h4>
              </div>
              <div className="space-y-2">
                {linkedCreditNotes.map((cn) => (
                  <div
                    key={cn.id}
                    className="p-3.5 rounded-xl border border-purple-200 bg-purple-50/50 flex items-center justify-between text-xs"
                  >
                    <div>
                      <div className="font-mono font-bold text-purple-900">{cn.invoice_number}</div>
                      <div className="text-[11px] text-purple-700 mt-0.5">
                        Issued on {cn.invoice_date} • Credit Value: {formatCurrency(cn.total_amount)}
                      </div>
                    </div>
                    <Link
                      to={`/portal/invoices/${cn.id}`}
                      className="px-3 py-1.5 rounded-lg bg-white border border-purple-300 text-purple-800 font-semibold text-xs hover:bg-purple-100 transition-colors"
                    >
                      Inspect Credit Note &rarr;
                    </Link>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Commercial Notes (if present) */}
          {invoice.notes && (
            <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-600">
              <span className="font-semibold text-slate-800">Commercial Notes: </span>
              <span>{invoice.notes}</span>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
