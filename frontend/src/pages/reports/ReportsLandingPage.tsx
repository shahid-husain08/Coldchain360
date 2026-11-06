import React from 'react';
import { Link } from 'react-router-dom';
import {
  Boxes,
  PieChart,
  UserCheck,
  ArrowDownLeft,
  ArrowUpRight,
  CalendarCheck,
  FileText,
  Clock,
  Shield,
  Lock,
  ArrowRight,
  BarChart3,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';

interface ReportCardConfig {
  id: string;
  title: string;
  category: 'Inventory' | 'Capacity' | 'Fulfillment' | 'Compliance';
  description: string;
  path: string;
  icon: React.ReactNode;
  staffOnly: boolean;
}

export const ReportsLandingPage: React.FC = () => {
  const { isCustomer, role } = useAuth();

  const reports: ReportCardConfig[] = [
    {
      id: 'current-stock',
      title: 'Current Physical Stock',
      category: 'Inventory',
      description:
        'Slot-level physical produce balances with unit-segregated totals, variety breakdown, and customer topology masking.',
      path: '/reports/current-stock',
      icon: <Boxes className="w-5 h-5 text-brand-600" />,
      staffOnly: false,
    },
    {
      id: 'warehouse-capacity',
      title: 'Warehouse Capacity & Utilization',
      category: 'Capacity',
      description:
        'Slot-first aggregation auditing nominal structural capacity, occupied stock, active inward reservations, and unclamped signed capacity.',
      path: '/reports/warehouse-capacity',
      icon: <PieChart className="w-5 h-5 text-indigo-600" />,
      staffOnly: true,
    },
    {
      id: 'customer-stock',
      title: 'Customer Stock Statement',
      category: 'Inventory',
      description:
        'Two-phase distinct-batch balance statements for customer produce ownership with internal slot distribution masking.',
      path: '/reports/customer-stock',
      icon: <UserCheck className="w-5 h-5 text-emerald-600" />,
      staffOnly: false,
    },
    {
      id: 'inward-history',
      title: 'Inward / GRN History',
      category: 'Fulfillment',
      description:
        'Historical vehicle dock receipts, weighbridge gross/tare/net weights, produce counts, and staff audit approvals.',
      path: '/reports/inward-history',
      icon: <ArrowDownLeft className="w-5 h-5 text-blue-600" />,
      staffOnly: false,
    },
    {
      id: 'outward-history',
      title: 'Outward / Dispatch History',
      category: 'Fulfillment',
      description:
        'Sales dispatches, gate pass security departures, returns deductions, and net throughput tracking.',
      path: '/reports/outward-history',
      icon: <ArrowUpRight className="w-5 h-5 text-amber-600" />,
      staffOnly: false,
    },
    {
      id: 'booking-history',
      title: 'Booking & Reservation History',
      category: 'Capacity',
      description:
        'Advance commercial reservation contracts, allocation status, and remaining unexpired inward reservation holds.',
      path: '/reports/booking-history',
      icon: <CalendarCheck className="w-5 h-5 text-violet-600" />,
      staffOnly: false,
    },
    {
      id: 'stock-ledger',
      title: 'Stock Movement Ledger',
      category: 'Compliance',
      description:
        'Immutable compliance audit trail tracking all inward, outward, transfer, and adjustment displacements with actor attribution.',
      path: '/reports/stock-ledger',
      icon: <FileText className="w-5 h-5 text-rose-600" />,
      staffOnly: true,
    },
    {
      id: 'batch-ageing',
      title: 'Batch Storage Ageing',
      category: 'Inventory',
      description:
        'Elapsed days in storage categorized into deterministic storage buckets (0-30, 31-60, 61-90, 91-180, >180 days).',
      path: '/reports/batch-ageing',
      icon: <Clock className="w-5 h-5 text-teal-600" />,
      staffOnly: false,
    },
  ];

  // For customers, filter out or clearly mark staffOnly reports
  const visibleReports = reports.filter((r) => !isCustomer || !r.staffOnly);
  const restrictedReports = reports.filter((r) => isCustomer && r.staffOnly);

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
      {/* Page Title & Context Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 mb-8">
        <div>
          <div className="inline-flex items-center space-x-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-brand-50 text-brand-800 border border-brand-200 mb-2">
            <BarChart3 className="w-3.5 h-3.5 text-brand-600" />
            <span>Operational & Financial Reporting</span>
          </div>
          <h1 className="text-3xl font-bold tracking-tight text-slate-900">
            Reporting & Analytics Subsystem
          </h1>
          <p className="mt-1 text-sm text-slate-600 max-w-2xl">
            Real-time, set-oriented operational statements and compliance audits. Export bounded CSV statements
            with automated formula injection protection and tenant sandboxing.
          </p>
        </div>

        {/* Current Active Role Pill */}
        <div className="flex items-center space-x-2 px-3 py-2 bg-white border border-slate-200 rounded-lg shadow-sm shrink-0">
          <Shield className="w-4 h-4 text-slate-500" />
          <div className="text-xs">
            <span className="text-slate-500">Active Role: </span>
            <span className="font-bold text-slate-800">{role}</span>
          </div>
        </div>
      </div>

      {/* Grid of Available Reports */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
        {visibleReports.map((report) => (
          <Link
            key={report.id}
            to={report.path}
            className="group bg-white border border-slate-200 hover:border-slate-400 rounded-xl p-5 shadow-sm hover:shadow transition-all flex flex-col justify-between"
          >
            <div>
              <div className="flex items-center justify-between mb-3">
                <div className="w-10 h-10 rounded-lg bg-slate-50 border border-slate-100 flex items-center justify-center group-hover:scale-105 transition-transform">
                  {report.icon}
                </div>
                <div className="flex items-center space-x-1.5">
                  <span className="text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                    {report.category}
                  </span>
                  {report.staffOnly ? (
                    <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200">
                      Staff Only
                    </span>
                  ) : (
                    <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-brand-50 text-brand-700 border border-brand-200">
                      Customer Safe
                    </span>
                  )}
                </div>
              </div>

              <h2 className="text-base font-bold text-slate-900 group-hover:text-brand-700 transition-colors">
                {report.title}
              </h2>
              <p className="mt-1.5 text-xs text-slate-600 leading-relaxed">
                {report.description}
              </p>
            </div>

            <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-xs font-semibold text-slate-700 group-hover:text-slate-900">
              <span>View Statement</span>
              <ArrowRight className="w-4 h-4 text-slate-400 group-hover:text-brand-600 group-hover:translate-x-1 transition-all" />
            </div>
          </Link>
        ))}
      </div>

      {/* Restricted Reports Section (Visible only to Customers as an educational indicator) */}
      {isCustomer && restrictedReports.length > 0 && (
        <div className="mt-10 pt-6 border-t border-slate-200">
          <div className="flex items-center space-x-2 text-xs font-semibold text-slate-500 mb-3 uppercase tracking-wider">
            <Lock className="w-3.5 h-3.5 text-slate-400" />
            <span>Internal Facilities & Compliance Reports (Restricted)</span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {restrictedReports.map((report) => (
              <div
                key={report.id}
                className="bg-slate-50/80 border border-slate-200 rounded-lg p-4 opacity-75 flex items-start space-x-3"
              >
                <div className="w-8 h-8 rounded bg-slate-200/60 flex items-center justify-center shrink-0 text-slate-500">
                  <Lock className="w-4 h-4" />
                </div>
                <div>
                  <div className="flex items-center space-x-2">
                    <span className="text-xs font-bold text-slate-700">{report.title}</span>
                    <span className="text-[10px] font-semibold px-1.5 py-0.2 rounded bg-amber-100 text-amber-800">
                      Internal Staff
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-500 leading-relaxed">
                    {report.description}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
