import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { bookingApi } from '../api/bookingApi';
import {
  BookingCreate,
  BookingQueryParams,
  BookingResponse,
} from '../types/booking';
import { warehouseKeys } from './useWarehouses';

export const bookingKeys = {
  all: ['bookings'] as const,
  lists: () => [...bookingKeys.all, 'list'] as const,
  list: (params?: BookingQueryParams) => [...bookingKeys.lists(), params] as const,
  details: () => [...bookingKeys.all, 'detail'] as const,
  detail: (id: string) => [...bookingKeys.details(), id] as const,
};

export const useBookings = (params?: BookingQueryParams) => {
  return useQuery({
    queryKey: bookingKeys.list(params),
    queryFn: () => bookingApi.getBookings(params),
  });
};

export const useBooking = (id: string) => {
  return useQuery({
    queryKey: bookingKeys.detail(id),
    queryFn: () => bookingApi.getBooking(id),
    enabled: !!id,
  });
};

export const useCreateBooking = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (data: BookingCreate) => bookingApi.createBooking(data),
    onSuccess: (data: BookingResponse) => {
      queryClient.invalidateQueries({ queryKey: bookingKeys.lists() });
      if (data.warehouse_id) {
        queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(data.warehouse_id) });
      }
    },
  });
};

export const useConfirmBooking = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => bookingApi.confirmBooking(id),
    onSuccess: (data: BookingResponse) => {
      queryClient.invalidateQueries({ queryKey: bookingKeys.lists() });
      queryClient.invalidateQueries({ queryKey: bookingKeys.detail(data.id) });
    },
  });
};

export const useCancelBooking = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => bookingApi.cancelBooking(id),
    onSuccess: (data: BookingResponse) => {
      queryClient.invalidateQueries({ queryKey: bookingKeys.lists() });
      queryClient.invalidateQueries({ queryKey: bookingKeys.detail(data.id) });
      if (data.warehouse_id) {
        queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(data.warehouse_id) });
      } else {
        queryClient.invalidateQueries({ queryKey: warehouseKeys.trees() });
      }
    },
  });
};

export const useExpireBooking = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => bookingApi.expireBooking(id),
    onSuccess: (data: BookingResponse) => {
      queryClient.invalidateQueries({ queryKey: bookingKeys.lists() });
      queryClient.invalidateQueries({ queryKey: bookingKeys.detail(data.id) });
      if (data.warehouse_id) {
        queryClient.invalidateQueries({ queryKey: warehouseKeys.tree(data.warehouse_id) });
      } else {
        queryClient.invalidateQueries({ queryKey: warehouseKeys.trees() });
      }
    },
  });
};

