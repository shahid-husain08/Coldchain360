import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  Users,
  UserPlus,
  Search,
  Copy,
  Check,
  RefreshCw,
} from 'lucide-react';
import { userApi } from '../../api/userApi';
import { useAuth } from '../../context/AuthContext';
import { UserRole } from '../../types/auth';
import { UserListItem, UserCreatePayload } from '../../types/user';
import { Badge, BadgeVariant } from '../../components/common/Badge';
import { Button } from '../../components/common/Button';
import { Modal } from '../../components/common/Modal';
import { ConfirmDialog } from '../../components/common/ConfirmDialog';
import { useToast } from '../../components/common/Toast';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';

export const UserManagementPage: React.FC = () => {
  const { user: currentUser } = useAuth();
  const queryClient = useQueryClient();
  const toast = useToast();

  // Search & Filter State
  const [searchTerm, setSearchTerm] = useState('');
  const [roleFilter, setRoleFilter] = useState<UserRole | ''>('');
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [copiedId, setCopiedId] = useState<string | null>(null);

  // Modal & Drawer State
  const [isRegisterModalOpen, setIsRegisterModalOpen] = useState(false);
  const [statusTargetUser, setStatusTargetUser] = useState<UserListItem | null>(null);

  // Form State
  const [formFullName, setFormFullName] = useState('');
  const [formEmail, setFormEmail] = useState('');
  const [formPassword, setFormPassword] = useState('');
  const [formRole, setFormRole] = useState<UserRole>('STAFF');
  const [formOrgId, setFormOrgId] = useState('');
  const [formCustomerId, setFormCustomerId] = useState('');
  const [formError, setFormError] = useState<string | null>(null);

  const isSuperAdmin = currentUser?.role === 'SUPER_ADMIN';

  // Fetch Users
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['users', searchTerm, roleFilter, statusFilter],
    queryFn: () =>
      userApi.getUsers({
        search: searchTerm || undefined,
        role: roleFilter || undefined,
        is_active: statusFilter === '' ? undefined : statusFilter === 'true',
        limit: 100,
      }),
  });

  // Create User Mutation
  const createMutation = useMutation({
    mutationFn: (payload: UserCreatePayload) => userApi.createUser(payload),
    onSuccess: (newUser) => {
      queryClient.invalidateQueries({ queryKey: ['users'] });
      toast.success(
        'User Registered Successfully',
        `${newUser.full_name} (${newUser.registration_id}) has been created.`
      );
      setIsRegisterModalOpen(false);
      resetForm();
    },
    onError: (err: any) => {
      const msg = err.response?.data?.detail || err.message || 'Failed to register user.';
      setFormError(typeof msg === 'string' ? msg : JSON.stringify(msg));
    },
  });

  // Toggle Status Mutation
  const statusMutation = useMutation({
    mutationFn: ({ id, is_active }: { id: string; is_active: boolean }) =>
      userApi.updateUserStatus(id, is_active),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ['users'] });
      toast.success(
        'Status Updated',
        `User ${updated.full_name} is now ${updated.is_active ? 'Active' : 'Deactivated'}.`
      );
      setStatusTargetUser(null);
    },
    onError: (err: any) => {
      const msg = err.response?.data?.detail || err.message || 'Failed to update user status.';
      toast.error(
        'Action Prohibited',
        typeof msg === 'string' ? msg : JSON.stringify(msg)
      );
      setStatusTargetUser(null);
    },
  });

  const resetForm = () => {
    setFormFullName('');
    setFormEmail('');
    setFormPassword('');
    setFormRole(isSuperAdmin ? 'OWNER' : 'STAFF');
    setFormOrgId('');
    setFormCustomerId('');
    setFormError(null);
  };

  const handleCopyId = (regId: string) => {
    navigator.clipboard.writeText(regId);
    setCopiedId(regId);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const handleRegisterSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);

    if (!formFullName.trim() || !formEmail.trim() || !formPassword) {
      setFormError('Full name, email, and password are required.');
      return;
    }

    if (formPassword.length < 8) {
      setFormError('Password must be at least 8 characters long.');
      return;
    }

    if (isSuperAdmin && !formOrgId.trim()) {
      setFormError('Target organization ID is required for platform administrators.');
      return;
    }

    if (formRole === 'CUSTOMER' && !formCustomerId.trim()) {
      setFormError('Customer profile ID is required when creating a Customer account.');
      return;
    }

    createMutation.mutate({
      full_name: formFullName.trim(),
      email: formEmail.trim().toLowerCase(),
      password: formPassword,
      role: formRole,
      organization_id: isSuperAdmin ? formOrgId.trim() : undefined,
      customer_id: formRole === 'CUSTOMER' ? formCustomerId.trim() : undefined,
    });
  };

  const roleBadgeVariant = (role: UserRole): BadgeVariant => {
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

  const availableRoles = isSuperAdmin
    ? [
        { label: 'Organization Owner (OWNER)', value: 'OWNER' },
        { label: 'Warehouse Manager (WAREHOUSE_MANAGER)', value: 'WAREHOUSE_MANAGER' },
        { label: 'Operational Staff (STAFF)', value: 'STAFF' },
        { label: 'Customer (CUSTOMER)', value: 'CUSTOMER' },
      ]
    : [
        { label: 'Warehouse Manager (WAREHOUSE_MANAGER)', value: 'WAREHOUSE_MANAGER' },
        { label: 'Operational Staff (STAFF)', value: 'STAFF' },
        { label: 'Customer (CUSTOMER)', value: 'CUSTOMER' },
      ];

  return (
    <div className="space-y-6">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 bg-white p-6 rounded-2xl border border-slate-200/80 shadow-xs">
        <div>
          <div className="flex items-center gap-2.5">
            <div className="h-10 w-10 rounded-xl bg-slate-900 flex items-center justify-center text-emerald-400">
              <Users className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-xl font-bold tracking-tight text-slate-900">User Management</h1>
              <p className="text-xs text-slate-500 mt-0.5">
                {isSuperAdmin
                  ? 'Platform-wide user management, cross-tenant administration, and permanent registration audit.'
                  : 'Manage users, assign operational roles, and register customer logins within your organization.'}
              </p>
            </div>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button
            onClick={() => refetch()}
            variant="outline"
            size="sm"
            className="rounded-xl flex items-center gap-1.5"
          >
            <RefreshCw className="h-3.5 w-3.5 text-slate-500" />
            <span>Refresh</span>
          </Button>
          <Button
            onClick={() => {
              resetForm();
              setIsRegisterModalOpen(true);
            }}
            variant="primary"
            size="sm"
            className="rounded-xl flex items-center gap-1.5 bg-emerald-600 hover:bg-emerald-700 text-white"
          >
            <UserPlus className="h-4 w-4" />
            <span>Register User</span>
          </Button>
        </div>
      </div>

      {/* Filter and Search Bar */}
      <div className="bg-white p-4 rounded-2xl border border-slate-200/80 shadow-xs flex flex-col md:flex-row gap-3 items-stretch md:items-center justify-between">
        <div className="relative flex-1">
          <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-slate-400" />
          <input
            type="text"
            placeholder="Search by name, email, or Registration ID (e.g. CC360-USR-000001)..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full pl-9 pr-4 py-2 text-xs bg-slate-50 border border-slate-200 rounded-xl focus:bg-white focus:outline-hidden focus:ring-2 focus:ring-emerald-500/20 focus:border-emerald-500 transition-all text-slate-900"
          />
        </div>
        <div className="flex items-center gap-2">
          <select
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value as any)}
            className="text-xs py-2 px-3 bg-slate-50 border border-slate-200 rounded-xl text-slate-700 focus:outline-hidden focus:ring-2 focus:ring-emerald-500/20"
          >
            <option value="">All Roles</option>
            {isSuperAdmin && <option value="SUPER_ADMIN">SUPER ADMIN</option>}
            <option value="OWNER">OWNER</option>
            <option value="WAREHOUSE_MANAGER">WAREHOUSE MANAGER</option>
            <option value="STAFF">STAFF</option>
            <option value="CUSTOMER">CUSTOMER</option>
          </select>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="text-xs py-2 px-3 bg-slate-50 border border-slate-200 rounded-xl text-slate-700 focus:outline-hidden focus:ring-2 focus:ring-emerald-500/20"
          >
            <option value="">All Statuses</option>
            <option value="true">Active Only</option>
            <option value="false">Deactivated Only</option>
          </select>
        </div>
      </div>

      {/* Users Table */}
      <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden">
        {isLoading ? (
          <div className="p-12 flex justify-center items-center">
            <LoadingSpinner size="lg" />
          </div>
        ) : isError ? (
          <div className="p-12 text-center text-xs text-rose-600">
            Failed to load users. Please verify your permissions and try again.
          </div>
        ) : !data?.items.length ? (
          <div className="p-12 text-center">
            <Users className="h-8 w-8 text-slate-300 mx-auto mb-2" />
            <div className="text-sm font-semibold text-slate-900">No users found</div>
            <div className="text-xs text-slate-500 mt-1">
              Try adjusting your search criteria or register a new user account.
            </div>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-100 bg-slate-50/75 text-[11px] font-bold uppercase tracking-wider text-slate-500">
                  <th className="py-3 px-4">Registration ID</th>
                  <th className="py-3 px-4">User</th>
                  <th className="py-3 px-4">Role</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Registered Date</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {data.items.map((u) => {
                  const isCurrent = u.id === currentUser?.id;
                  const canDeactivate =
                    !isCurrent &&
                    (isSuperAdmin ||
                      (currentUser?.role === 'OWNER' &&
                        u.role !== 'OWNER' &&
                        u.role !== 'SUPER_ADMIN'));

                  return (
                    <tr key={u.id} className="hover:bg-slate-50/60 transition-colors">
                      <td className="py-3.5 px-4 font-mono font-medium text-slate-700">
                        <div className="flex items-center gap-1.5">
                          <span>{u.registration_id}</span>
                          <button
                            onClick={() => handleCopyId(u.registration_id)}
                            title="Copy Registration ID"
                            className="p-1 rounded-md text-slate-400 hover:text-slate-600 hover:bg-slate-100 transition-colors"
                          >
                            {copiedId === u.registration_id ? (
                              <Check className="h-3 w-3 text-emerald-600" />
                            ) : (
                              <Copy className="h-3 w-3" />
                            )}
                          </button>
                        </div>
                      </td>
                      <td className="py-3.5 px-4">
                        <div className="font-semibold text-slate-900">{u.full_name}</div>
                        <div className="text-[11px] text-slate-400">{u.email}</div>
                      </td>
                      <td className="py-3.5 px-4">
                        <Badge variant={roleBadgeVariant(u.role)} size="sm">
                          {u.role.replace('_', ' ')}
                        </Badge>
                      </td>
                      <td className="py-3.5 px-4">
                        {u.is_active ? (
                          <Badge variant="success" size="sm" dot>
                            Active
                          </Badge>
                        ) : (
                          <Badge variant="danger" size="sm" dot>
                            Deactivated
                          </Badge>
                        )}
                      </td>
                      <td className="py-3.5 px-4 text-slate-500">
                        {new Date(u.created_at).toLocaleDateString(undefined, {
                          year: 'numeric',
                          month: 'short',
                          day: 'numeric',
                        })}
                      </td>
                      <td className="py-3.5 px-4 text-right">
                        {canDeactivate ? (
                          <button
                            onClick={() => setStatusTargetUser(u)}
                            className={`text-[11px] font-medium px-2.5 py-1 rounded-lg border transition-colors ${
                              u.is_active
                                ? 'text-rose-600 border-rose-200 hover:bg-rose-50'
                                : 'text-emerald-700 border-emerald-200 hover:bg-emerald-50'
                            }`}
                          >
                            {u.is_active ? 'Deactivate' : 'Activate'}
                          </button>
                        ) : isCurrent ? (
                          <span className="text-[11px] text-slate-400 italic">Current Session</span>
                        ) : (
                          <span className="text-[11px] text-slate-400 italic">Protected</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Register User Modal */}
      <Modal
        isOpen={isRegisterModalOpen}
        onClose={() => setIsRegisterModalOpen(false)}
        title="Register New User Account"
      >
        <form onSubmit={handleRegisterSubmit} className="space-y-4">
          {formError && (
            <div className="p-3 text-xs bg-rose-50 text-rose-700 rounded-xl border border-rose-200">
              {formError}
            </div>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">Full Name</label>
            <input
              type="text"
              required
              placeholder="e.g. Rajesh Kumar"
              value={formFullName}
              onChange={(e) => setFormFullName(e.target.value)}
              className="w-full text-xs px-3 py-2 border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-emerald-500/20"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">Email Address</label>
            <input
              type="email"
              required
              placeholder="e.g. rajesh@example.com"
              value={formEmail}
              onChange={(e) => setFormEmail(e.target.value)}
              className="w-full text-xs px-3 py-2 border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-emerald-500/20"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Account Role
            </label>
            <select
              value={formRole}
              onChange={(e) => setFormRole(e.target.value as UserRole)}
              className="w-full text-xs px-3 py-2 bg-white border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-emerald-500/20"
            >
              {availableRoles.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </div>

          {isSuperAdmin && (
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Target Organization ID (UUID)
              </label>
              <input
                type="text"
                required
                placeholder="Target Organization UUID"
                value={formOrgId}
                onChange={(e) => setFormOrgId(e.target.value)}
                className="w-full text-xs px-3 py-2 border border-slate-200 rounded-xl font-mono focus:outline-hidden focus:ring-2 focus:ring-emerald-500/20"
              />
              <span className="text-[10px] text-slate-400 mt-0.5 block">
                Platform Administrators must specify the tenant organization for this account.
              </span>
            </div>
          )}

          {formRole === 'CUSTOMER' && (
            <div>
              <label className="block text-xs font-semibold text-slate-700 mb-1">
                Customer Profile UUID
              </label>
              <input
                type="text"
                required
                placeholder="Associated Customer UUID"
                value={formCustomerId}
                onChange={(e) => setFormCustomerId(e.target.value)}
                className="w-full text-xs px-3 py-2 border border-slate-200 rounded-xl font-mono focus:outline-hidden focus:ring-2 focus:ring-emerald-500/20"
              />
              <span className="text-[10px] text-slate-400 mt-0.5 block">
                Customer accounts must map to a valid customer master record in the target organization.
              </span>
            </div>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">Initial Password</label>
            <input
              type="password"
              required
              minLength={8}
              placeholder="Minimum 8 characters"
              value={formPassword}
              onChange={(e) => setFormPassword(e.target.value)}
              className="w-full text-xs px-3 py-2 border border-slate-200 rounded-xl focus:outline-hidden focus:ring-2 focus:ring-emerald-500/20"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2 border-t border-slate-100">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setIsRegisterModalOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              disabled={createMutation.isPending}
              data-testid="submit-register-user-btn"
              className="bg-emerald-600 hover:bg-emerald-700 text-white"
            >
              {createMutation.isPending ? 'Registering...' : 'Register User'}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Confirm Status Toggle Dialog */}
      <ConfirmDialog
        isOpen={!!statusTargetUser}
        onClose={() => setStatusTargetUser(null)}
        onConfirm={() => {
          if (statusTargetUser) {
            statusMutation.mutate({
              id: statusTargetUser.id,
              is_active: !statusTargetUser.is_active,
            });
          }
        }}
        title={`${statusTargetUser?.is_active ? 'Deactivate' : 'Activate'} User Account`}
        message={`Are you sure you want to ${
          statusTargetUser?.is_active ? 'deactivate' : 'activate'
        } ${statusTargetUser?.full_name} (${statusTargetUser?.registration_id})? ${
          statusTargetUser?.is_active
            ? 'This will immediately revoke all active login sessions for this user.'
            : 'The user will regain access to authorized platform features.'
        }`}
        confirmLabel={statusTargetUser?.is_active ? 'Deactivate Account' : 'Activate Account'}
        variant={statusTargetUser?.is_active ? 'danger' : 'primary'}
      />
    </div>
  );
};
