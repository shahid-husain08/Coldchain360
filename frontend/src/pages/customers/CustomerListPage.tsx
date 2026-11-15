import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Plus, ChevronLeft, ChevronRight } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useCustomers } from '../../hooks/useCustomers';
import { Customer, CustomerType } from '../../types/customer';
import { PageHeader } from '../../components/common/PageHeader';
import { Button } from '../../components/common/Button';
import { Input } from '../../components/common/Input';
import { Select } from '../../components/common/Select';
import { Badge } from '../../components/common/Badge';
import { LoadingSpinner } from '../../components/common/LoadingSpinner';
import { ErrorAlert } from '../../components/common/ErrorAlert';
import { EmptyState } from '../../components/common/EmptyState';
import { CustomerFormModal } from '../../components/customers/CustomerFormModal';

export const CustomerListPage: React.FC = () => {
  const navigate = useNavigate();
  const { role } = useAuth();
  const canManage = role === 'OWNER' || role === 'WAREHOUSE_MANAGER';

  // Filters & Pagination state
  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [customerType, setCustomerType] = useState<CustomerType | 'all'>('all');
  const [activeFilter, setActiveFilter] = useState<'all' | 'active' | 'inactive'>('active');
  const [page, setPage] = useState(1);
  const pageSize = 15;

  // Modal state
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [selectedCustomer, setSelectedCustomer] = useState<Customer | null>(null);

  // Debounce search input
  React.useEffect(() => {
    const handler = setTimeout(() => {
      setDebouncedSearch(search);
      setPage(1); // Reset to first page on search change
    }, 300);
    return () => clearTimeout(handler);
  }, [search]);

  // Fetch customers with query params
  const { data, isLoading, error, refetch } = useCustomers({
    search: debouncedSearch.trim() || undefined,
    customer_type: customerType === 'all' ? undefined : customerType,
    is_active: activeFilter === 'all' ? undefined : activeFilter === 'active',
    limit: pageSize,
    offset: (page - 1) * pageSize,
  });

  const total = data?.total || 0;
  const totalPages = Math.ceil(total / pageSize);
  const customers = data?.items || [];

  const handleOpenCreate = () => {
    setSelectedCustomer(null);
    setIsModalOpen(true);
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
      <PageHeader
        title="Customer Directory"
        subtitle="Manage cold storage depositors, farmers, traders, and commercial accounts"
        actionSlot={
          canManage ? (
            <Button onClick={handleOpenCreate} leftIcon={<Plus className="w-4 h-4" />}>
              Register Customer
            </Button>
          ) : undefined
        }
      />

      {/* Filter and Search Bar */}
      <div className="bg-white p-4 rounded-lg shadow-sm border border-gray-200 flex flex-col md:flex-row gap-4 items-center justify-between">
        <div className="w-full md:w-80">
          <Input
            placeholder="Search by name, code, phone, tax ID..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        <div className="flex flex-wrap items-center gap-3 w-full md:w-auto">
          <div className="w-44">
            <Select
              label=""
              value={customerType}
              onChange={(e) => {
                setCustomerType(e.target.value as CustomerType | 'all');
                setPage(1);
              }}
              options={[
                { value: 'all', label: 'All Customer Types' },
                { value: 'FARMER', label: 'Farmers' },
                { value: 'TRADER', label: 'Traders' },
                { value: 'BUSINESS', label: 'Business / Corp' },
                { value: 'OTHER', label: 'Other' },
              ]}
            />
          </div>

          <div className="w-40">
            <Select
              label=""
              value={activeFilter}
              onChange={(e) => {
                setActiveFilter(e.target.value as 'all' | 'active' | 'inactive');
                setPage(1);
              }}
              options={[
                { value: 'active', label: 'Active Only' },
                { value: 'inactive', label: 'Inactive Only' },
                { value: 'all', label: 'All Statuses' },
              ]}
            />
          </div>
        </div>
      </div>

      {/* Main Table or State */}
      {isLoading ? (
        <div className="py-20">
          <LoadingSpinner size="lg" message="Loading customer records..." />
        </div>
      ) : error ? (
        <ErrorAlert
          title="Failed to load customer list"
          message={error instanceof Error ? error.message : 'Error retrieving customers from server.'}
        />
      ) : customers.length === 0 ? (
        <EmptyState
          title={debouncedSearch ? 'No matching customers found' : 'No customers registered yet'}
          description={
            debouncedSearch
              ? `No depositors match "${debouncedSearch}". Try modifying your search criteria.`
              : 'Register your first customer or farmer account to start issuing storage receipts.'
          }
          actionLabel={canManage && !debouncedSearch ? 'Register Customer' : undefined}
          onAction={canManage && !debouncedSearch ? handleOpenCreate : undefined}
        />
      ) : (
        <div className="bg-white rounded-lg border border-gray-200 shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-gray-200 text-left text-sm">
              <thead className="bg-gray-50 text-gray-700 font-semibold text-xs uppercase tracking-wider">
                <tr>
                  <th scope="col" className="px-5 py-3">Code / ID</th>
                  <th scope="col" className="px-5 py-3">Customer Name</th>
                  <th scope="col" className="px-5 py-3">Type</th>
                  <th scope="col" className="px-5 py-3">Phone & Email</th>
                  <th scope="col" className="px-5 py-3">Location</th>
                  <th scope="col" className="px-5 py-3">Status</th>
                  <th scope="col" className="px-5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-200 bg-white">
                {customers.map((c) => (
                  <tr
                    key={c.id}
                    onClick={() => navigate(`/customers/${c.id}`)}
                    className="hover:bg-blue-50/50 cursor-pointer transition-colors"
                  >
                    <td className="px-5 py-3.5 font-mono text-xs font-semibold text-blue-700 whitespace-nowrap">
                      {c.code}
                    </td>
                    <td className="px-5 py-3.5 font-medium text-gray-900 whitespace-nowrap">
                      {c.name}
                      {c.tax_id && (
                        <span className="block text-xs font-normal text-gray-500">
                          Tax ID: {c.tax_id}
                        </span>
                      )}
                    </td>
                    <td className="px-5 py-3.5 whitespace-nowrap">
                      <Badge variant={getCustomerTypeBadgeVariant(c.customer_type)}>
                        {c.customer_type}
                      </Badge>
                    </td>
                    <td className="px-5 py-3.5 text-gray-700 whitespace-nowrap">
                      <div>{c.phone}</div>
                      {c.email && <div className="text-xs text-gray-400">{c.email}</div>}
                    </td>
                    <td className="px-5 py-3.5 text-gray-600 whitespace-nowrap">
                      {[c.village, c.district, c.state].filter(Boolean).join(', ') || (
                        <span className="text-gray-400 italic">Not set</span>
                      )}
                    </td>
                    <td className="px-5 py-3.5 whitespace-nowrap">
                      <Badge variant={c.is_active ? 'success' : 'neutral'}>
                        {c.is_active ? 'Active' : 'Inactive'}
                      </Badge>
                    </td>
                    <td className="px-5 py-3.5 text-right whitespace-nowrap">
                      <span className="text-xs text-blue-600 hover:text-blue-800 font-medium">
                        View Profile →
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination Toolbar */}
          <div className="bg-gray-50 px-5 py-3.5 border-t border-gray-200 flex flex-col sm:flex-row items-center justify-between gap-3 text-sm text-gray-600">
            <div>
              Showing <span className="font-semibold text-gray-900">{(page - 1) * pageSize + 1}</span> to{' '}
              <span className="font-semibold text-gray-900">
                {Math.min(page * pageSize, total)}
              </span>{' '}
              of <span className="font-semibold text-gray-900">{total}</span> customers
            </div>

            <div className="flex items-center space-x-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                <ChevronLeft className="w-4 h-4 mr-1" /> Previous
              </Button>
              <span className="text-xs font-medium text-gray-700 px-2">
                Page {page} of {totalPages || 1}
              </span>
              <Button
                variant="secondary"
                size="sm"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next <ChevronRight className="w-4 h-4 ml-1" />
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Customer Form Modal */}
      <CustomerFormModal
        isOpen={isModalOpen}
        onClose={() => {
          setIsModalOpen(false);
          setSelectedCustomer(null);
        }}
        customer={selectedCustomer}
        onSuccess={() => {
          refetch();
        }}
      />
    </div>
  );
};
