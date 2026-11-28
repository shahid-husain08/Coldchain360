import React from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { QueryClientProvider } from '@tanstack/react-query';
import { queryClient } from './api/queryClient';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ToastProvider } from './components/common/Toast';
import { ProtectedRoute } from './components/layout/ProtectedRoute';
import { RoleGuard } from './components/layout/RoleGuard';
import { AppLayout } from './components/layout/AppLayout';
import { PortalLayout } from './components/layout/PortalLayout';
import { LoginPage } from './pages/auth/LoginPage';
import { UnauthorizedPage } from './pages/auth/UnauthorizedPage';
import { NotFoundPage } from './pages/NotFoundPage';

// Operational Pages
import {
  DashboardPage,
  InventoryPage,
  TemperatureMonitoringPage,
  CommercialPage,
  BillingPage,
  InvoicesPage,
  PaymentsPage,
} from './pages/operational';
import { WarehouseListPage } from './pages/warehouses/WarehouseListPage';
import { WarehouseDetailPage } from './pages/warehouses/WarehouseDetailPage';
import { CustomerListPage } from './pages/customers/CustomerListPage';
import { CustomerDetailPage } from './pages/customers/CustomerDetailPage';
import { BookingListPage } from './pages/bookings/BookingListPage';
import { BookingDetailPage } from './pages/bookings/BookingDetailPage';
import { GoodsReceiptListPage } from './pages/inward/GoodsReceiptListPage';
import { GoodsReceiptDetailPage } from './pages/inward/GoodsReceiptDetailPage';
import { OutwardOrderListPage } from './pages/outward/OutwardOrderListPage';
import { OutwardOrderDetailPage } from './pages/outward/OutwardOrderDetailPage';
import { OutwardDispatchDetailPage } from './pages/outward/OutwardDispatchDetailPage';
import { GatePassDetailPage } from './pages/outward/GatePassDetailPage';
import { UserManagementPage } from './pages/users/UserManagementPage';
import { UserProfilePage } from './pages/profile/UserProfilePage';

// Customer Portal Pages (Phase 5A.5 Part 1, Part 2, Part 3, Part 4, Part 5 & Part 6)
import {
  PortalOverviewPage,
  PortalStockPage,
  PortalBookingsPage,
  PortalInwardPage,
  PortalOrdersPage,
  PortalInvoicesPage,
  PortalInvoiceDetailPage,
  PortalPaymentsPage,
  PortalPaymentDetailPage,
  PortalStatementPage,
} from './pages/portal';

// Phase 3E Reporting Suite Pages (Preserved)
import { ReportsLandingPage } from './pages/reports/ReportsLandingPage';
import { CurrentStockReport } from './pages/reports/CurrentStockReport';
import { WarehouseCapacityReport } from './pages/reports/WarehouseCapacityReport';
import { CustomerStockReport } from './pages/reports/CustomerStockReport';
import { InwardHistoryReport } from './pages/reports/InwardHistoryReport';
import { OutwardHistoryReport } from './pages/reports/OutwardHistoryReport';
import { BookingHistoryReport } from './pages/reports/BookingHistoryReport';
import { StockLedgerReport } from './pages/reports/StockLedgerReport';
import { BatchAgeingReport } from './pages/reports/BatchAgeingReport';

/**
 * Root navigation redirector based on authenticated session and role
 */
const RootRedirect: React.FC = () => {
  const { isAuthenticated, role, isLoading } = useAuth();

  if (isLoading) {
    return null;
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  if (role === 'CUSTOMER') {
    return <Navigate to="/portal" replace />;
  }

  return <Navigate to="/dashboard" replace />;
};

export const App: React.FC = () => {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <ToastProvider>
          <Routes>
            {/* Root Route */}
            <Route path="/" element={<RootRedirect />} />

            {/* Public Authentication Routes */}
            <Route path="/login" element={<LoginPage />} />
            <Route path="/unauthorized" element={<UnauthorizedPage />} />

            {/* Operational Warehouse Layout (Restricted to SUPER_ADMIN, OWNER, WAREHOUSE_MANAGER, STAFF) */}
            <Route
              element={
                <ProtectedRoute>
                  <RoleGuard allowedRoles={['SUPER_ADMIN', 'OWNER', 'WAREHOUSE_MANAGER', 'STAFF']}>
                    <AppLayout />
                  </RoleGuard>
                </ProtectedRoute>
              }
            >
              <Route path="/dashboard" element={<DashboardPage />} />
              <Route path="/warehouses" element={<WarehouseListPage />} />
              <Route path="/warehouses/:warehouseId" element={<WarehouseDetailPage />} />
              <Route path="/customers" element={<CustomerListPage />} />
              <Route path="/customers/:customerId" element={<CustomerDetailPage />} />
              <Route path="/bookings" element={<BookingListPage />} />
              <Route path="/bookings/:bookingId" element={<BookingDetailPage />} />
              <Route path="/inward" element={<GoodsReceiptListPage />} />
              <Route path="/inward/:receiptId" element={<GoodsReceiptDetailPage />} />
              <Route path="/inventory" element={<InventoryPage />} />
              <Route path="/temperature" element={<TemperatureMonitoringPage />} />
              <Route path="/outward" element={<OutwardOrderListPage />} />
              <Route path="/outward/orders/:orderId" element={<OutwardOrderDetailPage />} />
              <Route path="/outward/dispatches/:dispatchId" element={<OutwardDispatchDetailPage />} />
              <Route path="/outward/gate-passes/:gatePassId" element={<GatePassDetailPage />} />
              <Route path="/commercial" element={<CommercialPage />} />
              <Route path="/billing" element={<BillingPage />} />
              <Route path="/invoices" element={<InvoicesPage />} />
              <Route path="/payments" element={<PaymentsPage />} />

              {/* User Profile & Administration */}
              <Route path="/profile" element={<UserProfilePage />} />
              <Route
                path="/users"
                element={
                  <RoleGuard allowedRoles={['SUPER_ADMIN', 'OWNER']}>
                    <UserManagementPage />
                  </RoleGuard>
                }
              />

              {/* Preserved Reporting Suite */}
              <Route path="/reports" element={<ReportsLandingPage />} />
              <Route path="/reports/current-stock" element={<CurrentStockReport />} />
              <Route path="/reports/warehouse-capacity" element={<WarehouseCapacityReport />} />
              <Route path="/reports/customer-stock" element={<CustomerStockReport />} />
              <Route path="/reports/inward-history" element={<InwardHistoryReport />} />
              <Route path="/reports/outward-history" element={<OutwardHistoryReport />} />
              <Route path="/reports/booking-history" element={<BookingHistoryReport />} />
              <Route path="/reports/stock-ledger" element={<StockLedgerReport />} />
              <Route path="/reports/batch-ageing" element={<BatchAgeingReport />} />
            </Route>

            {/* Customer Self-Service Portal (Restricted to CUSTOMER Role) */}
            <Route
              path="/portal"
              element={
                <ProtectedRoute>
                  <RoleGuard allowedRoles={['CUSTOMER']}>
                    <PortalLayout />
                  </RoleGuard>
                </ProtectedRoute>
              }
            >
              <Route index element={<PortalOverviewPage />} />
              <Route path="stock" element={<PortalStockPage />} />
              <Route path="bookings" element={<PortalBookingsPage />} />
              <Route path="inward" element={<PortalInwardPage />} />
              <Route path="orders" element={<PortalOrdersPage />} />
              <Route path="invoices" element={<PortalInvoicesPage />} />
              <Route path="invoices/:invoiceId" element={<PortalInvoiceDetailPage />} />
              <Route path="payments" element={<PortalPaymentsPage />} />
              <Route path="payments/:paymentId" element={<PortalPaymentDetailPage />} />
              <Route path="statement" element={<PortalStatementPage />} />
            </Route>

            {/* 404 Fallback */}
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
};

export default App;
