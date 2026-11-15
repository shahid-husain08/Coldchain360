import React from 'react';
import { CheckCircle2, AlertTriangle, PackageCheck } from 'lucide-react';
import { Modal } from '../common/Modal';
import { Button } from '../common/Button';
import { GoodsReceiptResponse } from '../../types/goodsReceipt';
import { formatDecimal, addDecimals } from '../../utils/decimal';

interface GRNApprovalDialogProps {
  isOpen: boolean;
  onClose: () => void;
  onConfirm: () => Promise<void>;
  receipt: GoodsReceiptResponse;
  isLoading?: boolean;
}

export const GRNApprovalDialog: React.FC<GRNApprovalDialogProps> = ({
  isOpen,
  onClose,
  onConfirm,
  receipt,
  isLoading = false,
}) => {
  const totalContainers = addDecimals(...receipt.lines.map((l) => l.quantity));
  const distinctUnits = Array.from(new Set(receipt.lines.map((l) => l.unit))).join(', ');
  const distinctSlots = Array.from(new Set(receipt.lines.map((l) => l.storage_slot_id))).length;

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Approve Goods Receipt & Post Physical Inventory" maxWidth="lg">
      <div className="space-y-4">
        {/* Header Summary */}
        <div className="p-4 bg-indigo-50 border border-indigo-200 rounded-lg flex items-start gap-3">
          <PackageCheck className="h-6 w-6 text-indigo-600 shrink-0 mt-0.5" />
          <div className="text-xs space-y-1">
            <span className="font-semibold text-indigo-950 text-sm block">
              Confirm Inward Acceptance for {receipt.grn_number}
            </span>
            <p className="text-indigo-800">
              Vehicle <strong className="font-mono">{receipt.vehicle_number}</strong> carrying{' '}
              <strong>{formatDecimal(receipt.net_weight)} {receipt.weight_unit}</strong> net weighbridge produce.
            </p>
          </div>
        </div>

        {/* Tally Metrics Summary */}
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-center text-xs">
          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg">
            <span className="text-slate-500 block mb-0.5">Total Containers</span>
            <span className="font-bold text-slate-900 text-sm">
              {formatDecimal(totalContainers)} <span className="font-normal text-xs">{distinctUnits}</span>
            </span>
          </div>

          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg">
            <span className="text-slate-500 block mb-0.5">Tally Lines</span>
            <span className="font-bold text-slate-900 text-sm">
              {receipt.lines.length} line item{receipt.lines.length > 1 ? 's' : ''}
            </span>
          </div>

          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg">
            <span className="text-slate-500 block mb-0.5">Destination Slots</span>
            <span className="font-bold text-slate-900 text-sm">
              {distinctSlots} storage slot{distinctSlots > 1 ? 's' : ''}
            </span>
          </div>
        </div>

        {/* Critical Invariant Warning */}
        <div className="p-4 bg-amber-50 border border-amber-200 rounded-lg flex items-start gap-3">
          <AlertTriangle className="h-5 w-5 text-amber-600 shrink-0 mt-0.5" />
          <div className="text-xs text-amber-900 space-y-1">
            <span className="font-semibold block text-amber-950">
              Irreversible Ledger & Inventory Mutation
            </span>
            <p className="leading-relaxed">
              Approving this GRN executes the atomic 10-step warehouse transaction:
            </p>
            <ul className="list-disc pl-4 space-y-0.5 text-amber-800">
              <li>Generates sequential produce inventory batches (<code className="font-mono">BAT-YYYY-XXXXX</code>).</li>
              <li>Allocates physical batch locations in destination storage slots.</li>
              <li>Appends immutable <code className="font-mono">INWARD</code> stock movements to the inventory ledger.</li>
              {receipt.booking_id && <li>Updates linked booking reservation progress and prevents double-counting.</li>}
              <li>Records billable inward handling and weighbridge commercial events.</li>
            </ul>
          </div>
        </div>

        {/* Action Buttons */}
        <div className="flex justify-end gap-3 pt-3 border-t border-slate-200">
          <Button variant="outline" onClick={onClose} disabled={isLoading}>
            Cancel
          </Button>
          <Button
            variant="primary"
            onClick={onConfirm}
            isLoading={isLoading}
            disabled={isLoading}
            className="bg-emerald-600 hover:bg-emerald-700 text-white"
          >
            <CheckCircle2 className="h-4 w-4 mr-2" />
            Approve & Post Physical Stock
          </Button>
        </div>
      </div>
    </Modal>
  );
};

