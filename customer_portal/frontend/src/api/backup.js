import api from './client';

export const getBackupOverview = () => api.get('admin/backup/').then((r) => r.data);
export const getBackupJob = () => api.get('admin/backup/job/').then((r) => r.data);
export const saveBackupConfig = (data) => api.put('admin/backup/config/', data).then((r) => r.data);
export const listBackupFolders = (path) =>
  api.get('admin/backup/folders/', { params: { path: path || '' } }).then((r) => r.data);
export const createBackup = (format) => api.post('admin/backup/create/', { format }).then((r) => r.data);
export const restoreBackup = (data) => api.post('admin/backup/restore/', data).then((r) => r.data);
export const restoreBackupFile = (formData, onUploadProgress) =>
  api.post('admin/backup/restore/', formData, { onUploadProgress }).then((r) => r.data);
export const deleteBackup = (name) => api.post('admin/backup/delete/', { name }).then((r) => r.data);
export const downloadBackup = (name) =>
  api.get('admin/backup/download/', { params: { name }, responseType: 'blob' }).then((r) => r.data);
export const exportBackupKeys = (data) =>
  api.post('admin/backup/keys/export/', data, { responseType: 'blob' }).then((r) => r.data);
export const importBackupKeys = (formData) => api.post('admin/backup/keys/import/', formData).then((r) => r.data);
