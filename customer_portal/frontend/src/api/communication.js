import api from './client';

export const getSmsConfig = () => api.get('admin/sms/config/').then((r) => r.data);
export const saveSmsConfig = (data) => api.put('admin/sms/config/', data).then((r) => r.data);
export const testSmsConnection = (data) => api.post('admin/sms/config/test-connection/', data).then((r) => r.data);
export const sendTestSms = (data) => api.post('admin/sms/config/test-send/', data).then((r) => r.data);
export const downloadSmsTemplate = () =>
  api.get('admin/sms/template.xlsx', { responseType: 'blob' }).then((r) => r.data);

export const previewBulkSms = (formData) =>
  api.post('admin/sms/bulk/preview/', formData).then((r) => r.data);
export const startBulkSms = (data) => api.post('admin/sms/bulk/start/', data).then((r) => r.data);
export const listSmsCampaigns = () => api.get('admin/sms/campaigns/').then((r) => r.data);
export const getSmsCampaign = (id) => api.get(`admin/sms/campaigns/${id}/`).then((r) => r.data);
export const smsCampaignAction = (id, action) =>
  api.post(`admin/sms/campaigns/${id}/action/`, { action }).then((r) => r.data);

export const getWhatsAppStatus = () => api.get('admin/whatsapp/status/').then((r) => r.data);
export const resetWhatsApp = () => api.post('admin/whatsapp/reset/').then((r) => r.data);
export const sendWhatsAppTest = (data) => api.post('admin/whatsapp/test/', data).then((r) => r.data);
export const previewWhatsAppExcel = (formData) =>
  api.post('admin/whatsapp/preview/', formData).then((r) => r.data);
export const listWhatsAppCampaigns = () => api.get('admin/whatsapp/campaigns/').then((r) => r.data);
export const startWhatsAppCampaign = (data) =>
  api.post('admin/whatsapp/campaigns/start/', data).then((r) => r.data);
export const getWhatsAppCampaign = (id) => api.get(`admin/whatsapp/campaigns/${id}/`).then((r) => r.data);
export const whatsappCampaignAction = (id, action) =>
  api.post(`admin/whatsapp/campaigns/${id}/action/`, { action }).then((r) => r.data);
