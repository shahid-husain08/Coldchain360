/**
 * ColdChain360 Customer Portal Inactivity & Idle Timeout Hook (Phase 5A.7 - SEC-04)
 *
 * Guarantees:
 * 1. Configurable 15-minute inactivity timeout (default: 900,000 ms).
 * 2. Tracks real user interactions (DOM events: mousedown, keydown, touchstart, scroll).
 * 3. Does NOT treat background API requests, queries, or polling as user activity.
 * 4. Multi-tab synchronization via local storage timestamp (no tokens or credentials stored).
 * 5. Single-flight timeout execution: prevents duplicate/concurrent logout calls.
 * 6. Server-side session revocation: calls provided onTimeout (which triggers /auth/logout).
 */

import { useEffect, useRef, useCallback } from 'react';

export interface UseIdleTimeoutOptions {
  /**
   * Duration of user inactivity before session expiration in milliseconds.
   * Default: 15 minutes (900,000 ms).
   */
  timeoutMs?: number;

  /**
   * Callback invoked when inactivity threshold is reached.
   */
  onTimeout: () => void | Promise<void>;

  /**
   * Whether idle timeout tracking is active.
   * Default: true.
   */
  enabled?: boolean;

  /**
   * Check interval frequency in milliseconds.
   * Default: 5,000 ms (5s).
   */
  checkIntervalMs?: number;

  /**
   * Cross-tab synchronization key in localStorage (stores only millisecond integer timestamp).
   */
  crossTabStorageKey?: string;
}

const DEFAULT_TIMEOUT_MS = 15 * 60 * 1000; // 15 minutes
const DEFAULT_CHECK_INTERVAL_MS = 5000; // 5 seconds
const ACTIVITY_THROTTLE_MS = 1000; // 1 second throttle on activity listeners
const STORAGE_SYNC_KEY = 'cc360_user_last_active';

export const useIdleTimeout = ({
  timeoutMs = DEFAULT_TIMEOUT_MS,
  onTimeout,
  enabled = true,
  checkIntervalMs = DEFAULT_CHECK_INTERVAL_MS,
  crossTabStorageKey = STORAGE_SYNC_KEY,
}: UseIdleTimeoutOptions): void => {
  const lastActiveRef = useRef<number>(Date.now());
  const isExecutingRef = useRef<boolean>(false);
  const onTimeoutRef = useRef(onTimeout);
  onTimeoutRef.current = onTimeout;

  /**
   * Records user interaction timestamp.
   * Throttled to avoid excessive localStorage and state updates.
   */
  const handleUserActivity = useCallback(() => {
    if (!enabled || isExecutingRef.current) return;

    const now = Date.now();
    if (now - lastActiveRef.current > ACTIVITY_THROTTLE_MS) {
      lastActiveRef.current = now;
      try {
        localStorage.setItem(crossTabStorageKey, now.toString());
      } catch {
        // Fallback gracefully if localStorage is unavailable
      }
    }
  }, [enabled, crossTabStorageKey]);

  useEffect(() => {
    if (!enabled) return;

    // Initialize last active from existing cross-tab storage or current time
    let initialTimestamp = Date.now();
    try {
      const stored = localStorage.getItem(crossTabStorageKey);
      if (stored) {
        const parsed = parseInt(stored, 10);
        if (!isNaN(parsed) && parsed <= initialTimestamp && (initialTimestamp - parsed) < timeoutMs) {
          initialTimestamp = parsed;
        }
      }
      localStorage.setItem(crossTabStorageKey, initialTimestamp.toString());
    } catch {
      // Safe fallback
    }
    lastActiveRef.current = initialTimestamp;
    isExecutingRef.current = false;

    // Listen only to meaningful user interaction events
    const trackedEvents = ['mousedown', 'keydown', 'touchstart', 'scroll'];
    const eventOptions: AddEventListenerOptions = { passive: true };

    trackedEvents.forEach((event) => {
      window.addEventListener(event, handleUserActivity, eventOptions);
    });

    // Multi-tab synchronization listener
    const handleStorageChange = (e: StorageEvent) => {
      if (e.key === crossTabStorageKey && e.newValue) {
        const remoteTime = parseInt(e.newValue, 10);
        if (!isNaN(remoteTime) && remoteTime > lastActiveRef.current) {
          lastActiveRef.current = remoteTime;
        }
      }
    };
    window.addEventListener('storage', handleStorageChange);

    // Periodic check interval
    const intervalId = window.setInterval(async () => {
      if (isExecutingRef.current) return;

      // Check current time against latest activity timestamp
      let latestActive = lastActiveRef.current;
      try {
        const stored = localStorage.getItem(crossTabStorageKey);
        if (stored) {
          const parsed = parseInt(stored, 10);
          if (!isNaN(parsed) && parsed > latestActive) {
            latestActive = parsed;
            lastActiveRef.current = parsed;
          }
        }
      } catch {
        // Ignore storage errors
      }

      const elapsed = Date.now() - latestActive;
      if (elapsed >= timeoutMs) {
        isExecutingRef.current = true;
        try {
          await onTimeoutRef.current();
        } finally {
          // Leave isExecutingRef true to prevent duplicate triggers
        }
      }
    }, checkIntervalMs);

    return () => {
      trackedEvents.forEach((event) => {
        window.removeEventListener(event, handleUserActivity);
      });
      window.removeEventListener('storage', handleStorageChange);
      window.clearInterval(intervalId);
    };
  }, [enabled, timeoutMs, checkIntervalMs, crossTabStorageKey, handleUserActivity]);
};

