import React from 'react';

export const Footer: React.FC = () => {
  return (
    <footer className="bg-white border-t border-slate-200 mt-auto py-6">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row justify-between items-center text-xs text-slate-500 gap-2">
        <p>© 2026 ColdChain360. Next-Gen Multi-Tenant Cold Storage Management SaaS.</p>
        <div className="flex space-x-6 text-slate-400">
          <span>React 18 + Vite</span>
          <span>•</span>
          <span>FastAPI + SQLAlchemy 2</span>
          <span>•</span>
          <span>PostgreSQL 16</span>
        </div>
      </div>
    </footer>
  );
};

