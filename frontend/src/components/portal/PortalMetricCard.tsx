import React from 'react';
import { LucideIcon } from 'lucide-react';

interface PortalMetricCardProps {
  label: string;
  value: string | number;
  subtext?: string;
  icon: LucideIcon;
  badge?: string;
  variant?: 'default' | 'emerald' | 'amber' | 'blue' | 'purple';
}

const variantStyles = {
  default: {
    bg: 'bg-white',
    iconBg: 'bg-slate-100 text-slate-700',
    border: 'border-slate-200/80',
  },
  emerald: {
    bg: 'bg-white',
    iconBg: 'bg-emerald-100 text-emerald-800',
    border: 'border-emerald-200/60',
  },
  amber: {
    bg: 'bg-white',
    iconBg: 'bg-amber-100 text-amber-800',
    border: 'border-amber-200/60',
  },
  blue: {
    bg: 'bg-white',
    iconBg: 'bg-blue-100 text-blue-800',
    border: 'border-blue-200/60',
  },
  purple: {
    bg: 'bg-white',
    iconBg: 'bg-purple-100 text-purple-800',
    border: 'border-purple-200/60',
  },
};

export const PortalMetricCard: React.FC<PortalMetricCardProps> = ({
  label,
  value,
  subtext,
  icon: Icon,
  badge,
  variant = 'default',
}) => {
  const styles = variantStyles[variant];

  return (
    <div className={`p-4 rounded-2xl border ${styles.border} ${styles.bg} shadow-sm flex flex-col justify-between`}>
      <div className="flex items-start justify-between">
        <div>
          <p className="text-xs font-medium text-slate-500 uppercase tracking-wider">{label}</p>
          <p className="text-2xl font-bold text-slate-900 mt-1 tracking-tight">{value}</p>
        </div>
        <div className={`h-10 w-10 rounded-xl flex items-center justify-center shrink-0 ${styles.iconBg}`}>
          <Icon className="h-5 w-5" />
        </div>
      </div>
      {(subtext || badge) && (
        <div className="mt-3 flex items-center justify-between text-xs text-slate-500 pt-2 border-t border-slate-100">
          <span>{subtext}</span>
          {badge && (
            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-100 text-slate-700">
              {badge}
            </span>
          )}
        </div>
      )}
    </div>
  );
};

