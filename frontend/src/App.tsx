import { useState, useEffect, useCallback } from 'react';
import { Routes, Route } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { Navbar } from './components/layout/Navbar';
import { Footer } from './components/layout/Footer';
import { WelcomePage } from './pages/WelcomePage';
import { NotFoundPage } from './pages/NotFoundPage';
import { ReportsLandingPage } from './pages/reports/ReportsLandingPage';
import { CurrentStockReport } from './pages/reports/CurrentStockReport';
import { WarehouseCapacityReport } from './pages/reports/WarehouseCapacityReport';
import { CustomerStockReport } from './pages/reports/CustomerStockReport';
import { InwardHistoryReport } from './pages/reports/InwardHistoryReport';
import { OutwardHistoryReport } from './pages/reports/OutwardHistoryReport';
import { BookingHistoryReport } from './pages/reports/BookingHistoryReport';
import { StockLedgerReport } from './pages/reports/StockLedgerReport';
import { BatchAgeingReport } from './pages/reports/BatchAgeingReport';
import { checkHealth, HealthResponse } from './services/api';

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const fetchHealth = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await checkHealth();
      setHealth(data);
    } catch (err: any) {
      setHealth(null);
      setError(err.message || 'Unable to connect to backend service');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchHealth();
  }, [fetchHealth]);

  return (
    <AuthProvider>
      <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900">
        <Navbar health={health} loading={loading} error={error} />
        <main className="flex-grow">
          <Routes>
            <Route
              path="/"
              element={
                <WelcomePage
                  health={health}
                  loading={loading}
                  error={error}
                  onRefreshHealth={fetchHealth}
                />
              }
            />

            {/* Reporting Suite Routes */}
            <Route path="/reports" element={<ReportsLandingPage />} />
            <Route path="/reports/current-stock" element={<CurrentStockReport />} />
            <Route path="/reports/warehouse-capacity" element={<WarehouseCapacityReport />} />
            <Route path="/reports/customer-stock" element={<CustomerStockReport />} />
            <Route path="/reports/inward-history" element={<InwardHistoryReport />} />
            <Route path="/reports/outward-history" element={<OutwardHistoryReport />} />
            <Route path="/reports/booking-history" element={<BookingHistoryReport />} />
            <Route path="/reports/stock-ledger" element={<StockLedgerReport />} />
            <Route path="/reports/batch-ageing" element={<BatchAgeingReport />} />

            {/* Fallback */}
            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </main>
        <Footer />
      </div>
    </AuthProvider>
  );
}

export default App;
