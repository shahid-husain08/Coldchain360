import React from 'react';
import { Search, RotateCcw, Calendar, Filter } from 'lucide-react';

interface ReportFilterBarProps {
  fromDate?: string;
  toDate?: string;
  commodity?: string;
  onFromDateChange?: (val: string) => void;
  onToDateChange?: (val: string) => void;
  onCommodityChange?: (val: string) => void;
  onReset: () => void;
  onApply?: () => void;
  showDateFilter?: boolean;
  showCommodityFilter?: boolean;
  commodityPlaceholder?: string;
  children?: React.ReactNode;
}

export const ReportFilterBar: React.FC<ReportFilterBarProps> = ({
  fromDate = '',
  toDate = '',
  commodity = '',
  onFromDateChange,
  onToDateChange,
  onCommodityChange,
  onReset,
  onApply,
  showDateFilter = true,
  showCommodityFilter = true,
  commodityPlaceholder = 'Filter by commodity or keyword...',
  children,
}) => {
  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (onApply) onApply();
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="bg-white border border-slate-200 rounded-lg p-4 shadow-sm mb-6 space-y-3"
    >
      <div className="flex flex-wrap items-center gap-3">
        {/* Date Filter Range */}
        {showDateFilter && (
          <div className="flex items-center space-x-2">
            <div className="flex items-center space-x-1.5 px-2.5 py-1.5 bg-slate-50 border border-slate-200 rounded-lg text-xs">
              <Calendar className="w-3.5 h-3.5 text-slate-400" />
              <label htmlFor="fromDateInput" className="text-slate-500 font-medium">From:</label>
              <input
                id="fromDateInput"
                type="date"
                value={fromDate}
                onChange={(e) => onFromDateChange && onFromDateChange(e.target.value)}
                className="bg-transparent text-slate-800 text-xs focus:outline-none"
              />
            </div>
            <div className="flex items-center space-x-1.5 px-2.5 py-1.5 bg-slate-50 border border-slate-200 rounded-lg text-xs">
              <Calendar className="w-3.5 h-3.5 text-slate-400" />
              <label htmlFor="toDateInput" className="text-slate-500 font-medium">To:</label>
              <input
                id="toDateInput"
                type="date"
                value={toDate}
                onChange={(e) => onToDateChange && onToDateChange(e.target.value)}
                className="bg-transparent text-slate-800 text-xs focus:outline-none"
              />
            </div>
          </div>
        )}

        {/* Commodity / Search Filter */}
        {showCommodityFilter && (
          <div className="relative flex-grow min-w-[200px] max-w-sm">
            <div className="absolute inset-y-0 left-0 pl-2.5 flex items-center pointer-events-none">
              <Search className="w-3.5 h-3.5 text-slate-400" />
            </div>
            <input
              type="text"
              value={commodity}
              onChange={(e) => onCommodityChange && onCommodityChange(e.target.value)}
              placeholder={commodityPlaceholder}
              className="w-full pl-8 pr-3 py-1.5 text-xs bg-slate-50 border border-slate-200 rounded-lg text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-slate-900 focus:bg-white transition-colors"
            />
          </div>
        )}

        {/* Slot for report-specific dropdowns or flags */}
        {children}

        {/* Action Buttons */}
        <div className="flex items-center space-x-2 ml-auto">
          <button
            type="button"
            onClick={onReset}
            className="inline-flex items-center px-2.5 py-1.5 text-xs font-medium rounded-lg text-slate-600 bg-slate-100 hover:bg-slate-200 border border-slate-200 transition-colors"
            title="Clear filters"
          >
            <RotateCcw className="w-3 h-3 mr-1" />
            <span>Reset</span>
          </button>
          {onApply && (
            <button
              type="submit"
              className="inline-flex items-center px-3 py-1.5 text-xs font-semibold rounded-lg text-white bg-slate-900 hover:bg-slate-800 shadow-sm transition-colors"
            >
              <Filter className="w-3 h-3 mr-1 text-brand-400" />
              <span>Apply</span>
            </button>
          )}
        </div>
      </div>
    </form>
  );
};
