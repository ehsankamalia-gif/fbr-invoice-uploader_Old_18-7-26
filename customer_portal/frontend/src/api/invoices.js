import api from './client';

export const getInvoiceFormOptions = () => api.get('admin/invoices/options/').then((r) => r.data);
export const getInvoicePricePreview = (motorcycleId) =>
  api.get(`admin/invoices/price-preview/${motorcycleId}/`).then((r) => r.data);
export const getInvoicePricePreviewByModel = (productModelId, color) =>
  api.get(`admin/invoices/price-preview-by-model/${productModelId}/`, { params: { color } }).then((r) => r.data);
export const createInvoice = (data) => api.post('admin/invoices/create/', data).then((r) => r.data);
export const lookupCustomerByCnic = (cnic) =>
  api.get('admin/invoices/customer-lookup/', { params: { cnic } }).then((r) => r.data);
export const searchRecentCustomers = (q) =>
  api.get('admin/invoices/recent-customers/', { params: q ? { q } : {} }).then((r) => r.data);
export const searchBusinessNames = (q) =>
  api.get('admin/invoices/business-lookup/', { params: { q } }).then((r) => r.data);
export const listInvoices = ({ search, page = 1, pageSize = 25 } = {}) =>
  api.get('admin/invoices/', {
    params: {
      page,
      page_size: pageSize,
      ...(search ? { search } : {}),
    },
  }).then((r) => r.data);
export const getInvoiceStats = () =>
  api.get('admin/invoices/stats/').then((r) => r.data);
