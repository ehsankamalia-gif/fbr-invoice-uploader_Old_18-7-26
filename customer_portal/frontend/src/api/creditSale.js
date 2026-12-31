import api from './client';

export const searchCreditBuyers = (q) =>
  api.get('admin/credit-sales/buyers/', { params: { q } }).then((r) => r.data);

export const searchCreditChassis = (q) =>
  api.get('admin/credit-sales/chassis/', { params: { q } }).then((r) => r.data);

/** Full in-stock chassis list for the credit-sale dropdown (no query filter). */
export const getCreditChassisStock = () =>
  api.get('admin/credit-sales/chassis/').then((r) => r.data);
export const createCreditSale = (data) =>
  api.post('admin/credit-sales/', data).then((r) => r.data);

export const listCreditReturnOpen = (q) =>
  api.get('admin/credit-returns/open/', { params: q ? { q } : {} }).then((r) => r.data);

export const listCreditReturns = () =>
  api.get('admin/credit-returns/').then((r) => r.data);

export const createCreditReturn = (data) =>
  api.post('admin/credit-returns/', data).then((r) => r.data);
