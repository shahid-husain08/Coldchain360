import { CapacityUnit } from '../../types/warehouse';
import { BadgeVariant } from '../common/Badge';

export interface UtilizationTier {
  label: string;
  variant: BadgeVariant;
  colorClass: string;
  barColorClass: string;
}

/**
 * Presentation rules for storage utilization thresholds:
 * - Normal: < 75% (emerald)
 * - High: 75% <= util < 90% (amber)
 * - Near Capacity: 90% <= util <= 100% (orange)
 * - Overcapacity: > 100% (rose)
 */
export const getUtilizationTier = (percentage: number): UtilizationTier => {
  if (percentage > 100) {
    return {
      label: 'Over Capacity',
      variant: 'danger',
      colorClass: 'text-rose-700 bg-rose-50 border-rose-200',
      barColorClass: 'bg-rose-600',
    };
  }
  if (percentage >= 90) {
    return {
      label: 'Near Capacity',
      variant: 'warning',
      colorClass: 'text-orange-700 bg-orange-50 border-orange-200',
      barColorClass: 'bg-orange-500',
    };
  }
  if (percentage >= 75) {
    return {
      label: 'High',
      variant: 'warning',
      colorClass: 'text-amber-700 bg-amber-50 border-amber-200',
      barColorClass: 'bg-amber-500',
    };
  }
  return {
    label: 'Normal',
    variant: 'success',
    colorClass: 'text-emerald-700 bg-emerald-50 border-emerald-200',
    barColorClass: 'bg-emerald-500',
  };
};

export const formatQuantity = (val: string | number | undefined | null): string => {
  if (val === undefined || val === null) return '0';
  const num = typeof val === 'string' ? parseFloat(val) : val;
  if (isNaN(num)) return '0';
  return num.toLocaleString('en-IN', { maximumFractionDigits: 2 });
};

export const formatPercent = (val: string | number | undefined | null): string => {
  if (val === undefined || val === null) return '0%';
  const num = typeof val === 'string' ? parseFloat(val) : val;
  if (isNaN(num)) return '0%';
  return `${num.toFixed(1)}%`;
};

export const getUnitLabel = (unit: CapacityUnit): string => {
  switch (unit) {
    case 'BAGS':
      return 'Bags';
    case 'CRATES':
      return 'Crates';
    case 'KG':
      return 'kg';
    case 'QUINTAL':
      return 'Quintals';
    case 'TONNE':
      return 'Tonnes';
    default:
      return unit;
  }
};

