import React from 'react';
import { Modal } from '../common/Modal';
import { Badge } from '../common/Badge';
import { EmptyState } from '../common/EmptyState';
import { SlotInventoryResponse } from '../../types/inventory';
import { formatDecimal } from '../../utils/decimal';
import { Boxes, Info, AlertTriangle, MapPin, ArrowLeftRight } from 'lucide-react';

export interface SlotBatchBreakdownDialogProps {
  isOpen: boolean;
  onClose: () => void;
  slot: SlotInventoryResponse | null;
  chamberName?: string;
  floorName?: string;
  warehouseName?: string;
  warehouseId?: string;
  onInitiateTransfer?: (batchId: string, slotId: string, warehouseId?: string) => void;
}

export const SlotBatchBreakdownDialog: React.FC<SlotBatchBreakdownDialogProps> = ({
  isOpen,
  onClose,
  slot,
  chamberName,
  floorName,
  warehouseName,
  warehouseId,
  onInitiateTransfer,
}) => {
  if (!slot) return null;

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'AVAILABLE':
        return <Badge variant="success">Available</Badge>;
      case 'PARTIAL':
        return <Badge variant="info">Partially Occupied</Badge>;
      case 'OCCUPIED':
        return <Badge variant="warning">Fully Occupied</Badge>;
      case 'RESERVED':
        return <Badge variant="accent">Reserved</Badge>;
      case 'MAINTENANCE':
        return <Badge variant="danger">Maintenance</Badge>;
      case 'INACTIVE':
        return <Badge variant="neutral">Inactive</Badge>;
      default:
        return <Badge variant="neutral">{status}</Badge>;
    }
  };

  const isOverCapacity = slot.is_over_capacity || Number(slot.available_capacity) < 0;

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title={`Storage Slot Details: ${slot.slot_code}`}
      maxWidth="lg"
    >
      <div className="space-y-6 text-slate-800">
        {/* Hierarchy Context Breadcrumb */}
        <div className="flex items-center gap-2 text-xs text-slate-500 bg-slate-50 p-3 rounded-xl border border-slate-200">
          <MapPin className="h-4 w-4 text-emerald-600 shrink-0" />
          <span>Facility: <strong className="text-slate-800 font-medium">{warehouseName || 'Warehouse'}</strong></span>
          <span>&rsaquo;</span>
          <span>Chamber: <strong className="text-slate-800 font-medium">{chamberName || 'Chamber'}</strong></span>
          <span>&rsaquo;</span>
          <span>Floor: <strong className="text-slate-800 font-medium">{floorName || 'Floor'}</strong></span>
          <span>&rsaquo;</span>
          <span className="font-mono font-bold text-slate-900">{slot.slot_code}</span>
          <div className="ml-auto">{getStatusBadge(slot.status)}</div>
        </div>

        {/* Capacity Accounting Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="bg-slate-50/80 p-3 rounded-xl border border-slate-200/80">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 block mb-1">
              Nominal Capacity
            </span>
            <div className="flex items-baseline gap-1">
              <span className="text-lg font-bold font-mono text-slate-900">
                {formatDecimal(slot.capacity)}
              </span>
              <span className="text-[11px] font-semibold text-slate-500">{slot.unit}</span>
            </div>
          </div>

          <div className="bg-slate-50/80 p-3 rounded-xl border border-slate-200/80">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 block mb-1">
              Physical Stock
            </span>
            <div className="flex items-baseline gap-1">
              <span className="text-lg font-bold font-mono text-emerald-600">
                {formatDecimal(slot.physical_inventory)}
              </span>
              <span className="text-[11px] font-semibold text-slate-500">{slot.unit}</span>
            </div>
          </div>

          <div className="bg-slate-50/80 p-3 rounded-xl border border-slate-200/80">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 block mb-1">
              Active Reservations
            </span>
            <div className="flex items-baseline gap-1">
              <span className="text-lg font-bold font-mono text-amber-600">
                {formatDecimal(slot.active_reservations)}
              </span>
              <span className="text-[11px] font-semibold text-slate-500">{slot.unit}</span>
            </div>
          </div>

          <div
            className={`p-3 rounded-xl border ${
              isOverCapacity
                ? 'bg-rose-50/70 border-rose-200 text-rose-800'
                : 'bg-slate-50/80 border-slate-200/80 text-slate-900'
            }`}
          >
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 block mb-1">
              {isOverCapacity ? 'Raw Capacity Balance' : 'Available Capacity'}
            </span>
            <div className="flex items-baseline gap-1">
              <span
                className={`text-lg font-bold font-mono ${
                  isOverCapacity ? 'text-rose-600' : 'text-slate-900'
                }`}
              >
                {formatDecimal(slot.available_capacity)}
              </span>
              <span className="text-[11px] font-semibold text-slate-500">{slot.unit}</span>
            </div>
            {isOverCapacity && (
              <span className="text-[10px] font-semibold text-rose-600 block mt-0.5">
                Effective Available: 0.00 {slot.unit}
              </span>
            )}
          </div>
        </div>

        {/* Over-capacity alert */}
        {isOverCapacity && (
          <div className="flex items-center gap-2 p-3 bg-rose-50 border border-rose-200 rounded-xl text-xs text-rose-800">
            <AlertTriangle className="h-4 w-4 shrink-0 text-rose-600" />
            <span>
              <strong>Over-Capacity Warning:</strong> Total allocated and physical produce exceeds nominal capacity by{' '}
              <strong className="font-mono">{formatDecimal(slot.over_capacity_quantity)} {slot.unit}</strong>.
              Raw balance is negative ({formatDecimal(slot.available_capacity)} {slot.unit}); operational intake space is 0.00 {slot.unit}.
            </span>
          </div>
        )}

        {/* Informational Callout */}
        <div className="flex items-start gap-2.5 p-3.5 bg-sky-50/60 border border-sky-200/80 rounded-xl text-xs text-sky-800">
          <Info className="h-4 w-4 shrink-0 text-sky-600 mt-0.5" />
          <div className="leading-relaxed">
            <strong>Capacity Accounting Invariant:</strong> Nominal Capacity = Physical Stock + Active Reservations + Raw Difference.
            When within limits, Available Capacity equals Raw Difference. In over-capacity states, Raw Difference is negative (-{formatDecimal(slot.over_capacity_quantity)} {slot.unit}) and Effective Available Capacity is clamped to 0.00 {slot.unit}.
          </div>
        </div>

        {/* Batches Table */}
        <div>
          <div className="flex items-center justify-between mb-3">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700 flex items-center gap-2">
              <Boxes className="h-4 w-4 text-emerald-600" />
              <span>Physically Stored Produce Batches ({slot.batches.length})</span>
            </h4>
          </div>

          {slot.batches.length === 0 ? (
            <div className="py-8 bg-slate-50 rounded-xl border border-dashed border-slate-200">
              <EmptyState
                title="No Physical Stock in Slot"
                description="This storage slot is currently empty or holding advance reservation capacity only."
              />
            </div>
          ) : (
            <div className="border border-slate-200 rounded-xl overflow-hidden shadow-sm">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="bg-slate-50 text-slate-500 font-semibold border-b border-slate-200 uppercase tracking-wider text-[11px]">
                    <th className="py-2.5 px-3">Batch Number</th>
                    <th className="py-2.5 px-3">Commodity & Variety</th>
                    <th className="py-2.5 px-3">Grade</th>
                    <th className="py-2.5 px-3 text-right">Stored Quantity</th>
                    {onInitiateTransfer && <th className="py-2.5 px-3 text-right">Action</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {slot.batches.map((batch) => (
                    <tr key={batch.id} className="hover:bg-slate-50/60 transition-colors">
                      <td className="py-2.5 px-3 font-mono font-bold text-slate-900">
                        {batch.batch_number || batch.batch_id?.slice(0, 8) || 'N/A'}
                      </td>
                      <td className="py-2.5 px-3 font-medium text-slate-800">
                        {batch.commodity || '—'}{' '}
                        {batch.variety ? (
                          <span className="text-slate-500 font-normal">({batch.variety})</span>
                        ) : null}
                      </td>
                      <td className="py-2.5 px-3">
                        <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium bg-slate-100 text-slate-700">
                          {batch.grade || 'Standard'}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono font-bold text-emerald-700">
                        {formatDecimal(batch.current_quantity)} {batch.unit}
                      </td>
                      {onInitiateTransfer && (
                        <td className="py-2.5 px-3 text-right">
                          <button
                            type="button"
                            onClick={() => {
                              onClose();
                              onInitiateTransfer(batch.batch_id || batch.id, slot.slot_id, warehouseId);
                            }}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-semibold bg-emerald-50 text-emerald-700 hover:bg-emerald-100 border border-emerald-200 transition-colors"
                          >
                            <ArrowLeftRight className="h-3 w-3" />
                            <span>Transfer</span>
                          </button>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </Modal>
  );
};
