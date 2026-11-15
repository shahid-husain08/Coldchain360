import React from 'react';
import {
  X,
  Truck,
  CheckCircle2,
  Clock,
  Printer,
  Calendar,
  Warehouse,
  ShieldCheck,
  Package,
  AlertCircle,
  FileText,
  BadgeAlert,
} from 'lucide-react';
import { useCustomerOutwardOrderDetail, useCustomerOutwardHistory } from '../../hooks/usePortal';
import { Badge } from '../common/Badge';
import { formatDecimal, subtractDecimals } from '../../utils/decimal';

interface PortalOrderDetailModalProps {
  orderId: string | null;
  isOpen: boolean;
  onClose: () => void;
}

export const PortalOrderDetailModal: React.FC<PortalOrderDetailModalProps> = ({
  orderId,
  isOpen,
  onClose,
}) => {
  const {
    data: order,
    isLoading: loadingOrder,
    error: orderError,
  } = useCustomerOutwardOrderDetail(orderId || undefined);

  const { data: dispatchesData, isLoading: loadingDispatches } = useCustomerOutwardHistory(
    orderId ? { order_id: orderId } : undefined
  );

  if (!isOpen || !orderId) return null;

  const handlePrint = () => {
    window.print();
  };

  const getOrderStatusBadge = (status: string) => {
    switch (status) {
      case 'COMPLETED':
        return <Badge variant="success">COMPLETED</Badge>;
      case 'PARTIALLY_DISPATCHED':
        return <Badge variant="accent">PARTIAL DISPATCH</Badge>;
      case 'CONFIRMED':
        return <Badge variant="accent">CONFIRMED (PROCESSING)</Badge>;
      case 'DRAFT':
        return <Badge variant="warning">DRAFT REQUEST</Badge>;
      case 'CANCELLED':
        return <Badge variant="danger">CANCELLED</Badge>;
      default:
        return <Badge variant="neutral">{status}</Badge>;
    }
  };

  const getFulfillmentStep = (status: string) => {
    switch (status) {
      case 'COMPLETED':
        return 4;
      case 'PARTIALLY_DISPATCHED':
        return 3;
      case 'CONFIRMED':
        return 2;
      case 'DRAFT':
        return 1;
      case 'CANCELLED':
        return -1;
      default:
        return 1;
    }
  };

  const currentStep = order ? getFulfillmentStep(order.status) : 1;
  const dispatches = dispatchesData?.items || [];

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="order-detail-title"
      className="fixed inset-0 z-50 overflow-y-auto bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4"
    >
      <div className="bg-white rounded-2xl shadow-2xl border border-slate-200/80 max-w-3xl w-full max-h-[92vh] flex flex-col overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between bg-slate-50/70">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-xl bg-purple-100 text-purple-800 flex items-center justify-center shadow-sm">
              <Truck className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 id="order-detail-title" className="text-base font-bold text-slate-900 font-mono">
                  {order?.order_number || 'Loading Order...'}
                </h2>
                {order && getOrderStatusBadge(order.status)}
              </div>
              <p className="text-xs text-slate-500 mt-0.5">
                Produce Withdrawal Order • Fulfillment & Gate-Out Tracking
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handlePrint}
              type="button"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-100 transition-colors"
              title="Print Order Summary"
            >
              <Printer className="h-3.5 w-3.5" />
              <span>Print</span>
            </button>
            <button
              onClick={onClose}
              type="button"
              aria-label="Close dialog"
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Modal Body */}
        <div className="p-6 space-y-6 overflow-y-auto flex-1">
          {loadingOrder && (
            <div className="py-12 text-center text-slate-400">
              <div className="inline-block animate-spin rounded-full h-6 w-6 border-b-2 border-emerald-600"></div>
              <p className="mt-2 text-xs">Loading order details...</p>
            </div>
          )}

          {orderError && (
            <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>Unable to load order details. You may not have access to this record.</span>
            </div>
          )}

          {order && (
            <>
              {/* Order Metadata Strip */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 p-4 rounded-xl bg-slate-50 border border-slate-200/80 text-xs">
                <div>
                  <div className="text-slate-400 text-[11px] flex items-center gap-1">
                    <Calendar className="h-3 w-3 text-slate-400" />
                    <span>Order Date</span>
                  </div>
                  <div className="font-semibold text-slate-800 mt-0.5">{order.order_date}</div>
                </div>

                <div>
                  <div className="text-slate-400 text-[11px] flex items-center gap-1">
                    <Clock className="h-3 w-3 text-slate-400" />
                    <span>Requested Pickup</span>
                  </div>
                  <div className="font-semibold text-slate-800 mt-0.5">
                    {order.requested_dispatch_date || <span className="text-slate-400 italic">Standard</span>}
                  </div>
                </div>

                <div>
                  <div className="text-slate-400 text-[11px] flex items-center gap-1">
                    <Warehouse className="h-3 w-3 text-slate-400" />
                    <span>Fulfillment Facility</span>
                  </div>
                  <div className="font-semibold text-slate-800 mt-0.5 font-mono text-[11px] truncate">
                    {order.warehouse_id}
                  </div>
                </div>

                <div>
                  <div className="text-slate-400 text-[11px] flex items-center gap-1">
                    <ShieldCheck className="h-3 w-3 text-slate-400" />
                    <span>Manager Confirmation</span>
                  </div>
                  <div className="font-semibold text-slate-800 mt-0.5">
                    {order.confirmed_at ? (
                      <span className="text-emerald-700">
                        Confirmed {new Date(order.confirmed_at).toLocaleDateString()}
                      </span>
                    ) : order.status === 'CANCELLED' ? (
                      <span className="text-rose-600">Cancelled</span>
                    ) : (
                      <span className="text-amber-600">Pending Review</span>
                    )}
                  </div>
                </div>
              </div>

              {/* Commercial Instructions */}
              {order.notes && (
                <div className="p-3.5 rounded-xl bg-purple-50/60 border border-purple-200/70 text-xs">
                  <span className="font-semibold text-purple-900">Commercial / Delivery Notes: </span>
                  <span className="text-purple-800">{order.notes}</span>
                </div>
              )}

              {/* Fulfillment Progress Stepper */}
              <div className="space-y-2">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                  Fulfillment Status & Timeline
                </h3>
                {currentStep === -1 ? (
                  <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-center gap-2">
                    <BadgeAlert className="h-4 w-4 shrink-0 text-rose-600" />
                    <span>This withdrawal order was cancelled prior to warehouse dispatch.</span>
                  </div>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 pt-2">
                    {/* Step 1 */}
                    <div
                      className={`p-3 rounded-xl border text-xs flex flex-col justify-between ${
                        currentStep >= 1
                          ? 'border-emerald-200 bg-emerald-50/60 text-emerald-900'
                          : 'border-slate-200 bg-slate-50 text-slate-400'
                      }`}
                    >
                      <div className="flex items-center gap-1.5 font-bold">
                        <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                        <span>1. Order Placed</span>
                      </div>
                      <div className="text-[10px] text-slate-500 mt-1">Request logged in system</div>
                    </div>

                    {/* Step 2 */}
                    <div
                      className={`p-3 rounded-xl border text-xs flex flex-col justify-between ${
                        currentStep >= 2
                          ? 'border-emerald-200 bg-emerald-50/60 text-emerald-900'
                          : currentStep === 1
                          ? 'border-amber-200 bg-amber-50/60 text-amber-900'
                          : 'border-slate-200 bg-slate-50 text-slate-400'
                      }`}
                    >
                      <div className="flex items-center gap-1.5 font-bold">
                        {currentStep >= 2 ? (
                          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                        ) : (
                          <Clock className="h-3.5 w-3.5 text-amber-600" />
                        )}
                        <span>2. Confirmed</span>
                      </div>
                      <div className="text-[10px] text-slate-500 mt-1">
                        {order.confirmed_at ? 'Stock reserved for picking' : 'Awaiting manager confirmation'}
                      </div>
                    </div>

                    {/* Step 3 */}
                    <div
                      className={`p-3 rounded-xl border text-xs flex flex-col justify-between ${
                        currentStep >= 3
                          ? 'border-emerald-200 bg-emerald-50/60 text-emerald-900'
                          : currentStep === 2
                          ? 'border-purple-200 bg-purple-50/60 text-purple-900'
                          : 'border-slate-200 bg-slate-50 text-slate-400'
                      }`}
                    >
                      <div className="flex items-center gap-1.5 font-bold">
                        {currentStep >= 3 ? (
                          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                        ) : (
                          <Truck className="h-3.5 w-3.5 text-slate-400" />
                        )}
                        <span>3. Picking & Staged</span>
                      </div>
                      <div className="text-[10px] text-slate-500 mt-1">
                        {order.status === 'PARTIALLY_DISPATCHED'
                          ? 'Partial dispatch active'
                          : order.status === 'COMPLETED'
                          ? 'All produce staged'
                          : 'Pending dock pick'}
                      </div>
                    </div>

                    {/* Step 4 */}
                    <div
                      className={`p-3 rounded-xl border text-xs flex flex-col justify-between ${
                        currentStep === 4
                          ? 'border-emerald-200 bg-emerald-50/60 text-emerald-900'
                          : 'border-slate-200 bg-slate-50 text-slate-400'
                      }`}
                    >
                      <div className="flex items-center gap-1.5 font-bold">
                        {currentStep === 4 ? (
                          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                        ) : (
                          <ShieldCheck className="h-3.5 w-3.5 text-slate-400" />
                        )}
                        <span>4. Gate-Out / Complete</span>
                      </div>
                      <div className="text-[10px] text-slate-500 mt-1">
                        {currentStep === 4 ? 'All shipments departed' : 'Pending gate departure'}
                      </div>
                    </div>
                  </div>
                )}
              </div>

              {/* Produce Lines Table */}
              <div className="space-y-3">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700 flex items-center gap-2">
                  <Package className="h-4 w-4 text-emerald-600" />
                  <span>Requested Produce Lines ({order.lines.length})</span>
                </h3>

                <div className="rounded-xl border border-slate-200/80 overflow-hidden bg-white">
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs text-left">
                      <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
                        <tr>
                          <th className="py-2.5 px-3">Commodity</th>
                          <th className="py-2.5 px-3">Variety / Grade</th>
                          <th className="py-2.5 px-3 text-right">Requested Qty</th>
                          <th className="py-2.5 px-3 text-right">Warehouse Allocated</th>
                          <th className="py-2.5 px-3 text-right">Dispatched</th>
                          <th className="py-2.5 px-3 text-right">Remaining</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {order.lines.map((line) => {
                          const remainingQty = subtractDecimals(line.requested_quantity, line.dispatched_quantity);
                          return (
                            <tr key={line.id} className="hover:bg-slate-50/60 transition-colors">
                              <td className="py-2.5 px-3 font-semibold text-slate-900">
                                {line.commodity}
                              </td>
                              <td className="py-2.5 px-3 text-slate-600">
                                {line.variety} {line.grade ? `• Grade ${line.grade}` : ''}
                                {line.batch_id && (
                                  <div className="text-[10px] text-slate-400 font-mono">
                                    Lot: {line.batch_id.slice(0, 8)}...
                                  </div>
                                )}
                              </td>
                              <td className="py-2.5 px-3 text-right font-mono font-medium text-slate-800">
                                {formatDecimal(line.requested_quantity)} {line.unit}
                              </td>
                              <td className="py-2.5 px-3 text-right font-mono text-purple-700">
                                {formatDecimal(line.allocated_quantity)} {line.unit}
                              </td>
                              <td className="py-2.5 px-3 text-right font-mono font-bold text-emerald-800">
                                {formatDecimal(line.dispatched_quantity)} {line.unit}
                              </td>
                              <td className="py-2.5 px-3 text-right font-mono font-bold text-slate-700">
                                {formatDecimal(remainingQty)} {line.unit}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>

              {/* Linked Dispatches & Digital Gate Passes */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700 flex items-center gap-2">
                    <Truck className="h-4 w-4 text-emerald-600" />
                    <span>Linked Dispatches & Digital Gate Passes ({dispatches.length})</span>
                  </h3>
                  <span className="text-[11px] text-slate-400">Authorized shipments</span>
                </div>

                {loadingDispatches ? (
                  <div className="py-6 text-center text-slate-400 text-xs">Loading linked shipments...</div>
                ) : dispatches.length > 0 ? (
                  <div className="rounded-xl border border-slate-200/80 overflow-hidden bg-white">
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs text-left">
                        <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
                          <tr>
                            <th className="py-2.5 px-3">Dispatch #</th>
                            <th className="py-2.5 px-3">Vehicle / Transporter</th>
                            <th className="py-2.5 px-3">Gate Pass #</th>
                            <th className="py-2.5 px-3 text-right">Net Produce</th>
                            <th className="py-2.5 px-3">Departure Date</th>
                            <th className="py-2.5 px-3 text-center">Status</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {dispatches.map((disp) => (
                            <tr key={disp.dispatch_id} className="hover:bg-slate-50/60">
                              <td className="py-2.5 px-3 font-mono font-semibold text-slate-900">
                                {disp.dispatch_number}
                              </td>
                              <td className="py-2.5 px-3">
                                <div className="font-semibold text-slate-800">{disp.vehicle_number || '---'}</div>
                                {disp.transporter_name && (
                                  <div className="text-[10px] text-slate-500">{disp.transporter_name}</div>
                                )}
                              </td>
                              <td className="py-2.5 px-3">
                                {disp.gate_pass_number ? (
                                  <div>
                                    <span className="font-mono font-bold text-emerald-700">
                                      {disp.gate_pass_number}
                                    </span>
                                    <div className="text-[10px] text-slate-400">{disp.gate_pass_status}</div>
                                  </div>
                                ) : (
                                  <span className="text-slate-400 italic">Pending gate-pass</span>
                                )}
                              </td>
                              <td className="py-2.5 px-3 text-right font-mono font-bold text-emerald-800">
                                {formatDecimal(disp.net_dispatched_quantity)} {disp.unit}
                              </td>
                              <td className="py-2.5 px-3 text-slate-600">
                                {disp.departed_at ? (
                                  <div>{new Date(disp.departed_at).toLocaleString()}</div>
                                ) : (
                                  <span className="text-slate-400 italic">Dock staging</span>
                                )}
                              </td>
                              <td className="py-2.5 px-3 text-center">
                                <Badge
                                  variant={
                                    disp.status === 'DISPATCHED'
                                      ? 'success'
                                      : disp.status === 'PICKED'
                                      ? 'accent'
                                      : 'warning'
                                  }
                                >
                                  {disp.status}
                                </Badge>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ) : (
                  <div className="p-4 rounded-xl bg-slate-50 border border-slate-200/80 text-xs text-slate-500 flex items-center gap-2">
                    <FileText className="h-4 w-4 text-slate-400 shrink-0" />
                    <span>No dispatches authorized yet. Dispatches will appear here once warehouse operations stage and authorize vehicles at the gate.</span>
                  </div>
                )}
              </div>

              {/* Data Isolation Notice */}
              <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/80 flex items-start gap-2.5 text-xs text-slate-600">
                <ShieldCheck className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />
                <div>
                  <span className="font-semibold text-slate-800">Operational Data Isolation:</span> Internal warehouse staff picking sheets, picker names, and storage slot coordinates are protected for operational and commercial security. Physical stock deduction is applied upon warehouse gate-pass departure.
                </div>
              </div>
            </>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3.5 border-t border-slate-200 bg-slate-50/50 flex items-center justify-end">
          <button
            onClick={onClose}
            type="button"
            className="px-4 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-100 text-slate-700 text-xs font-semibold shadow-sm transition-colors"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
};

