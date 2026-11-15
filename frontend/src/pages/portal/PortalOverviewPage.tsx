import React from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Boxes,
  CalendarCheck,
  PackageCheck,
  Clock,
  ArrowUpRight,
  RefreshCw,
  ArrowDownRight,
  Layers,
  AlertCircle,
} from 'lucide-react';
import { useCustomerDashboard } from '../../hooks/usePortal';
import { PortalMetricCard } from '../../components/portal/PortalMetricCard';
import { Badge } from '../../components/common/Badge';
import { formatDecimal } from '../../utils/decimal';

export const PortalOverviewPage: React.FC = () => {
  const navigate = useNavigate();

  const {
    data: dashboard,
    isLoading,
    error,
    refetch,
  } = useCustomerDashboard();

  const totalStockSummary = React.useMemo(() => {
    if (!dashboard?.physical_stock || dashboard.physical_stock.length === 0) {
      return '0.00 Units';
    }
    return dashboard.physical_stock
      .map((item) => `${formatDecimal(item.quantity)} ${item.unit}`)
      .join(' • ');
  }, [dashboard]);

  const activeReservationsCount =
    (dashboard?.booking_counts.pending || 0) +
    (dashboard?.booking_counts.confirmed || 0) +
    (dashboard?.booking_counts.partially_received || 0);

  const getActivityTypeBadge = (type: string) => {
    switch (type.toUpperCase()) {
      case 'INWARD':
        return <Badge variant="success">INWARD</Badge>;
      case 'OUTWARD':
        return <Badge variant="accent">OUTWARD</Badge>;
      default:
        return <Badge variant="neutral">{type}</Badge>;
    }
  };

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <h1 className="text-xl font-bold text-slate-900 tracking-tight">Customer Portal Overview</h1>
            {dashboard?.customer_code && (
              <Badge variant="neutral" size="sm">
                {dashboard.customer_code}
              </Badge>
            )}
            {dashboard?.customer_type && (
              <Badge variant="accent" size="sm">
                {dashboard.customer_type}
              </Badge>
            )}
          </div>
          <p className="text-xs text-slate-500">
            Real-time cold storage produce inventory, batch ageing, and space reservation pipeline for{' '}
            <span className="font-semibold text-slate-800">{dashboard?.customer_name || 'Your Account'}</span>
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => refetch()}
            className="p-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-600 text-xs font-medium transition-colors"
            title="Refresh dashboard"
          >
            <RefreshCw className="h-4 w-4" />
          </button>
          <button
            onClick={() => navigate('/portal/stock')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold shadow-sm transition-colors"
          >
            <Boxes className="h-4 w-4" />
            <span>My Produce Stock</span>
          </button>
          <button
            onClick={() => navigate('/portal/bookings')}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-slate-200/80 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold shadow-sm transition-colors"
          >
            <CalendarCheck className="h-4 w-4" />
            <span>My Bookings</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>Unable to load dashboard summary. Please verify your network and session.</span>
          </div>
          <button
            onClick={() => refetch()}
            className="text-xs font-semibold underline hover:no-underline"
          >
            Retry
          </button>
        </div>
      )}

      {/* KPI Cards Grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <PortalMetricCard
          label="Physical Stored Stock"
          value={isLoading ? '...' : totalStockSummary}
          subtext={`${dashboard?.active_batches_count || 0} active produce lot(s)`}
          icon={Boxes}
          variant="emerald"
        />

        <PortalMetricCard
          label="Active Reservations"
          value={isLoading ? '...' : activeReservationsCount}
          subtext={`${dashboard?.booking_counts.confirmed || 0} confirmed holds`}
          icon={CalendarCheck}
          variant="blue"
        />

        <PortalMetricCard
          label="Active Produce Batches"
          value={isLoading ? '...' : dashboard?.active_batches_count || 0}
          subtext="Segregated cold room lots"
          icon={PackageCheck}
          variant="purple"
        />

        <PortalMetricCard
          label="Completed Bookings"
          value={isLoading ? '...' : dashboard?.booking_counts.completed || 0}
          subtext="Fulfilled intake schedules"
          icon={Clock}
          variant="default"
        />
      </div>

      {/* Middle Grid: Stock by Unit & Booking Pipeline */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Physical Stock Grouped by Packaging Unit */}
        <div className="p-5 rounded-2xl bg-white border border-slate-200/80 shadow-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-2">
                <Layers className="h-4 w-4 text-emerald-600" />
                <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                  Stock by Produce Unit
                </h2>
              </div>
              <button
                onClick={() => navigate('/portal/stock')}
                className="text-xs font-semibold text-emerald-700 hover:text-emerald-800 flex items-center gap-1"
              >
                <span>Inspect Batches</span>
                <ArrowUpRight className="h-3.5 w-3.5" />
              </button>
            </div>

            {isLoading ? (
              <div className="py-8 text-center text-xs text-slate-400">Loading stock breakdown...</div>
            ) : dashboard?.physical_stock && dashboard.physical_stock.length > 0 ? (
              <div className="space-y-2.5">
                {dashboard.physical_stock.map((item, idx) => (
                  <div
                    key={idx}
                    className="flex items-center justify-between p-3 rounded-xl bg-slate-50/70 border border-slate-100"
                  >
                    <div>
                      <div className="font-semibold text-slate-900 text-xs">{item.unit}</div>
                      {typeof item.batch_count === 'number' && (
                        <div className="text-[11px] text-slate-400">
                          {item.batch_count} distinct lot(s) in chamber
                        </div>
                      )}
                    </div>
                    <div className="text-right">
                      <div className="font-mono font-bold text-slate-900 text-sm">
                        {formatDecimal(item.quantity)}
                      </div>
                      <div className="text-[10px] text-slate-400 uppercase font-medium">{item.unit}</div>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="py-8 text-center text-slate-400">
                <Boxes className="h-8 w-8 mx-auto text-slate-300 mb-2" />
                <p className="text-xs">No active physical produce stock in storage.</p>
              </div>
            )}
          </div>

          <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-500">
            <span>Slot coordinates masked for facility confidentiality</span>
            <span className="font-medium text-slate-700">
              As of {dashboard?.as_of ? new Date(dashboard.as_of).toLocaleDateString() : '--'}
            </span>
          </div>
        </div>

        {/* Space Reservation Pipeline */}
        <div className="p-5 rounded-2xl bg-white border border-slate-200/80 shadow-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-2">
                <CalendarCheck className="h-4 w-4 text-blue-600" />
                <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
                  Space Reservation Pipeline
                </h2>
              </div>
              <button
                onClick={() => navigate('/portal/bookings')}
                className="text-xs font-semibold text-blue-700 hover:text-blue-800 flex items-center gap-1"
              >
                <span>View Bookings</span>
                <ArrowUpRight className="h-3.5 w-3.5" />
              </button>
            </div>

            {isLoading ? (
              <div className="py-8 text-center text-xs text-slate-400">Loading reservation counts...</div>
            ) : dashboard?.booking_counts ? (
              <div className="space-y-2">
                <div className="flex items-center justify-between p-2.5 rounded-xl bg-slate-50 text-xs">
                  <span className="font-medium text-slate-700">Pending Review</span>
                  <Badge variant="warning">{dashboard.booking_counts.pending}</Badge>
                </div>
                <div className="flex items-center justify-between p-2.5 rounded-xl bg-slate-50 text-xs">
                  <span className="font-medium text-slate-700">Confirmed Holds</span>
                  <Badge variant="success">{dashboard.booking_counts.confirmed}</Badge>
                </div>
                <div className="flex items-center justify-between p-2.5 rounded-xl bg-slate-50 text-xs">
                  <span className="font-medium text-slate-700">Partially Received</span>
                  <Badge variant="accent">{dashboard.booking_counts.partially_received}</Badge>
                </div>
                <div className="flex items-center justify-between p-2.5 rounded-xl bg-slate-50 text-xs">
                  <span className="font-medium text-slate-700">Completed Fulfillment</span>
                  <Badge variant="neutral">{dashboard.booking_counts.completed}</Badge>
                </div>
                <div className="flex items-center justify-between p-2.5 rounded-xl bg-slate-50 text-xs">
                  <span className="font-medium text-slate-700">Cancelled / Void</span>
                  <Badge variant="danger">{dashboard.booking_counts.cancelled}</Badge>
                </div>
              </div>
            ) : (
              <div className="py-8 text-center text-slate-400 text-xs">No booking records found.</div>
            )}
          </div>

          <div className="mt-4 pt-3 border-t border-slate-100 text-[11px] text-slate-500">
            Capacity bookings are administered by cold storage facility operations
          </div>
        </div>
      </div>

      {/* Full Width: Recent Stock Activity Feed */}
      <div className="rounded-2xl border border-slate-200/80 bg-white shadow-sm overflow-hidden">
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between bg-slate-50/40">
          <div className="flex items-center gap-2">
            <Clock className="h-4 w-4 text-emerald-600" />
            <h2 className="text-xs font-bold uppercase tracking-wider text-slate-700">
              Recent Produce Activity
            </h2>
          </div>
          <div className="text-[11px] text-slate-400">Audit movements logged in warehouse</div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-50 text-slate-500 uppercase tracking-wider text-[10px] border-b border-slate-200">
              <tr>
                <th className="py-3 px-4">Activity</th>
                <th className="py-3 px-4">Reference #</th>
                <th className="py-3 px-4">Commodity</th>
                <th className="py-3 px-4 text-right">Quantity</th>
                <th className="py-3 px-4">Timestamp</th>
                <th className="py-3 px-4 text-center">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {isLoading ? (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-slate-400">
                    <div className="inline-block animate-spin rounded-full h-5 w-5 border-b-2 border-emerald-600"></div>
                    <p className="mt-1 text-xs">Loading activity feed...</p>
                  </td>
                </tr>
              ) : dashboard?.recent_activity && dashboard.recent_activity.length > 0 ? (
                dashboard.recent_activity.map((act) => (
                  <tr key={act.id} className="hover:bg-slate-50/60 transition-colors">
                    <td className="py-3 px-4">
                      <div className="flex items-center gap-2">
                        {act.activity_type.toUpperCase() === 'INWARD' ? (
                          <div className="p-1 rounded-lg bg-emerald-100 text-emerald-700">
                            <ArrowDownRight className="h-3.5 w-3.5" />
                          </div>
                        ) : (
                          <div className="p-1 rounded-lg bg-blue-100 text-blue-700">
                            <ArrowUpRight className="h-3.5 w-3.5" />
                          </div>
                        )}
                        <span className="font-semibold text-slate-800">{act.activity_type}</span>
                      </div>
                    </td>
                    <td className="py-3 px-4 font-mono font-medium text-slate-900">
                      {act.reference_number}
                    </td>
                    <td className="py-3 px-4 text-slate-700 font-medium">{act.commodity}</td>
                    <td className="py-3 px-4 text-right font-mono font-bold text-slate-900">
                      {formatDecimal(act.quantity)} {act.unit}
                    </td>
                    <td className="py-3 px-4 text-slate-500">
                      {new Date(act.timestamp).toLocaleString()}
                    </td>
                    <td className="py-3 px-4 text-center">{getActivityTypeBadge(act.status)}</td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-slate-400">
                    <Clock className="h-6 w-6 mx-auto text-slate-300 mb-1" />
                    <p className="text-xs">No recent stock movements recorded.</p>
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
