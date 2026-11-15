import React from 'react';
import { ShieldCheck, CheckCircle2 } from 'lucide-react';
import { Modal } from '../common/Modal';
import { Button } from '../common/Button';
import { OutwardDispatchResponse } from '../../types/outward';
import { formatDecimal, addDecimals } from '../../utils/decimal';

interface DispatchAuthorizationDialogProps {
  isOpen: boolean;
  onClose: () => void;
  onConfirm: () => Promise<void>;
  dispatch: OutwardDispatchResponse;
  isLoading?: boolean;
}

export const DispatchAuthorizationDialog: React.FC<DispatchAuthorizationDialogProps> = ({
  isOpen,
  onClose,
  onConfirm,
  dispatch,
  isLoading = false,
}) => {
  const totalContainers = addDecimals(
    ...dispatch.items.map((i) => i.picked_quantity || i.allocated_quantity)
  );

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Authorize Outward Dispatch & Issue Gate Pass"
      maxWidth="lg"
    >
      <div className="space-y-4 text-xs">
        {/* Warning Banner */}
        <div className="p-3.5 bg-indigo-50 border border-indigo-200 rounded-lg flex items-start gap-3 text-indigo-950">
          <ShieldCheck className="h-6 w-6 text-indigo-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-bold text-sm block">Manager Dispatch Authorization</span>
            <p className="text-indigo-800 leading-relaxed">
              Confirming this operation commits an <strong>irreversible physical stock deduction</strong> from warehouse inventory batches and generates the official security Gate Pass.
            </p>
          </div>
        </div>

        {/* Carrier & Weights Summary */}
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-center">
          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg">
            <span className="text-slate-500 block mb-0.5">Vehicle Registration</span>
            <span className="font-mono font-bold text-slate-900 text-sm">
              {dispatch.vehicle_number || <span className="text-slate-400 italic">Not set</span>}
            </span>
          </div>

          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg">
            <span className="text-slate-500 block mb-0.5">Total Produce Loaded</span>
            <span className="font-mono font-bold text-slate-900 text-sm">
              {formatDecimal(totalContainers)} {dispatch.unit}
            </span>
          </div>

          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg">
            <span className="text-slate-500 block mb-0.5">Net Weighbridge</span>
            <span className="font-mono font-bold text-slate-900 text-sm">
              {dispatch.net_weight ? `${formatDecimal(dispatch.net_weight)} KG` : 'N/A'}
            </span>
          </div>
        </div>

        {/* Picked Items Tally */}
        <div className="bg-slate-50 p-3 rounded-lg border border-slate-200 space-y-2">
          <span className="font-semibold text-slate-700 block uppercase tracking-wider text-[11px]">
            Items to Deduct from Warehouse Ledger ({dispatch.items.length})
          </span>
          <div className="divide-y divide-slate-200">
            {dispatch.items.map((item) => (
              <div key={item.id} className="py-2 flex items-center justify-between">
                <div>
                  <span className="font-semibold text-slate-900 block">
                    {item.commodity} — {item.variety}
                  </span>
                  <span className="text-[11px] text-slate-500">
                    Slot: <span className="font-mono">{item.storage_slot_code || item.storage_slot_id.slice(0, 8)}</span> | Batch: <span className="font-mono">{item.batch_number}</span>
                  </span>
                </div>
                <div className="text-right">
                  <span className="font-mono font-bold text-slate-900 block">
                    {formatDecimal(item.picked_quantity || item.allocated_quantity)} {dispatch.unit}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* 4-Step Ledger Invariant Notice */}
        <div className="p-3 bg-slate-100/70 border border-slate-200 rounded-lg text-slate-600 space-y-1 text-[11px]">
          <span className="font-semibold text-slate-800 block">System Ledger Invariants upon Authorization:</span>
          <ul className="list-disc pl-4 space-y-0.5">
            <li>Deducts physical inventory from batch locations under row locks.</li>
            <li>Appends immutable <code className="font-mono">OUTWARD</code> stock movement records to the inventory ledger.</li>
            <li>Issues security <code className="font-mono">GatePass</code> in <code className="font-mono">ISSUED</code> status for perimeter verification.</li>
            <li>Updates outward order line fulfillment and marks order completed if fully fulfilled.</li>
          </ul>
        </div>

        {/* Actions */}
        <div className="flex justify-end gap-3 pt-3 border-t border-slate-200">
          <Button variant="outline" onClick={onClose} disabled={isLoading}>
            Cancel
          </Button>
          <Button
            variant="primary"
            onClick={onConfirm}
            isLoading={isLoading}
            disabled={isLoading || !dispatch.vehicle_number || !dispatch.driver_name}
            className="bg-emerald-600 hover:bg-emerald-700 text-white"
          >
            <CheckCircle2 className="h-4 w-4 mr-2" />
            Authorize & Issue Gate Pass
          </Button>
        </div>

        {(!dispatch.vehicle_number || !dispatch.driver_name) && (
          <p className="text-[11px] text-rose-600 text-right">
            Vehicle registration and driver name must be recorded before authorizing dispatch.
          </p>
        )}
      </div>
    </Modal>
  );
};
