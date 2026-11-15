import React from 'react';
import { FileQuestion, Home } from 'lucide-react';
import { Link } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { Button } from '../components/common';

export const NotFoundPage: React.FC = () => {
  const { isAuthenticated, role } = useAuth();

  const homePath = !isAuthenticated ? '/login' : role === 'CUSTOMER' ? '/portal' : '/dashboard';

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
      <div className="max-w-md w-full bg-white rounded-2xl shadow-sm border border-slate-200 p-8 text-center">
        <div className="inline-flex items-center justify-center h-14 w-14 rounded-full bg-slate-100 text-slate-500 mb-4 border border-slate-200">
          <FileQuestion className="h-7 w-7" />
        </div>
        <h2 className="text-xl font-bold text-slate-900">Page Not Found</h2>
        <p className="mt-2 text-xs sm:text-sm text-slate-500 leading-relaxed">
          The requested route does not exist or has been relocated within the warehouse management system.
        </p>

        <div className="mt-6">
          <Link to={homePath}>
            <Button variant="primary" size="md" leftIcon={<Home className="h-4 w-4" />} className="w-full">
              Back to System Home
            </Button>
          </Link>
        </div>
      </div>
    </div>
  );
};
