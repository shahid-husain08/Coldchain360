import React from 'react';
import { Package, Scale, Layers } from 'lucide-react';
import { UnitQuantitySummary } from '../../services/reportingApi';

interface ReportUnitSummariesProps {
  summaries?: UnitQuantitySummary[];
}

export const ReportUnitSummaries: React.FC<ReportUnitSummariesProps> = ({ summaries }) => {
  if (!summaries || summaries.length === 0) {
    return null;
  }

  const getUnitIcon = (unit: string) => {
    switch (unit) {
      case 'BAGS':
        return <Package className="w-4 h-4 text-brand-600" />;
      case 'CRATES':
        return <Layers className="w-4 h-4 text-emerald-600" />;
      case 'KG':
        return <Scale className="w-4 h-4 text-indigo-600" />;
      default:
        return <Package className="w-4 h-4 text-slate-600" />;
    }
  };

  const formatNumber = (val: string | number) => {
    const num = typeof val === 'number' ? val : parseFloat(val);
    if (isNaN(num)) return '0.00';
    return num.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  };

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-4 mb-6">
      {summaries.map((summary) => (
        <div
          key={summary.unit}
          className="bg-white border border-slate-200 rounded-lg p-4 shadow-sm flex items-center justify-between"
        >
          <div>
            <div className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Total in {summary.unit}
            </div>
            <div className="mt-1 text-xl font-bold tracking-tight text-slate-900">
              {formatNumber(summary.total_quantity)}
              <span className="ml-1.5 text-xs font-semibold text-slate-500">{summary.unit}</span>
            </div>
            <div className="mt-0.5 text-xs text-slate-500 font-medium">
              Across {summary.item_count.toLocaleString()} item{summary.item_count === 1 ? '' : 's'}
            </div>
          </div>
          <div className="w-9 h-9 rounded-lg bg-slate-50 border border-slate-100 flex items-center justify-center">
            {getUnitIcon(summary.unit)}
          </div>
        </div>
      ))}
    </div>
  );
};
