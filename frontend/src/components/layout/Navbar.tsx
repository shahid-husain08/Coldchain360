import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  Snowflake,
  ShieldCheck,
  Activity,
  FileBarChart,
  UserCheck,
  Home,
} from 'lucide-react';
import { HealthResponse } from '../../services/api';
import { useAuth, UserRole } from '../../context/AuthContext';

interface NavbarProps {
  health: HealthResponse | null;
  loading: boolean;
  error: string | null;
}

export const Navbar: React.FC<NavbarProps> = ({ health, loading, error }) => {
  const location = useLocation();
  const { user, role, switchSimulatedRole } = useAuth();

  const isReportsActive = location.pathname.startsWith('/reports');
  const isOverviewActive = location.pathname === '/';

  return (
    <header className="sticky top-0 z-50 bg-white/95 backdrop-blur border-b border-slate-200">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex justify-between items-center h-16">
          {/* Left Side: Logo & Navigation Links */}
          <div className="flex items-center space-x-8">
            <Link to="/" className="flex items-center space-x-3 group">
              <div className="flex items-center justify-center w-9 h-9 rounded-lg bg-slate-900 text-brand-400 group-hover:bg-slate-800 transition-colors">
                <Snowflake className="w-5 h-5 text-emerald-400" />
              </div>
              <div>
                <span className="text-lg font-bold tracking-tight text-slate-900">
                  ColdChain<span className="text-emerald-600">360</span>
                </span>
                <span className="hidden sm:inline-block ml-2 text-xs font-semibold px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                  SaaS v0.1.0-MVP
                </span>
              </div>
            </Link>

            {/* Nav Links */}
            <nav className="hidden md:flex items-center space-x-1">
              <Link
                to="/"
                className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                  isOverviewActive
                    ? 'bg-slate-100 text-slate-900 font-semibold'
                    : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
                }`}
              >
                <Home className="w-3.5 h-3.5" />
                <span>Overview</span>
              </Link>
              <Link
                to="/reports"
                className={`flex items-center space-x-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                  isReportsActive
                    ? 'bg-emerald-50 text-emerald-800 font-semibold border border-emerald-200/60'
                    : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
                }`}
              >
                <FileBarChart className="w-3.5 h-3.5 text-emerald-600" />
                <span>Reports & Analytics</span>
              </Link>
            </nav>
          </div>

          {/* Right Side: Role Switcher & Live API Health */}
          <div className="flex items-center space-x-3">
            {/* Simulated Role Switcher (Development Only) */}
            {import.meta.env.DEV && (
              <div className="flex items-center space-x-2 px-2.5 py-1 bg-amber-50/80 border border-amber-200/80 rounded-lg">
                <UserCheck className="w-3.5 h-3.5 text-amber-600" />
                <span className="text-[10px] font-bold text-amber-700 bg-amber-100 px-1 py-0.2 rounded hidden sm:inline">
                  DEV
                </span>
                <select
                  value={role}
                  onChange={(e) => switchSimulatedRole(e.target.value as UserRole)}
                  className="text-xs font-medium bg-transparent text-slate-800 focus:outline-none cursor-pointer"
                  title={`Simulated Dev Role (Active: ${user?.full_name || 'Staff'})`}
                >
                  <option value="STAFF">STAFF (Auditor / Full View)</option>
                  <option value="OWNER">OWNER (Tenant Admin)</option>
                  <option value="WAREHOUSE_MANAGER">WAREHOUSE_MANAGER</option>
                  <option value="CUSTOMER">CUSTOMER (Masked / Isolated)</option>
                </select>
              </div>
            )}

            <div className="hidden xl:flex items-center space-x-2 text-xs text-slate-500 font-medium border-l border-slate-200 pl-3">
              <ShieldCheck className="w-4 h-4 text-emerald-600" />
              <span>Phase 3E: UI Suite</span>
            </div>

            {/* Live API Health Pill */}
            <div className="flex items-center space-x-2 px-3 py-1.5 rounded-full border text-xs font-medium bg-slate-50">
              <Activity className="w-3.5 h-3.5 text-slate-400" />
              <span className="text-slate-600 hidden sm:inline">API:</span>
              {loading ? (
                <span className="flex items-center space-x-1.5 text-slate-500">
                  <span className="w-2 h-2 rounded-full bg-slate-400 animate-pulse"></span>
                  <span>Connecting...</span>
                </span>
              ) : health ? (
                <span className="flex items-center space-x-1.5 text-emerald-700 font-semibold">
                  <span className="w-2 h-2 rounded-full bg-emerald-500"></span>
                  <span>Online ({health.environment})</span>
                </span>
              ) : (
                <span className="flex items-center space-x-1.5 text-amber-600 font-medium" title={error || 'Offline'}>
                  <span className="w-2 h-2 rounded-full bg-amber-500"></span>
                  <span>Standby</span>
                </span>
              )}
            </div>
          </div>
        </div>
      </div>
    </header>
  );
};
