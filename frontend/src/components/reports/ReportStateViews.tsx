import React from 'react';
import { AlertCircle, Lock, RefreshCw, SearchX } from 'lucide-react';

export const LoadingSkeleton: React.FC<{ columnsCount?: number; rowsCount?: number }> = ({
  columnsCount = 8,
  rowsCount = 6,
}) => {
  return (
    <div className="animate-pulse p-4 space-y-4">
      {Array.from({ length: rowsCount }).map((_, rIdx) => (
        <div key={rIdx} className="flex space-x-4">
          {Array.from({ length: columnsCount }).map((_, cIdx) => (
            <div
              key={cIdx}
              className="h-4 bg-slate-200 rounded"
              style={{ width: `${Math.max(40, 100 - cIdx * 8)}%` }}
            />
          ))}
        </div>
      ))}
    </div>
  );
};

export const EmptyState: React.FC<{ message?: string; onResetFilters?: () => void }> = ({
  message = 'No records found matching your active filter criteria.',
  onResetFilters,
}) => {
  return (
    <div className="py-16 px-4 text-center">
      <div className="w-12 h-12 rounded-full bg-slate-100 flex items-center justify-center mx-auto mb-3 text-slate-400">
        <SearchX className="w-6 h-6" />
      </div>
      <h3 className="text-sm font-semibold text-slate-800">No Records Found</h3>
      <p className="mt-1 text-xs text-slate-500 max-w-sm mx-auto">{message}</p>
      {onResetFilters && (
        <button
          type="button"
          onClick={onResetFilters}
          className="mt-4 inline-flex items-center px-3 py-1.5 text-xs font-medium rounded-lg text-slate-700 bg-white border border-slate-200 hover:bg-slate-50 shadow-sm transition-colors"
        >
          Reset All Filters
        </button>
      )}
    </div>
  );
};

export const ErrorState: React.FC<{ error: string; onRetry?: () => void }> = ({
  error,
  onRetry,
}) => {
  return (
    <div className="p-6 m-4 bg-rose-50 border border-rose-200 rounded-lg text-center">
      <div className="w-10 h-10 rounded-full bg-rose-100 flex items-center justify-center mx-auto mb-3 text-rose-600">
        <AlertCircle className="w-5 h-5" />
      </div>
      <h3 className="text-sm font-semibold text-rose-900">Failed to Load Report</h3>
      <p className="mt-1 text-xs text-rose-700 max-w-md mx-auto">{error}</p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-4 inline-flex items-center px-3 py-1.5 text-xs font-medium rounded-lg text-rose-800 bg-rose-100 hover:bg-rose-200 transition-colors"
        >
          <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
          Retry Request
        </button>
      )}
    </div>
  );
};

export const ForbiddenState: React.FC<{ reportTitle?: string; message?: string }> = ({
  reportTitle = 'Operational Report',
  message,
}) => {
  return (
    <div className="p-8 my-8 max-w-2xl mx-auto bg-amber-50/60 border border-amber-200 rounded-xl text-center">
      <div className="w-12 h-12 rounded-full bg-amber-100 flex items-center justify-center mx-auto mb-3 text-amber-700">
        <Lock className="w-6 h-6" />
      </div>
      <span className="inline-block px-2.5 py-0.5 rounded text-xs font-semibold bg-amber-100 text-amber-800 border border-amber-200 mb-2">
        HTTP 403 Forbidden
      </span>
      <h2 className="text-lg font-bold text-slate-900">{reportTitle} is Restricted</h2>
      <p className="mt-2 text-xs text-slate-600 leading-relaxed">
        {message ||
          'This report contains operational facility capacity or immutable compliance ledger movements accessible strictly to internal warehouse staff (Owner, Warehouse Manager, Staff).'}
      </p>
      <div className="mt-4 p-3 bg-white/80 border border-amber-200 rounded text-xs text-left text-slate-700 space-y-1">
        <div className="font-semibold text-amber-900">Why am I seeing this?</div>
        <div>
          Your account is registered as a <span className="font-semibold text-slate-900">Customer</span>.
          ColdChain360 multi-tenant sandboxing prevents customer visibility into operational facility topology,
          other tenants&apos; occupancy, and administrative audit trails.
        </div>
      </div>
    </div>
  );
};
