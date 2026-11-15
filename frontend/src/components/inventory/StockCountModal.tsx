import React, { useState, useEffect, useMemo, useRef } from 'react';
import {
  ClipboardCheck,
  CheckCircle2,
  Scale,
} from 'lucide-react';
import { Modal } from '../common/Modal';
import { Button } from '../common/Button';
import { ErrorAlert } from '../common/ErrorAlert';
import { LoadingSpinner } from '../common/LoadingSpinner';
import { useWarehouses } from '../../hooks/useWarehouses';
import { useWarehouseInventory, useCreateStockCount } from '../../hooks/useInventory';
import {
  SlotInventoryResponse,
  BatchLocationDetailResponse,
  PhysicalStockCountResponse,
} from '../../types/inventory';
import { formatDecimal } from '../../utils/decimal';

export interface StockCountModalProps {
  isOpen: boolean;
  onClose: () => void;
  initialWarehouseId?: string;
  initialStorageSlotId?: string;
  initialBatchId?: string;
  onSuccessCount?: (count: PhysicalStockCountResponse) => void;
}

const COMMON_DISCREPANCY_REASONS = [
  'Shrinkage / Dehydration weight loss',
  'Damaged packaging / Spoilage removed',
  'Physical miscount during intake putaway',
  'Material handling damage during transport',
  'Surplus from previous batch discrepancy',
  'Periodic cycle count verification',
];

export const StockCountModal: React.FC<StockCountModalProps> = ({
  isOpen,
  onClose,
  initialWarehouseId,
  initialStorageSlotId,
  initialBatchId,
  onSuccessCount,
}) => {
  // Form state
  const [warehouseId, setWarehouseId] = useState<string>('');
  const [storageSlotId, setStorageSlotId] = useState<string>('');
  const [batchId, setBatchId] = useState<string>('');
  const [countedQuantity, setCountedQuantity] = useState<string>('');
  const [discrepancyReason, setDiscrepancyReason] = useState<string>('');

  // UI state
  const [formError, setFormError] = useState<string | null>(null);
  const [successCount, setSuccessCount] = useState<PhysicalStockCountResponse | null>(null);

  // Queries & Mutations
  const { data: warehouses, isLoading: loadingWarehouses } = useWarehouses(true);
  const { data: warehouseTree, isLoading: loadingTree } = useWarehouseInventory(warehouseId);
  const createCountMutation = useCreateStockCount();

  // Reset or initialize on open only
  const prevIsOpenRef = useRef(false);

  useEffect(() => {
    if (isOpen && !prevIsOpenRef.current) {
      setFormError(null);
      setSuccessCount(null);
      setCountedQuantity('');
      setDiscrepancyReason('');

      if (initialWarehouseId) {
        setWarehouseId(initialWarehouseId);
      } else if (warehouses && warehouses.length > 0) {
        setWarehouseId(warehouses[0].id);
      }

      if (initialStorageSlotId) {
        setStorageSlotId(initialStorageSlotId);
      }
      if (initialBatchId) {
        setBatchId(initialBatchId);
      }
    }
    prevIsOpenRef.current = isOpen;
  }, [isOpen, initialWarehouseId, initialStorageSlotId, initialBatchId, warehouses]);

  // If warehouseId not yet set and warehouses load
  useEffect(() => {
    if (!warehouseId && warehouses && warehouses.length > 0) {
      setWarehouseId(initialWarehouseId || warehouses[0].id);
    }
  }, [warehouses, warehouseId, initialWarehouseId]);

  // Extract all occupied slots with batches in current warehouse
  const occupiedSlots = useMemo(() => {
    if (!warehouseTree) return [];
    const slots: SlotInventoryResponse[] = [];
    for (const chamber of warehouseTree.chambers) {
      for (const floor of chamber.floors) {
        for (const slot of floor.slots) {
          if (slot.batches && slot.batches.length > 0) {
            slots.push(slot);
          }
        }
      }
    }
    return slots;
  }, [warehouseTree]);

  // Auto-select first occupied slot if none selected
  useEffect(() => {
    if (occupiedSlots.length > 0 && !storageSlotId) {
      setStorageSlotId(occupiedSlots[0].slot_id);
    }
  }, [occupiedSlots, storageSlotId]);

  // Selected slot object
  const selectedSlot = useMemo(() => {
    return occupiedSlots.find((s) => s.slot_id === storageSlotId) || null;
  }, [occupiedSlots, storageSlotId]);

  // Batches in selected slot
  const slotBatches = useMemo(() => {
    return selectedSlot?.batches || [];
  }, [selectedSlot]);

  // Auto-select first batch if none selected
  useEffect(() => {
    if (slotBatches.length > 0 && (!batchId || !slotBatches.some((b) => b.batch_id === batchId))) {
      setBatchId(slotBatches[0].batch_id || '');
    }
  }, [slotBatches, batchId]);

  // Selected batch object
  const selectedBatch = useMemo<BatchLocationDetailResponse | null>(() => {
    return slotBatches.find((b) => b.batch_id === batchId) || null;
  }, [slotBatches, batchId]);

  // Pre-fill expected quantity on batch change
  const expectedQtyNum = useMemo(() => {
    if (!selectedBatch) return 0;
    const n = parseFloat(String(selectedBatch.current_quantity));
    return isNaN(n) ? 0 : n;
  }, [selectedBatch]);

  // Variance calculation
  const countedQtyNum = parseFloat(countedQuantity);
  const isValidCountedQty = !isNaN(countedQtyNum) && countedQtyNum >= 0;

  const varianceNum = useMemo(() => {
    if (!isValidCountedQty) return null;
    return countedQtyNum - expectedQtyNum;
  }, [isValidCountedQty, countedQtyNum, expectedQtyNum]);

  // Handle count submission
  const handleSubmit = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    setFormError(null);

    if (!warehouseId) {
      setFormError('Please select a warehouse.');
      return;
    }
    if (!storageSlotId) {
      setFormError('Please select a storage slot.');
      return;
    }
    if (!batchId) {
      setFormError('Please select a batch.');
      return;
    }
    if (!isValidCountedQty) {
      setFormError('Please enter a valid non-negative physical count quantity.');
      return;
    }

    if (varianceNum !== null && Math.abs(varianceNum) > 0.0001 && (!discrepancyReason || discrepancyReason.trim().length < 3)) {
      setFormError('Variance observed: Please provide an explanatory discrepancy reason (minimum 3 characters).');
      return;
    }

    try {
      const res = await createCountMutation.mutateAsync({
        warehouse_id: warehouseId,
        storage_slot_id: storageSlotId,
        batch_id: batchId,
        counted_quantity: countedQtyNum,
        discrepancy_reason: discrepancyReason.trim() || undefined,
      });

      setSuccessCount(res);
      if (onSuccessCount) {
        onSuccessCount(res);
      }
    } catch (err: unknown) {
      const errorMsg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        (err as Error)?.message ||
        'Failed to record physical stock count.';
      setFormError(errorMsg);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Record Physical Stock Count"
      maxWidth="lg"
    >
      {successCount ? (
        <div className="space-y-6 py-2">
          <div className="bg-emerald-50 border border-emerald-200 rounded-xl p-6 text-center">
            <CheckCircle2 className="h-12 w-12 text-emerald-600 mx-auto mb-3" />
            <h3 className="text-lg font-bold text-slate-900">Physical Count Audit Recorded</h3>
            <p className="text-sm text-slate-600 mt-1">
              Count Reference:{' '}
              <span className="font-mono font-semibold text-emerald-700">
                {successCount.count_number}
              </span>
            </p>
            <p className="text-xs text-slate-500 mt-1">
              Status:{' '}
              <span className="font-semibold text-amber-700 bg-amber-100 px-2 py-0.5 rounded-full">
                {successCount.status} (Pending Manager Reconciliation)
              </span>
            </p>
          </div>

          <div className="bg-slate-50 border border-slate-200 rounded-lg p-4 space-y-3 text-sm">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <span className="text-xs text-slate-500 block">Warehouse & Slot</span>
                <span className="font-semibold text-slate-800">
                  {successCount.warehouse_name || 'Warehouse'} &bull; Slot {successCount.storage_slot_code}
                </span>
              </div>
              <div>
                <span className="text-xs text-slate-500 block">Batch</span>
                <span className="font-semibold text-slate-800">
                  {successCount.batch_number} ({successCount.commodity})
                </span>
              </div>
              <div>
                <span className="text-xs text-slate-500 block">Expected System Balance</span>
                <span className="font-mono font-medium text-slate-700">
                  {formatDecimal(successCount.expected_quantity)} {successCount.unit}
                </span>
              </div>
              <div>
                <span className="text-xs text-slate-500 block">Physical Count Observed</span>
                <span className="font-mono font-bold text-slate-900">
                  {formatDecimal(successCount.counted_quantity)} {successCount.unit}
                </span>
              </div>
            </div>

            <div className="pt-2 border-t border-slate-200 flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-600">Calculated Variance:</span>
              <span
                className={`font-mono font-bold text-sm ${
                  parseFloat(String(successCount.variance_quantity)) === 0
                    ? 'text-slate-700'
                    : parseFloat(String(successCount.variance_quantity)) > 0
                    ? 'text-blue-700'
                    : 'text-rose-700'
                }`}
              >
                {parseFloat(String(successCount.variance_quantity)) > 0 ? '+' : ''}
                {formatDecimal(successCount.variance_quantity)} {successCount.unit}
              </span>
            </div>

            {successCount.discrepancy_reason && (
              <div className="pt-2 border-t border-slate-200">
                <span className="text-xs text-slate-500 block">Audit Reason:</span>
                <span className="text-xs text-slate-700 italic">
                  &ldquo;{successCount.discrepancy_reason}&rdquo;
                </span>
              </div>
            )}
          </div>

          <div className="flex justify-end gap-3 pt-2">
            <Button
              variant="outline"
              onClick={() => {
                setSuccessCount(null);
                setCountedQuantity('');
                setDiscrepancyReason('');
              }}
            >
              Record Another Count
            </Button>
            <Button variant="primary" onClick={onClose}>
              Close & View Cycle Counts
            </Button>
          </div>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-5">
          {formError && <ErrorAlert message={formError} />}

          {/* Warehouse Selection */}
          <div>
            <label className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5">
              1. Warehouse
            </label>
            {loadingWarehouses ? (
              <div className="flex items-center gap-2 text-xs text-slate-500 py-2">
                <LoadingSpinner size="sm" /> Loading warehouses...
              </div>
            ) : (
              <select
                className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-lime-500 focus:border-lime-500 text-slate-800"
                value={warehouseId}
                onChange={(e) => {
                  setWarehouseId(e.target.value);
                  setStorageSlotId('');
                  setBatchId('');
                }}
              >
                {warehouses?.map((wh) => (
                  <option key={wh.id} value={wh.id}>
                    {wh.name} ({wh.code})
                  </option>
                ))}
              </select>
            )}
          </div>

          {/* Slot & Batch Selection */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5">
                2. Storage Slot
              </label>
              {loadingTree ? (
                <div className="flex items-center gap-2 text-xs text-slate-500 py-2">
                  <LoadingSpinner size="sm" /> Loading slots...
                </div>
              ) : occupiedSlots.length === 0 ? (
                <div className="p-3 text-xs bg-amber-50 text-amber-800 border border-amber-200 rounded-lg">
                  No occupied storage slots with active inventory found in this warehouse.
                </div>
              ) : (
                <select
                  className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-lime-500 focus:border-lime-500 text-slate-800"
                  value={storageSlotId}
                  onChange={(e) => {
                    setStorageSlotId(e.target.value);
                    setBatchId('');
                  }}
                >
                  {occupiedSlots.map((slot) => (
                    <option key={slot.slot_id} value={slot.slot_id}>
                      {slot.slot_code} ({slot.batches.length} batch
                      {slot.batches.length > 1 ? 'es' : ''} &bull;{' '}
                      {formatDecimal(slot.physical_inventory)} {slot.unit})
                    </option>
                  ))}
                </select>
              )}
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-700 uppercase tracking-wider mb-1.5">
                3. Produce Batch
              </label>
              {slotBatches.length === 0 ? (
                <div className="p-3 text-xs bg-slate-100 text-slate-600 rounded-lg">
                  Select a slot with active batches.
                </div>
              ) : (
                <select
                  className="w-full text-sm border border-slate-300 rounded-lg px-3 py-2 bg-white focus:outline-none focus:ring-2 focus:ring-lime-500 focus:border-lime-500 text-slate-800"
                  value={batchId}
                  onChange={(e) => setBatchId(e.target.value)}
                >
                  {slotBatches.map((batch) => (
                    <option key={batch.batch_id || batch.id} value={batch.batch_id || ''}>
                      {batch.batch_number} &bull; {batch.commodity} ({formatDecimal(batch.current_quantity)} {batch.unit})
                    </option>
                  ))}
                </select>
              )}
            </div>
          </div>

          {/* Current System Expected Quantity Display */}
          {selectedBatch && (
            <div className="bg-slate-50 border border-slate-200 rounded-lg p-3.5 flex items-center justify-between">
              <div>
                <span className="text-xs text-slate-500 font-medium block">
                  Authoritative System Expected Balance (Snapshot):
                </span>
                <span className="text-base font-mono font-bold text-slate-900">
                  {formatDecimal(expectedQtyNum)} {selectedBatch.unit}
                </span>
                <span className="text-xs text-slate-500 ml-2">
                  in Slot {selectedSlot?.slot_code}
                </span>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setCountedQuantity(String(expectedQtyNum))}
              >
                Match Expected
              </Button>
            </div>
          )}

          {/* Physical Count Input */}
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="text-xs font-semibold text-slate-700 uppercase tracking-wider">
                4. Physical Count Observed
              </label>
              {selectedBatch && (
                <span className="text-xs font-semibold text-slate-500">
                  Unit: {selectedBatch.unit}
                </span>
              )}
            </div>
            <div className="relative">
              <input
                type="number"
                step="any"
                min="0"
                placeholder="0.00"
                className="w-full text-base font-mono border border-slate-300 rounded-lg px-3 py-2.5 bg-white focus:outline-none focus:ring-2 focus:ring-lime-500 focus:border-lime-500 text-slate-900"
                value={countedQuantity}
                onChange={(e) => setCountedQuantity(e.target.value)}
              />
              <div className="absolute inset-y-0 right-0 pr-3 flex items-center pointer-events-none">
                <span className="text-xs font-semibold text-slate-400">
                  {selectedBatch?.unit || ''}
                </span>
              </div>
            </div>
          </div>

          {/* Variance Preview Banner */}
          {varianceNum !== null && (
            <div
              className={`p-3.5 rounded-lg border flex items-start gap-3 ${
                Math.abs(varianceNum) < 0.0001
                  ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
                  : varianceNum > 0
                  ? 'bg-blue-50 border-blue-200 text-blue-900'
                  : 'bg-rose-50 border-rose-200 text-rose-900'
              }`}
            >
              <Scale className="h-5 w-5 flex-shrink-0 mt-0.5" />
              <div className="flex-1">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider">
                    {Math.abs(varianceNum) < 0.0001
                      ? 'Zero Variance (Exact Match)'
                      : varianceNum > 0
                      ? 'Positive Discrepancy (Surplus)'
                      : 'Negative Discrepancy (Shrinkage / Deficit)'}
                  </span>
                  <span className="font-mono font-bold text-sm">
                    {varianceNum > 0 ? '+' : ''}
                    {formatDecimal(varianceNum)} {selectedBatch?.unit}
                  </span>
                </div>
                <p className="text-xs mt-1 opacity-90">
                  {Math.abs(varianceNum) < 0.0001
                    ? 'Physical count matches authoritative database snapshot.'
                    : varianceNum > 0
                    ? `Physical count exceeds expected balance by ${formatDecimal(varianceNum)} ${selectedBatch?.unit}. Manager approval required to post surplus.`
                    : `Physical count is lower than expected balance by ${formatDecimal(Math.abs(varianceNum))} ${selectedBatch?.unit}. Manager approval required to post write-off.`}
                </p>
              </div>
            </div>
          )}

          {/* Discrepancy Reason Input */}
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="text-xs font-semibold text-slate-700 uppercase tracking-wider">
                5. Discrepancy / Audit Reason{' '}
                {varianceNum !== null && Math.abs(varianceNum) > 0.0001 && (
                  <span className="text-rose-600">* (Mandatory for variance)</span>
                )}
              </label>
            </div>
            <textarea
              rows={2}
              placeholder="Provide reason for count observation or discrepancy..."
              className="w-full text-xs border border-slate-300 rounded-lg p-2.5 bg-white focus:outline-none focus:ring-2 focus:ring-lime-500 focus:border-lime-500 text-slate-900"
              value={discrepancyReason}
              onChange={(e) => setDiscrepancyReason(e.target.value)}
            />

            {/* Common Reason Quick Chips */}
            <div className="mt-2 flex flex-wrap gap-1.5">
              {COMMON_DISCREPANCY_REASONS.map((reason) => (
                <button
                  key={reason}
                  type="button"
                  className="text-[11px] px-2 py-0.5 rounded-full border border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100 transition-colors"
                  onClick={() => setDiscrepancyReason(reason)}
                >
                  {reason}
                </button>
              ))}
            </div>
          </div>

          {/* Footer Controls */}
          <div className="flex justify-end gap-3 pt-4 border-t border-slate-200">
            <Button type="button" variant="outline" onClick={onClose}>
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              onClick={() => handleSubmit()}
              disabled={createCountMutation.isPending || occupiedSlots.length === 0}
            >
              {createCountMutation.isPending ? (
                <span className="flex items-center gap-2">
                  <LoadingSpinner size="sm" /> Recording...
                </span>
              ) : (
                <span className="flex items-center gap-1.5">
                  <ClipboardCheck className="h-4 w-4" /> Record Count
                </span>
              )}
            </Button>
          </div>
        </form>
      )}
    </Modal>
  );
};

