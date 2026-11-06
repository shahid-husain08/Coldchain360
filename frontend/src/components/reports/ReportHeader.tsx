import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, Download, RefreshCw } from 'lucide-react';

interface ReportHeaderProps {
  title: string;
  description: string;
  category: string;
  onRefresh: () => void;
  onExportCsv: () => void;
  loading: boolean;
  exporting: boolean;
}

export const ReportHeader: React.FC<ReportHeaderProps> = ({
  title,
  description,
  category,
  onRefresh,
  onExportCsv,
  loading,
  exporting,
}) => {
  return (
    <div className="mb-6">
      <div className="flex items-center space-x-2 text-xs font-medium text-slate-500 mb-2">
        <Link
          to="/reports"
          className="inline-flex items-center hover:text-slate-900 transition-colors"
        >
          <ArrowLeft className="w-3.5 h-3.5 mr-1" />
          <span>Reports Directory</span>
        </Link>
        <span>/</span>
        <span className="text-slate-700 font-semibold">{category}</span>
      </div>

      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900 flex items-center space-x-2">
            <span>{title}</span>
          </h1>
          <p className="mt-1 text-sm text-slate-600 max-w-3xl leading-relaxed">
            {description}
          </p>
        </div>

        <div className="flex items-center space-x-2 shrink-0">
          <button
            type="button"
            onClick={onRefresh}
            disabled={loading || exporting}
            className="inline-flex items-center px-3 py-2 text-xs font-medium rounded-lg text-slate-700 bg-white hover:bg-slate-50 border border-slate-200 shadow-sm transition-colors disabled:opacity-50"
            title="Refresh Report Data"
          >
            <RefreshCw className={`w-3.5 h-3.5 mr-1.5 ${loading ? 'animate-spin text-brand-600' : 'text-slate-500'}`} />
            <span>{loading ? 'Refreshing...' : 'Refresh'}</span>
          </button>

          <button
            type="button"
            onClick={onExportCsv}
            disabled={loading || exporting}
            className="inline-flex items-center px-3 py-2 text-xs font-semibold rounded-lg text-white bg-slate-900 hover:bg-slate-800 shadow-sm transition-colors disabled:opacity-50"
            title="Export CSV Statement"
          >
            {exporting ? (
              <>
                <RefreshCw className="w-3.5 h-3.5 mr-1.5 animate-spin text-brand-400" />
                <span>Streaming CSV...</span>
              </>
            ) : (
              <>
                <Download className="w-3.5 h-3.5 mr-1.5 text-brand-400" />
                <span>Export CSV</span>
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
};
