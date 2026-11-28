import React, { useState } from 'react';
import {
  User as UserIcon,
  Shield,
  Building,
  Mail,
  Calendar,
  Copy,
  Check,
  IdCard,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { Badge, BadgeVariant } from '../../components/common/Badge';
import { UserRole } from '../../types/auth';

export const UserProfilePage: React.FC = () => {
  const { user } = useAuth();
  const [copiedId, setCopiedId] = useState(false);

  const handleCopyId = () => {
    if (user?.registration_id) {
      navigator.clipboard.writeText(user.registration_id);
      setCopiedId(true);
      setTimeout(() => setCopiedId(false), 2000);
    }
  };

  const roleBadgeVariant = (role?: UserRole): BadgeVariant => {
    switch (role) {
      case 'SUPER_ADMIN':
        return 'danger';
      case 'OWNER':
        return 'accent';
      case 'WAREHOUSE_MANAGER':
        return 'warning';
      case 'STAFF':
        return 'info';
      case 'CUSTOMER':
        return 'success';
      default:
        return 'neutral';
    }
  };

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      {/* Header Banner */}
      <div className="bg-white p-6 sm:p-8 rounded-2xl border border-slate-200/80 shadow-xs">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <div className="h-16 w-16 rounded-2xl bg-slate-900 flex items-center justify-center text-emerald-400 shadow-md">
              <UserIcon className="h-8 w-8" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-xl font-bold tracking-tight text-slate-900">
                  {user?.full_name || 'Authorized User'}
                </h1>
                <Badge variant={roleBadgeVariant(user?.role)} size="sm">
                  {user?.role?.replace('_', ' ') || 'STAFF'}
                </Badge>
              </div>
              <p className="text-xs text-slate-500 mt-1 flex items-center gap-1.5">
                <Mail className="h-3.5 w-3.5" />
                <span>{user?.email}</span>
              </p>
            </div>
          </div>

          {/* Registration ID Spotlight Card */}
          <div className="bg-slate-50 border border-slate-200/90 rounded-xl p-3.5 flex flex-col justify-center min-w-56">
            <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-1 flex items-center gap-1">
              <IdCard className="h-3 w-3 text-emerald-600" />
              <span>Permanent Registration ID</span>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="font-mono text-sm font-bold text-slate-900">
                {user?.registration_id || 'Not Assigned'}
              </span>
              <button
                onClick={handleCopyId}
                title="Copy Registration ID"
                className="p-1 rounded-md text-slate-500 hover:text-slate-800 hover:bg-slate-200/60 transition-colors"
              >
                {copiedId ? (
                  <Check className="h-3.5 w-3.5 text-emerald-600" />
                ) : (
                  <Copy className="h-3.5 w-3.5" />
                )}
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Account Details Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Identity & Tenancy Card */}
        <div className="bg-white p-6 rounded-2xl border border-slate-200/80 shadow-xs space-y-4">
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-400 border-b border-slate-100 pb-3">
            <Building className="h-4 w-4 text-slate-500" />
            <span>Organization Context</span>
          </div>

          <div className="space-y-3 text-xs">
            <div>
              <span className="text-slate-400 block text-[11px]">Organization UUID</span>
              <span className="font-mono text-slate-800 font-medium break-all">
                {user?.organization_id}
              </span>
            </div>

            {user?.customer_id && (
              <div>
                <span className="text-slate-400 block text-[11px]">Customer Entity Link</span>
                <span className="font-mono text-slate-800 font-medium break-all">
                  {user.customer_id}
                </span>
              </div>
            )}

            <div>
              <span className="text-slate-400 block text-[11px]">Account Status</span>
              <div className="mt-0.5">
                {user?.is_active ? (
                  <Badge variant="success" size="sm" dot>
                    Active & Authorized
                  </Badge>
                ) : (
                  <Badge variant="danger" size="sm" dot>
                    Suspended
                  </Badge>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* Security & Access Invariants */}
        <div className="bg-white p-6 rounded-2xl border border-slate-200/80 shadow-xs space-y-4">
          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-400 border-b border-slate-100 pb-3">
            <Shield className="h-4 w-4 text-emerald-600" />
            <span>Security & Session Invariants</span>
          </div>

          <div className="space-y-3 text-xs">
            <div>
              <span className="text-slate-400 block text-[11px]">Session Authentication</span>
              <span className="text-slate-700 font-medium">
                Short-lived JWT (15-min) + HttpOnly Opaque Refresh Token
              </span>
            </div>

            <div>
              <span className="text-slate-400 block text-[11px]">Registration Timestamp</span>
              <span className="text-slate-700 font-medium flex items-center gap-1.5 mt-0.5">
                <Calendar className="h-3.5 w-3.5 text-slate-400" />
                {user?.created_at
                  ? new Date(user.created_at).toLocaleString()
                  : 'System Initialized'}
              </span>
            </div>

            <div>
              <span className="text-slate-400 block text-[11px]">Credential Protection</span>
              <span className="text-slate-700 font-medium">
                Argon2id Salted Hash (Never stored or transmitted in plaintext)
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
