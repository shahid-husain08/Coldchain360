import { apiClient } from './client';
import {
  BookingCreate,
  BookingResponse,
  BookingListResponse,
  BookingQueryParams,
} from '../types/booking';

export const bookingApi = {
  /**
   * Create an advance booking and reserve capacity across storage slots.
   */
  async createBooking(data: BookingCreate): Promise<BookingResponse> {
    const res = await apiClient.post<BookingResponse>('/bookings', data);
    return res.data;
  },

  /**
   * List and filter bookings with pagination.
   */
  async getBookings(params?: BookingQueryParams): Promise<BookingListResponse> {
    const res = await apiClient.get<BookingListResponse>('/bookings', { params });
    return res.data;
  },

  /**
   * Get full booking details with slot allocations.
   */
  async getBooking(id: string): Promise<BookingResponse> {
    const res = await apiClient.get<BookingResponse>(`/bookings/${id}`);
    return res.data;
  },

  /**
   * Transition PENDING booking to CONFIRMED.
   */
  async confirmBooking(id: string): Promise<BookingResponse> {
    const res = await apiClient.post<BookingResponse>(`/bookings/${id}/confirm`);
    return res.data;
  },

  /**
   * Cancel PENDING or CONFIRMED booking and release reserved capacity.
   */
  async cancelBooking(id: string): Promise<BookingResponse> {
    const res = await apiClient.post<BookingResponse>(`/bookings/${id}/cancel`);
    return res.data;
  },

  /**
   * Expire an eligible PENDING booking if its expires_at has passed.
   */
  async expireBooking(id: string): Promise<BookingResponse> {
    const res = await apiClient.post<BookingResponse>(`/bookings/${id}/expire`);
    return res.data;
  },
};

