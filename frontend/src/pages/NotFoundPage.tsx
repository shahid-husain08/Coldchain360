import React from 'react';
import { Link } from 'react-router-dom';
import { Home } from 'lucide-react';

export const NotFoundPage: React.FC = () => {
  return (
    <div className="max-w-md mx-auto my-20 p-8 text-center bg-white border border-slate-200 rounded-xl shadow-sm">
      <h1 className="text-4xl font-extrabold text-slate-900 mb-2 font-mono">404</h1>
      <p className="text-slate-600 mb-6 text-sm">The page you are looking for does not exist.</p>
      <Link 
        to="/" 
        className="inline-flex items-center px-4 py-2 text-sm font-medium rounded-lg text-white bg-slate-900 hover:bg-slate-800 transition-colors"
      >
        <Home className="w-4 h-4 mr-2" />
        Back to Welcome Page
      </Link>
    </div>
  );
};

