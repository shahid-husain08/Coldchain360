import { QueryClient } from '@tanstack/react-query';
import { ApiError } from './client';

/**
 * Global TanStack Query Client Configuration.
 * Configured with resilient defaults that prevent retry loops on 401/403/404 errors.
 */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60 * 2, // 2 minutes fresh state
      gcTime: 1000 * 60 * 10,   // 10 minutes cache retention
      refetchOnWindowFocus: false, // Prevent unexpected refetches during active warehouse entry
      retry: (failureCount, error) => {
        // Never retry client errors (401 Unauthorized, 403 Forbidden, 404 Not Found, 422 Validation Error)
        if (error instanceof ApiError) {
          if ([400, 401, 403, 404, 422].includes(error.status)) {
            return false;
          }
        }
        // Retry at most 2 times for transient network/5xx server errors
        return failureCount < 2;
      },
    },
    mutations: {
      retry: false, // Operations and financial mutations must never auto-retry to prevent duplicates
    },
  },
});

