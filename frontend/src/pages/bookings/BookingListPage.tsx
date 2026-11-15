import React, { useState, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { Plus, Search, ChevronLeft, ChevronRight, X } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useBookings } from '../../hooks/useBookings';
import { useCustomers } from '../../hooks/useCustomers';
import { useWarehouses } from '../../hooks/useWarehouses';
import { BookingStatus } from '../../types/booking';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { Input } from '../../components/common/Input';
import { Select } from '../../components/common/Select';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { EmptyState } from '../../components/common/EmptyState';
import { BookingStatusBadge } from '../../components/bookings/BookingStatusBadge';
import { BookingFormModal } from '../../components/bookings/BookingFormModal';
import { formatDecimal } from '../../utils/decimal';

export const BookingListPage: React.FC = () => {
  const navigate = useNavigate();
  const { role } = useAuth();
  const canManage = role === 'OWNER' || role === 'WAREHOUSE_MANAGER';

  // Filters State
  const [searchTerm, setSearchTerm] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<BookingStatus | 'ALL'>('ALL');
  const [customerFilter, setCustomerFilter] = useState('');
  const [warehouseFilter, setWarehouseFilter] = useState('');
  const [arrivalDateFrom, setArrivalDateFrom] = useState('');
  const [arrivalDateTo, setArrivalDateTo] = useState('');

  // Pagination State
  const [page, setPage] = useState(1);
  const pageSize = 15;

  // Modal State
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);

  // Debounce search
  React.useEffect(() => {
    const handler = setTimeout(() => {
      setDebouncedSearch(searchTerm);
      setPage(1);
    }, 300);
    return () => clearTimeout(handler);
  }, [searchTerm]);

  // Query Bookings with Backend Filters & Pagination
  const queryParams = useMemo(() => {
    return {
      limit: pageSize,
      offset: (page - 1) * pageSize,
      status: statusFilter !== 'ALL' ? statusFilter : undefined,
      customer_id: customerFilter || undefined,
      warehouse_id: warehouseFilter || undefined,
      booking_number: debouncedSearch ? debouncedSearch : undefined,
      commodity: debouncedSearch ? debouncedSearch : undefined,
      arrival_date_from: arrivalDateFrom || undefined,
      arrival_date_to: arrivalDateTo || undefined,
    };
  }, [page, pageSize, statusFilter, customerFilter, warehouseFilter, debouncedSearch, arrivalDateFrom, arrivalDateTo]);

  const { data: bookingsResponse, isLoading, isError, error, refetch } = useBookings(queryParams);

  // Auxiliary data for customer/warehouse name lookup
  const { data: customerListResponse } = useCustomers({ limit: 100 });
  const { data: warehouses } = useWarehouses();

  const customerMap = useMemo(() => {
    const map = new Map<string, string>();
    customerListResponse?.items.forEach((c) => map.set(c.id, c.name));
    return map;
  }, [customerListResponse]);

  const warehouseMap = useMemo(() => {
    const map = new Map<string, string>();
    warehouses?.forEach((w) => map.set(w.id, w.name));
    return map;
  }, [warehouses]);

  // Filter options
  const customerOptions = useMemo(() => {
    return [
      { value: '', label: 'All Customers' },
      ...(customerListResponse?.items || []).map((c) => ({
        value: c.id,
        label: c.name,
      })),
    ];
  }, [customerListResponse]);

  const warehouseOptions = useMemo(() => {
    return [
      { value: '', label: 'All Warehouses' },
      ...(warehouses || []).map((w) => ({
        value: w.id,
        label: w.name,
      })),
    ];
  }, [warehouses]);

  const statusTabOptions: { label: string; value: BookingStatus | 'ALL' }[] = [
    { label: 'All Bookings', value: 'ALL' },
    { label: 'Pending', value: 'PENDING' },
    { label: 'Confirmed', value: 'CONFIRMED' },
    { label: 'Partially Received', value: 'PARTIALLY_RECEIVED' },
    { label: 'Completed', value: 'COMPLETED' },
    { label: 'Cancelled', value: 'CANCELLED' },
    { label: 'Expired', value: 'EXPIRED' },
  ];

  const clearFilters = () => {
    setSearchTerm('');
    setDebouncedSearch('');
    setStatusFilter('ALL');
    setCustomerFilter('');
    setWarehouseFilter('');
    setArrivalDateFrom('');
    setArrivalDateTo('');
    setPage(1);
  };

  const hasActiveFilters =
    Boolean(searchTerm) ||
    statusFilter !== 'ALL' ||
    Boolean(customerFilter) ||
    Boolean(warehouseFilter) ||
    Boolean(arrivalDateFrom) ||
    Boolean(arrivalDateTo);

  const totalItems = bookingsResponse?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));

  return (
    <div className="space-y-6">
      <PageHeader
        title="Storage Space Bookings"
        subtitle="Advance reservation of storage slots. Physical inventory is created exclusively upon inward goods receipt approval."
        actionSlot={
          canManage && (
            <Button onClick={() => setIsCreateModalOpen(true)}>
              <Plus className="h-4 w-4 mr-2" />
              New Booking
            </Button>
          )
        }
      />

      {/* Status Tabs Navigation */}
      <div className="flex border-b border-slate-200 overflow-x-auto gap-2 pb-1">
        {statusTabOptions.map((tab) => {
          const isActive = statusFilter === tab.value;
          return (
            <button
              key={tab.value}
              onClick={() => {
                setStatusFilter(tab.value);
                setPage(1);
              }}
              className={`px-3 py-1.5 text-xs font-medium rounded-t-md whitespace-nowrap transition-colors ${
                isActive
                  ? 'bg-white text-indigo-700 border-t-2 border-indigo-600 font-semibold shadow-sm'
                  : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Filter & Search Bar */}
      <div className="bg-white p-4 rounded-lg border border-slate-200 shadow-sm space-y-3">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <div className="relative">
            <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              placeholder="Search reference # or commodity..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-full text-xs pl-9 pr-3 py-2 rounded-lg border border-slate-300 focus:outline-none focus:ring-2 focus:ring-indigo-500"
            />
          </div>

          <Select
            label=""
            options={customerOptions}
            value={customerFilter}
            onChange={(e) => {
              setCustomerFilter(e.target.value);
              setPage(1);
            }}
          />

          <Select
            label=""
            options={warehouseOptions}
            value={warehouseFilter}
            onChange={(e) => {
              setWarehouseFilter(e.target.value);
              setPage(1);
            }}
          />

          <div className="flex gap-2 items-center">
            <Input
              type="date"
              placeholder="Arrival From"
              value={arrivalDateFrom}
              onChange={(e) => {
                setArrivalDateFrom(e.target.value);
                setPage(1);
              }}
            />
            <Input
              type="date"
              placeholder="Arrival To"
              value={arrivalDateTo}
              onChange={(e) => {
                setArrivalDateTo(e.target.value);
                setPage(1);
              }}
            />
          </div>
        </div>

        {hasActiveFilters && (
          <div className="flex justify-between items-center text-xs text-slate-600 pt-2 border-t border-slate-100">
            <span>Filtering active</span>
            <button
              onClick={clearFilters}
              className="flex items-center text-indigo-600 hover:text-indigo-800 font-medium"
            >
              <X className="h-3.5 w-3.5 mr-1" />
              Clear all filters
            </button>
          </div>
        )}
      </div>

      {/* Main Content Area */}
      {isLoading ? (
        <div className="py-12 flex justify-center">
          <LoadingSpinner size="lg" message="Loading storage space bookings..." />
        </div>
      ) : isError ? (
        <ErrorAlert
          title="Failed to Load Bookings"
          message={error instanceof Error ? error.message : 'An unexpected error occurred.'}
        />
      ) : !bookingsResponse || bookingsResponse.items.length === 0 ? (
        <EmptyState
          title="No Space Bookings Found"
          description={
            hasActiveFilters
              ? 'No bookings matched your filter criteria. Try adjusting or clearing your filters.'
              : 'No advance capacity bookings have been created yet.'
          }
          actionLabel={canManage ? 'Create First Booking' : undefined}
          onAction={canManage ? () => setIsCreateModalOpen(true) : undefined}
        />
      ) : (
        <div className="bg-white rounded-lg border border-slate-200 shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-slate-600 font-medium uppercase tracking-wider">
                  <th className="py-3 px-4">Booking #</th>
                  <th className="py-3 px-4">Customer</th>
                  <th className="py-3 px-4">Warehouse</th>
                  <th className="py-3 px-4">Commodity / Variety</th>
                  <th className="py-3 px-4">Reserved Quantity</th>
                  <th className="py-3 px-4">Expected Arrival</th>
                  <th className="py-3 px-4">Expiry</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {bookingsResponse.items.map((booking) => {
                  const customerName = customerMap.get(booking.customer_id) || 'Delivering Customer';
                  const warehouseName = booking.warehouse_id
                    ? warehouseMap.get(booking.warehouse_id) || 'Warehouse Facility'
                    : 'Facility';

                  return (
                    <tr
                      key={booking.id}
                      className="hover:bg-slate-50 transition-colors cursor-pointer"
                      onClick={() => navigate(`/bookings/${booking.id}`)}
                    >
                      <td className="py-3 px-4 font-semibold text-indigo-700 whitespace-nowrap">
                        {booking.booking_number}
                      </td>
                      <td className="py-3 px-4 text-slate-800 font-medium">
                        {customerName}
                      </td>
                      <td className="py-3 px-4 text-slate-600">
                        {warehouseName}
                      </td>
                      <td className="py-3 px-4 text-slate-700">
                        <span className="font-medium">{booking.commodity}</span>
                        {booking.variety && (
                          <span className="text-slate-400 block text-[11px]">{booking.variety}</span>
                        )}
                      </td>
                      <td className="py-3 px-4 font-medium text-slate-800 whitespace-nowrap">
                        {formatDecimal(booking.requested_quantity)} {booking.capacity_unit}
                        <span className="text-[11px] text-slate-400 block">
                          {booking.allocations.length} slot{booking.allocations.length > 1 ? 's' : ''}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-slate-600 whitespace-nowrap">
                        {booking.expected_arrival_date}
                      </td>
                      <td className="py-3 px-4 text-slate-500 whitespace-nowrap">
                        {booking.expires_at ? new Date(booking.expires_at).toLocaleDateString() : '—'}
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap">
                        <BookingStatusBadge status={booking.status} />
                      </td>
                      <td className="py-3 px-4 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => navigate(`/bookings/${booking.id}`)}
                        >
                          View Details
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Server-Side Pagination Bar */}
          <div className="py-3 px-4 border-t border-slate-200 bg-slate-50 flex items-center justify-between text-xs text-slate-600">
            <div>
              Showing <span className="font-semibold">{(page - 1) * pageSize + 1}</span> to{' '}
              <span className="font-semibold">{Math.min(page * pageSize, totalItems)}</span> of{' '}
              <span className="font-semibold">{totalItems}</span> bookings
            </div>
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                <ChevronLeft className="h-3.5 w-3.5 mr-1" />
                Previous
              </Button>
              <span className="px-2 font-medium">
                Page {page} of {totalPages}
              </span>
              <Button
                variant="outline"
                size="sm"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
                <ChevronRight className="h-3.5 w-3.5 ml-1" />
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Creation Modal */}
      {isCreateModalOpen && (
        <BookingFormModal
          isOpen={isCreateModalOpen}
          onClose={() => setIsCreateModalOpen(false)}
          onSuccess={() => refetch()}
        />
      )}
    </div>
  );
};
