import React, { useState } from 'react';
import { 
  Warehouse, 
  Layers, 
  CheckCircle2, 
  ArrowRight, 
  Database, 
  Server, 
  Sparkles, 
  Scale, 
  FileCheck,
  RefreshCw
} from 'lucide-react';
import { HealthResponse, checkHealth } from '../services/api';

interface WelcomePageProps {
  health: HealthResponse | null;
  loading: boolean;
  error: string | null;
  onRefreshHealth: () => void;
}

export const WelcomePage: React.FC<WelcomePageProps> = ({ 
  health, 
  loading, 
  error, 
  onRefreshHealth 
}) => {
  const [testingEndpoint, setTestingEndpoint] = useState(false);
  const [customTestResult, setCustomTestResult] = useState<string | null>(null);

  const handleTestPing = async () => {
    setTestingEndpoint(true);
    setCustomTestResult(null);
    try {
      const res = await checkHealth();
      setCustomTestResult(`HTTP 200 OK — Service: ${res.service} v${res.version} [DB: ${res.database}]`);
    } catch (err: any) {
      setCustomTestResult(`Connection Failed: ${err.message}`);
    } finally {
      setTestingEndpoint(false);
    }
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-10">
      
      {/* Top Banner / Hero */}
      <div className="bg-white border border-slate-200 rounded-xl p-8 shadow-sm mb-8">
        <div className="max-w-3xl">
          <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full text-xs font-semibold bg-brand-50 text-brand-800 border border-brand-200 mb-4">
            <Sparkles className="w-3.5 h-3.5 text-brand-600" />
            <span>Phase 1A: Foundation & Scaffolding Complete</span>
          </div>
          <h1 className="text-3xl sm:text-4xl font-bold tracking-tight text-slate-900 mb-3">
            Cold Storage Management SaaS
          </h1>
          <p className="text-base text-slate-600 leading-relaxed mb-6">
            Welcome to the new ColdChain360 application foundation. Built from the ground up to replace legacy single-tier systems with an auditable, multi-tenant, batch-accurate cold storage operations platform.
          </p>

          <div className="flex flex-wrap items-center gap-3">
            <button 
              onClick={handleTestPing}
              disabled={testingEndpoint}
              className="inline-flex items-center px-4 py-2 text-sm font-medium rounded-lg shadow-sm text-white bg-slate-900 hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-slate-900 transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-4 h-4 mr-2 ${testingEndpoint ? 'animate-spin' : ''}`} />
              {testingEndpoint ? 'Pinging API...' : 'Test Backend Connection'}
            </button>

            <a 
              href="http://localhost:8000/api/v1/docs" 
              target="_blank" 
              rel="noreferrer"
              className="inline-flex items-center px-4 py-2 text-sm font-medium rounded-lg text-slate-700 bg-slate-100 hover:bg-slate-200 border border-slate-200 transition-colors"
            >
              <span>Swagger API Docs</span>
              <ArrowRight className="w-4 h-4 ml-2 text-slate-500" />
            </a>
          </div>

          {customTestResult && (
            <div className={`mt-4 p-3 rounded-lg text-xs font-mono border ${
              customTestResult.startsWith('HTTP 200') 
                ? 'bg-brand-50 text-brand-900 border-brand-200' 
                : 'bg-rose-50 text-rose-900 border-rose-200'
            }`}>
              {customTestResult}
            </div>
          )}
        </div>
      </div>

      {/* Backend Health Diagnostics Card */}
      <div className="bg-white border border-slate-200 rounded-xl p-6 shadow-sm mb-8">
        <div className="flex justify-between items-center mb-4">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-500 flex items-center">
            <Server className="w-4 h-4 mr-2 text-slate-400" />
            Infrastructure Status Diagnostics
          </h2>
          <button 
            onClick={onRefreshHealth} 
            className="text-xs text-brand-700 hover:text-brand-800 font-medium inline-flex items-center"
          >
            <RefreshCw className="w-3.5 h-3.5 mr-1" /> Refresh
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="p-4 rounded-lg bg-slate-50 border border-slate-100">
            <span className="text-xs text-slate-500 font-medium block mb-1">FastAPI Service</span>
            <span className="text-sm font-bold text-slate-900">
              {loading ? 'Checking...' : health ? health.service : 'Offline'}
            </span>
          </div>

          <div className="p-4 rounded-lg bg-slate-50 border border-slate-100">
            <span className="text-xs text-slate-500 font-medium block mb-1">API Version</span>
            <span className="text-sm font-bold text-slate-900 font-mono">
              {loading ? '...' : health ? `v${health.version}` : 'v0.1.0'}
            </span>
          </div>

          <div className="p-4 rounded-lg bg-slate-50 border border-slate-100">
            <span className="text-xs text-slate-500 font-medium block mb-1">Environment</span>
            <span className="text-sm font-bold text-slate-900 capitalize">
              {loading ? '...' : health ? health.environment : 'local'}
            </span>
          </div>

          <div className="p-4 rounded-lg bg-slate-50 border border-slate-100">
            <span className="text-xs text-slate-500 font-medium block mb-1">PostgreSQL Link</span>
            <span className={`text-sm font-bold flex items-center ${
              health?.database === 'connected' ? 'text-brand-700' : 'text-slate-600'
            }`}>
              <Database className="w-3.5 h-3.5 mr-1.5" />
              {loading ? 'Probing...' : health ? health.database : error ? 'Database pending' : 'Ready'}
            </span>
          </div>
        </div>
      </div>

      {/* Architecture Refinements & Roadmap Status Table */}
      <div className="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-sm">
        <div className="px-6 py-4 border-b border-slate-200 bg-slate-50/50 flex justify-between items-center">
          <h2 className="text-sm font-semibold text-slate-900 flex items-center">
            <Layers className="w-4 h-4 mr-2 text-slate-500" />
            Phase Implementation & Refinement Tracking
          </h2>
          <span className="text-xs font-medium text-slate-500">Fast-Track Delivery</span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-slate-500 uppercase tracking-wider font-semibold">
                <th className="py-3 px-6">Deliverable / Component</th>
                <th className="py-3 px-6">Target Specification</th>
                <th className="py-3 px-6">Status</th>
                <th className="py-3 px-6 text-right">Phase</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-slate-700">
              <tr>
                <td className="py-3.5 px-6 font-medium text-slate-900 flex items-center space-x-2">
                  <CheckCircle2 className="w-4 h-4 text-brand-600" />
                  <span>Backend & Frontend Scaffolding</span>
                </td>
                <td className="py-3.5 px-6">FastAPI, React + TypeScript + Vite, Tailwind CSS, Centralized Config</td>
                <td className="py-3.5 px-6">
                  <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-brand-50 text-brand-800 border border-brand-200">
                    Ready (1A)
                  </span>
                </td>
                <td className="py-3.5 px-6 text-right font-mono text-slate-500">Phase 1A</td>
              </tr>

              <tr>
                <td className="py-3.5 px-6 font-medium text-slate-900 flex items-center space-x-2">
                  <CheckCircle2 className="w-4 h-4 text-brand-600" />
                  <span>Docker & Orchestration</span>
                </td>
                <td className="py-3.5 px-6">Dockerfiles, Docker Compose, PostgreSQL 16 volume, Health Checks</td>
                <td className="py-3.5 px-6">
                  <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-brand-50 text-brand-800 border border-brand-200">
                    Ready (1A)
                  </span>
                </td>
                <td className="py-3.5 px-6 text-right font-mono text-slate-500">Phase 1A</td>
              </tr>

              <tr>
                <td className="py-3.5 px-6 font-medium text-slate-900 flex items-center space-x-2">
                  <Warehouse className="w-4 h-4 text-slate-400" />
                  <span>Database Models & Migrations</span>
                </td>
                <td className="py-3.5 px-6">SQLAlchemy 2, Alembic, Multi-tenant schemas, Slot capacities with defined units</td>
                <td className="py-3.5 px-6">
                  <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-amber-50 text-amber-800 border border-amber-200">
                    Next Deliverable
                  </span>
                </td>
                <td className="py-3.5 px-6 text-right font-mono text-slate-500">Phase 1B</td>
              </tr>

              <tr>
                <td className="py-3.5 px-6 font-medium text-slate-900 flex items-center space-x-2">
                  <Scale className="w-4 h-4 text-slate-400" />
                  <span>Auth, RBAC & Tenant Isolation</span>
                </td>
                <td className="py-3.5 px-6">JWT auth, Owner/Manager/Staff/Customer roles, Scoped tenant dependencies, Pytest tests</td>
                <td className="py-3.5 px-6">
                  <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-slate-100 text-slate-600">
                    Planned
                  </span>
                </td>
                <td className="py-3.5 px-6 text-right font-mono text-slate-500">Phase 1C</td>
              </tr>

              <tr>
                <td className="py-3.5 px-6 font-medium text-slate-900 flex items-center space-x-2">
                  <FileCheck className="w-4 h-4 text-slate-400" />
                  <span>Batch Inventory & Append-Only Movement Ledger</span>
                </td>
                <td className="py-3.5 px-6">Decoupled batch locations, explicit capacity units, non-negative enforcement</td>
                <td className="py-3.5 px-6">
                  <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-slate-100 text-slate-600">
                    Planned
                  </span>
                </td>
                <td className="py-3.5 px-6 text-right font-mono text-slate-500">Phase 2</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

    </div>
  );
};

