import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, act, fireEvent } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { useIdleTimeout } from '../hooks/useIdleTimeout';
import { LoginPage } from '../pages/auth/LoginPage';
import { AuthProvider } from '../context/AuthContext';

// Helper component to mount and test the hook in isolation
interface TestHarnessProps {
  timeoutMs?: number;
  checkIntervalMs?: number;
  enabled?: boolean;
  onTimeout: () => void | Promise<void>;
  crossTabStorageKey?: string;
}

const IdleTimeoutHarness: React.FC<TestHarnessProps> = ({
  timeoutMs = 1000,
  checkIntervalMs = 200,
  enabled = true,
  onTimeout,
  crossTabStorageKey = 'test_idle_key',
}) => {
  useIdleTimeout({
    timeoutMs,
    checkIntervalMs,
    enabled,
    onTimeout,
    crossTabStorageKey,
  });

  return (
    <div data-testid="idle-harness">
      <button data-testid="user-btn">Clickable Element</button>
      <input data-testid="user-input" placeholder="Type here" />
    </div>
  );
};

describe('Phase 5A.7 — SEC-04 Customer Portal Idle Session Expiration', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.clearAllTimers();
    vi.useRealTimers();
    window.localStorage.clear();
  });

  it('1. Invokes onTimeout when user is inactive beyond timeoutMs', async () => {
    const onTimeout = vi.fn();

    render(
      <IdleTimeoutHarness
        timeoutMs={5000}
        checkIntervalMs={1000}
        onTimeout={onTimeout}
      />
    );

    expect(onTimeout).not.toHaveBeenCalled();

    // Advance time past timeout
    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(onTimeout).not.toHaveBeenCalled();

    act(() => {
      vi.advanceTimersByTime(3000); // Total 6000ms > 5000ms
    });
    expect(onTimeout).toHaveBeenCalledTimes(1);
  });

  it('2. Resets inactivity timer on DOM events (mousedown, keydown, touchstart, scroll)', () => {
    const onTimeout = vi.fn();

    render(
      <IdleTimeoutHarness
        timeoutMs={5000}
        checkIntervalMs={1000}
        onTimeout={onTimeout}
      />
    );

    // Advance 2.5 seconds (less than 5s timeout)
    act(() => {
      vi.advanceTimersByTime(2500);
    });
    expect(onTimeout).not.toHaveBeenCalled();

    // User interacts via mousedown (resets activity at 2500ms)
    act(() => {
      fireEvent.mouseDown(window);
    });

    // Advance another 2.5 seconds (total 5s, but only 2.5s since last active)
    act(() => {
      vi.advanceTimersByTime(2500);
    });
    expect(onTimeout).not.toHaveBeenCalled();

    // User interacts via keydown (resets activity at 5000ms)
    act(() => {
      fireEvent.keyDown(window, { key: 'a' });
    });

    // Advance another 2.5 seconds (total 7.5s from start, but only 2.5s since keydown)
    act(() => {
      vi.advanceTimersByTime(2500);
    });
    expect(onTimeout).not.toHaveBeenCalled();

    // User interacts via touchstart (resets activity at 7500ms)
    act(() => {
      fireEvent.touchStart(window);
    });

    // Advance another 2.5 seconds (total 10s from start)
    act(() => {
      vi.advanceTimersByTime(2500);
    });
    expect(onTimeout).not.toHaveBeenCalled();

    // Now allow full 5100ms to elapse without interaction (> 5000ms timeout)
    act(() => {
      vi.advanceTimersByTime(5100);
    });
    expect(onTimeout).toHaveBeenCalledTimes(1);
  });

  it('3. Guarantees single-flight execution: does not trigger multiple timeouts', () => {
    const onTimeout = vi.fn();

    render(
      <IdleTimeoutHarness
        timeoutMs={3000}
        checkIntervalMs={500}
        onTimeout={onTimeout}
      />
    );

    // Advance time far past timeout through multiple check intervals
    act(() => {
      vi.advanceTimersByTime(10000);
    });

    // Should only have executed once despite multiple checks
    expect(onTimeout).toHaveBeenCalledTimes(1);
  });

  it('4. Respects enabled=false flag and does not fire when disabled', () => {
    const onTimeout = vi.fn();

    render(
      <IdleTimeoutHarness
        timeoutMs={2000}
        checkIntervalMs={500}
        enabled={false}
        onTimeout={onTimeout}
      />
    );

    act(() => {
      vi.advanceTimersByTime(10000);
    });

    expect(onTimeout).not.toHaveBeenCalled();
  });

  it('5. Synchronizes user activity across browser tabs via storage events', () => {
    const onTimeout = vi.fn();
    const syncKey = 'cc360_cross_tab_test';

    render(
      <IdleTimeoutHarness
        timeoutMs={6000}
        checkIntervalMs={1000}
        onTimeout={onTimeout}
        crossTabStorageKey={syncKey}
      />
    );

    // Advance 4 seconds
    act(() => {
      vi.advanceTimersByTime(4000);
    });
    expect(onTimeout).not.toHaveBeenCalled();

    // Simulate another browser tab recording user activity
    const newActiveTimestamp = Date.now();
    window.localStorage.setItem(syncKey, newActiveTimestamp.toString());
    act(() => {
      window.dispatchEvent(
        new StorageEvent('storage', {
          key: syncKey,
          newValue: newActiveTimestamp.toString(),
        })
      );
    });

    // Advance 3 seconds (total 7s from mount, but only 3s from cross-tab activity)
    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(onTimeout).not.toHaveBeenCalled();

    // Advance remaining 3.5s to trigger timeout
    act(() => {
      vi.advanceTimersByTime(3500);
    });
    expect(onTimeout).toHaveBeenCalledTimes(1);
  });

  it('6. Renders Session Expired banner on LoginPage when session_expired=true query param is present', () => {
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/login?session_expired=true']}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    expect(screen.getByText(/Session expired:/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Your session ended due to 15 minutes of inactivity\. Please sign in again\./i)
    ).toBeInTheDocument();
  });

  it('7. Does NOT render Session Expired banner on LoginPage during normal visit', () => {
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/login']}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    );

    expect(screen.queryByText(/Session expired:/i)).not.toBeInTheDocument();
  });

  it('8. Background polling and API network calls do NOT reset inactivity timer', async () => {
    const onTimeout = vi.fn();

    render(
      <IdleTimeoutHarness
        timeoutMs={5000}
        checkIntervalMs={1000}
        onTimeout={onTimeout}
      />
    );

    // Simulate background polling (e.g. TanStack Query or setInterval fetching /api/v1/dashboard/customer-summary)
    const backgroundPollingInterval = setInterval(() => {
      // Background network activity: does NOT emit DOM window events
      void fetch('/api/v1/dashboard/customer-summary').catch(() => {});
    }, 1000);

    try {
      // Advance time by 6 seconds with active background polling
      act(() => {
        vi.advanceTimersByTime(6000);
      });

      // Despite network polling every 1s, lack of user DOM interaction must expire the session
      expect(onTimeout).toHaveBeenCalledTimes(1);
    } finally {
      clearInterval(backgroundPollingInterval);
    }
  });

  it('9. Enforces exact 15-minute boundary: active at 14m 55s, expires at 15m 05s', () => {
    const onTimeout = vi.fn();
    const FIFTEEN_MINUTES_MS = 15 * 60 * 1000; // 900,000 ms

    render(
      <IdleTimeoutHarness
        timeoutMs={FIFTEEN_MINUTES_MS}
        checkIntervalMs={5000} // 5s check interval
        onTimeout={onTimeout}
      />
    );

    // Advance to 14m 55s (895,000 ms)
    act(() => {
      vi.advanceTimersByTime(14 * 60 * 1000 + 55 * 1000);
    });
    expect(onTimeout).not.toHaveBeenCalled();

    // Advance another 10s to 15m 05s (905,000 ms)
    act(() => {
      vi.advanceTimersByTime(10 * 1000);
    });
    expect(onTimeout).toHaveBeenCalledTimes(1);
  });

  it('10. Confirms warehouse staff roles (WAREHOUSE_MANAGER, STAFF) are not bound by customer portal timeout', () => {
    const onTimeout = vi.fn();

    // Role-based enablement simulated as in PortalLayout: enabled: !!user && user.role === 'CUSTOMER'
    const isCustomer = false; // Warehouse Manager / Staff session

    render(
      <IdleTimeoutHarness
        timeoutMs={2000}
        checkIntervalMs={500}
        enabled={isCustomer}
        onTimeout={onTimeout}
      />
    );

    act(() => {
      vi.advanceTimersByTime(10000);
    });

    // Staff session remains uninterrupted by customer idle timer
    expect(onTimeout).not.toHaveBeenCalled();
  });
});
