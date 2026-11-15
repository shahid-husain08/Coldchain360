import React, { useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  ArrowLeft,
  Edit2,
  UserX,
  FileText,
  MapPin,
  Phone,
  CreditCard,
  Building,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import {
  useCustomer,
  useCustomerBillingProfile,
  useDeactivateCustomer,
} from '../../hooks/useCustomers';
import { CustomerType } from '../../types/customer';
import { Button } from '../../components/common/Button';
import { Badge } from '../../components/common/Badge';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { ConfirmDialog } from '../../components/common/ConfirmDialog';
import { CustomerFormModal } from '../../components/customers/CustomerFormModal';
import { CustomerBillingProfileModal } from '../../components/customers/CustomerBillingProfileModal';
import { useToast } from '../../components/common/Toast';

export const CustomerDetailPage: React.FC = () => {
  const { customerId } = useParams<{ customerId: string }>();
  const navigate = useNavigate();
  const { role } = useAuth();
  const { success: toastSuccess, info: toastInfo } = useToast();
  const canManage = role === 'OWNER' || role === 'WAREHOUSE_MANAGER';

  // Modals & Dialog state
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [isBillingModalOpen, setIsBillingModalOpen] = useState(false);
  const [isDeactivateOpen, setIsDeactivateOpen] = useState(false);
  const [deactivateError, setDeactivateError] = useState<string | null>(null);

  // Queries & Mutations
  const {
    data: customer,
    isLoading: isCustomerLoading,
    error: customerError,
    refetch: refetchCustomer,
  } = useCustomer(customerId || '');

  const {
    data: billingProfile,
    isLoading: isBillingLoading,
    refetch: refetchBilling,
  } = useCustomerBillingProfile(customerId || '');

  const deactivateMutation = useDeactivateCustomer();

  if (!customerId) {
    return <ErrorAlert title="Invalid route" message="Customer ID was not specified." />;
  }

  if (isCustomerLoading) {
    return (
      <div className="py-24">
        <LoadingSpinner size="lg" message="Loading customer account details..." />
      </div>
    );
  }

  if (customerError || !customer) {
    return (
      <div className="space-y-4">
        <Button variant="secondary" onClick={() => navigate('/customers')}>
          <ArrowLeft className="w-4 h-4 mr-2" /> Back to Customers
        </Button>
        <ErrorAlert
          title="Customer not found"
          message={
            customerError instanceof Error
              ? customerError.message
              : 'Customer account does not exist or was deleted.'
          }
        />
      </div>
    );
  }

  const handleDeactivate = async () => {
    setDeactivateError(null);
    try {
      await deactivateMutation.mutateAsync(customerId);
      toastInfo('Customer Deactivated', `${customer.name} has been marked as inactive.`);
      setIsDeactivateOpen(false);
      refetchCustomer();
    } catch (err: unknown) {
      const errMsg =
        err instanceof Error
          ? err.message
          : 'Could not deactivate customer. Active bookings or stock may still be attached.';
      setDeactivateError(errMsg);
    }
  };

  const getCustomerTypeBadgeVariant = (type: CustomerType) => {
    switch (type) {
      case 'FARMER':
        return 'success' as const;
      case 'TRADER':
        return 'warning' as const;
      case 'BUSINESS':
        return 'info' as const;
      default:
        return 'neutral' as const;
    }
  };

  return (
    <div className="space-y-6">
      {/* Breadcrumb Navigation */}
      <div className="flex items-center space-x-2 text-sm text-gray-500">
        <button
          onClick={() => navigate('/customers')}
          className="hover:text-blue-600 flex items-center font-medium"
        >
          <ArrowLeft className="w-4 h-4 mr-1" /> Customer Directory
        </button>
        <span>/</span>
        <span className="font-semibold text-gray-900">{customer.name}</span>
      </div>

      {/* Header Profile Card */}
      <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-6">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2 mb-1.5">
              <span className="font-mono text-sm font-bold text-blue-700 bg-blue-50 px-2.5 py-0.5 rounded border border-blue-200">
                {customer.code}
              </span>
              <h1 className="text-2xl font-bold text-gray-900">{customer.name}</h1>
              <Badge variant={getCustomerTypeBadgeVariant(customer.customer_type)}>
                {customer.customer_type}
              </Badge>
              <Badge variant={customer.is_active ? 'success' : 'neutral'}>
                {customer.is_active ? 'Active' : 'Inactive'}
              </Badge>
            </div>
            <p className="text-sm text-gray-500">
              Customer Account ID: <span className="font-mono text-xs">{customer.id}</span>
            </p>
          </div>

          <div className="flex items-center space-x-3">
            {canManage && (
              <>
                <Button
                  variant="secondary"
                  onClick={() => setIsEditModalOpen(true)}
                  leftIcon={<Edit2 className="w-4 h-4" />}
                >
                  Edit Customer
                </Button>

                {customer.is_active && (
                  <Button
                    variant="danger"
                    onClick={() => {
                      setDeactivateError(null);
                      setIsDeactivateOpen(true);
                    }}
                    leftIcon={<UserX className="w-4 h-4" />}
                  >
                    Deactivate
                  </Button>
                )}
              </>
            )}
          </div>
        </div>
      </div>

      {/* Main Content Details Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left Column: Demographics & Contact */}
        <div className="lg:col-span-2 space-y-6">
          {/* Primary Contact Details */}
          <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-5">
            <h3 className="text-base font-bold text-gray-900 mb-4 flex items-center">
              <Phone className="w-4 h-4 text-blue-600 mr-2" />
              Contact Information
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
              <div>
                <span className="text-gray-500 block text-xs font-semibold uppercase">
                  Primary Mobile
                </span>
                <span className="text-gray-900 font-medium text-base mt-0.5 block">
                  {customer.phone}
                </span>
              </div>
              <div>
                <span className="text-gray-500 block text-xs font-semibold uppercase">
                  Alternate Phone
                </span>
                <span className="text-gray-900 font-medium mt-0.5 block">
                  {customer.alternate_phone || <span className="text-gray-400 italic">None</span>}
                </span>
              </div>
              <div>
                <span className="text-gray-500 block text-xs font-semibold uppercase">
                  Email Address
                </span>
                <span className="text-gray-900 font-medium mt-0.5 block">
                  {customer.email || <span className="text-gray-400 italic">None</span>}
                </span>
              </div>
              <div>
                <span className="text-gray-500 block text-xs font-semibold uppercase">
                  Tax / Identity ID
                </span>
                <span className="font-mono text-gray-900 font-medium mt-0.5 block">
                  {customer.tax_id || <span className="text-gray-400 italic font-sans">None</span>}
                </span>
              </div>
            </div>
          </div>

          {/* Physical Location */}
          <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-5">
            <h3 className="text-base font-bold text-gray-900 mb-4 flex items-center">
              <MapPin className="w-4 h-4 text-emerald-600 mr-2" />
              Physical & Geographic Address
            </h3>
            <div className="space-y-3 text-sm">
              <div>
                <span className="text-gray-500 block text-xs font-semibold uppercase">
                  Street / Farm Address
                </span>
                <p className="text-gray-900 font-medium mt-0.5">
                  {customer.address || <span className="text-gray-400 italic">No street address</span>}
                </p>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 pt-2 border-t border-gray-100">
                <div>
                  <span className="text-gray-500 block text-xs font-semibold uppercase">Village</span>
                  <span className="text-gray-900 font-medium mt-0.5 block">
                    {customer.village || '-'}
                  </span>
                </div>
                <div>
                  <span className="text-gray-500 block text-xs font-semibold uppercase">Taluka</span>
                  <span className="text-gray-900 font-medium mt-0.5 block">
                    {customer.taluka || '-'}
                  </span>
                </div>
                <div>
                  <span className="text-gray-500 block text-xs font-semibold uppercase">District</span>
                  <span className="text-gray-900 font-medium mt-0.5 block">
                    {customer.district || '-'}
                  </span>
                </div>
                <div>
                  <span className="text-gray-500 block text-xs font-semibold uppercase">State / PIN</span>
                  <span className="text-gray-900 font-medium mt-0.5 block">
                    {[customer.state, customer.pincode].filter(Boolean).join(' - ') || '-'}
                  </span>
                </div>
              </div>
            </div>
          </div>

          {/* Operational Notes */}
          {customer.notes && (
            <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-5">
              <h3 className="text-base font-bold text-gray-900 mb-2 flex items-center">
                <FileText className="w-4 h-4 text-purple-600 mr-2" />
                Operational Notes
              </h3>
              <p className="text-sm text-gray-700 bg-gray-50 rounded p-3 whitespace-pre-line border border-gray-100">
                {customer.notes}
              </p>
            </div>
          )}
        </div>

        {/* Right Column: Commercial & Billing Profile */}
        <div className="space-y-6">
          <div className="bg-white rounded-lg border border-gray-200 shadow-sm p-5">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-base font-bold text-gray-900 flex items-center">
                <CreditCard className="w-4 h-4 text-indigo-600 mr-2" />
                Billing Profile
              </h3>
              {canManage && (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => setIsBillingModalOpen(true)}
                  leftIcon={<Edit2 className="w-3.5 h-3.5" />}
                >
                  Edit Profile
                </Button>
              )}
            </div>

            {isBillingLoading ? (
              <LoadingSpinner size="sm" message="Loading commercial profile..." />
            ) : billingProfile ? (
              <div className="space-y-4 text-sm">
                <div>
                  <span className="text-gray-500 block text-xs font-semibold uppercase">
                    Legal Entity Name
                  </span>
                  <span className="text-gray-900 font-medium mt-0.5 block">
                    {billingProfile.legal_name || customer.name}
                  </span>
                </div>

                {billingProfile.trade_name && (
                  <div>
                    <span className="text-gray-500 block text-xs font-semibold uppercase">
                      Trade Name (DBA)
                    </span>
                    <span className="text-gray-900 font-medium mt-0.5 block">
                      {billingProfile.trade_name}
                    </span>
                  </div>
                )}

                <div className="grid grid-cols-2 gap-3 pt-2 border-t border-gray-100">
                  <div>
                    <span className="text-gray-500 block text-xs font-semibold uppercase">GSTIN</span>
                    <span className="font-mono text-gray-900 font-semibold mt-0.5 block text-xs">
                      {billingProfile.gstin || <span className="text-gray-400 font-sans italic">Not registered</span>}
                    </span>
                  </div>
                  <div>
                    <span className="text-gray-500 block text-xs font-semibold uppercase">PAN</span>
                    <span className="font-mono text-gray-900 font-semibold mt-0.5 block text-xs">
                      {billingProfile.pan || <span className="text-gray-400 font-sans italic">None</span>}
                    </span>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <span className="text-gray-500 block text-xs font-semibold uppercase">State Code</span>
                    <span className="font-mono text-gray-900 font-semibold mt-0.5 block">
                      {billingProfile.state_code || '-'}
                    </span>
                  </div>
                  <div>
                    <span className="text-gray-500 block text-xs font-semibold uppercase">Credit Terms</span>
                    <span className="font-bold text-blue-700 mt-0.5 block">
                      {billingProfile.credit_period_days} Days
                    </span>
                  </div>
                </div>

                <div className="pt-2 border-t border-gray-100">
                  <span className="text-gray-500 block text-xs font-semibold uppercase">
                    Billing Address
                  </span>
                  <p className="text-gray-900 mt-0.5 text-xs">
                    {billingProfile.billing_address || (
                      <span className="text-gray-400 italic">Same as primary address</span>
                    )}
                  </p>
                </div>

                {(billingProfile.billing_contact_name ||
                  billingProfile.billing_contact_phone ||
                  billingProfile.billing_contact_email) && (
                  <div className="pt-2 border-t border-gray-100">
                    <span className="text-gray-500 block text-xs font-semibold uppercase mb-1">
                      Finance Contact
                    </span>
                    <div className="bg-gray-50 rounded p-2.5 space-y-1 text-xs">
                      {billingProfile.billing_contact_name && (
                        <div className="font-medium text-gray-900">
                          {billingProfile.billing_contact_name}
                        </div>
                      )}
                      {billingProfile.billing_contact_phone && (
                        <div className="text-gray-600">{billingProfile.billing_contact_phone}</div>
                      )}
                      {billingProfile.billing_contact_email && (
                        <div className="text-gray-600">{billingProfile.billing_contact_email}</div>
                      )}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="text-center py-6 text-gray-500 text-sm">
                <Building className="w-8 h-8 mx-auto text-gray-300 mb-2" />
                No billing profile on file. Click Edit Profile to configure GSTIN and credit terms.
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Edit Customer Modal */}
      <CustomerFormModal
        isOpen={isEditModalOpen}
        onClose={() => setIsEditModalOpen(false)}
        customer={customer}
        onSuccess={() => {
          refetchCustomer();
          toastSuccess('Customer Updated', 'Customer master data was successfully saved.');
        }}
      />

      {/* Edit Billing Profile Modal */}
      <CustomerBillingProfileModal
        isOpen={isBillingModalOpen}
        onClose={() => setIsBillingModalOpen(false)}
        customerId={customer.id}
        customerName={customer.name}
        profile={billingProfile}
        onSuccess={() => {
          refetchBilling();
          toastSuccess('Billing Profile Updated', 'Commercial GST and credit terms were updated.');
        }}
      />

      {/* Deactivate Customer Confirmation Dialog */}
      <ConfirmDialog
        isOpen={isDeactivateOpen}
        title={`Deactivate ${customer.name}?`}
        message="Are you sure you want to deactivate this customer account? Inactive customers cannot have new intake gate passes or bookings created."
        confirmLabel="Deactivate Account"
        cancelLabel="Keep Active"
        variant="danger"
        isLoading={deactivateMutation.isPending}
        onConfirm={handleDeactivate}
        onClose={() => {
          setIsDeactivateOpen(false);
          setDeactivateError(null);
        }}
      />

      {/* Surfaced Deactivation Error Alert */}
      {deactivateError && (
        <div className="mt-4">
          <ErrorAlert
            title="Cannot Deactivate Customer"
            message={deactivateError}
          />
        </div>
      )}
    </div>
  );
};
