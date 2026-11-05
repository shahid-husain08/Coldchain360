import React from 'react';
import { Snowflake, ShieldCheck, Activity } from 'lucide-react';
import { HealthResponse } from '../../services/api';

interface NavbarProps {
  health: HealthResponse | null;
  loading: boolean;
  error: string | null;
}

export const Navbar: React.FC<NavbarProps> = ({ health, loading, error }) => {
  return (
    <header className="sticky top-0 z-50 bg-white/95 backdrop-blur border-b border-slate-200">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="flex justify-between items-center h-16">
          {/* Logo & Product Title */}
          <div className="flex items-center space-x-3">
            <div className="flex items-center justify-center w-9 h-9 rounded-lg bg-slate-900 text-brand-400">
              <Snowflake className="w-5 h-5" />
            </div>
            <div>
              <span className="text-lg font-bold tracking-tight text-slate-900">
                ColdChain<span className="text-brand-600">360</span>
              </span>
              <span className="hidden sm:inline-block ml-2 text-xs font-semibold px-2 py-0.5 rounded bg-slate-100 text-slate-600">
                SaaS v0.1.0-MVP
              </span>
            </div>
          </div>

          {/* Right Side: Environment & Live API Health */}
          <div className="flex items-center space-x-4">
            <div className="hidden md:flex items-center space-x-2 text-xs text-slate-500 font-medium border-r border-slate-200 pr-4">
              <ShieldCheck className="w-4 h-4 text-slate-400" />
              <span>Phase 1A: Foundation</span>
            </div>

            {/* Live API Health Pill */}
            <div className="flex items-center space-x-2 px-3 py-1.5 rounded-full border text-xs font-medium bg-slate-50">
              <Activity className="w-3.5 h-3.5 text-slate-400" />
              <span className="text-slate-600">API:</span>
              {loading ? (
                <span className="flex items-center space-x-1.5 text-slate-500">
                  <span className="w-2 h-2 rounded-full bg-slate-400 animate-pulse"></span>
                  <span>Connecting...</span>
                </span>
              ) : health ? (
                <span className="flex items-center space-x-1.5 text-brand-700 font-semibold">
                  <span className="w-2 h-2 rounded-full bg-brand-500"></span>
                  <span>Online ({health.environment})</span>
                </span>
              ) : (
                <span className="flex items-center space-x-1.5 text-amber-600 font-medium" title={error || 'Offline'}>
                  <span className="w-2 h-2 rounded-full bg-amber-500"></span>
                  <span>Offline / Standby</span>
                </span>
              )}
            </div>
          </div>
        </div>
      </div>
    </header>
  );
};

