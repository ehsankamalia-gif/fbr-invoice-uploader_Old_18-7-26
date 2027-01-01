<script setup>
import { computed, onMounted, onUnmounted, provide, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '../stores/auth';
import SidebarBranch from '../components/SidebarBranch.vue';
import { applyMenuTree, menuItemKey, moveMenuItem } from '../utils/menuOrder';
import { useOrganization } from '../composables/useOrganization';
import { getAuthorityLetterUnread } from '../api/authorityLetter';

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const { organizationName, organizationLogo, loadOrganization } = useOrganization();
const sidebarOpen = ref(false);
loadOrganization();

// Desktop-only "docked but narrow" mode, independent of the mobile
// slide-in/out overlay above (sidebarOpen). Persisted so it survives
// reloads/navigation.
let storedCollapsed = false;
try {
  storedCollapsed = localStorage.getItem('admin_sidebar_collapsed') === 'true';
} catch (e) {
  storedCollapsed = false;
}
const collapsed = ref(storedCollapsed);
function toggleCollapsed() {
  collapsed.value = !collapsed.value;
  try {
    localStorage.setItem('admin_sidebar_collapsed', String(collapsed.value));
  } catch (e) {
    // ignore (private browsing / storage blocked) - the toggle still works for this page view
  }
}

// Pages that are not their own menu row still belong to the menu item they edit.
const RELATED_ROUTES = {
  'admin-sales': ['admin-manage-finance-sale-create', 'admin-manage-finance-sale-edit', 'admin-sale-detail'],
  'admin-credit-sale-dashboard': [],
  'admin-manage-finance-installments': ['admin-manage-finance-installment-create', 'admin-manage-finance-installment-edit'],
  'admin-manage-finance-ledger': ['admin-manage-finance-ledger-create', 'admin-manage-finance-ledger-edit'],
  'admin-dealers': ['admin-dealer-create', 'admin-dealer-edit'],
  'admin-inventory': ['admin-inventory-import', 'admin-manage-motorcycle-create', 'admin-manage-motorcycle-edit'],
  'admin-customers': ['admin-customer-summary', 'admin-customer-detail', 'admin-customer-ledger'],
  'admin-manage-customers': ['admin-manage-customer-create', 'admin-manage-customer-edit'],
  'admin-manage-product-models': ['admin-manage-product-model-create', 'admin-manage-product-model-edit'],
  'admin-portal-accounts': ['admin-portal-account-create', 'admin-portal-account-edit'],
};
const openGroups = ref({});

function isGroupOpen(key) {
  return !!openGroups.value[key];
}

function siblingGroupKeys(key) {
  const walk = (list) => {
    if ((list || []).some((item) => item.openKey === key)) {
      return list.filter((item) => item.type === 'group' && item.openKey).map((item) => item.openKey);
    }
    for (const item of list || []) {
      const found = walk(item.children);
      if (found) return found;
    }
    return null;
  };
  return walk(mainItems.value) || [];
}

function setGroupOpen(key, shouldOpen) {
  if (!key || key === 'main') return;
  const next = { ...openGroups.value };
  if (shouldOpen) {
    for (const sibling of siblingGroupKeys(key)) next[sibling] = false;
    next[key] = true;
  } else {
    next[key] = false;
  }
  openGroups.value = next;
}

function toggleGroup(key) {
  setGroupOpen(key, !openGroups.value[key]);
}
function openGroup(key) {
  setGroupOpen(key, true);
}

const defaultMainItems = [
  { perm: 'view_dashboard', label: 'Dashboard', icon: 'fas fa-tachometer-alt', routeName: 'admin-dashboard' },
  {
    type: 'group', label: 'FBR Invoices', icon: 'fas fa-file-invoice', openKey: 'fbr',
    children: [
      { perm: 'create_invoices', label: 'Create Invoice', icon: 'fas fa-file-invoice-dollar', routeName: 'admin-invoice-create' },
      { perm: 'view_invoices', label: 'All Invoices', icon: 'fas fa-file-invoice', routeName: 'admin-invoices' },
      { perm: 'view_sales_reports', label: 'Sales Reports', icon: 'fas fa-chart-line', routeName: 'admin-sales-reports' },
      { perm: 'view_print_document', label: 'Print Document', icon: 'fas fa-print', routeName: 'admin-print-document' },
      { perms: ['view_print_document', 'view_sales'], label: 'Authority Letter Requests', icon: 'fas fa-file-signature', routeName: 'admin-authority-letter-requests' },
      { perm: 'manage_customers', label: 'Manage Customers', icon: 'fas fa-address-book', routeName: 'admin-manage-customers' },
    ],
  },
  {
    type: 'group', label: 'Credit Sales', icon: 'fas fa-hand-holding-usd', openKey: 'credit',
    children: [
      { perm: 'view_sales', label: 'Credit Sale Dashboard', icon: 'fas fa-chart-pie', routeName: 'admin-credit-sale-dashboard' },
      { perms: ['manage_finance_sales', 'view_sales'], label: 'New Credit Sale', icon: 'fas fa-plus-circle', routeName: 'admin-credit-sale-entry' },
      { perms: ['manage_finance_sales', 'view_sales'], label: 'Credit Sale Returns', icon: 'fas fa-undo', routeName: 'admin-credit-sale-returns' },
      { perm: 'view_sales', label: 'Credit Sales List', icon: 'fas fa-shopping-cart', routeName: 'admin-sales' },
      { perm: 'view_payments', label: 'Payments', icon: 'fas fa-credit-card', routeName: 'admin-payments' },
      { perms: ['view_customers', 'view_customer_summary'], label: 'Customers', icon: 'fas fa-users', routeName: 'admin-customers' },
      { perm: 'view_dealers', label: 'Dealers', icon: 'fas fa-handshake', routeName: 'admin-dealers' },
      { perm: 'view_old_credit_ledger', label: 'Old Credit Ledger', icon: 'fas fa-book-open', routeName: 'admin-old-credit-ledger' },
      { perm: 'view_finance_credit_ledger', label: 'Finance Credit Ledger', icon: 'fas fa-wallet', routeName: 'admin-finance-credit-ledger' },
      { perm: 'view_combined_ledger', label: 'Combined Ledger', icon: 'fas fa-layer-group', routeName: 'admin-combined-ledger' },
      { perms: ['view_combined_ledger', 'view_old_credit_ledger', 'view_finance_credit_ledger', 'view_transactions', 'view_sales'], label: 'Bank Statement', icon: 'fas fa-receipt', routeName: 'admin-bank-statement' },
      { perm: 'manage_finance_installments', label: 'Installments', icon: 'fas fa-calendar-day', routeName: 'admin-manage-finance-installments' },
      { perm: 'manage_finance_ledger', label: 'Ledger Entries', icon: 'fas fa-book', routeName: 'admin-manage-finance-ledger' },
      { perm: 'view_transactions', label: 'Transactions', icon: 'fas fa-history', routeName: 'admin-transactions' },
      { perm: 'view_portal_accounts', label: 'Portal Accounts', icon: 'fas fa-user-shield', routeName: 'admin-portal-accounts' },
    ],
  },
  {
    type: 'group', label: 'Spare Parts', icon: 'fas fa-wrench', openKey: 'spare',
    children: [
      { perm: 'view_spare_ledger', label: 'Enter Amount', icon: 'fas fa-rupee-sign', routeName: 'admin-spare-entry' },
      { perm: 'view_spare_ledger', label: 'Transactions', icon: 'fas fa-exchange-alt', routeName: 'admin-spare-ledger-transactions' },
      { perm: 'view_spare_ledger', label: 'Monthly Report', icon: 'fas fa-calendar-alt', routeName: 'admin-spare-ledger-monthly-report' },
      { perm: 'view_spare_ledger', label: 'Monthly Summary', icon: 'fas fa-list-alt', routeName: 'admin-spare-ledger-monthly-summary' },
    ],
  },
  {
    type: 'group', label: 'Bookings & Quotes', icon: 'fas fa-calendar-check', openKey: 'bookings',
    children: [
      { perm: 'view_advance_bookings', label: 'Advance Bookings', icon: 'fas fa-calendar-check', routeName: 'admin-advance-bookings' },
      { perm: 'view_quotations', label: 'Quotations', icon: 'fas fa-file-alt', routeName: 'admin-quotations' },
    ],
  },
  {
    type: 'group', label: 'Inventory', icon: 'fas fa-warehouse', openKey: 'inventory',
    children: [
      { perm: 'view_inventory', label: 'Motorcycle Stock', icon: 'fas fa-motorcycle', routeName: 'admin-inventory' },
      { perm: 'view_prices', label: 'Prices', icon: 'fas fa-tags', routeName: 'admin-prices' },
      { perm: 'manage_product_models', label: 'Product Models', icon: 'fas fa-cogs', routeName: 'admin-manage-product-models' },
      { perm: 'view_captured_data', label: 'Captured Data', icon: 'fas fa-camera', routeName: 'admin-captured-data' },
    ],
  },
  {
    type: 'group', label: 'Communication', icon: 'fas fa-comments', openKey: 'communication',
    children: [
      { perm: 'manage_sms', label: 'Bulk SMS', icon: 'fas fa-paper-plane', routeName: 'admin-sms-bulk' },
      { perms: ['view_sms', 'manage_sms'], label: 'SMS Campaigns', icon: 'fas fa-list', routeName: 'admin-sms-campaigns' },
      { perms: ['view_whatsapp', 'manage_whatsapp'], label: 'WhatsApp Campaigns', icon: 'fas fa-bullhorn', routeName: 'admin-whatsapp-campaigns' },
    ],
  },
  {
    type: 'group', label: 'Settings', icon: 'fas fa-cog', openKey: 'settings',
    children: [
      { adminOnly: true, label: 'Organization Configuration', icon: 'fas fa-building', routeName: 'admin-organization' },
      { perm: 'manage_fbr_config', label: 'FBR Settings', icon: 'fas fa-sliders-h', routeName: 'admin-fbr-config' },
      { perms: ['create_invoices', 'manage_customers', 'manage_fbr_config'], label: 'Address Shortcodes', icon: 'fas fa-keyboard', routeName: 'admin-address-shortcodes' },
      { perms: ['view_sms', 'manage_sms'], label: 'SMS Configuration', icon: 'fas fa-sms', routeName: 'admin-sms-config' },
      { perms: ['view_whatsapp', 'manage_whatsapp'], label: 'WhatsApp Connection', icon: 'fab fa-whatsapp', routeName: 'admin-whatsapp-connection' },
      { perms: ['view_backup', 'manage_backup'], label: 'Professional Backup', icon: 'fas fa-database', routeName: 'admin-backup' },
    ],
  },
];

// Bump when default menu grouping changes so saved drag order does not hide the update.
const ORDER_KEY = 'admin_sidebar_order_v15';

function readOrder() {
  try {
    return JSON.parse(localStorage.getItem(ORDER_KEY) || 'null');
  } catch (e) {
    return null;
  }
}

const savedOrder = readOrder();
const mainItems = ref(applyMenuTree(defaultMainItems, savedOrder));

const drag = ref(null);
const dragOverKey = ref('');

function saveOrder() {
  const children = {};
  const placement = {};
  function walk(list, parentKey) {
    const keys = [];
    for (const item of list) {
      const key = menuItemKey(item);
      keys.push(key);
      placement[key] = parentKey;
      if (item.children) walk(item.children, item.openKey || key);
    }
    if (parentKey === 'main') return keys;
    children[parentKey] = keys;
    return keys;
  }
  const main = walk(mainItems.value, 'main');
  try {
    localStorage.setItem(ORDER_KEY, JSON.stringify({
      main,
      children,
      placement,
    }));
  } catch (e) {
    // Order still applies for this visit when storage is blocked.
  }
}

function routeMatches(item, name) {
  return item.routeName === name || RELATED_ROUTES[item.routeName]?.includes(name);
}

function ancestorKeys(list, key, trail = []) {
  for (const item of list) {
    if (menuItemKey(item) === key) return trail;
    if (item.children) {
      const found = ancestorKeys(item.children, key, item.openKey ? [...trail, item.openKey] : trail);
      if (found) return found;
    }
  }
  return null;
}

function pathFor(list, name, trail = []) {
  for (const item of list) {
    if (routeMatches(item, name)) return trail;
    if (item.children) {
      const found = pathFor(item.children, name, item.openKey ? [...trail, item.openKey] : trail);
      if (found) return found;
    }
  }
  return null;
}

function syncGroups(name) {
  const next = {};
  for (const key of pathFor(mainItems.value, name) || []) next[key] = true;
  openGroups.value = next;
}

syncGroups(route.name);
watch(() => route.name, syncGroups);

const authorityUnread = ref(0);
let authorityUnreadTimer = null;

async function refreshAuthorityUnread() {
  try {
    const data = await getAuthorityLetterUnread();
    authorityUnread.value = Number(data.unread || 0);
  } catch (e) {
    authorityUnread.value = 0;
  }
}

onMounted(() => {
  refreshAuthorityUnread();
  authorityUnreadTimer = setInterval(refreshAuthorityUnread, 20000);
});
onUnmounted(() => {
  if (authorityUnreadTimer) clearInterval(authorityUnreadTimer);
});
watch(() => route.name, (name) => {
  if (name === 'admin-authority-letter-requests') {
    window.setTimeout(refreshAuthorityUnread, 500);
  } else {
    refreshAuthorityUnread();
  }
});

function cloneTree(list) {
  return list.map((item) => (
    item.children ? { ...item, children: cloneTree(item.children) } : { ...item }
  ));
}

function findNode(list, key) {
  for (let index = 0; index < list.length; index += 1) {
    const item = list[index];
    if (menuItemKey(item) === key) return { list, index, item };
    if (item.children) {
      const found = findNode(item.children, key);
      if (found) return found;
    }
  }
  return null;
}

function containsKey(item, key) {
  if (!item?.children) return false;
  for (const child of item.children) {
    if (menuItemKey(child) === key || containsKey(child, key)) return true;
  }
  return false;
}

function moveNode(fromKey, toParentKey, beforeKey) {
  if (!fromKey || fromKey === toParentKey || fromKey === beforeKey) return false;
  const items = cloneTree(mainItems.value);
  const source = findNode(items, fromKey);
  if (!source) return false;
  if (source.item.type === 'group' && (toParentKey === source.item.openKey || containsKey(source.item, toParentKey))) return false;
  const [moved] = source.list.splice(source.index, 1);
  let targetList = items;
  if (toParentKey !== 'main') {
    const parent = findNode(items, toParentKey);
    if (!parent || parent.item.type !== 'group') return false;
    if (!parent.item.children) parent.item.children = [];
    targetList = parent.item.children;
    openGroup(toParentKey);
    for (const key of ancestorKeys(items, toParentKey) || []) openGroup(key);
  }
  const at = beforeKey ? targetList.findIndex((entry) => menuItemKey(entry) === beforeKey) : -1;
  if (at < 0) targetList.push(moved);
  else targetList.splice(at, 0, moved);
  mainItems.value = items;
  return true;
}

function onDragStart(section, item, event) {
  drag.value = { section, key: menuItemKey(item), isGroup: item.type === 'group' };
  event.dataTransfer.effectAllowed = 'move';
  event.dataTransfer.setData('text/plain', menuItemKey(item));
}

function onDragOver(item) {
  dragOverKey.value = menuItemKey(item);
  if (item.type === 'group' && drag.value && drag.value.key !== item.openKey) openGroup(item.openKey);
}

function finishDrag() {
  drag.value = null;
  dragOverKey.value = '';
}

function parentKeyFrom(section) {
  if (section === 'main') return 'main';
  if (section.startsWith('child:')) return section.slice(6);
  return '';
}

function onNest(targetGroup) {
  if (!drag.value || !targetGroup?.openKey) {
    finishDrag();
    return;
  }
  const fromKey = drag.value.key;
  const fromParent = parentKeyFrom(drag.value.section);
  if (!drag.value.isGroup && fromParent === 'main') {
    finishDrag();
    return;
  }
  if (moveNode(fromKey, targetGroup.openKey, null)) saveOrder();
  finishDrag();
}

function onDrop(section, item) {
  if (!drag.value) {
    finishDrag();
    return;
  }
  const fromSection = drag.value.section;
  const fromKey = drag.value.key;
  const targetKey = menuItemKey(item);
  const toParent = parentKeyFrom(section);
  const fromParent = parentKeyFrom(fromSection);
  if (!toParent || !fromParent) {
    finishDrag();
    return;
  }
  if (drag.value.isGroup || fromParent !== 'main' || toParent !== 'main') {
    if (moveNode(fromKey, toParent, targetKey)) saveOrder();
    finishDrag();
    return;
  }
  mainItems.value = moveMenuItem(mainItems.value, fromKey, targetKey);
  saveOrder();
  finishDrag();
}

function onDragEnd() {
  drag.value = null;
  dragOverKey.value = '';
}

function canNav(item) {
  if (item.adminOnly) return auth.role === 'admin';
  if (item.perms?.length) return item.perms.some((code) => auth.can(code));
  return auth.can(item.perm);
}

const canSeeAuthorityBell = computed(() => auth.can('view_print_document') || auth.can('view_sales'));

async function logout() {
  await auth.logout();
  router.push({ name: 'admin-login' });
}

provide('sidebarMenu', {
  collapsed,
  dragOverKey,
  route,
  authorityUnread,
  canNav,
  isGroupOpen,
  toggleGroup,
  onDragOver,
  onDrop,
  onNest,
  onDragStart,
  onDragEnd,
  menuItemKey,
});
</script>

<template>
  <div class="flex min-h-screen bg-gray-50">
    <div
      v-if="sidebarOpen"
      class="sidebar-overlay fixed inset-0 z-40 md:hidden"
      @click="sidebarOpen = false"
    ></div>

    <aside
      data-sidebar-accordion="1"
      class="sidebar-gradient text-white flex flex-col fixed md:relative z-50 h-screen transition-all duration-300"
      :class="[collapsed ? 'md:w-20' : 'md:w-64', 'w-64', sidebarOpen ? 'translate-x-0' : '-translate-x-full md:translate-x-0']"
    >
      <div class="p-6 border-b border-white/10 relative">
        <template v-if="!collapsed">
          <h1 class="text-2xl font-bold flex items-center min-w-0 pr-10">
            <img v-if="organizationLogo" :src="organizationLogo" alt="" class="w-8 h-8 mr-3 rounded object-contain bg-white/10 shrink-0" />
            <i v-else class="fas fa-motorcycle mr-3 shrink-0"></i>
            <span class="truncate">{{ organizationName }}</span>
          </h1>
          <p class="text-sm text-white/60 mt-1">Admin Portal</p>
        </template>
        <div v-else class="flex justify-center">
          <img v-if="organizationLogo" :src="organizationLogo" alt="" class="w-8 h-8 rounded object-contain bg-white/10" />
          <i v-else class="fas fa-motorcycle text-2xl"></i>
        </div>
        <router-link
          v-if="canSeeAuthorityBell"
          data-al-header-bell
          :to="{ name: 'admin-authority-letter-requests' }"
          class="absolute text-white hover:text-white/80"
          :class="collapsed ? 'right-1.5 top-1.5' : 'right-4 top-6'"
          title="Authority letter requests"
        >
          <i class="fas fa-bell"></i>
          <span
            v-if="authorityUnread > 0"
            class="absolute -top-1.5 -right-2 min-w-[16px] h-4 px-1 rounded-full bg-red-500 text-white text-[10px] font-bold inline-flex items-center justify-center"
          >{{ authorityUnread }}</span>
        </router-link>
        <button
          type="button"
          @click="toggleCollapsed"
          class="hidden md:flex items-center justify-center absolute -right-3 top-7 w-6 h-6 bg-white text-gray-700 rounded-full shadow hover:bg-gray-100 transition z-10"
          :title="collapsed ? 'Expand sidebar' : 'Collapse sidebar'"
        >
          <i class="fas text-xs" :class="collapsed ? 'fa-chevron-right' : 'fa-chevron-left'"></i>
        </button>
      </div>

      <nav class="flex-1 p-4 overflow-y-auto">
        <SidebarBranch :items="mainItems" parent-key="main" :depth="0" />

        <template v-if="auth.role === 'admin'">
          <div class="border-t border-white/10 my-4"></div>
          <div v-if="!collapsed" class="text-xs uppercase text-white/50 font-semibold mb-2 px-2">Administration</div>
          <router-link
            :to="{ name: 'admin-staff-list' }"
            class="sidebar-link flex items-center rounded-lg mb-2"
            :class="[collapsed ? 'justify-center px-2 py-3' : 'px-4 py-3', { 'active bg-white/15': route.name && route.name.startsWith('admin-staff') }]"
            :title="collapsed ? 'Staff Management' : ''"
          >
            <i class="fas fa-user-cog" :class="{ 'w-6 mr-3': !collapsed }"></i>
            <span v-if="!collapsed">Staff Management</span>
          </router-link>
        </template>
      </nav>

      <div class="p-4 border-t border-white/10">
        <div v-if="!collapsed" class="flex items-center justify-between text-sm">
          <div class="min-w-0">
            <p class="font-semibold truncate">{{ auth.user?.username }}</p>
            <p class="text-white/50 text-xs">{{ auth.role === 'admin' ? 'Admin' : 'Staff' }}</p>
          </div>
          <button @click="logout" class="text-white/70 hover:text-white ml-2" title="Logout">
            <i class="fas fa-sign-out-alt"></i>
          </button>
        </div>
        <button v-else @click="logout" class="w-full flex items-center justify-center text-white/70 hover:text-white" title="Logout">
          <i class="fas fa-sign-out-alt"></i>
        </button>
      </div>
    </aside>

    <main class="flex-1">
      <header class="md:hidden bg-white p-4 flex items-center justify-between border-b border-gray-200 sticky top-0 z-30">
        <button class="p-2 rounded-lg text-gray-600 hover:bg-gray-100 transition" @click="sidebarOpen = true">
          <i class="fas fa-bars text-xl"></i>
        </button>
        <h1 class="text-xl font-bold text-gray-800 truncate">{{ organizationName }} Admin</h1>
        <div class="w-10"></div>
      </header>

      <div class="p-4 md:p-8">
        <router-view />
      </div>
    </main>
  </div>
</template>
