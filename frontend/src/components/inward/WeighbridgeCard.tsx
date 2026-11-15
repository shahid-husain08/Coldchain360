import React from 'react';
import { Scale, FileText } from 'lucide-react';
import { formatDecimal } from '../../utils/decimal';

interface WeighbridgeCardProps {
  grossWeight: string | number;
  tareWeight: string | number;
  netWeight: string | number;
  weightUnit?: string;
  slipNumber?: string | null;
  className?: string;
}

export const WeighbridgeCard: React.FC<WeighbridgeCardProps> = ({
  grossWeight,
  tareWeight,
  netWeight,
  weightUnit = 'KG',
  slipNumber,
  className = '',
}) => {
  return (
    <div className={`bg-white rounded-lg border border-slate-200 shadow-sm overflow-hidden ${className}`}>
      {/* Header */}
      <div className="p-4 border-b border-slate-100 bg-slate-50 flex items-center justify-between">
        <div className="flex items-center gap-2 text-slate-800 font-semibold text-xs uppercase tracking-wider">
          <Scale className="h-4 w-4 text-indigo-600" />
          <span>Dock Weighbridge Scale Figures</span>
        </div>
        {slipNumber && (
          <div className="flex items-center gap-1.5 text-xs text-slate-600 bg-white px-2.5 py-1 rounded border border-slate-200 shadow-2xs font-mono">
            <FileText className="h-3.5 w-3.5 text-slate-400" />
            <span>Slip: {slipNumber}</span>
          </div>
        )}
      </div>

      {/* Figures Grid */}
      <div className="p-4 grid grid-cols-1 sm:grid-cols-3 gap-4 text-center">
        <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
          <span className="text-[11px] font-medium text-slate-500 uppercase tracking-wider block mb-1">
            Gross Weight (Entry)
          </span>
          <span className="text-base font-bold text-slate-900 font-mono">
            {formatDecimal(grossWeight)} <span className="text-xs text-slate-500 font-sans">{weightUnit}</span>
          </span>
        </div>

        <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
          <span className="text-[11px] font-medium text-slate-500 uppercase tracking-wider block mb-1">
            Tare Weight (Exit)
          </span>
          <span className="text-base font-bold text-slate-700 font-mono">
            {formatDecimal(tareWeight)} <span className="text-xs text-slate-500 font-sans">{weightUnit}</span>
          </span>
        </div>

        <div className="p-3 rounded-lg bg-indigo-50 border border-indigo-200">
          <span className="text-[11px] font-semibold text-indigo-900 uppercase tracking-wider block mb-1">
            Net Weight (Produce)
          </span>
          <span className="text-base font-bold text-indigo-700 font-mono">
            {formatDecimal(netWeight)} <span className="text-xs text-indigo-600 font-sans">{weightUnit}</span>
          </span>
        </div>
      </div>

      {/* Safety Notice */}
      <div className="px-4 py-2.5 bg-slate-50/50 border-t border-slate-100 text-[11px] text-slate-500">
        Weighbridge readings measure total truck scale tonnage and are kept separate from produce container counts.
      </div>
    </div>
  );
};

