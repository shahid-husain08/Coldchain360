import React, { useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  Boxes,
  CalendarCheck,
  LogOut,
  Snowflake,
  UserCheck,
  Menu,
  X,
  LayoutDashboard,
  ArrowDownToLine,
  Truck,
  FileText,
  CreditCard,
  FileSpreadsheet,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { Badge } from '../common/Badge';
import { useIdleTimeout } from '../../hooks/useIdleTimeout';

interface PortalNavItem {
  name: string;
  to: string;
  icon: React.ComponentType<{ className?: string }>;
  end?: boolean;
}

const customerNav: PortalNavItem[] = [
  { name: 'Portal Overview', to: '/portal', icon: LayoutDashboard, end: true },
  { name: 'My Produce Stock', to: '/portal/stock', icon: Boxes },
  { name: 'My Bookings', to: '/portal/bookings', icon: CalendarCheck },
  { name: 'Inward History', to: '/portal/inward', icon: ArrowDownToLine },
  { name: 'Withdrawal Orders', to: '/portal/orders', icon: Truck },
  { name: 'Invoices & Credits', to: '/portal/invoices', icon: FileText },
  { name: 'Payments & Receipts', to: '/portal/payments', icon: CreditCard },
  { name: 'Account Statement', to: '/portal/statement', icon: FileSpreadsheet },
];

export const PortalLayout: React.FC = () => {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  // SEC-04: 15-minute customer portal inactivity timeout with server refresh revocation
  useIdleTimeout({
    enabled: !!user && user.role === 'CUSTOMER',
    timeoutMs: Number(import.meta.env.VITE_IDLE_TIMEOUT_MS) || 15 * 60 * 1000,
    onTimeout: async () => {
      await logout();
      navigate('/login?session_expired=true', { replace: true });
    },
  });

  const handleLogout = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  const navLinkClasses = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-3 px-3.5 py-2.5 text-xs font-medium rounded-xl transition-colors ${isActive
      ? 'bg-emerald-600 text-white shadow-sm'
      : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
    }`;

  return (
    <div className="min-h-screen bg-slate-50 flex">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex lg:flex-col w-64 bg-white border-r border-slate-200/80 p-4 shrink-0 justify-between print:hidden">
        <div>
          {/* Brand */}
          <div className="flex items-center gap-2.5 px-3 py-2 mb-6">
            <div className="h-9 w-9 rounded-xl bg-emerald-600 flex items-center justify-center text-white shadow-sm">
              <Snowflake className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight text-slate-900 leading-none">
                ColdChain360
              </div>
              <div className="text-[10px] text-emerald-700 font-medium mt-0.5">Customer Portal</div>
            </div>
          </div>

          {/* Navigation */}
          <div className="mb-6">
            <h3 className="px-3 text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-2">
              Customer Self-Service
            </h3>
            <nav className="space-y-1">
              {customerNav.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    className={navLinkClasses}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span>{item.name}</span>
                  </NavLink>
                );
              })}
            </nav>
          </div>
        </div>

        {/* User Account & Logout */}
        <div className="pt-4 border-t border-slate-100 px-2">
          <div className="flex items-center justify-between mb-3">
            <div className="min-w-0 flex-1">
              <div className="text-xs font-semibold text-slate-900 truncate">
                {user?.full_name || 'Customer'}
              </div>
              <div className="text-[11px] text-slate-400 truncate">{user?.email}</div>
            </div>
            <Badge variant="accent" size="sm">
              CUSTOMER
            </Badge>
          </div>
          <button
            onClick={handleLogout}
            className="flex items-center justify-center gap-2 w-full px-3 py-2 text-xs font-medium text-rose-600 hover:text-rose-700 hover:bg-rose-50 rounded-xl transition-colors border border-rose-100"
          >
            <LogOut className="h-3.5 w-3.5" />
            <span>Sign Out</span>
          </button>
        </div>
      </aside>

      {/* Mobile Drawer Backdrop */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-40 bg-slate-900/40 backdrop-blur-sm lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
        />
      )}

      {/* Mobile Drawer */}
      <div
        className={`fixed inset-y-0 left-0 z-50 w-72 bg-white p-4 flex flex-col justify-between transform transition-transform duration-300 ease-in-out lg:hidden shadow-2xl ${mobileMenuOpen ? 'translate-x-0' : '-translate-x-full'
          }`}
      >
        <div>
          <div className="flex items-center justify-between px-3 py-2 mb-6">
            <div className="flex items-center gap-2.5">
              <div className="h-8 w-8 rounded-xl bg-emerald-600 flex items-center justify-center text-white">
                <Snowflake className="h-4 w-4" />
              </div>
              <span className="text-sm font-bold text-slate-900">ColdChain360</span>
            </div>
            <button
              onClick={() => setMobileMenuOpen(false)}
              className="p-1 rounded-lg text-slate-400 hover:text-slate-600"
            >
              <X className="h-5 w-5" />
            </button>
          </div>

          <nav className="space-y-1">
            {customerNav.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  onClick={() => setMobileMenuOpen(false)}
                  className={navLinkClasses}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{item.name}</span>
                </NavLink>
              );
            })}
          </nav>
        </div>

        <div className="pt-4 border-t border-slate-100 px-2">
          <div className="mb-3">
            <div className="text-xs font-semibold text-slate-900">{user?.full_name}</div>
            <div className="text-[11px] text-slate-400">{user?.email}</div>
          </div>
          <button
            onClick={handleLogout}
            className="flex items-center justify-center gap-2 w-full px-3 py-2 text-xs font-medium text-rose-600 hover:bg-rose-50 rounded-xl transition-colors border border-rose-100"
          >
            <LogOut className="h-3.5 w-3.5" />
            <span>Sign Out</span>
          </button>
        </div>
      </div>

      {/* Main Content Viewport */}
      <div className="flex-1 flex flex-col min-w-0 overflow-y-auto">
        {/* Mobile Header */}
        <header className="lg:hidden bg-white border-b border-slate-200/80 px-4 py-3 flex items-center justify-between sticky top-0 z-30 print:hidden">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileMenuOpen(true)}
              className="p-1.5 rounded-lg text-slate-600 hover:bg-slate-100"
            >
              <Menu className="h-5 w-5" />
              <span className="sr-only">Open navigation menu</span>
            </button>
            <span className="text-sm font-bold text-slate-900">ColdChain360 Portal</span>
          </div>
          <Badge variant="accent" size="sm">
            CUSTOMER
          </Badge>
        </header>

        {/* Desktop Header bar */}
        <header className="hidden lg:flex bg-white/70 backdrop-blur-md border-b border-slate-200/80 px-8 py-3.5 items-center justify-between sticky top-0 z-20 print:hidden">
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <UserCheck className="h-3.5 w-3.5 text-emerald-600" />
            <span>Customer Self-Service Account</span>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-xs text-slate-500 font-medium">Customer:</span>
            <span className="text-xs font-semibold text-slate-800">{user?.full_name}</span>
          </div>
        </header>

        {/* Page Content */}
        <main className="p-4 sm:p-6 lg:p-8 flex-1 max-w-7xl w-full mx-auto print:p-0 print:max-w-none">
          <Outlet />
        </main>
      </div>
    </div>
  );
};

