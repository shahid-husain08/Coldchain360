import React, { useState } from 'react';
import {
  CalendarCheck,
  Download,
  Search,
  RefreshCw,
  Info,
  AlertCircle,
} from 'lucide-react';
import { useCustomerBookings } from '../../hooks/usePortal';
import { portalApi } from '../../api/portalApi';
import { Badge } from '../../components/common/Badge';
import { formatDecimal } from '../../utils/decimal';

export const PortalBookingsPage: React.FC = () => {
  const [commoditySearch, setCommoditySearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [onlyActive, setOnlyActive] = useState<boolean>(false);
  const [isExporting, setIsExporting] = useState(false);

  const { data: bookingsData, isLoading, error, refetch } = useCustomerBookings({
    commodity: commoditySearch.trim() || undefined,
    status: statusFilter || undefined,
    only_active_reservations: onlyActive ? true : undefined,
    limit: 50,
    offset: 0,
  });

  const handleExport = async () => {
    setIsExporting(true);
    try {
      await portalApi.exportCustomerBookingsCsv({
        commodity: commoditySearch.trim() || undefined,
        status: statusFilter || undefined,
        only_active_reservations: onlyActive ? true : undefined,
      });
    } catch {
      // Handled in downloadBlob
    } finally {
      setIsExporting(false);
    }
  };

  const getStatusBadge = (status: string) => {
    switch (status) {
      case 'CONFIRMED':
        return <Badge variant="success">CONFIRMED</Badge>;
      case 'PENDING':
        return <Badge variant="warning">PENDING</Badge>;
      case 'PARTIALLY_RECEIVED':
        return <Badge variant="accent">PARTIAL RECEIPT</Badge>;
      case 'COMPLETED':
        return <Badge variant="neutral">COMPLETED</Badge>;
      case 'CANCELLED':
        return <Badge variant="danger">CANCELLED</Badge>;
      case 'EXPIRED':
        return <Badge variant="neutral">EXPIRED</Badge>;
      default:
        return <Badge variant="neutral">{status}</Badge>;
    }
  };

  const totalBookings = bookingsData?.total || 0;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight">My Space Bookings</h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Advance cold chamber capacity holds and reservation arrival schedules
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => refetch()}
            className="p-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-600 text-xs font-medium transition-colors"
            title="Refresh bookings"
          >
            <RefreshCw className="h-4 w-4" />
          </button>
          <button
            onClick={handleExport}
            disabled={isExporting || totalBookings === 0}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold shadow-sm transition-colors disabled:opacity-50"
          >
            <Download className="h-4 w-4" />
            <span>{isExporting ? 'Exporting...' : 'Export Bookings CSV'}</span>
          </button>
        </div>
      </div>

      {/* Reservation Management Notice */}
      <div className="p-4 rounded-2xl bg-blue-50/80 border border-blue-200/80 flex items-start gap-3 text-xs text-blue-900">
        <Info className="h-4 w-4 text-blue-700 mt-0.5 shrink-0" />
        <div>
          <span className="font-semibold">Capacity Reservation Policy:</span> Space bookings are reviewed and confirmed
          by warehouse administration to ensure slot temperature compatibility. To schedule new advance holds or modify
          an active reservation, please contact facility dispatch management.
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>Unable to retrieve bookings history. Please try again.</span>
        </div>
      )}

      {/* Filter Toolbar */}
      <div className="p-4 rounded-2xl bg-white border border-slate-200/80 shadow-sm flex flex-col sm:flex-row items-center gap-3">
        <div className="relative flex-1 w-full">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            placeholder="Search commodity or variety..."
            value={commoditySearch}
            onChange={(e) => setCommoditySearch(e.target.value)}
            className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-slate-200 bg-slate-50/50 text-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
          />
        </div>

        <div className="w-full sm:w-48">
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="w-full py-2 px-3 text-xs rounded-xl border border-slate-200 bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-emerald-500"
          >
            <option value="">All Statuses</option>
            <option value="CONFIRMED">CONFIRMED</option>
            <option value="PENDING">PENDING</option>
            <option value="PARTIALLY_RECEIVED">PARTIALLY RECEIVED</option>
            <option value="COMPLETED">COMPLETED</option>
            <option value="CANCELLED">CANCELLED</option>
            <option value="EXPIRED">EXPIRED</option>
          </select>
        </div>

        <label className="flex items-center gap-2 cursor-pointer text-xs text-slate-700 select-none shrink-0 px-2">
          <input
            type="checkbox"
            checked={onlyActive}
            onChange={(e) => setOnlyActive(e.target.checked)}
            className="h-4 w-4 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
          />
          <span>Active Holds Only</span>
        </label>
      </div>

      {/* Bookings Table */}
      <div className="rounded-2xl border border-slate-200/80 bg-white shadow-sm overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50/40">
          <div className="flex items-center gap-2">
            <CalendarCheck className="h-4 w-4 text-emerald-600" />
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
              Capacity Holds ({totalBookings})
            </h2>
          </div>
          <div className="text-[11px] text-slate-400">
            Physical stock is only created upon Goods Receipt (GRN) approval
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
              <tr>
                <th className="py-3 px-4">Booking #</th>
                <th className="py-3 px-4">Commodity</th>
                <th className="py-3 px-4">Warehouse Facility</th>
                <th className="py-3 px-4 text-right">Requested</th>
                <th className="py-3 px-4 text-right">Received</th>
                <th className="py-3 px-4 text-right">Active Hold</th>
                <th className="py-3 px-4">Expected Arrival</th>
                <th className="py-3 px-4 text-center">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {isLoading ? (
                <tr>
                  <td colSpan={8} className="py-12 text-center text-slate-400">
                    <div className="inline-block animate-spin rounded-full h-6 w-6 border-b-2 border-emerald-600"></div>
                    <p className="mt-2 text-xs">Loading reservation history...</p>
                  </td>
                </tr>
              ) : bookingsData?.items && bookingsData.items.length > 0 ? (
                bookingsData.items.map((b) => (
                  <tr key={b.booking_id} className="hover:bg-slate-50/60 transition-colors">
                    <td className="py-3 px-4 font-mono font-semibold text-slate-900">
                      {b.booking_number}
                    </td>
                    <td className="py-3 px-4">
                      <div className="font-semibold text-slate-900">{b.commodity}</div>
                      {b.variety && <div className="text-[11px] text-slate-500">{b.variety}</div>}
                    </td>
                    <td className="py-3 px-4 text-slate-700 font-medium">
                      {b.warehouse_name || 'Central Facility'}
                    </td>
                    <td className="py-3 px-4 text-right font-mono text-slate-700 font-medium">
                      {formatDecimal(b.requested_quantity)} {b.capacity_unit}
                    </td>
                    <td className="py-3 px-4 text-right font-mono text-slate-500">
                      {formatDecimal(b.received_quantity)} {b.capacity_unit}
                    </td>
                    <td className="py-3 px-4 text-right font-mono font-bold text-emerald-800">
                      {formatDecimal(b.allocated_remaining_reserved_quantity)} {b.capacity_unit}
                    </td>
                    <td className="py-3 px-4 text-slate-600">
                      <div>{b.expected_arrival_date}</div>
                      {b.expires_at && (
                        <div className="text-[10px] text-slate-400">
                          Expires: {new Date(b.expires_at).toLocaleDateString()}
                        </div>
                      )}
                    </td>
                    <td className="py-3 px-4 text-center">
                      {getStatusBadge(b.status)}
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={8} className="py-12 text-center text-slate-400">
                    <CalendarCheck className="h-8 w-8 mx-auto text-slate-300 mb-2" />
                    <p className="text-xs font-medium text-slate-600">No space reservations found.</p>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

