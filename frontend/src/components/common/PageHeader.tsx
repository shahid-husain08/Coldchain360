import React from 'react';
import { ChevronRight } from 'lucide-react';
import { Link } from 'react-router-dom';

export interface BreadcrumbItem {
  label: string;
  href?: string;
}

export interface PageHeaderProps {
  title: string;
  subtitle?: string;
  breadcrumbs?: BreadcrumbItem[];
  badge?: React.ReactNode;
  actionSlot?: React.ReactNode;
}

export const PageHeader: React.FC<PageHeaderProps> = ({
  title,
  subtitle,
  breadcrumbs,
  badge,
  actionSlot,
}) => {
  return (
    <div className="mb-6">
      {breadcrumbs && breadcrumbs.length > 0 && (
        <nav aria-label="Breadcrumb" className="mb-2">
          <ol className="flex items-center space-x-1.5 text-xs text-slate-500">
            {breadcrumbs.map((item, idx) => (
              <li key={idx} className="flex items-center">
                {idx > 0 && <ChevronRight className="h-3.5 w-3.5 text-slate-400 mx-1 shrink-0" />}
                {item.href ? (
                  <Link
                    to={item.href}
                    className="hover:text-slate-900 transition-colors font-medium text-slate-500"
                  >
                    {item.label}
                  </Link>
                ) : (
                  <span className="text-slate-800 font-semibold">{item.label}</span>
                )}
              </li>
            ))}
          </ol>
        </nav>
      )}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900">{title}</h1>
            {badge && <div>{badge}</div>}
          </div>
          {subtitle && <p className="mt-1 text-xs sm:text-sm text-slate-500">{subtitle}</p>}
        </div>
        {actionSlot && <div className="flex items-center gap-2.5 shrink-0">{actionSlot}</div>}
      </div>
    </div>
  );
};

