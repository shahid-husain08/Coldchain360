import React, { useState } from 'react';
import { Boxes, Layers, ArrowLeftRight, ClipboardCheck } from 'lucide-react';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { InventoryOverviewCards } from '../../components/inventory/InventoryOverviewCards';
import { BatchInventoryTable } from '../../components/inventory/BatchInventoryTable';
import { WarehouseSlotExplorer } from '../../components/inventory/WarehouseSlotExplorer';
import { StockMovementTable } from '../../components/inventory/StockMovementTable';
import { StockTransferModal } from '../../components/inventory/StockTransferModal';
import { StockCountAuditTable } from '../../components/inventory/StockCountAuditTable';
import { StockCountModal } from '../../components/inventory/StockCountModal';
import { useInventorySummary } from '../../hooks/useInventory';
import { useAuth } from '../../context/AuthContext';

export const InventoryPage: React.FC = () => {
  const { user } = useAuth();
  const [activeTab, setActiveTab] = useState<'batches' | 'slots' | 'counts' | 'movements'>('batches');

  // Inter-slot stock transfer modal state
  const [isTransferModalOpen, setIsTransferModalOpen] = useState(false);
  const [transferDefaults, setTransferDefaults] = useState<{
    warehouseId?: string;
    slotId?: string;
    batchId?: string;
  }>({});

  // Cycle count audit modal state
  const [isCountModalOpen, setIsCountModalOpen] = useState(false);
  const [countDefaults, setCountDefaults] = useState<{
    warehouseId?: string;
    slotId?: string;
    batchId?: string;
  }>({});

  const { data: summary, isLoading: loadingSummary } = useInventorySummary();

  // Role authorization for operational inventory actions: internal staff roles only
  const canOperate =
    user?.role === 'OWNER' || user?.role === 'WAREHOUSE_MANAGER' || user?.role === 'STAFF';

  const handleInitiateTransfer = (params: {
    warehouseId?: string;
    slotId?: string;
    batchId?: string;
  }) => {
    setTransferDefaults(params);
    setIsTransferModalOpen(true);
  };

  const handleInitiateCount = (params?: {
    warehouseId?: string;
    slotId?: string;
    batchId?: string;
  }) => {
    setCountDefaults(params || {});
    setIsCountModalOpen(true);
  };

  return (
    <div className="space-y-6">
      {/* Top Header */}
      <PageHeader
        title="Physical Inventory & Slots Explorer"
        subtitle="Real-time produce lot balances, storage slot capacity accounting, cycle count reconciliation, and immutable movement ledger."
        breadcrumbs={[{ label: 'Operations' }, { label: 'Inventory' }]}
        actionSlot={
          canOperate ? (
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                leftIcon={<ClipboardCheck className="h-4 w-4 text-slate-600" />}
                onClick={() => handleInitiateCount()}
              >
                Physical Count
              </Button>
              <Button
                variant="primary"
                size="sm"
                leftIcon={<ArrowLeftRight className="h-4 w-4 text-emerald-400" />}
                onClick={() => {
                  setTransferDefaults({});
                  setIsTransferModalOpen(true);
                }}
              >
                Transfer Stock
              </Button>
            </div>
          ) : undefined
        }
      />

      {/* Overview KPI Cards */}
      <InventoryOverviewCards summary={summary} isLoading={loadingSummary} />

      {/* Tab Navigation */}
      <div className="flex border-b border-slate-200">
        <button
          type="button"
          onClick={() => setActiveTab('batches')}
          className={`flex items-center gap-2 py-3 px-4 border-b-2 font-medium text-xs transition-colors ${
            activeTab === 'batches'
              ? 'border-emerald-600 text-emerald-800 font-semibold'
              : 'border-transparent text-slate-500 hover:text-slate-700 hover:border-slate-300'
          }`}
        >
          <Boxes className="h-4 w-4" />
          <span>Produce Batches</span>
          {summary && (
            <span className="ml-1.5 px-2 py-0.5 rounded-full text-[10px] bg-slate-100 text-slate-600 font-mono">
              {summary.total_batches}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('slots')}
          className={`flex items-center gap-2 py-3 px-4 border-b-2 font-medium text-xs transition-colors ${
            activeTab === 'slots'
              ? 'border-emerald-600 text-emerald-800 font-semibold'
              : 'border-transparent text-slate-500 hover:text-slate-700 hover:border-slate-300'
          }`}
        >
          <Layers className="h-4 w-4" />
          <span>Slot Occupancy Explorer</span>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('counts')}
          className={`flex items-center gap-2 py-3 px-4 border-b-2 font-medium text-xs transition-colors ${
            activeTab === 'counts'
              ? 'border-emerald-600 text-emerald-800 font-semibold'
              : 'border-transparent text-slate-500 hover:text-slate-700 hover:border-slate-300'
          }`}
        >
          <ClipboardCheck className="h-4 w-4" />
          <span>Cycle Counts & Audits</span>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab('movements')}
          className={`flex items-center gap-2 py-3 px-4 border-b-2 font-medium text-xs transition-colors ${
            activeTab === 'movements'
              ? 'border-emerald-600 text-emerald-800 font-semibold'
              : 'border-transparent text-slate-500 hover:text-slate-700 hover:border-slate-300'
          }`}
        >
          <ArrowLeftRight className="h-4 w-4" />
          <span>Stock Movement Ledger</span>
        </button>
      </div>

      {/* Tab Content */}
      <div className="mt-4">
        {activeTab === 'batches' && (
          <BatchInventoryTable
            onInitiateTransfer={canOperate ? handleInitiateTransfer : undefined}
          />
        )}
        {activeTab === 'slots' && (
          <WarehouseSlotExplorer
            onInitiateTransfer={canOperate ? handleInitiateTransfer : undefined}
          />
        )}
        {activeTab === 'counts' && (
          <StockCountAuditTable
            onInitiateCount={canOperate ? () => handleInitiateCount() : undefined}
          />
        )}
        {activeTab === 'movements' && <StockMovementTable />}
      </div>

      {/* Stock Transfer Modal Wizard */}
      <StockTransferModal
        isOpen={isTransferModalOpen}
        onClose={() => setIsTransferModalOpen(false)}
        initialWarehouseId={transferDefaults.warehouseId}
        initialSourceSlotId={transferDefaults.slotId}
        initialBatchId={transferDefaults.batchId}
        onSuccessTransfer={() => {
          // Switch to movements tab so the operator immediately sees the newly logged transfer
          setActiveTab('movements');
        }}
      />

      {/* Physical Stock Count Modal */}
      <StockCountModal
        isOpen={isCountModalOpen}
        onClose={() => setIsCountModalOpen(false)}
        initialWarehouseId={countDefaults.warehouseId}
        initialStorageSlotId={countDefaults.slotId}
        initialBatchId={countDefaults.batchId}
        onSuccessCount={() => {
          // Switch to counts tab so the operator immediately sees the newly recorded count
          setActiveTab('counts');
        }}
      />
    </div>
  );
};
export default InventoryPage;
