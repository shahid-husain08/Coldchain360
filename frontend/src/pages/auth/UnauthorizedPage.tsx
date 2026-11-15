import React from 'react';
import { ShieldAlert, ArrowLeft } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { Button } from '../../components/common';

export const UnauthorizedPage: React.FC = () => {
  const { user, role, logout } = useAuth();
  const navigate = useNavigate();

  const handleReturn = () => {
    if (role === 'CUSTOMER') {
      navigate('/portal', { replace: true });
    } else {
      navigate('/dashboard', { replace: true });
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
      <div className="max-w-md w-full bg-white rounded-2xl shadow-sm border border-slate-200 p-8 text-center">
        <div className="inline-flex items-center justify-center h-14 w-14 rounded-full bg-rose-50 text-rose-600 mb-4 border border-rose-100">
          <ShieldAlert className="h-7 w-7" />
        </div>
        <h2 className="text-xl font-bold text-slate-900">Access Restricted</h2>
        <p className="mt-2 text-xs sm:text-sm text-slate-500 leading-relaxed">
          Your account role (<span className="font-semibold text-slate-800">{role || 'GUEST'}</span>) does not have authorization to view this operational resource.
        </p>

        {user && (
          <div className="mt-4 p-3 bg-slate-50 rounded-xl border border-slate-100 text-xs text-slate-600">
            Signed in as <span className="font-medium text-slate-900">{user.email}</span>
          </div>
        )}

        <div className="mt-6 flex flex-col sm:flex-row gap-3">
          <Button
            variant="primary"
            size="md"
            leftIcon={<ArrowLeft className="h-4 w-4" />}
            onClick={handleReturn}
            className="flex-1"
          >
            Return to Dashboard
          </Button>
          <Button
            variant="outline"
            size="md"
            onClick={logout}
            className="flex-1"
          >
            Sign Out
          </Button>
        </div>
      </div>
    </div>
  );
};

