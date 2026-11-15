import React from 'react';
import {
  X,
  ArrowDownToLine,
  Truck,
  Scale,
  Calendar,
  Warehouse,
  ShieldCheck,
  Printer,
  Package,
} from 'lucide-react';
import { InwardHistoryItem } from '../../types/portal';
import { Badge } from '../common/Badge';
import { formatDecimal } from '../../utils/decimal';

interface PortalInwardDetailModalProps {
  grn: InwardHistoryItem | null;
  isOpen: boolean;
  onClose: () => void;
}

export const PortalInwardDetailModal: React.FC<PortalInwardDetailModalProps> = ({
  grn,
  isOpen,
  onClose,
}) => {
  if (!isOpen || !grn) return null;

  const handlePrint = () => {
    window.print();
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'APPROVED':
        return <Badge variant="success">APPROVED</Badge>;
      case 'DRAFT':
        return <Badge variant="warning">DRAFT INTAKE</Badge>;
      case 'CANCELLED':
        return <Badge variant="danger">CANCELLED</Badge>;
      default:
        return <Badge variant="neutral">{status}</Badge>;
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="inward-modal-title"
      className="fixed inset-0 z-50 overflow-y-auto bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4"
    >
      <div className="bg-white rounded-2xl shadow-2xl border border-slate-200/80 max-w-2xl w-full max-h-[92vh] flex flex-col overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-200 flex items-center justify-between bg-slate-50/70">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-xl bg-emerald-100 text-emerald-800 flex items-center justify-center shadow-sm">
              <ArrowDownToLine className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 id="inward-modal-title" className="text-base font-bold text-slate-900 font-mono">
                  {grn.grn_number}
                </h2>
                {getStatusBadge(grn.status)}
              </div>
              <p className="text-xs text-slate-500 mt-0.5">
                Goods Receipt Note • Cold-Chain Produce Inward Intake
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handlePrint}
              type="button"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-700 hover:bg-slate-100 transition-colors"
              title="Print Goods Receipt"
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

        {/* Content Body */}
        <div className="p-6 space-y-6 overflow-y-auto">
          {/* Metadata Summary Banner */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 p-4 rounded-xl bg-slate-50 border border-slate-200/80 text-xs">
            <div>
              <div className="text-slate-400 text-[11px]">Customer Account</div>
              <div className="font-semibold text-slate-800 mt-0.5">
                {grn.customer_name} ({grn.customer_code})
              </div>
            </div>
            <div>
              <div className="text-slate-400 text-[11px] flex items-center gap-1">
                <Warehouse className="h-3 w-3 text-slate-400" />
                <span>Facility / Warehouse</span>
              </div>
              <div className="font-semibold text-slate-800 mt-0.5">
                {grn.warehouse_name || 'Primary Facility'}
              </div>
            </div>
            <div>
              <div className="text-slate-400 text-[11px] flex items-center gap-1">
                <Calendar className="h-3 w-3 text-slate-400" />
                <span>Dock Arrival Date</span>
              </div>
              <div className="font-semibold text-slate-800 mt-0.5">
                {new Date(grn.received_at).toLocaleDateString()} {new Date(grn.received_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
              </div>
            </div>
            <div>
              <div className="text-slate-400 text-[11px] flex items-center gap-1">
                <ShieldCheck className="h-3 w-3 text-slate-400" />
                <span>Approval Status</span>
              </div>
              <div className="font-semibold text-slate-800 mt-0.5">
                {grn.approved_at ? (
                  <span className="text-emerald-700">
                    Approved: {new Date(grn.approved_at).toLocaleDateString()}
                  </span>
                ) : grn.status === 'CANCELLED' ? (
                  <span className="text-rose-600">Receipt Cancelled</span>
                ) : (
                  <span className="text-amber-600">Pending Manager Approval</span>
                )}
              </div>
            </div>
          </div>

          {/* Transport & Logistics Section */}
          <div className="space-y-3">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600 flex items-center gap-2">
              <Truck className="h-4 w-4 text-emerald-600" />
              <span>Transport & Vehicle Logistics</span>
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="p-3 rounded-xl border border-slate-200/80 bg-white">
                <div className="text-[11px] text-slate-400">Vehicle Registration</div>
                <div className="font-mono font-semibold text-slate-900 mt-0.5 text-xs">
                  {grn.vehicle_number}
                </div>
              </div>
              <div className="p-3 rounded-xl border border-slate-200/80 bg-white">
                <div className="text-[11px] text-slate-400">Driver Name</div>
                <div className="font-semibold text-slate-800 mt-0.5 text-xs">
                  {grn.driver_name || <span className="text-slate-400 italic">Not recorded</span>}
                </div>
              </div>
              <div className="p-3 rounded-xl border border-slate-200/80 bg-white">
                <div className="text-[11px] text-slate-400">Weighbridge Slip #</div>
                <div className="font-mono font-semibold text-slate-800 mt-0.5 text-xs">
                  {grn.weighbridge_slip_number || <span className="text-slate-400 italic font-sans">N/A</span>}
                </div>
              </div>
            </div>
          </div>

          {/* Certified Weighbridge Scale Section */}
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600 flex items-center gap-2">
                <Scale className="h-4 w-4 text-emerald-600" />
                <span>Certified Weighbridge Scale Readings</span>
              </h3>
              <span className="text-[11px] text-slate-400">Scale Unit: {grn.weight_unit}</span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="p-3.5 rounded-xl border border-slate-200/80 bg-slate-50/50">
                <div className="text-[11px] text-slate-500">Gross Weight</div>
                <div className="font-mono text-base font-bold text-slate-900 mt-1">
                  {formatDecimal(grn.gross_weight)} <span className="text-xs font-normal text-slate-500">{grn.weight_unit}</span>
                </div>
                <div className="text-[10px] text-slate-400 mt-0.5">Loaded vehicle on arrival</div>
              </div>
              <div className="p-3.5 rounded-xl border border-slate-200/80 bg-slate-50/50">
                <div className="text-[11px] text-slate-500">Tare Weight</div>
                <div className="font-mono text-base font-bold text-slate-900 mt-1">
                  {formatDecimal(grn.tare_weight)} <span className="text-xs font-normal text-slate-500">{grn.weight_unit}</span>
                </div>
                <div className="text-[10px] text-slate-400 mt-0.5">Unloaded empty vehicle</div>
              </div>
              <div className="p-3.5 rounded-xl border border-emerald-200 bg-emerald-50/60 shadow-sm">
                <div className="text-[11px] font-semibold text-emerald-800">Net Produce Weight</div>
                <div className="font-mono text-base font-bold text-emerald-900 mt-1">
                  {formatDecimal(grn.net_weight)} <span className="text-xs font-normal text-emerald-700">{grn.weight_unit}</span>
                </div>
                <div className="text-[10px] text-emerald-700 mt-0.5">Certified bulk weight (Gross - Tare)</div>
              </div>
            </div>
            <div className="text-[11px] text-slate-500 italic px-1">
              Note: Weighbridge certified scales record bulk vehicle tonnage in {grn.weight_unit}. This is strictly distinguished from package count units.
            </div>
          </div>

          {/* Produce Packaging Tally & Space Booking Section */}
          <div className="space-y-3">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600 flex items-center gap-2">
              <Package className="h-4 w-4 text-emerald-600" />
              <span>Produce Intake Packaging & Booking</span>
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="p-3.5 rounded-xl border border-slate-200/80 bg-white">
                <div className="text-[11px] text-slate-400">Total Produce Received</div>
                <div className="font-mono text-base font-bold text-slate-900 mt-1">
                  {formatDecimal(grn.total_produce_quantity)}{' '}
                  <span className="text-xs font-semibold text-emerald-700 uppercase">
                    {grn.produce_unit}
                  </span>
                </div>
                <div className="text-[11px] text-slate-500 mt-0.5">
                  Tally count across {grn.lines_count} produce line(s)
                </div>
              </div>
              <div className="p-3.5 rounded-xl border border-slate-200/80 bg-white">
                <div className="text-[11px] text-slate-400">Advance Space Booking Reference</div>
                <div className="font-mono text-sm font-semibold text-slate-900 mt-1">
                  {grn.booking_number ? (
                    <span className="text-emerald-800">#{grn.booking_number}</span>
                  ) : (
                    <span className="text-slate-400 italic font-sans text-xs">Walk-in Intake (No Prior Booking)</span>
                  )}
                </div>
                <div className="text-[11px] text-slate-500 mt-0.5">
                  {grn.booking_number ? 'Reserved cold storage space applied' : 'Direct arrival intake without reservation'}
                </div>
              </div>
            </div>
          </div>

          {/* Customer Privacy & Masking Notice */}
          <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200/80 flex items-start gap-2.5 text-xs text-slate-600">
            <ShieldCheck className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />
            <div>
              <span className="font-semibold text-slate-800">Customer Account Data Isolation:</span> Internal warehouse staff approver identities, creator records, and individual chamber slot rack coordinates are protected for operational and commercial security. Active stock batches created from this receipt can be viewed under{' '}
              <span className="font-semibold text-slate-800">My Produce Stock</span>.
            </div>
          </div>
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

