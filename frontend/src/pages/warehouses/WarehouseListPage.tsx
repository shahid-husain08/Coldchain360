import React, { useState, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { useWarehouses } from '../../hooks/useWarehouses';
import { Warehouse } from '../../types/warehouse';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { Input } from '../../components/common/Input';
import { Select } from '../../components/common/Select';
import { Badge } from '../../components/common/Badge';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { EmptyState } from '../../components/common/EmptyState';
import { WarehouseFormModal } from '../../components/warehouses/WarehouseFormModal';

export const WarehouseListPage: React.FC = () => {
  const navigate = useNavigate();
  const { role } = useAuth();
  const canManage = role === 'OWNER' || role === 'WAREHOUSE_MANAGER';

  const [search, setSearch] = useState('');
  const [activeFilter, setActiveFilter] = useState<'all' | 'active' | 'inactive'>('all');
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingWarehouse, setEditingWarehouse] = useState<Warehouse | null>(null);

  // Fetch warehouses
  const { data: warehouses, isLoading, error } = useWarehouses(
    activeFilter === 'all' ? undefined : activeFilter === 'active'
  );

  // Filter client-side by search query
  const filteredWarehouses = useMemo(() => {
    if (!warehouses) return [];
    if (!search.trim()) return warehouses;
    const q = search.toLowerCase();
    return warehouses.filter(
      (w) =>
        w.name.toLowerCase().includes(q) ||
        w.code.toLowerCase().includes(q) ||
        (w.address && w.address.toLowerCase().includes(q))
    );
  }, [warehouses, search]);

  const handleOpenCreate = () => {
    setEditingWarehouse(null);
    setIsModalOpen(true);
  };

  const handleOpenEdit = (w: Warehouse, e: React.MouseEvent) => {
    e.stopPropagation();
    setEditingWarehouse(w);
    setIsModalOpen(true);
  };

  const handleCloseModal = () => {
    setIsModalOpen(false);
    setEditingWarehouse(null);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Warehouse Topology"
        subtitle="Manage multi-facility cold storage structures, chambers, floors, and storage slots"
        actionSlot={
          canManage ? (
            <Button onClick={handleOpenCreate} leftIcon={<span>+</span>}>
              New Warehouse
            </Button>
          ) : undefined
        }
      />

      {/* Filter and Search Bar */}
      <div className="bg-white p-4 rounded-lg shadow-sm border border-gray-200 flex flex-col sm:flex-row gap-4 items-center justify-between">
        <div className="w-full sm:w-80">
          <Input
            placeholder="Search by code, name, or location..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        <div className="flex items-center space-x-3 w-full sm:w-auto">
          <Select
            label=""
            value={activeFilter}
            onChange={(e) => setActiveFilter(e.target.value as 'all' | 'active' | 'inactive')}
            options={[
              { value: 'all', label: 'All Statuses' },
              { value: 'active', label: 'Active Facilities Only' },
              { value: 'inactive', label: 'Inactive Only' },
            ]}
          />
        </div>
      </div>

      {/* Content State Handling */}
      {isLoading ? (
        <div className="py-16">
          <LoadingSpinner size="lg" message="Loading warehouse facilities..." />
        </div>
      ) : error ? (
        <ErrorAlert
          title="Failed to load warehouses"
          message={error instanceof Error ? error.message : 'Could not retrieve warehouse records.'}
        />
      ) : filteredWarehouses.length === 0 ? (
        <EmptyState
          title={search ? 'No matching facilities found' : 'No warehouses registered yet'}
          description={
            search
              ? `No warehouses match the query "${search}". Try adjusting your filters.`
              : 'Add your primary cold storage facility to start configuring chambers, floors, and storage slots.'
          }
          actionLabel={canManage && !search ? 'Register First Warehouse' : undefined}
          onAction={canManage && !search ? handleOpenCreate : undefined}
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {filteredWarehouses.map((w) => (
            <div
              key={w.id}
              onClick={() => navigate(`/warehouses/${w.id}`)}
              className="bg-white rounded-lg border border-gray-200 shadow-sm hover:shadow-md hover:border-blue-300 transition-all cursor-pointer p-5 flex flex-col justify-between"
            >
              <div>
                <div className="flex items-start justify-between mb-3">
                  <div>
                    <span className="font-mono text-xs font-bold text-blue-700 bg-blue-50 px-2 py-0.5 rounded border border-blue-200">
                      {w.code}
                    </span>
                    <h3 className="text-lg font-bold text-gray-900 mt-1">{w.name}</h3>
                  </div>
                  <Badge variant={w.is_active ? 'success' : 'neutral'}>
                    {w.is_active ? 'Active' : 'Inactive'}
                  </Badge>
                </div>

                <p className="text-sm text-gray-500 mb-4 line-clamp-2">
                  {w.address || 'No physical address configured.'}
                </p>

                <div className="bg-gray-50 rounded-md p-3 border border-gray-100 flex items-center justify-between text-sm">
                  <span className="text-gray-500 font-medium">Registered:</span>
                  <span className="text-gray-700 text-xs font-semibold">
                    {new Date(w.created_at).toLocaleDateString()}
                  </span>
                </div>
              </div>

              <div className="mt-5 pt-3 border-t border-gray-100 flex items-center justify-between">
                <span className="text-xs text-blue-600 font-medium group-hover:underline">
                  View Chamber Topology →
                </span>
                {canManage && (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={(e) => handleOpenEdit(w, e)}
                  >
                    Edit
                  </Button>
                )}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Warehouse Create / Edit Modal */}
      <WarehouseFormModal
        isOpen={isModalOpen}
        onClose={handleCloseModal}
        warehouse={editingWarehouse}
      />
    </div>
  );
};
