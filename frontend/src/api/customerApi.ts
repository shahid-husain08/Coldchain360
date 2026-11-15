import { apiClient } from './client';
import {
  Customer,
  CustomerCreate,
  CustomerUpdate,
  CustomerListResponse,
  CustomerType,
  CustomerBillingProfile,
  CustomerBillingProfileUpdate,
} from '../types/customer';

export interface CustomerQueryParams {
  search?: string;
  customer_type?: CustomerType;
  is_active?: boolean;
  limit?: number;
  offset?: number;
}

export const customerApi = {
  async getCustomers(params?: CustomerQueryParams): Promise<CustomerListResponse> {
    const res = await apiClient.get<CustomerListResponse>('/customers', { params });
    return res.data;
  },

  async getCustomer(id: string): Promise<Customer> {
    const res = await apiClient.get<Customer>(`/customers/${id}`);
    return res.data;
  },

  async createCustomer(data: CustomerCreate): Promise<Customer> {
    const res = await apiClient.post<Customer>('/customers', data);
    return res.data;
  },

  async updateCustomer(id: string, data: CustomerUpdate): Promise<Customer> {
    const res = await apiClient.patch<Customer>(`/customers/${id}`, data);
    return res.data;
  },

  async deactivateCustomer(id: string): Promise<Customer> {
    const res = await apiClient.delete<Customer>(`/customers/${id}`);
    return res.data;
  },

  async getBillingProfile(customerId: string): Promise<CustomerBillingProfile> {
    const res = await apiClient.get<CustomerBillingProfile>(`/customers/${customerId}/billing-profile`);
    return res.data;
  },

  async updateBillingProfile(
    customerId: string,
    data: CustomerBillingProfileUpdate
  ): Promise<CustomerBillingProfile> {
    const res = await apiClient.patch<CustomerBillingProfile>(
      `/customers/${customerId}/billing-profile`,
      data
    );
    return res.data;
  },
};

