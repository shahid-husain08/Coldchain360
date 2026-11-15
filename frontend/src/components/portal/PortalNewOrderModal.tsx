import React, { useState, useMemo } from 'react';
import {
  X,
  Plus,
  Trash2,
  Truck,
  AlertCircle,
  CheckCircle2,
  Sparkles,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import {
  useCreateCustomerOutwardOrder,
  useCustomerContracts,
  useCustomerStock,
} from '../../hooks/usePortal';
import { CapacityUnit } from '../../types/warehouse';
import { OutwardOrderResponse } from '../../types/outward';
import { isValidDecimal, isPositiveDecimal, formatDecimal, addDecimals } from '../../utils/decimal';

interface OrderLineForm {
  commodity: string;
  variety: string;
  grade: string;
  batch_id?: string;
  requested_quantity: string;
  unit: CapacityUnit;
}

interface PortalNewOrderModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess?: (order: OutwardOrderResponse) => void;
}

export const PortalNewOrderModal: React.FC<PortalNewOrderModalProps> = ({
  isOpen,
  onClose,
  onSuccess,
}) => {
  const { user } = useAuth();
  const { data: contractsData, isLoading: loadingContracts } = useCustomerContracts({ status: 'ACTIVE' });
  const { data: stockData } = useCustomerStock({ limit: 100 });
  const createOrderMutation = useCreateCustomerOutwardOrder();

  // Extract unique warehouses from customer contracts and active stored stock
  const warehouseOptions = useMemo(() => {
    const map = new Map<string, string>();
    if (contractsData?.items) {
      contractsData.items.forEach((c) => {
        if (c.warehouse_id && c.warehouse_name) {
          map.set(c.warehouse_id, c.warehouse_name);
        }
      });
    }
    return Array.from(map.entries()).map(([id, name]) => ({ id, name }));
  }, [contractsData]);

  const [warehouseId, setWarehouseId] = useState<string>('');
  const [customWarehouseId, setCustomWarehouseId] = useState<string>('');
  const [requestedDate, setRequestedDate] = useState<string>(
    new Date(Date.now() + 86400000).toISOString().split('T')[0]
  );
  const [notes, setNotes] = useState<string>('');
  const [lines, setLines] = useState<OrderLineForm[]>([
    { commodity: '', variety: '', grade: '', requested_quantity: '', unit: 'BAGS' },
  ]);
  const [formError, setFormError] = useState<string | null>(null);
  const [isConfirming, setIsConfirming] = useState<boolean>(false);
  const [createdOrder, setCreatedOrder] = useState<OutwardOrderResponse | null>(null);

  // Auto-select first warehouse if available
  React.useEffect(() => {
    if (warehouseOptions.length > 0 && !warehouseId) {
      setWarehouseId(warehouseOptions[0].id);
    }
  }, [warehouseOptions, warehouseId]);

  if (!isOpen) return null;

  const handleAddLine = () => {
    setLines([...lines, { commodity: '', variety: '', grade: '', requested_quantity: '', unit: 'BAGS' }]);
  };

  const handleRemoveLine = (index: number) => {
    if (lines.length === 1) return;
    setLines(lines.filter((_, i) => i !== index));
  };

  const handleLineChange = (index: number, field: keyof OrderLineForm, value: string) => {
    const updated = [...lines];
    updated[index] = { ...updated[index], [field]: value };
    setLines(updated);
  };

  // Quick-fill line from active stored produce batch
  const handleQuickFillFromBatch = (index: number, batchId: string) => {
    const batch = stockData?.items.find((b) => b.batch_id === batchId);
    if (!batch) return;

    const updated = [...lines];
    updated[index] = {
      ...updated[index],
      commodity: batch.commodity,
      variety: batch.variety,
      grade: batch.grade || '',
      batch_id: batch.batch_id,
      unit: batch.unit,
      requested_quantity: String(batch.current_quantity || ''),
    };
    setLines(updated);
  };

  const validateForm = (): boolean => {
    setFormError(null);
    const targetWarehouse = warehouseId || customWarehouseId;
    if (!targetWarehouse) {
      setFormError('Please select or specify the fulfillment warehouse facility.');
      return false;
    }

    if (lines.length === 0) {
      setFormError('At least one produce line is required for withdrawal.');
      return false;
    }

    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      if (!line.commodity.trim()) {
        setFormError(`Line #${i + 1}: Commodity is required.`);
        return false;
      }
      if (!line.variety.trim()) {
        setFormError(`Line #${i + 1}: Variety is required.`);
        return false;
      }
      if (!isValidDecimal(line.requested_quantity) || !isPositiveDecimal(line.requested_quantity)) {
        setFormError(`Line #${i + 1}: Requested quantity must be a positive number greater than 0.`);
        return false;
      }
    }
    return true;
  };

  const handleProceedToConfirm = (e: React.FormEvent) => {
    e.preventDefault();
    if (validateForm()) {
      setIsConfirming(true);
    }
  };

  const handleFinalSubmit = async () => {
    const targetWarehouse = warehouseId || customWarehouseId;
    try {
      const response = await createOrderMutation.mutateAsync({
        customer_id: user?.customer_id || '',
        warehouse_id: targetWarehouse,
        requested_dispatch_date: requestedDate || undefined,
        notes: notes.trim() || undefined,
        lines: lines.map((l) => ({
          commodity: l.commodity.trim(),
          variety: l.variety.trim(),
          grade: l.grade.trim() || undefined,
          batch_id: l.batch_id || undefined,
          requested_quantity: formatDecimal(l.requested_quantity),
          unit: l.unit,
        })),
      });

      setCreatedOrder(response);
      setIsConfirming(false);
      if (onSuccess) onSuccess(response);
    } catch (err: any) {
      setIsConfirming(false);
      const msg = err?.response?.data?.detail || err?.message || 'Failed to submit withdrawal order.';
      setFormError(typeof msg === 'string' ? msg : JSON.stringify(msg));
    }
  };

  const handleResetAndClose = () => {
    setCreatedOrder(null);
    setIsConfirming(false);
    setFormError(null);
    onClose();
  };

  // Calculate order totals
  const totalQuantity = lines.reduce((acc, l) => {
    return isValidDecimal(l.requested_quantity) ? addDecimals(acc, l.requested_quantity) : acc;
  }, '0.00');

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="new-order-modal-title"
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
              <h2 id="new-order-modal-title" className="text-base font-bold text-slate-900">
                {createdOrder
                  ? 'Withdrawal Order Confirmed'
                  : isConfirming
                  ? 'Confirm Withdrawal Request'
                  : 'Place Produce Withdrawal Order'}
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Commercial request to pick, stage, and dispatch stored cold-chain produce
              </p>
            </div>
          </div>
          <button
            onClick={handleResetAndClose}
            type="button"
            aria-label="Close dialog"
            className="p-1.5 rounded-xl text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Modal Body */}
        <div className="p-6 overflow-y-auto flex-1 space-y-6">
          {formError && (
            <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{formError}</span>
            </div>
          )}

          {/* VIEW 1: SUCCESSFUL ORDER CREATION */}
          {createdOrder ? (
            <div className="py-6 text-center space-y-4">
              <div className="h-16 w-16 bg-emerald-100 text-emerald-700 rounded-full flex items-center justify-center mx-auto shadow-sm">
                <CheckCircle2 className="h-8 w-8" />
              </div>
              <div>
                <h3 className="text-lg font-bold text-slate-900">Withdrawal Request Placed Successfully!</h3>
                <div className="mt-2 inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-slate-100 border border-slate-200">
                  <span className="text-xs text-slate-500">Order Reference:</span>
                  <span className="font-mono text-sm font-bold text-emerald-800">{createdOrder.order_number}</span>
                </div>
              </div>
              <p className="text-xs text-slate-600 max-w-md mx-auto">
                Your request has been logged in <span className="font-semibold text-slate-900">DRAFT</span> status. The warehouse manager will review and confirm your withdrawal. Stock will remain in your inventory until dispatch authorization at the gate.
              </p>
              <div className="pt-4 flex items-center justify-center gap-3">
                <button
                  onClick={handleResetAndClose}
                  type="button"
                  className="px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shadow-sm transition-colors"
                >
                  Return to Withdrawal Orders
                </button>
              </div>
            </div>
          ) : isConfirming ? (
            /* VIEW 2: CONFIRMATION STEP */
            <div className="space-y-5">
              <div className="p-4 rounded-xl bg-purple-50/70 border border-purple-200 text-xs space-y-2">
                <div className="font-bold text-purple-900 flex items-center gap-1.5">
                  <Truck className="h-4 w-4" />
                  <span>Review Withdrawal Summary Before Submission</span>
                </div>
                <p className="text-purple-800 text-[11px]">
                  Please verify requested produce lines and pickup date. Warehouse staff will review this request and stage produce upon confirmation.
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-xs">
                <div>
                  <span className="text-slate-400 text-[11px]">Fulfillment Facility:</span>
                  <div className="font-semibold text-slate-800 mt-0.5 truncate">
                    {warehouseOptions.find((w) => w.id === (warehouseId || customWarehouseId))?.name ||
                      warehouseId ||
                      customWarehouseId}
                  </div>
                </div>
                <div>
                  <span className="text-slate-400 text-[11px]">Requested Pickup Date:</span>
                  <div className="font-semibold text-slate-800 mt-0.5">{requestedDate || 'Standard'}</div>
                </div>
              </div>

              {/* Lines summary */}
              <div className="rounded-xl border border-slate-200 overflow-hidden">
                <table className="w-full text-xs text-left">
                  <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
                    <tr>
                      <th className="py-2.5 px-3">Commodity & Variety</th>
                      <th className="py-2.5 px-3">Quality Grade</th>
                      <th className="py-2.5 px-3 text-right">Requested Qty</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white">
                    {lines.map((l, idx) => (
                      <tr key={idx}>
                        <td className="py-2 px-3 font-semibold text-slate-900">
                          {l.commodity} — {l.variety}
                          {l.batch_id && <span className="text-[10px] text-slate-400 block font-mono">Lot: {l.batch_id.slice(0, 8)}...</span>}
                        </td>
                        <td className="py-2 px-3 text-slate-600">{l.grade || 'Standard'}</td>
                        <td className="py-2 px-3 text-right font-mono font-bold text-emerald-800">
                          {formatDecimal(l.requested_quantity)} {l.unit}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {notes && (
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200 text-xs">
                  <span className="text-slate-500 font-medium">Instructions: </span>
                  <span className="text-slate-700">{notes}</span>
                </div>
              )}

              <div className="pt-4 border-t border-slate-200 flex items-center justify-end gap-3">
                <button
                  type="button"
                  onClick={() => setIsConfirming(false)}
                  className="px-4 py-2.5 rounded-xl border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-100 transition-colors"
                >
                  Back to Edit
                </button>
                <button
                  type="button"
                  onClick={handleFinalSubmit}
                  disabled={createOrderMutation.isPending}
                  className="px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shadow-sm transition-colors flex items-center gap-2 disabled:opacity-60"
                >
                  {createOrderMutation.isPending ? (
                    <>
                      <div className="animate-spin rounded-full h-3.5 w-3.5 border-b-2 border-white"></div>
                      <span>Submitting Order...</span>
                    </>
                  ) : (
                    <span>Confirm & Submit Request</span>
                  )}
                </button>
              </div>
            </div>
          ) : (
            /* VIEW 3: INITIAL DATA ENTRY FORM */
            <form onSubmit={handleProceedToConfirm} className="space-y-6">
              {/* Facility & Pickup Info */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Fulfillment Warehouse <span className="text-rose-500">*</span>
                  </label>
                  {warehouseOptions.length > 0 ? (
                    <select
                      value={warehouseId}
                      onChange={(e) => setWarehouseId(e.target.value)}
                      title="Select fulfillment warehouse"
                      className="w-full text-xs rounded-xl border border-slate-300 p-2.5 bg-white text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    >
                      {warehouseOptions.map((w) => (
                        <option key={w.id} value={w.id}>
                          {w.name}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      type="text"
                      placeholder="Enter Warehouse UUID (e.g. facility identifier)"
                      value={customWarehouseId}
                      onChange={(e) => setCustomWarehouseId(e.target.value)}
                      className="w-full text-xs rounded-xl border border-slate-300 p-2.5 font-mono text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    />
                  )}
                  {loadingContracts && (
                    <span className="text-[10px] text-slate-400 mt-0.5">Loading active facilities...</span>
                  )}
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Requested Pickup Date
                  </label>
                  <div className="relative">
                    <input
                      type="date"
                      value={requestedDate}
                      onChange={(e) => setRequestedDate(e.target.value)}
                      title="Requested pickup date"
                      className="w-full text-xs rounded-xl border border-slate-300 p-2.5 text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                    />
                  </div>
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  Commercial / Transport Instructions
                </label>
                <textarea
                  rows={2}
                  placeholder="e.g. Transport vehicle MH-15-EG-4521 will arrive at Dock 1 for loading"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  className="w-full text-xs rounded-xl border border-slate-300 p-2.5 text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
              </div>

              {/* Multi-line Produce Requests */}
              <div>
                <div className="flex items-center justify-between mb-3">
                  <div>
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                      Produce Lines to Withdraw ({lines.length})
                    </h3>
                    <p className="text-[11px] text-slate-400">Total: {totalQuantity} units requested</p>
                  </div>
                  <button
                    type="button"
                    onClick={handleAddLine}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl border border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-emerald-800 text-xs font-semibold transition-colors"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    <span>Add Produce Line</span>
                  </button>
                </div>

                <div className="space-y-3">
                  {lines.map((line, idx) => (
                    <div
                      key={idx}
                      className="p-3.5 rounded-xl border border-slate-200 bg-slate-50/60 space-y-2.5"
                    >
                      {/* Optional Quick-fill from Active Stored Stock */}
                      {stockData?.items && stockData.items.length > 0 && (
                        <div className="flex items-center gap-2 pb-2 border-b border-slate-200/60">
                          <Sparkles className="h-3.5 w-3.5 text-amber-500 shrink-0" />
                          <span className="text-[10px] text-slate-500 font-medium">Quick-Pick from Stored Stock:</span>
                          <select
                            onChange={(e) => {
                              if (e.target.value) handleQuickFillFromBatch(idx, e.target.value);
                            }}
                            defaultValue=""
                            title="Quick-pick stored produce lot"
                            className="text-[11px] py-1 px-2 rounded-lg border border-slate-200 bg-white text-slate-700 focus:outline-none focus:ring-1 focus:ring-emerald-500 max-w-xs truncate"
                          >
                            <option value="">-- Choose active stored lot --</option>
                            {stockData.items.map((b) => (
                              <option key={b.batch_id} value={b.batch_id}>
                                {b.commodity} ({b.variety}) — Available: {formatDecimal(b.current_quantity)} {b.unit} ({b.warehouse_name})
                              </option>
                            ))}
                          </select>
                        </div>
                      )}

                      <div className="grid grid-cols-1 sm:grid-cols-12 gap-3 items-center">
                        <div className="sm:col-span-3">
                          <label className="block text-[10px] font-semibold text-slate-500 uppercase mb-0.5">
                            Commodity *
                          </label>
                          <input
                            type="text"
                            placeholder="e.g. Potato"
                            value={line.commodity}
                            onChange={(e) => handleLineChange(idx, 'commodity', e.target.value)}
                            className="w-full text-xs rounded-lg border border-slate-300 p-2 bg-white text-slate-900 focus:outline-none focus:ring-1 focus:ring-emerald-500"
                          />
                        </div>

                        <div className="sm:col-span-3">
                          <label className="block text-[10px] font-semibold text-slate-500 uppercase mb-0.5">
                            Variety *
                          </label>
                          <input
                            type="text"
                            placeholder="e.g. Kufri Jyoti"
                            value={line.variety}
                            onChange={(e) => handleLineChange(idx, 'variety', e.target.value)}
                            className="w-full text-xs rounded-lg border border-slate-300 p-2 bg-white text-slate-900 focus:outline-none focus:ring-1 focus:ring-emerald-500"
                          />
                        </div>

                        <div className="sm:col-span-2">
                          <label className="block text-[10px] font-semibold text-slate-500 uppercase mb-0.5">
                            Grade
                          </label>
                          <input
                            type="text"
                            placeholder="e.g. A"
                            value={line.grade}
                            onChange={(e) => handleLineChange(idx, 'grade', e.target.value)}
                            className="w-full text-xs rounded-lg border border-slate-300 p-2 bg-white text-slate-900 focus:outline-none focus:ring-1 focus:ring-emerald-500"
                          />
                        </div>

                        <div className="sm:col-span-2">
                          <label className="block text-[10px] font-semibold text-slate-500 uppercase mb-0.5">
                            Quantity *
                          </label>
                          <input
                            type="number"
                            step="any"
                            min="0.01"
                            placeholder="0.00"
                            value={line.requested_quantity}
                            onChange={(e) => handleLineChange(idx, 'requested_quantity', e.target.value)}
                            className="w-full text-xs font-mono rounded-lg border border-slate-300 p-2 bg-white text-slate-900 focus:outline-none focus:ring-1 focus:ring-emerald-500"
                          />
                        </div>

                        <div className="sm:col-span-1">
                          <label className="block text-[10px] font-semibold text-slate-500 uppercase mb-0.5">
                            Unit
                          </label>
                          <select
                            value={line.unit}
                            onChange={(e) => handleLineChange(idx, 'unit', e.target.value as CapacityUnit)}
                            title="Produce packaging unit"
                            className="w-full text-xs rounded-lg border border-slate-300 p-2 bg-white text-slate-900 focus:outline-none focus:ring-1 focus:ring-emerald-500"
                          >
                            <option value="BAGS">BAGS</option>
                            <option value="CRATES">CRATES</option>
                            <option value="KG">KG</option>
                          </select>
                        </div>

                        <div className="sm:col-span-1 flex justify-end items-end pt-3 sm:pt-0">
                          <button
                            type="button"
                            disabled={lines.length === 1}
                            onClick={() => handleRemoveLine(idx)}
                            className="p-2 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 disabled:opacity-30 disabled:pointer-events-none transition-colors"
                            title="Remove line"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Operational Advisory */}
              <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200/80 text-[11px] text-amber-800">
                <span className="font-semibold">Notice:</span> Submitting this order creates a commercial withdrawal reservation. Physical stock deduction will occur only when warehouse operations physically dispatch produce through the gate.
              </div>

              {/* Actions */}
              <div className="pt-4 border-t border-slate-200 flex items-center justify-end gap-3">
                <button
                  type="button"
                  onClick={handleResetAndClose}
                  className="px-4 py-2.5 rounded-xl border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-100 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shadow-sm transition-colors flex items-center gap-2"
                >
                  <span>Review & Submit Order</span>
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
};
