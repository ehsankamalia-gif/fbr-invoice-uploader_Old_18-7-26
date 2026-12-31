import api from './client';

export const getInventoryEnhanced = (params) =>
  api.get('admin/inventory/enhanced/', { params }).then((r) => r.data);
export const inventoryExportUrl = (params = {}) => {
  const qs = new URLSearchParams(params).toString();
  return `/api/admin/inventory/export.csv${qs ? `?${qs}` : ''}`;
};

export const getInventoryScrapeDefaults = () => api.get('admin/inventory/scrape/').then((r) => r.data);
export const getInventoryScrapeStatus = () => api.get('admin/inventory/scrape/status/').then((r) => r.data);
export const saveInventoryScrapeUrl = (url) => api.post('admin/inventory/scrape/save-url/', { url }).then((r) => r.data);
export const saveInventoryScrapeCredentials = (data) =>
  api.post('admin/inventory/scrape/save-credentials/', data).then((r) => r.data);
export const launchInventoryScrape = (data) => api.post('admin/inventory/scrape/launch/', data).then((r) => r.data);
export const runInventoryScrape = (data) => api.post('admin/inventory/scrape/run/', data).then((r) => r.data);
export const importInventoryScrape = (data) => api.post('admin/inventory/scrape/import/', data).then((r) => r.data);

export const listPrices = (params) => api.get('admin/prices/', { params }).then((r) => r.data);
export const getPrice = (id) => api.get(`admin/prices/${id}/`).then((r) => r.data);
export const createPrice = (data) => api.post('admin/prices/', data).then((r) => r.data);
export const updatePrice = (id, data) => api.put(`admin/prices/${id}/`, data).then((r) => r.data);
export const expirePrice = (id) => api.delete(`admin/prices/${id}/`);

export const listDealers = (search) =>
  api.get('admin/dealers/', { params: search ? { search } : {} }).then((r) => r.data);

export const listCapturedData = (search) =>
  api.get('admin/captured-data/', { params: search ? { search } : {} }).then((r) => r.data);
export const softDeleteCaptured = (id) =>
  api.post(`admin/captured-data/${id}/soft-delete/`).then((r) => r.data);

export const listAdvanceBookings = (params) =>
  api.get('admin/advance-bookings/', { params }).then((r) => r.data);
export const createAdvanceBooking = (data) =>
  api.post('admin/advance-bookings/', data).then((r) => r.data);
export const advanceBookingAction = (bookingNumber, action, extra = {}) =>
  api.post(`admin/advance-bookings/${encodeURIComponent(bookingNumber)}/action/`, { action, ...extra }).then((r) => r.data);

export const listQuotations = (search) =>
  api.get('admin/quotations/', { params: search ? { search } : {} }).then((r) => r.data);
export const getQuotation = (number) =>
  api.get(`admin/quotations/${encodeURIComponent(number)}/`).then((r) => r.data);
export const createQuotation = (data) => api.post('admin/quotations/', data).then((r) => r.data);
export const quotationAction = (number, action) =>
  api.post(`admin/quotations/${encodeURIComponent(number)}/`, { action }).then((r) => r.data);

export const getSalesReports = (params) =>
  api.get('admin/sales-reports/', { params }).then((r) => r.data);
export const lookupPrintDocument = (chassis, extra) =>
  api.get('admin/print-document/', { params: { chassis, ...(extra || {}) } }).then((r) => r.data);
export const listPrintDocumentChassis = (q) =>
  api.get('admin/print-document/chassis/', { params: q ? { q } : {} }).then((r) => r.data);
