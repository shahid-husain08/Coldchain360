import React, { useState } from 'react';
import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import {
  LayoutDashboard,
  Warehouse,
  Users,
  CalendarCheck,
  PackagePlus,
  Boxes,
  Truck,
  Thermometer,
  FileSpreadsheet,
  Receipt,
  FileText,
  CreditCard,
  BarChart3,
  LogOut,
  Menu,
  X,
  Snowflake,
  Shield,
  UserCog,
  User as UserIcon,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { Badge } from '../common/Badge';

interface NavItem {
  name: string;
  to: string;
  icon: React.ComponentType<{ className?: string }>;
}

const operationalNav: NavItem[] = [
  { name: 'Dashboard', to: '/dashboard', icon: LayoutDashboard },
  { name: 'Warehouses', to: '/warehouses', icon: Warehouse },
  { name: 'Customers', to: '/customers', icon: Users },
  { name: 'Bookings', to: '/bookings', icon: CalendarCheck },
  { name: 'Inward (GRN)', to: '/inward', icon: PackagePlus },
  { name: 'Inventory & Slots', to: '/inventory', icon: Boxes },
  { name: 'Temperature Monitoring', to: '/temperature', icon: Thermometer },
  { name: 'Outward & Dispatches', to: '/outward', icon: Truck },
];

const commercialNav: NavItem[] = [
  { name: 'Tariffs & Contracts', to: '/commercial', icon: FileSpreadsheet },
  { name: 'Billing Runs', to: '/billing', icon: Receipt },
  { name: 'Invoices & Credits', to: '/invoices', icon: FileText },
  { name: 'Payment Receipts', to: '/payments', icon: CreditCard },
];

const analyticsNav: NavItem[] = [
  { name: 'Operational Reports', to: '/reports', icon: BarChart3 },
];

export const AppLayout: React.FC = () => {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const administrationNav: NavItem[] = [
    ...(user?.role === 'SUPER_ADMIN' || user?.role === 'OWNER'
      ? [{ name: 'User Management', to: '/users', icon: UserCog }]
      : []),
    { name: 'My Profile', to: '/profile', icon: UserIcon },
  ];

  const handleLogout = async () => {
    await logout();
    navigate('/login', { replace: true });
  };

  const roleBadgeVariant = (role?: string) => {
    switch (role) {
      case 'SUPER_ADMIN':
        return 'danger';
      case 'OWNER':
        return 'accent';
      case 'WAREHOUSE_MANAGER':
        return 'warning';
      case 'STAFF':
        return 'info';
      default:
        return 'neutral';
    }
  };

  const navLinkClasses = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-3 px-3 py-2 text-xs font-medium rounded-xl transition-colors ${
      isActive
        ? 'bg-slate-900 text-white shadow-sm'
        : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
    }`;

  const renderNavSection = (title: string, items: NavItem[]) => (
    <div className="mb-6">
      <h3 className="px-3 text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-2">
        {title}
      </h3>
      <nav className="space-y-1">
        {items.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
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
  );

  return (
    <div className="min-h-screen bg-slate-50 flex">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex lg:flex-col w-64 bg-white border-r border-slate-200/80 p-4 shrink-0 justify-between">
        <div>
          {/* Brand */}
          <div className="flex items-center gap-2.5 px-3 py-2 mb-6">
            <div className="h-9 w-9 rounded-xl bg-slate-900 flex items-center justify-center text-emerald-400 shadow-sm">
              <Snowflake className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight text-slate-900 leading-none">
                ColdChain360
              </div>
              <div className="text-[10px] text-slate-400 mt-0.5">Facility Portal</div>
            </div>
          </div>

          {/* Navigation Sections */}
          {renderNavSection('Warehouse Operations', operationalNav)}
          {renderNavSection('Commercial & Finance', commercialNav)}
          {renderNavSection('Analytics & Audit', analyticsNav)}
          {renderNavSection('Administration', administrationNav)}
        </div>

        {/* User Profile & Sign Out Footer */}
        <div className="pt-4 border-t border-slate-100 px-2">
          <NavLink
            to="/profile"
            className="flex items-center justify-between mb-3 p-1.5 -mx-1.5 rounded-xl hover:bg-slate-50 transition-colors group cursor-pointer"
            title="View User Profile"
          >
            <div className="min-w-0 flex-1">
              <div className="text-xs font-semibold text-slate-900 truncate group-hover:text-emerald-700">
                {user?.full_name || 'Staff User'}
              </div>
              <div className="text-[11px] text-slate-400 truncate">{user?.email}</div>
            </div>
            <Badge variant={roleBadgeVariant(user?.role)} size="sm">
              {user?.role?.replace('_', ' ') || 'STAFF'}
            </Badge>
          </NavLink>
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
        className={`fixed inset-y-0 left-0 z-50 w-72 bg-white p-4 flex flex-col justify-between transform transition-transform duration-300 ease-in-out lg:hidden shadow-2xl ${
          mobileMenuOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div>
          <div className="flex items-center justify-between px-3 py-2 mb-6">
            <div className="flex items-center gap-2.5">
              <div className="h-8 w-8 rounded-xl bg-slate-900 flex items-center justify-center text-emerald-400">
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

          {renderNavSection('Warehouse Operations', operationalNav)}
          {renderNavSection('Commercial & Finance', commercialNav)}
          {renderNavSection('Analytics & Audit', analyticsNav)}
          {renderNavSection('Administration', administrationNav)}
        </div>

        <div className="pt-4 border-t border-slate-100 px-2">
          <NavLink
            to="/profile"
            onClick={() => setMobileMenuOpen(false)}
            className="block mb-3 p-1.5 -mx-1.5 rounded-xl hover:bg-slate-50 transition-colors group cursor-pointer"
            title="View User Profile"
          >
            <div className="text-xs font-semibold text-slate-900 group-hover:text-emerald-700">
              {user?.full_name}
            </div>
            <div className="text-[11px] text-slate-400">{user?.email}</div>
          </NavLink>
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
        <header className="lg:hidden bg-white border-b border-slate-200/80 px-4 py-3 flex items-center justify-between sticky top-0 z-30">
          <div className="flex items-center gap-3">
            <button
              onClick={() => setMobileMenuOpen(true)}
              className="p-1.5 rounded-lg text-slate-600 hover:bg-slate-100"
            >
              <Menu className="h-5 w-5" />
              <span className="sr-only">Open navigation menu</span>
            </button>
            <span className="text-sm font-bold text-slate-900">ColdChain360</span>
          </div>
          <Badge variant={roleBadgeVariant(user?.role)} size="sm">
            {user?.role?.replace('_', ' ') || 'STAFF'}
          </Badge>
        </header>

        {/* Desktop Header bar */}
        <header className="hidden lg:flex bg-white/70 backdrop-blur-md border-b border-slate-200/80 px-8 py-3.5 items-center justify-between sticky top-0 z-20">
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <Shield className="h-3.5 w-3.5 text-emerald-600" />
            <span>Authorized Operations Environment</span>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-xs text-slate-500 font-medium">Role:</span>
            <Badge variant={roleBadgeVariant(user?.role)} size="md">
              {user?.role?.replace('_', ' ') || 'STAFF'}
            </Badge>
          </div>
        </header>

        {/* Page Content */}
        <main className="p-4 sm:p-6 lg:p-8 flex-1 max-w-7xl w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
};

