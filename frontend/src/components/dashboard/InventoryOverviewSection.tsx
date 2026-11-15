import React from 'react';
import { useNavigate } from 'react-router-dom';
import { Package, AlertOctagon, ShieldAlert, ArrowRight } from 'lucide-react';
import { UnitQuantityBreakdown } from '../../types/dashboard';
import { Button } from '../common/Button';
import { formatQuantity, getUnitLabel } from './dashboardUtils';

interface InventoryOverviewSectionProps {
  physicalStock: UnitQuantityBreakdown[];
  quarantinedBatchesCount: number;
  damagedBatchesCount: number;
}

export const InventoryOverviewSection: React.FC<InventoryOverviewSectionProps> = ({
  physicalStock,
  quarantinedBatchesCount,
  damagedBatchesCount,
}) => {
  const navigate = useNavigate();

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-5 shadow-sm space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-slate-100 gap-2">
        <div className="flex items-center gap-2">
          <Package className="w-5 h-5 text-indigo-600" />
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Physical Inventory & Produce Batches
            </h2>
            <p className="text-xs text-slate-500">Live physical stock accounting across cold rooms</p>
          </div>
        </div>
        <Button
          variant="secondary"
          size="sm"
          className="text-xs"
          rightIcon={<ArrowRight className="w-3.5 h-3.5" />}
          onClick={() => navigate('/inventory')}
        >
          View Inventory
        </Button>
      </div>

      {/* Physical Stock by Unit */}
      <div>
        <h3 className="text-xs font-semibold text-slate-700 uppercase tracking-wider mb-2">
          Physical Stock by Unit
        </h3>
        {physicalStock.length === 0 ? (
          <p className="text-xs text-slate-400 italic">No physical stock batches currently in storage</p>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
            {physicalStock.map((stock) => (
              <div
                key={stock.unit}
                data-testid={`stock-unit-${stock.unit.toLowerCase()}`}
                className="p-3 rounded-lg bg-slate-50 border border-slate-200"
              >
                <div className="flex items-center justify-between text-xs text-slate-500">
                  <span>{getUnitLabel(stock.unit)}</span>
                  <span className="font-mono text-[10px] bg-slate-200/70 px-1 rounded">
                    {stock.unit}
                  </span>
                </div>
                <div className="text-lg font-bold text-slate-900 mt-1">
                  {formatQuantity(stock.quantity)}
                </div>
                {stock.batch_count !== null && stock.batch_count !== undefined && (
                  <div className="text-[11px] text-slate-500 mt-1">
                    {stock.batch_count} {stock.batch_count === 1 ? 'batch' : 'batches'}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Quality Containment Status */}
      <div className="pt-3 border-t border-slate-100">
        <h3 className="text-xs font-semibold text-slate-700 uppercase tracking-wider mb-2">
          Quality Isolation & Containment
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div
            data-testid="quarantined-batches-card"
            className={`p-3 rounded-lg border flex items-center justify-between ${
              quarantinedBatchesCount > 0
                ? 'bg-amber-50 border-amber-200 text-amber-900'
                : 'bg-slate-50 border-slate-200 text-slate-700'
            }`}
          >
            <div className="flex items-center gap-2.5">
              <ShieldAlert
                className={`w-5 h-5 ${quarantinedBatchesCount > 0 ? 'text-amber-600' : 'text-slate-400'}`}
              />
              <div>
                <span className="text-xs font-medium block">Quarantined Batches</span>
                <span className="text-[11px] text-slate-500">Produce lots held for inspection</span>
              </div>
            </div>
            <span
              className={`text-lg font-bold ${
                quarantinedBatchesCount > 0 ? 'text-amber-700' : 'text-slate-600'
              }`}
            >
              {quarantinedBatchesCount}
            </span>
          </div>

          <div
            data-testid="damaged-batches-card"
            className={`p-3 rounded-lg border flex items-center justify-between ${
              damagedBatchesCount > 0
                ? 'bg-rose-50 border-rose-200 text-rose-900'
                : 'bg-slate-50 border-slate-200 text-slate-700'
            }`}
          >
            <div className="flex items-center gap-2.5">
              <AlertOctagon
                className={`w-5 h-5 ${damagedBatchesCount > 0 ? 'text-rose-600' : 'text-slate-400'}`}
              />
              <div>
                <span className="text-xs font-medium block">Damaged Batches</span>
                <span className="text-[11px] text-slate-500">Non-conforming spoiled stock</span>
              </div>
            </div>
            <span
              className={`text-lg font-bold ${
                damagedBatchesCount > 0 ? 'text-rose-700' : 'text-slate-600'
              }`}
            >
              {damagedBatchesCount}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
};

