import api from './client';

export const getAuthorityLetterUnread = () =>
  api.get('admin/authority-letter-requests/unread/').then((r) => r.data);

export const listAuthorityLetterRequests = () =>
  api.get('admin/authority-letter-requests/').then((r) => r.data);

export const issueAuthorityLetterRequest = (id) =>
  api.post(`admin/authority-letter-requests/${id}/issue/`).then((r) => r.data);

export const issueAuthorityLetterByChassis = (chassis) =>
  api.post('admin/authority-letter-requests/issue-by-chassis/', { chassis }).then((r) => r.data);
