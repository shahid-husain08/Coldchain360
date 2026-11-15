import React from 'react';
import { Construction } from 'lucide-react';
import { PageHeader, BreadcrumbItem } from './PageHeader';
import { Badge } from './Badge';

export interface ModulePlaceholderProps {
  title: string;
  modulePhase: string;
  description: string;
  breadcrumbs?: BreadcrumbItem[];
  features?: string[];
}

export const ModulePlaceholder: React.FC<ModulePlaceholderProps> = ({
  title,
  modulePhase,
  description,
  breadcrumbs,
  features = [],
}) => {
  return (
    <div>
      <PageHeader
        title={title}
        subtitle={description}
        breadcrumbs={breadcrumbs}
        badge={
          <Badge variant="accent" size="sm">
            Scheduled for {modulePhase}
          </Badge>
        }
      />

      <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 sm:p-12 text-center shadow-sm">
        <div className="inline-flex h-14 w-14 items-center justify-center rounded-2xl bg-amber-50 text-amber-600 mb-4 border border-amber-200">
          <Construction className="h-7 w-7" />
        </div>
        <h3 className="text-base font-semibold text-slate-900">{title} Module</h3>
        <p className="mt-1 text-xs sm:text-sm text-slate-500 max-w-lg mx-auto leading-relaxed">
          The backend API endpoints for this domain are fully implemented and verified in the FastAPI service. The user interface will be implemented in <span className="font-semibold text-slate-800">{modulePhase}</span>.
        </p>

        {features.length > 0 && (
          <div className="mt-6 max-w-md mx-auto text-left bg-slate-50 rounded-xl p-4 border border-slate-100">
            <h4 className="text-xs font-semibold text-slate-700 uppercase tracking-wider mb-2">
              Features in this module:
            </h4>
            <ul className="space-y-1.5 text-xs text-slate-600">
              {features.map((feat, idx) => (
                <li key={idx} className="flex items-center gap-2">
                  <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                  <span>{feat}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  );
};

