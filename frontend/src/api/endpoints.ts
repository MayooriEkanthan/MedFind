import { apiClient } from './client';

export interface StockPublicView {
  pharmacy_id: number;
  pharmacy_name: string;
  pharmacy_address: string;
  city: string;
  phone: string;
  distance_km?: number;
  medicine_id: number;
  brand_name: string;
  generic_name: string;
  dosage_form: string;
  strength?: string;
  status: 'IN_STOCK' | 'LOW_STOCK' | 'OUT_OF_STOCK';
  last_updated: string;
}

export interface Pharmacy {
  id: number;
  name: string;
  license_number: string;
  address: string;
  city: string;
  postal_code: string;
  phone: string;
  email?: string;
  opening_hours: string;
  is_verified: boolean;
}

export interface EnquiryRequest {
  pharmacy_id: number;
  medicine_query: string;
  message: string;
  contact_phone?: string;
}

export interface HoldRequest {
  pharmacy_id: number;
  medicine_id: number;
  quantity: number;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  role: 'patient' | 'pharmacy_staff' | 'admin';
  user_id: number;
  email?: string;
  full_name?: string;
  pharmacy_id?: number | null;
  pharmacy_name?: string | null;
}

export interface UserMeResponse {
  id: number;
  email: string;
  full_name?: string;
  phone_number?: string;
  role: 'patient' | 'pharmacy_staff' | 'admin';
  is_active: boolean;
  pharmacy_id?: number | null;
  pharmacy_name?: string | null;
}

export interface ExtractedMedicineResponse {
  id: string;
  name: string;
  strength: string;
  form: string;
  frequency: string;
  confidence: number;
  matched_medicine_id?: number | null;
  matched_brand_name?: string | null;
}

export interface PrescriptionUploadResponse {
  status: string;
  filename: string;
  file_size_kb: number;
  content_type: string;
  ocr_engine: string;
  raw_text: string;
  extracted_medicines: ExtractedMedicineResponse[];
  message: string;
}

export interface RegisterRequest {
  email: string;
  password: string;
  full_name?: string;
  phone_number?: string;
  role: 'patient' | 'pharmacy_staff';
}

export const api = {
  // Authentication
  login: (email: string, password: string) =>
    apiClient.post<LoginResponse>('/auth/login', { email, password }),
  register: (data: RegisterRequest) =>
    apiClient.post<UserMeResponse>('/auth/register', data),
  getMe: () => apiClient.get<UserMeResponse>('/auth/me'),

  // Search
  searchMedicine: (query: string, city?: string) =>
    apiClient.get<StockPublicView[]>('/search', { params: { q: query, city } }),
  getMedicineSuggestions: (query: string) =>
    apiClient.get<
      Array<{
        id: number;
        brand_name: string;
        generic_name: string;
        dosage_form: string;
        strength: string;
        full_name: string;
      }>
    >('/search/suggestions', { params: { q: query } }),

  // Pharmacies
  getPharmacies: () => apiClient.get<Pharmacy[]>('/pharmacies'),
  getPharmacy: (id: number | string) => apiClient.get<Pharmacy>(`/pharmacies/${id}`),

  // Stock
  getPharmacyStock: (pharmacyId: number | string) =>
    apiClient.get(`/stock/pharmacy/${pharmacyId}`),
  updateStock: (stockId: number, data: { quantity?: number; status?: string }) =>
    apiClient.patch(`/stock/${stockId}`, data),

  // Enquiries
  submitEnquiry: (data: EnquiryRequest) => apiClient.post('/enquiries', data),
  getPharmacyEnquiries: (pharmacyId: number | string) =>
    apiClient.get(`/enquiries/pharmacy/${pharmacyId}`),

  // Holds
  requestHold: (data: HoldRequest) => apiClient.post('/holds', data),
  getHoldByCode: (code: string) => apiClient.get(`/holds/code/${code}`),
  getPharmacyHolds: (pharmacyId: number | string) =>
    apiClient.get(`/holds/pharmacy/${pharmacyId}`),
  fulfillHold: (holdId: number) => apiClient.post(`/holds/${holdId}/fulfill`),

  // Prescriptions
  uploadPrescription: (formData: FormData) =>
    apiClient.post<PrescriptionUploadResponse>('/prescriptions/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
  getSamplePrescription: () => apiClient.get<PrescriptionUploadResponse>('/prescriptions/sample'),

  // Admin
  getAdminStats: () => apiClient.get('/admin/stats'),
  getUsers: () => apiClient.get('/admin/users'),
  triggerRetentionPurge: () => apiClient.post('/admin/retention/purge'),
};

