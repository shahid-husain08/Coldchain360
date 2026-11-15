import React, { useState } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import {
  ArrowLeft,
  Calendar,
  Warehouse as WarehouseIcon,
  User,
  Package,
  Layers,
  Clock,
  CheckCircle,
  XCircle,
  AlertOctagon,
  FileText,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import {
  useBooking,
  useConfirmBooking,
  useCancelBooking,
  useExpireBooking,
} from '../../hooks/useBookings';
import { useCustomer } from '../../hooks/useCustomers';
import { useWarehouse } from '../../hooks/useWarehouses';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { ConfirmDialog } from '../../components/common/ConfirmDialog';
import { BookingStatusBadge } from '../../components/bookings/BookingStatusBadge';
import { formatDecimal } from '../../utils/decimal';

export const BookingDetailPage: React.FC = () => {
  const { bookingId } = useParams<{ bookingId: string }>();
  const navigate = useNavigate();
  const { role } = useAuth();
  const canManage = role === 'OWNER' || role === 'WAREHOUSE_MANAGER';

  // Action Dialog States
  const [isConfirmOpen, setIsConfirmOpen] = useState(false);
  const [isCancelOpen, setIsCancelOpen] = useState(false);
  const [isExpireOpen, setIsExpireOpen] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const { data: booking, isLoading, isError, error } = useBooking(bookingId || '');

  // Fetch linked Customer & Warehouse
  const { data: customer } = useCustomer(booking?.customer_id || '');
  const { data: warehouse } = useWarehouse(booking?.warehouse_id || '');

  // Mutations
  const confirmMutation = useConfirmBooking();
  const cancelMutation = useCancelBooking();
  const expireMutation = useExpireBooking();

  if (isLoading) {
    return (
      <div className="py-16 flex justify-center">
        <LoadingSpinner size="lg" message="Loading booking details..." />
      </div>
    );
  }

  if (isError || !booking) {
    return (
      <div className="space-y-4">
        <Button variant="outline" size="sm" onClick={() => navigate('/bookings')}>
          <ArrowLeft className="h-4 w-4 mr-2" />
          Back to Bookings
        </Button>
        <ErrorAlert
          title="Booking Not Found"
          message={error instanceof Error ? error.message : 'The requested booking could not be loaded.'}
        />
      </div>
    );
  }

  const isPending = booking.status === 'PENDING';
  const isConfirmed = booking.status === 'CONFIRMED';
  const canConfirm = canManage && isPending;
  const canCancel = canManage && (isPending || isConfirmed);

  // Check if booking is expired based on current server-aligned time
  const now = new Date();
  const expiresAtDate = booking.expires_at ? new Date(booking.expires_at) : null;
  const isPastExpiry = expiresAtDate ? now >= expiresAtDate : false;
  const canExpire = canManage && isPending && isPastExpiry;

  const handleConfirm = async () => {
    setActionError(null);
    try {
      await confirmMutation.mutateAsync(booking.id);
      setIsConfirmOpen(false);
    } catch (err: unknown) {
      if (err && typeof err === 'object' && 'response' in err) {
        const axErr = err as { response?: { data?: { detail?: string } } };
        setActionError(axErr.response?.data?.detail || 'Failed to confirm booking.');
      } else {
        setActionError('Failed to confirm booking reservation.');
      }
    }
  };

  const handleCancel = async () => {
    setActionError(null);
    try {
      await cancelMutation.mutateAsync(booking.id);
      setIsCancelOpen(false);
    } catch (err: unknown) {
      if (err && typeof err === 'object' && 'response' in err) {
        const axErr = err as { response?: { data?: { detail?: string } } };
        setActionError(axErr.response?.data?.detail || 'Failed to cancel booking.');
      } else {
        setActionError('Failed to cancel booking reservation.');
      }
    }
  };

  const handleExpire = async () => {
    setActionError(null);
    try {
      await expireMutation.mutateAsync(booking.id);
      setIsExpireOpen(false);
    } catch (err: unknown) {
      if (err && typeof err === 'object' && 'response' in err) {
        const axErr = err as { response?: { data?: { detail?: string } } };
        setActionError(axErr.response?.data?.detail || 'Failed to expire booking.');
      } else {
        setActionError('Failed to expire booking reservation.');
      }
    }
  };

  return (
    <div className="space-y-6">
      {/* Breadcrumb Navigation */}
      <div className="flex items-center gap-2 text-xs text-slate-500">
        <Link to="/bookings" className="hover:text-indigo-600 flex items-center">
          <ArrowLeft className="h-3.5 w-3.5 mr-1" />
          Space Bookings
        </Link>
        <span>/</span>
        <span className="font-semibold text-slate-700">{booking.booking_number}</span>
      </div>

      {/* Header with Title, Status & Actions */}
      <PageHeader
        title={`Booking ${booking.booking_number}`}
        subtitle={`Created on ${booking.booking_date} for ${customer?.name || 'Customer'}`}
        actionSlot={
          <div className="flex items-center gap-3">
            <BookingStatusBadge status={booking.status} size="md" />

            {canConfirm && (
              <Button
                variant="primary"
                size="sm"
                onClick={() => setIsConfirmOpen(true)}
                isLoading={confirmMutation.isPending}
                disabled={confirmMutation.isPending}
              >
                <CheckCircle className="h-4 w-4 mr-1.5" />
                Confirm Booking
              </Button>
            )}

            {canExpire && (
              <Button
                variant="outline"
                size="sm"
                className="text-amber-700 border-amber-300 hover:bg-amber-50"
                onClick={() => setIsExpireOpen(true)}
                isLoading={expireMutation.isPending}
                disabled={expireMutation.isPending}
              >
                <Clock className="h-4 w-4 mr-1.5" />
                Expire Reservation
              </Button>
            )}

            {canCancel && (
              <Button
                variant="danger"
                size="sm"
                onClick={() => setIsCancelOpen(true)}
                isLoading={cancelMutation.isPending}
                disabled={cancelMutation.isPending}
              >
                <XCircle className="h-4 w-4 mr-1.5" />
                Cancel Booking
              </Button>
            )}
          </div>
        }
      />

      {actionError && <ErrorAlert title="Action Failed" message={actionError} />}

      {/* Grid: Overview Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        {/* Card 1: Produce & Quantity */}
        <div className="bg-white p-5 rounded-lg border border-slate-200 shadow-sm space-y-4">
          <div className="flex items-center gap-2 text-indigo-700">
            <Package className="h-5 w-5" />
            <h3 className="font-semibold text-sm text-slate-800">Produce & Quantity</h3>
          </div>
          <div className="space-y-2 text-xs">
            <div className="flex justify-between py-1 border-b border-slate-100">
              <span className="text-slate-500">Commodity:</span>
              <span className="font-semibold text-slate-800">{booking.commodity}</span>
            </div>
            {booking.variety && (
              <div className="flex justify-between py-1 border-b border-slate-100">
                <span className="text-slate-500">Variety / Grade:</span>
                <span className="font-medium text-slate-700">{booking.variety}</span>
              </div>
            )}
            <div className="flex justify-between py-1 border-b border-slate-100">
              <span className="text-slate-500">Reserved Quantity:</span>
              <span className="font-semibold text-indigo-700">
                {formatDecimal(booking.requested_quantity)} {booking.capacity_unit}
              </span>
            </div>
            <div className="flex justify-between py-1 border-b border-slate-100">
              <span className="text-slate-500">Measurement Unit:</span>
              <span className="font-medium text-slate-700">{booking.capacity_unit}</span>
            </div>
            <div className="flex justify-between py-1">
              <span className="text-slate-500">Allocated Slots:</span>
              <span className="font-medium text-slate-700">{booking.allocations.length} storage slot(s)</span>
            </div>
          </div>
        </div>

        {/* Card 2: Customer & Facility */}
        <div className="bg-white p-5 rounded-lg border border-slate-200 shadow-sm space-y-4">
          <div className="flex items-center gap-2 text-indigo-700">
            <User className="h-5 w-5" />
            <h3 className="font-semibold text-sm text-slate-800">Delivering Customer</h3>
          </div>
          <div className="space-y-2 text-xs">
            <div className="flex justify-between py-1 border-b border-slate-100">
              <span className="text-slate-500">Customer Name:</span>
              <span className="font-semibold text-slate-800">
                {customer?.name || 'Customer'}
              </span>
            </div>
            {customer?.phone && (
              <div className="flex justify-between py-1 border-b border-slate-100">
                <span className="text-slate-500">Contact Phone:</span>
                <span className="text-slate-700">{customer.phone}</span>
              </div>
            )}
            {customer?.customer_type && (
              <div className="flex justify-between py-1 border-b border-slate-100">
                <span className="text-slate-500">Customer Type:</span>
                <span className="text-slate-700">{customer.customer_type}</span>
              </div>
            )}
            <div className="pt-2">
              <div className="flex items-center gap-1.5 text-slate-700 font-medium mb-1">
                <WarehouseIcon className="h-4 w-4 text-indigo-600" />
                <span>Facility: {warehouse?.name || 'Warehouse'}</span>
              </div>
              {warehouse?.address && <p className="text-[11px] text-slate-500">{warehouse.address}</p>}
            </div>
          </div>
        </div>

        {/* Card 3: Timeline & Reservation Expiry */}
        <div className="bg-white p-5 rounded-lg border border-slate-200 shadow-sm space-y-4">
          <div className="flex items-center gap-2 text-indigo-700">
            <Calendar className="h-5 w-5" />
            <h3 className="font-semibold text-sm text-slate-800">Timeline & Expiry</h3>
          </div>
          <div className="space-y-2 text-xs">
            <div className="flex justify-between py-1 border-b border-slate-100">
              <span className="text-slate-500">Booking Created:</span>
              <span className="text-slate-700">{booking.booking_date}</span>
            </div>
            <div className="flex justify-between py-1 border-b border-slate-100">
              <span className="text-slate-500">Expected Gate Arrival:</span>
              <span className="font-semibold text-slate-800">{booking.expected_arrival_date}</span>
            </div>
            <div className="flex justify-between py-1 border-b border-slate-100">
              <span className="text-slate-500">Reservation Expires:</span>
              <span className={`font-medium ${isPastExpiry && isPending ? 'text-rose-600' : 'text-slate-700'}`}>
                {booking.expires_at ? new Date(booking.expires_at).toLocaleString() : 'No expiry set'}
              </span>
            </div>
            <div className="flex justify-between py-1">
              <span className="text-slate-500">Last System Update:</span>
              <span className="text-slate-500">{new Date(booking.updated_at).toLocaleString()}</span>
            </div>
          </div>
        </div>
      </div>

      {/* Storage Slot Allocations Table */}
      <div className="bg-white rounded-lg border border-slate-200 shadow-sm overflow-hidden">
        <div className="p-4 border-b border-slate-200 bg-slate-50 flex items-center justify-between">
          <div className="flex items-center gap-2 text-slate-800 font-semibold text-sm">
            <Layers className="h-4 w-4 text-indigo-600" />
            <span>Reserved Storage Slot Breakdown ({booking.allocations.length})</span>
          </div>
          <span className="text-xs text-slate-500">
            Total Reserved: {formatDecimal(booking.requested_quantity)} {booking.capacity_unit}
          </span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="bg-slate-50/50 border-b border-slate-200 text-slate-500 font-medium uppercase tracking-wider">
                <th className="py-2.5 px-4">Allocation ID</th>
                <th className="py-2.5 px-4">Target Storage Slot</th>
                <th className="py-2.5 px-4">Reserved Quantity</th>
                <th className="py-2.5 px-4">Unit</th>
                <th className="py-2.5 px-4">Allocated At</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {booking.allocations.map((alloc, idx) => (
                <tr key={alloc.id} className="hover:bg-slate-50">
                  <td className="py-2.5 px-4 font-mono text-[11px] text-slate-500">
                    {alloc.id.slice(0, 8)}...
                  </td>
                  <td className="py-2.5 px-4 font-mono text-slate-700">
                    Slot {idx + 1} ({alloc.storage_slot_id})
                  </td>
                  <td className="py-2.5 px-4 font-semibold text-slate-800">
                    {formatDecimal(alloc.reserved_quantity)}
                  </td>
                  <td className="py-2.5 px-4 text-slate-600">
                    {alloc.capacity_unit}
                  </td>
                  <td className="py-2.5 px-4 text-slate-500">
                    {new Date(alloc.created_at).toLocaleDateString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Operational Guard Note */}
        <div className="p-4 bg-indigo-50/50 border-t border-indigo-100 flex items-start gap-3">
          <AlertOctagon className="h-5 w-5 text-indigo-600 shrink-0 mt-0.5" />
          <div className="text-xs text-indigo-950 space-y-1">
            <span className="font-semibold block">Capacity Hold Invariant</span>
            <p className="text-indigo-900 leading-relaxed">
              This booking holds reserved capacity in the target slots to prevent over-allocation. Zero physical
              inventory exists until goods physically arrive at the dock and an inward Goods Receipt Note (GRN) is
              approved by warehouse management.
            </p>
          </div>
        </div>
      </div>

      {/* Operational Notes */}
      {booking.notes && (
        <div className="bg-white p-5 rounded-lg border border-slate-200 shadow-sm space-y-2">
          <div className="flex items-center gap-2 text-slate-800 font-semibold text-xs uppercase tracking-wider">
            <FileText className="h-4 w-4 text-slate-500" />
            <span>Special Handling & Operational Notes</span>
          </div>
          <p className="text-xs text-slate-700 leading-relaxed bg-slate-50 p-3 rounded border border-slate-200">
            {booking.notes}
          </p>
        </div>
      )}

      {/* Confirm Dialog */}
      <ConfirmDialog
        isOpen={isConfirmOpen}
        onClose={() => setIsConfirmOpen(false)}
        onConfirm={handleConfirm}
        title="Confirm Space Booking"
        message={`Confirm booking reservation ${booking.booking_number} for ${formatDecimal(booking.requested_quantity)} ${booking.capacity_unit}? This locks the reservation until gate arrival or expiry.`}
        confirmLabel="Confirm Reservation"
        variant="primary"
        isLoading={confirmMutation.isPending}
      />

      {/* Cancel Dialog */}
      <ConfirmDialog
        isOpen={isCancelOpen}
        onClose={() => setIsCancelOpen(false)}
        onConfirm={handleCancel}
        title="Cancel Space Booking"
        message={`Are you sure you want to cancel booking ${booking.booking_number}? This will immediately release all reserved slot capacity back to the warehouse.`}
        confirmLabel="Yes, Cancel Booking"
        variant="danger"
        isLoading={cancelMutation.isPending}
      />

      {/* Expire Dialog */}
      <ConfirmDialog
        isOpen={isExpireOpen}
        onClose={() => setIsExpireOpen(false)}
        onConfirm={handleExpire}
        title="Expire Pending Reservation"
        message={`Booking ${booking.booking_number} has passed its expiration timestamp (${booking.expires_at ? new Date(booking.expires_at).toLocaleString() : ''}). Expire this reservation and release the capacity holds?`}
        confirmLabel="Expire Reservation"
        variant="danger"
        isLoading={expireMutation.isPending}
      />
    </div>
  );
};
