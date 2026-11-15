import React, { useState, useEffect, useMemo } from 'react';
import {
  ArrowLeftRight,
  CheckCircle2,
  AlertTriangle,
  ChevronRight,
  Layers,
} from 'lucide-react';
import { Modal } from '../common/Modal';
import { Button } from '../common/Button';
import { Badge } from '../common/Badge';
import { ErrorAlert } from '../common/ErrorAlert';
import { LoadingSpinner } from '../common/LoadingSpinner';
import { useWarehouses } from '../../hooks/useWarehouses';
import { useWarehouseInventory, useStockTransfer } from '../../hooks/useInventory';
import {
  SlotInventoryResponse,
  StockTransferResponse,
} from '../../types/inventory';
import { formatDecimal } from '../../utils/decimal';

export interface StockTransferModalProps {
  isOpen: boolean;
  onClose: () => void;
  initialWarehouseId?: string;
  initialSourceSlotId?: string;
  initialBatchId?: string;
  onSuccessTransfer?: (movement: StockTransferResponse) => void;
}

export const StockTransferModal: React.FC<StockTransferModalProps> = ({
  isOpen,
  onClose,
  initialWarehouseId,
  initialSourceSlotId,
  initialBatchId,
  onSuccessTransfer,
}) => {
  // Stepper state: 1: Source, 2: Destination, 3: Quantity & Remarks, 4: Review, 5: Success
  const [currentStep, setCurrentStep] = useState<1 | 2 | 3 | 4 | 5>(1);

  // Form selections
  const [warehouseId, setWarehouseId] = useState<string>('');
  const [sourceSlotId, setSourceSlotId] = useState<string>('');
  const [batchId, setBatchId] = useState<string>('');
  const [destSlotId, setDestSlotId] = useState<string>('');
  const [quantity, setQuantity] = useState<string>('');
  const [remarks, setRemarks] = useState<string>('');

  // UI Error state
  const [formError, setFormError] = useState<string | null>(null);
  const [successData, setSuccessData] = useState<StockTransferResponse | null>(null);

  // Queries & Mutations
  const { data: warehouses, isLoading: loadingWarehouses } = useWarehouses(true);
  const { data: warehouseTree, isLoading: loadingTree } = useWarehouseInventory(warehouseId);
  const transferMutation = useStockTransfer();

  // Initialize defaults on open or prop change
  useEffect(() => {
    if (isOpen) {
      setCurrentStep(1);
      setFormError(null);
      setSuccessData(null);
      setQuantity('');
      setRemarks('');
      setDestSlotId('');

      if (initialWarehouseId) {
        setWarehouseId(initialWarehouseId);
      } else if (warehouses && warehouses.length > 0 && !warehouseId) {
        setWarehouseId(warehouses[0].id);
      }

      if (initialSourceSlotId) {
        setSourceSlotId(initialSourceSlotId);
      }
      if (initialBatchId) {
        setBatchId(initialBatchId);
      }
    }
  }, [isOpen, initialWarehouseId, initialSourceSlotId, initialBatchId, warehouses]);

  // Flatten all slots across chambers and floors for the selected warehouse
  const allSlots = useMemo(() => {
    if (!warehouseTree?.chambers) return [];
    const list: { slot: SlotInventoryResponse; chamberName: string; floorNumber: number }[] = [];
    for (const ch of warehouseTree.chambers) {
      if (!ch.floors) continue;
      for (const fl of ch.floors) {
        if (!fl.slots) continue;
        for (const sl of fl.slots) {
          list.push({
            slot: sl,
            chamberName: ch.chamber_name,
            floorNumber: fl.floor_number,
          });
        }
      }
    }
    return list;
  }, [warehouseTree]);

  // Available source slots (only slots that currently have physical batches)
  const sourceSlotOptions = useMemo(() => {
    return allSlots.filter((item) => item.slot.batches && item.slot.batches.length > 0);
  }, [allSlots]);

  // Selected source slot object
  const selectedSourceSlot = useMemo(() => {
    return allSlots.find((item) => item.slot.slot_id === sourceSlotId)?.slot || null;
  }, [allSlots, sourceSlotId]);

  // Batches residing in the selected source slot
  const sourceBatches = useMemo(() => {
    return selectedSourceSlot?.batches || [];
  }, [selectedSourceSlot]);

  // Selected batch object
  const selectedBatch = useMemo(() => {
    return sourceBatches.find((b) => b.batch_id === batchId) || null;
  }, [sourceBatches, batchId]);

  // Available destination slots (must be in same warehouse, distinct from source slot)
  const destinationSlotOptions = useMemo(() => {
    return allSlots.filter((item) => item.slot.slot_id !== sourceSlotId);
  }, [allSlots, sourceSlotId]);

  // Selected destination slot object
  const selectedDestSlot = useMemo(() => {
    return allSlots.find((item) => item.slot.slot_id === destSlotId)?.slot || null;
  }, [allSlots, destSlotId]);

  // Handle auto-selection of first batch if source slot changes
  useEffect(() => {
    if (sourceBatches.length > 0 && !sourceBatches.some((b) => b.batch_id === batchId)) {
      setBatchId(sourceBatches[0].batch_id || '');
    }
  }, [sourceBatches, batchId]);

  // Validation for Step 1
  const validateStep1 = (): boolean => {
    setFormError(null);
    if (!warehouseId) {
      setFormError('Please select a warehouse facility.');
      return false;
    }
    if (!sourceSlotId || !selectedSourceSlot) {
      setFormError('Please select a valid source storage slot holding produce.');
      return false;
    }
    if (!batchId || !selectedBatch) {
      setFormError('Please select a produce batch to transfer.');
      return false;
    }
    if (Number(selectedBatch.current_quantity) <= 0) {
      setFormError('Selected batch has zero balance in this slot and cannot be transferred.');
      return false;
    }
    return true;
  };

  // Validation for Step 2
  const validateStep2 = (): boolean => {
    setFormError(null);
    if (!destSlotId || !selectedDestSlot) {
      setFormError('Please select a destination storage slot.');
      return false;
    }
    if (selectedDestSlot.status === 'MAINTENANCE' || selectedDestSlot.status === 'INACTIVE') {
      setFormError(`Destination slot is in ${selectedDestSlot.status} status and cannot receive stock.`);
      return false;
    }
    if (selectedBatch && selectedDestSlot.unit !== selectedBatch.unit) {
      setFormError(
        `Capacity unit mismatch: batch is measured in ${selectedBatch.unit}, but destination slot is ${selectedDestSlot.unit}.`
      );
      return false;
    }
    return true;
  };

  // Validation for Step 3
  const validateStep3 = (): boolean => {
    setFormError(null);
    const numQty = Number(quantity);
    if (isNaN(numQty) || numQty <= 0) {
      setFormError('Transfer quantity must be a positive decimal number greater than zero.');
      return false;
    }
    if (selectedBatch && numQty > Number(selectedBatch.current_quantity)) {
      setFormError(
        `Requested quantity (${formatDecimal(numQty)} ${selectedBatch.unit}) exceeds available batch balance in source slot (${formatDecimal(selectedBatch.current_quantity)} ${selectedBatch.unit}).`
      );
      return false;
    }
    if (remarks.trim().length < 3) {
      setFormError('Operational transfer remarks are mandatory (minimum 3 characters).');
      return false;
    }
    return true;
  };

  // Navigation handlers
  const handleNext = () => {
    if (currentStep === 1 && validateStep1()) {
      setCurrentStep(2);
    } else if (currentStep === 2 && validateStep2()) {
      setCurrentStep(3);
    } else if (currentStep === 3 && validateStep3()) {
      setCurrentStep(4);
    }
  };

  const handleBack = () => {
    setFormError(null);
    if (currentStep === 2) setCurrentStep(1);
    else if (currentStep === 3) setCurrentStep(2);
    else if (currentStep === 4) setCurrentStep(3);
  };

  // Submit transfer to backend
  const handleConfirmTransfer = async () => {
    setFormError(null);
    if (!validateStep1() || !validateStep2() || !validateStep3()) return;

    try {
      const response = await transferMutation.mutateAsync({
        batch_id: batchId,
        source_slot_id: sourceSlotId,
        destination_slot_id: destSlotId,
        quantity: quantity,
        remarks: remarks.trim(),
      });

      setSuccessData(response);
      setCurrentStep(5);
      if (onSuccessTransfer) {
        onSuccessTransfer(response);
      }
    } catch (err: any) {
      const detail =
        err.response?.data?.detail || err.message || 'An unexpected error occurred during transfer.';
      setFormError(typeof detail === 'string' ? detail : JSON.stringify(detail));
    }
  };

  // Destination capacity warning check
  const isDestCapacityWarning = useMemo(() => {
    if (!selectedDestSlot || !quantity) return false;
    const numQty = Number(quantity);
    const available = Number(selectedDestSlot.effective_available_capacity);
    return !isNaN(numQty) && numQty > available;
  }, [selectedDestSlot, quantity]);

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Inter-Slot Stock Transfer"
      description="Safely relocate physical produce lots between storage slots within the same warehouse facility."
      maxWidth="xl"
    >
      <div className="space-y-6 text-slate-800">
        {/* Step Progress Bar */}
        {currentStep < 5 && (
          <div className="flex items-center justify-between border-b border-slate-200 pb-3">
            {[
              { num: 1, label: 'Source' },
              { num: 2, label: 'Destination' },
              { num: 3, label: 'Quantity' },
              { num: 4, label: 'Confirm' },
            ].map((step, idx) => {
              const isActive = currentStep === step.num;
              const isPast = currentStep > step.num;
              return (
                <div key={step.num} className="flex items-center gap-2">
                  <div
                    className={`flex items-center justify-center w-6 h-6 rounded-full text-xs font-bold transition-colors ${
                      isActive
                        ? 'bg-emerald-600 text-white shadow-sm ring-2 ring-emerald-100'
                        : isPast
                        ? 'bg-slate-900 text-white'
                        : 'bg-slate-100 text-slate-400'
                    }`}
                  >
                    {step.num}
                  </div>
                  <span
                    className={`text-xs hidden sm:inline ${
                      isActive ? 'font-bold text-slate-900' : 'text-slate-500 font-medium'
                    }`}
                  >
                    {step.label}
                  </span>
                  {idx < 3 && <ChevronRight className="h-3.5 w-3.5 text-slate-300 ml-1" />}
                </div>
              );
            })}
          </div>
        )}

        {/* Global Error Alert */}
        {formError && (
          <ErrorAlert
            title="Transfer Validation Error"
            message={formError}
          />
        )}

        {/* ========================================================================= */}
        {/* STEP 1: SELECT SOURCE                                                     */}
        {/* ========================================================================= */}
        {currentStep === 1 && (
          <div className="space-y-4">
            {/* Warehouse Facility Selector */}
            <div>
              <label htmlFor="transfer-warehouse" className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5">
                Warehouse Facility <span className="text-rose-500">*</span>
              </label>
              {loadingWarehouses ? (
                <div className="py-2 flex items-center gap-2 text-xs text-slate-500">
                  <LoadingSpinner size="sm" />
                  <span>Loading warehouses...</span>
                </div>
              ) : (
                <select
                  id="transfer-warehouse"
                  value={warehouseId}
                  onChange={(e) => {
                    setWarehouseId(e.target.value);
                    setSourceSlotId('');
                    setBatchId('');
                    setDestSlotId('');
                  }}
                  className="block w-full rounded-lg border border-slate-300 text-sm py-2 px-3 bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500"
                >
                  <option value="" disabled>
                    -- Select Warehouse --
                  </option>
                  {warehouses?.map((wh) => (
                    <option key={wh.id} value={wh.id}>
                      {wh.name} ({wh.code})
                    </option>
                  ))}
                </select>
              )}
            </div>

            {/* Source Storage Slot Selector */}
            <div>
              <label htmlFor="source-slot" className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5">
                Source Storage Slot <span className="text-rose-500">*</span>
              </label>
              {loadingTree ? (
                <div className="py-2 flex items-center gap-2 text-xs text-slate-500">
                  <LoadingSpinner size="sm" />
                  <span>Loading warehouse slot tree...</span>
                </div>
              ) : sourceSlotOptions.length === 0 ? (
                <div className="p-3 bg-amber-50 border border-amber-200 rounded-lg text-xs text-amber-800">
                  No slots currently hold physical stock in this warehouse.
                </div>
              ) : (
                <select
                  id="source-slot"
                  value={sourceSlotId}
                  onChange={(e) => {
                    setSourceSlotId(e.target.value);
                    setBatchId('');
                  }}
                  className="block w-full rounded-lg border border-slate-300 text-sm py-2 px-3 bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500 font-mono"
                >
                  <option value="" disabled>
                    -- Select Source Slot with Stock --
                  </option>
                  {sourceSlotOptions.map((item) => (
                    <option key={item.slot.slot_id} value={item.slot.slot_id}>
                      {item.slot.slot_code} ({item.chamberName} &gt; Fl {item.floorNumber}) — {formatDecimal(item.slot.physical_inventory)} {item.slot.unit} ({item.slot.batches.length} lot(s))
                    </option>
                  ))}
                </select>
              )}
            </div>

            {/* Produce Batch Selector */}
            {sourceBatches.length > 0 && (
              <div>
                <label htmlFor="source-batch" className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5">
                  Stored Produce Batch <span className="text-rose-500">*</span>
                </label>
                <select
                  id="source-batch"
                  value={batchId}
                  onChange={(e) => setBatchId(e.target.value)}
                  className="block w-full rounded-lg border border-slate-300 text-sm py-2 px-3 bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500 font-mono"
                >
                  {sourceBatches.map((batch) => (
                    <option key={batch.batch_id} value={batch.batch_id || ''}>
                      {batch.batch_number} — {batch.commodity} ({batch.variety}) — {formatDecimal(batch.current_quantity)} {batch.unit}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {/* Selected Batch Summary Card */}
            {selectedBatch && (
              <div className="p-3.5 bg-slate-50 border border-slate-200 rounded-xl space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-slate-900 font-mono">
                    {selectedBatch.batch_number}
                  </span>
                  <span className="text-[11px] font-mono text-emerald-700 font-bold">
                    {formatDecimal(selectedBatch.current_quantity)} {selectedBatch.unit}
                  </span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-xs">
                  <div>
                    <span className="text-slate-500 block text-[10px] uppercase">Commodity:</span>
                    <strong className="text-slate-800">
                      {selectedBatch.commodity} ({selectedBatch.variety})
                    </strong>
                  </div>
                  <div>
                    <span className="text-slate-500 block text-[10px] uppercase">Grade:</span>
                    <strong className="text-slate-800">{selectedBatch.grade || 'Standard'}</strong>
                  </div>
                  <div>
                    <span className="text-slate-500 block text-[10px] uppercase">Slot Balance:</span>
                    <strong className="text-emerald-700 font-mono">
                      {formatDecimal(selectedBatch.current_quantity)} {selectedBatch.unit}
                    </strong>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {/* ========================================================================= */}
        {/* STEP 2: SELECT DESTINATION                                                */}
        {/* ========================================================================= */}
        {currentStep === 2 && (
          <div className="space-y-4">
            <div className="p-3 bg-slate-50 border border-slate-200 rounded-xl text-xs flex items-center justify-between">
              <div>
                <span className="text-slate-500 block text-[10px] uppercase">Transferring From:</span>
                <span className="font-mono font-bold text-slate-900">{selectedSourceSlot?.slot_code}</span>
                <span className="text-slate-600 ml-2">({selectedBatch?.batch_number})</span>
              </div>
              <div className="text-right">
                <span className="text-slate-500 block text-[10px] uppercase">Available in Slot:</span>
                <span className="font-mono font-bold text-emerald-700">
                  {formatDecimal(selectedBatch?.current_quantity)} {selectedBatch?.unit}
                </span>
              </div>
            </div>

            <div>
              <label htmlFor="dest-slot" className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5">
                Destination Storage Slot (Same Warehouse) <span className="text-rose-500">*</span>
              </label>
              <select
                id="dest-slot"
                value={destSlotId}
                onChange={(e) => setDestSlotId(e.target.value)}
                className="block w-full rounded-lg border border-slate-300 text-sm py-2 px-3 bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500 font-mono"
              >
                <option value="" disabled>
                  -- Select Target Destination Slot --
                </option>
                {destinationSlotOptions.map((item) => {
                  const sl = item.slot;
                  const isMaintenance = sl.status === 'MAINTENANCE' || sl.status === 'INACTIVE';
                  const isUnitMismatch = selectedBatch && sl.unit !== selectedBatch.unit;
                  const label = `${sl.slot_code} (${item.chamberName} > Fl ${item.floorNumber}) [${sl.status}] — Avail: ${formatDecimal(sl.effective_available_capacity)} ${sl.unit}${isMaintenance ? ' (INELIGIBLE)' : ''}${isUnitMismatch ? ' (UNIT MISMATCH)' : ''}`;
                  return (
                    <option
                      key={sl.slot_id}
                      value={sl.slot_id}
                      disabled={Boolean(isMaintenance || isUnitMismatch)}
                    >
                      {label}
                    </option>
                  );
                })}
              </select>
            </div>

            {/* Selected Destination Slot Capacity Accounting */}
            {selectedDestSlot && (
              <div className="p-4 bg-white border border-slate-200 rounded-xl space-y-3 shadow-sm">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Layers className="h-4 w-4 text-emerald-600" />
                    <span className="text-xs font-bold font-mono text-slate-900">
                      Destination: {selectedDestSlot.slot_code}
                    </span>
                  </div>
                  <Badge variant={selectedDestSlot.status === 'AVAILABLE' ? 'success' : 'accent'}>
                    {selectedDestSlot.status}
                  </Badge>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
                  <div className="p-2 bg-slate-50 rounded-lg">
                    <span className="text-[10px] text-slate-500 block uppercase">Nominal:</span>
                    <strong className="font-mono text-slate-900">
                      {formatDecimal(selectedDestSlot.capacity)} {selectedDestSlot.unit}
                    </strong>
                  </div>
                  <div className="p-2 bg-slate-50 rounded-lg">
                    <span className="text-[10px] text-slate-500 block uppercase">Occupied:</span>
                    <strong className="font-mono text-slate-900">
                      {formatDecimal(selectedDestSlot.physical_inventory)} {selectedDestSlot.unit}
                    </strong>
                  </div>
                  <div className="p-2 bg-slate-50 rounded-lg">
                    <span className="text-[10px] text-slate-500 block uppercase">Reserved:</span>
                    <strong className="font-mono text-amber-600">
                      {formatDecimal(selectedDestSlot.active_reservations)} {selectedDestSlot.unit}
                    </strong>
                  </div>
                  <div className="p-2 bg-emerald-50 rounded-lg border border-emerald-100">
                    <span className="text-[10px] text-emerald-800 block uppercase font-semibold">Available:</span>
                    <strong className="font-mono text-emerald-700">
                      {formatDecimal(selectedDestSlot.effective_available_capacity)} {selectedDestSlot.unit}
                    </strong>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {/* ========================================================================= */}
        {/* STEP 3: QUANTITY & REMARKS                                                */}
        {/* ========================================================================= */}
        {currentStep === 3 && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs bg-slate-50 p-3 rounded-xl border border-slate-200">
              <div>
                <span className="text-slate-500 block text-[10px] uppercase">Source Slot:</span>
                <span className="font-mono font-bold text-slate-900">{selectedSourceSlot?.slot_code}</span>
                <span className="text-slate-500 ml-1">
                  (Bal: {formatDecimal(selectedBatch?.current_quantity)} {selectedBatch?.unit})
                </span>
              </div>
              <div>
                <span className="text-slate-500 block text-[10px] uppercase">Destination Slot:</span>
                <span className="font-mono font-bold text-slate-900">{selectedDestSlot?.slot_code}</span>
                <span className="text-slate-500 ml-1">
                  (Avail: {formatDecimal(selectedDestSlot?.effective_available_capacity)} {selectedDestSlot?.unit})
                </span>
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label htmlFor="transfer-qty" className="block text-xs font-semibold text-slate-700 uppercase tracking-wider">
                  Transfer Quantity ({selectedBatch?.unit}) <span className="text-rose-500">*</span>
                </label>
                {selectedBatch && (
                  <button
                    type="button"
                    onClick={() => setQuantity(String(selectedBatch.current_quantity))}
                    className="text-[11px] text-emerald-700 hover:text-emerald-900 font-semibold underline"
                  >
                    Transfer Entire Lot ({formatDecimal(selectedBatch.current_quantity)})
                  </button>
                )}
              </div>
              <div className="relative rounded-lg shadow-sm">
                <input
                  id="transfer-qty"
                  type="number"
                  step="0.01"
                  min="0.01"
                  max={selectedBatch ? String(selectedBatch.current_quantity) : undefined}
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  placeholder="e.g. 50.00"
                  className="block w-full rounded-lg border border-slate-300 text-sm py-2 px-3 font-mono focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
                <div className="absolute inset-y-0 right-0 pr-3 flex items-center pointer-events-none text-slate-400 font-mono text-xs">
                  {selectedBatch?.unit}
                </div>
              </div>
            </div>

            {/* Inline warning if transfer quantity exceeds available space */}
            {isDestCapacityWarning && (
              <div className="flex items-start gap-2 p-3 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-800">
                <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600 mt-0.5" />
                <span>
                  <strong>Capacity Warning:</strong> Transfer quantity ({quantity} {selectedBatch?.unit}) exceeds destination available capacity ({formatDecimal(selectedDestSlot?.effective_available_capacity)} {selectedDestSlot?.unit}). The backend will reject this request with a 409 Conflict error.
                </span>
              </div>
            )}

            <div>
              <label htmlFor="transfer-remarks" className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5">
                Operational Transfer Remarks <span className="text-rose-500">*</span>
              </label>
              <textarea
                id="transfer-remarks"
                rows={2}
                value={remarks}
                onChange={(e) => setRemarks(e.target.value)}
                placeholder="Reason for transfer (e.g., Re-slotting for outbound dispatch staging)"
                className="block w-full rounded-lg border border-slate-300 text-sm py-2 px-3 focus:outline-none focus:ring-2 focus:ring-emerald-500"
              />
              <span className="text-[11px] text-slate-400 mt-1 block">
                Minimum 3 characters required for internal audit logging.
              </span>
            </div>
          </div>
        )}

        {/* ========================================================================= */}
        {/* STEP 4: REVIEW & CONFIRM                                                  */}
        {/* ========================================================================= */}
        {currentStep === 4 && (
          <div className="space-y-4">
            <div className="p-4 bg-slate-50 border border-slate-200 rounded-xl space-y-3">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700 flex items-center gap-1.5 border-b border-slate-200 pb-2">
                <ArrowLeftRight className="h-4 w-4 text-emerald-600" />
                <span>Review Transfer Details Before Execution</span>
              </h4>

              <div className="grid grid-cols-2 gap-3 text-xs">
                <div>
                  <span className="text-slate-500 block text-[10px] uppercase">Produce Batch:</span>
                  <strong className="text-slate-900 font-mono">{selectedBatch?.batch_number}</strong>
                  <div className="text-[11px] text-slate-600">
                    {selectedBatch?.commodity} ({selectedBatch?.variety})
                  </div>
                </div>

                <div>
                  <span className="text-slate-500 block text-[10px] uppercase">Transfer Volume:</span>
                  <strong className="text-emerald-700 font-mono text-base">
                    {formatDecimal(quantity)} {selectedBatch?.unit}
                  </strong>
                </div>

                <div>
                  <span className="text-slate-500 block text-[10px] uppercase">Source Slot:</span>
                  <strong className="text-slate-900 font-mono">{selectedSourceSlot?.slot_code}</strong>
                  <div className="text-[11px] text-slate-500">
                    Balance: {formatDecimal(selectedBatch?.current_quantity)} &rarr;{' '}
                    <span className="text-slate-900 font-mono">
                      {formatDecimal(Number(selectedBatch?.current_quantity || 0) - Number(quantity))}{' '}
                      {selectedBatch?.unit}
                    </span>
                  </div>
                </div>

                <div>
                  <span className="text-slate-500 block text-[10px] uppercase">Destination Slot:</span>
                  <strong className="text-slate-900 font-mono">{selectedDestSlot?.slot_code}</strong>
                  <div className="text-[11px] text-slate-500">
                    Avail: {formatDecimal(selectedDestSlot?.effective_available_capacity)} &rarr;{' '}
                    <span className="text-slate-900 font-mono">
                      {formatDecimal(
                        Number(selectedDestSlot?.effective_available_capacity || 0) - Number(quantity)
                      )}{' '}
                      {selectedDestSlot?.unit}
                    </span>
                  </div>
                </div>
              </div>

              <div className="pt-2 border-t border-slate-200 text-xs">
                <span className="text-slate-500 block text-[10px] uppercase">Transfer Reason / Remarks:</span>
                <p className="text-slate-800 italic mt-0.5">"{remarks}"</p>
              </div>
            </div>

            <div className="p-3 bg-amber-50 border border-amber-200 rounded-xl text-xs text-amber-800">
              <strong>Atomic Transaction Notice:</strong> Executing this transfer locks both storage slots deterministically, relocates physical stock, and appends an immutable entry to the stock movement ledger.
            </div>
          </div>
        )}

        {/* ========================================================================= */}
        {/* STEP 5: SUCCESS RESULT VOUCHER                                            */}
        {/* ========================================================================= */}
        {currentStep === 5 && successData && (
          <div className="space-y-4 py-2 text-center">
            <div className="w-12 h-12 bg-emerald-100 text-emerald-600 rounded-full flex items-center justify-center mx-auto mb-2">
              <CheckCircle2 className="h-6 w-6" />
            </div>
            <div>
              <h3 className="text-base font-bold text-slate-900">Stock Transfer Completed Successfully</h3>
              <p className="text-xs text-slate-500 mt-1">
                Produce has been safely transferred and logged in the immutable movement ledger.
              </p>
            </div>

            <div className="p-4 bg-slate-50 border border-slate-200 rounded-xl text-left space-y-2 max-w-md mx-auto text-xs">
              <div className="flex justify-between border-b border-slate-200 pb-1.5">
                <span className="text-slate-500">Movement Ref ID:</span>
                <span className="font-mono font-bold text-slate-900 text-[11px]">
                  {successData.movement_id}
                </span>
              </div>
              <div className="flex justify-between border-b border-slate-200 pb-1.5">
                <span className="text-slate-500">Batch Number:</span>
                <span className="font-mono font-bold text-slate-900">
                  {successData.batch_number}
                </span>
              </div>
              <div className="flex justify-between border-b border-slate-200 pb-1.5">
                <span className="text-slate-500">Transferred Volume:</span>
                <span className="font-mono font-bold text-emerald-700">
                  {formatDecimal(successData.quantity)} {successData.unit}
                </span>
              </div>
              <div className="flex justify-between border-b border-slate-200 pb-1.5">
                <span className="text-slate-500">Relocation Route:</span>
                <span className="font-mono font-bold text-slate-900">
                  {successData.source_slot_code} &rarr; {successData.destination_slot_code}
                </span>
              </div>
              <div className="flex justify-between pt-0.5">
                <span className="text-slate-500">Logged Remarks:</span>
                <span className="text-slate-700 italic">{successData.remarks || '—'}</span>
              </div>
            </div>
          </div>
        )}

        {/* ========================================================================= */}
        {/* FOOTER ACTIONS                                                            */}
        {/* ========================================================================= */}
        <div className="flex items-center justify-between pt-4 border-t border-slate-100">
          {currentStep < 5 ? (
            <>
              <div>
                {currentStep > 1 && (
                  <Button variant="secondary" size="sm" onClick={handleBack} disabled={transferMutation.isPending}>
                    Back
                  </Button>
                )}
              </div>
              <div className="flex items-center gap-2">
                <Button variant="outline" size="sm" onClick={onClose} disabled={transferMutation.isPending}>
                  Cancel
                </Button>
                {currentStep < 4 ? (
                  <Button variant="primary" size="sm" onClick={handleNext}>
                    Continue
                  </Button>
                ) : (
                  <Button
                    variant="primary"
                    size="sm"
                    onClick={handleConfirmTransfer}
                    isLoading={transferMutation.isPending}
                    disabled={transferMutation.isPending}
                  >
                    Confirm & Execute Transfer
                  </Button>
                )}
              </div>
            </>
          ) : (
            <div className="w-full flex justify-end">
              <Button variant="primary" size="sm" onClick={onClose}>
                Done & Close
              </Button>
            </div>
          )}
        </div>
      </div>
    </Modal>
  );
};

