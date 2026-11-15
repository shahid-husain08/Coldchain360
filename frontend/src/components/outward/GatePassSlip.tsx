import React from 'react';
import { Printer, ShieldCheck } from 'lucide-react';
import { GatePassResponse } from '../../types/outward';
import { GatePassStatusBadge } from './GatePassStatusBadge';
import { Button } from '../common/Button';
import { formatDecimal } from '../../utils/decimal';

interface GatePassSlipProps {
  gatePass: GatePassResponse;
  onPrint?: () => void;
}

export const GatePassSlip: React.FC<GatePassSlipProps> = ({ gatePass, onPrint }) => {
  const handlePrint = () => {
    if (onPrint) {
      onPrint();
    } else {
      window.print();
    }
  };

  return (
    <div className="bg-white rounded-xl border border-slate-200/90 shadow-sm p-6 space-y-6 print:p-0 print:border-none print:shadow-none">
      {/* Action Bar (hidden on print) */}
      <div className="flex items-center justify-between pb-4 border-b border-slate-100 print:hidden">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-5 w-5 text-indigo-600" />
          <h3 className="font-semibold text-slate-900 text-sm">Official Security Gate Pass</h3>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={handlePrint}>
            <Printer className="h-4 w-4 mr-1.5" />
            Print Gate Pass
          </Button>
        </div>
      </div>

      {/* Printable Slip Container */}
      <div className="border border-slate-300 rounded-lg p-6 bg-white space-y-6 print:border-2 print:border-black print:p-4">
        {/* Header Strip */}
        <div className="flex items-start justify-between border-b-2 border-slate-900 pb-4">
          <div>
            <span className="text-xs uppercase tracking-widest text-slate-500 font-bold block">
              ColdChain360 Warehouse Security
            </span>
            <h1 className="text-2xl font-bold font-mono tracking-tight text-slate-900 mt-0.5">
              {gatePass.gate_pass_number}
            </h1>
            <span className="text-xs text-slate-600 block mt-1">
              Facility: <strong>{gatePass.warehouse_name || `Warehouse ${gatePass.warehouse_id.slice(0, 8)}`}</strong>
            </span>
          </div>

          <div className="text-right space-y-1.5">
            <GatePassStatusBadge status={gatePass.status} />
            <span className="text-xs font-mono text-slate-500 block">
              Issued: {new Date(gatePass.issued_at).toLocaleString()}
            </span>
            {gatePass.departed_at && (
              <span className="text-xs font-mono text-emerald-700 font-semibold block">
                Departed: {new Date(gatePass.departed_at).toLocaleString()}
              </span>
            )}
          </div>
        </div>

        {/* Dispatch & Carrier Information Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs border-b border-slate-200 pb-4">
          <div>
            <span className="text-slate-400 uppercase tracking-wider font-semibold block mb-0.5">
              Dispatch Ref
            </span>
            <span className="font-mono font-bold text-slate-900">
              {gatePass.dispatch_number || gatePass.dispatch_id.slice(0, 8)}
            </span>
          </div>

          <div>
            <span className="text-slate-400 uppercase tracking-wider font-semibold block mb-0.5">
              Vehicle Registration
            </span>
            <span className="font-mono font-bold text-slate-900 text-sm">
              {gatePass.vehicle_number}
            </span>
          </div>

          <div>
            <span className="text-slate-400 uppercase tracking-wider font-semibold block mb-0.5">
              Driver Name
            </span>
            <span className="font-semibold text-slate-900">
              {gatePass.driver_name}
            </span>
            {gatePass.driver_phone && (
              <span className="text-[11px] text-slate-500 font-mono block">
                {gatePass.driver_phone}
              </span>
            )}
          </div>

          <div>
            <span className="text-slate-400 uppercase tracking-wider font-semibold block mb-0.5">
              Net Scale Weight
            </span>
            <span className="font-mono font-bold text-slate-900 text-sm">
              {gatePass.net_weight ? `${formatDecimal(gatePass.net_weight)} KG` : 'N/A'}
            </span>
          </div>
        </div>

        {/* Itemized Produce Tallies */}
        <div className="space-y-2">
          <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700">
            Authorized Produce Items ({gatePass.tallies.length})
          </h4>
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-300 bg-slate-50 text-slate-600 font-semibold uppercase tracking-wider">
                <th className="py-2 px-3">#</th>
                <th className="py-2 px-3">Commodity</th>
                <th className="py-2 px-3">Variety</th>
                <th className="py-2 px-3">Grade</th>
                <th className="py-2 px-3 text-right">Loaded Quantity</th>
                <th className="py-2 px-3">Unit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 text-slate-800">
              {gatePass.tallies.map((tally, idx) => (
                <tr key={idx}>
                  <td className="py-2 px-3 font-mono text-slate-400">{idx + 1}</td>
                  <td className="py-2 px-3 font-semibold">{tally.commodity}</td>
                  <td className="py-2 px-3">{tally.variety}</td>
                  <td className="py-2 px-3">{tally.grade || 'Standard'}</td>
                  <td className="py-2 px-3 text-right font-mono font-bold">
                    {formatDecimal(tally.loaded_quantity)}
                  </td>
                  <td className="py-2 px-3 font-medium text-slate-600">{tally.unit}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className="border-t-2 border-slate-900 font-bold bg-slate-50 text-slate-900">
                <td colSpan={4} className="py-2.5 px-3 text-right">
                  Total Produce Quantity:
                </td>
                <td className="py-2.5 px-3 text-right font-mono text-sm">
                  {formatDecimal(gatePass.total_quantity)}
                </td>
                <td className="py-2.5 px-3">{gatePass.unit}</td>
              </tr>
            </tfoot>
          </table>
        </div>

        {/* Remarks if present */}
        {gatePass.gate_remarks && (
          <div className="p-3 bg-slate-50 border border-slate-200 rounded text-xs">
            <span className="font-semibold text-slate-700 block mb-0.5">Gate Security Observations:</span>
            <span className="text-slate-600 italic">{gatePass.gate_remarks}</span>
          </div>
        )}

        {/* Security Signatures Block */}
        <div className="grid grid-cols-3 gap-6 pt-8 border-t border-slate-300 text-center text-xs">
          <div className="space-y-12">
            <div className="h-10 border-b border-dashed border-slate-400" />
            <span className="font-semibold text-slate-700 block uppercase tracking-wider text-[10px]">
              Warehouse / Staging Supervisor
            </span>
          </div>

          <div className="space-y-12">
            <div className="h-10 border-b border-dashed border-slate-400" />
            <span className="font-semibold text-slate-700 block uppercase tracking-wider text-[10px]">
              Transport Driver Signature
            </span>
          </div>

          <div className="space-y-12">
            <div className="h-10 border-b border-dashed border-slate-400" />
            <span className="font-semibold text-slate-700 block uppercase tracking-wider text-[10px]">
              Security Guard (Exit Stamp & Signature)
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};
