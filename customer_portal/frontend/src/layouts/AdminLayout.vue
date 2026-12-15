<script setup>
import { ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '../stores/auth';

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const sidebarOpen = ref(false);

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

const FBR_PORTAL_ROUTES = ['admin-invoices', 'admin-invoice-create', 'admin-fbr-config', 'admin-sales-reports', 'admin-print-document'];
const SALES_ROUTES = ['admin-advance-bookings', 'admin-quotations', 'admin-sales-reports', 'admin-print-document'];
const INVENTORY_ROUTES = ['admin-inventory', 'admin-prices', 'admin-captured-data'];
const fbrPortalOpen = ref(FBR_PORTAL_ROUTES.includes(route.name));
const salesOpen = ref(SALES_ROUTES.includes(route.name));
const inventoryOpen = ref(INVENTORY_ROUTES.includes(route.name));
watch(
  () => route.name,
  (name) => {
    fbrPortalOpen.value = FBR_PORTAL_ROUTES.includes(name);
    salesOpen.value = SALES_ROUTES.includes(name);
    inventoryOpen.value = INVENTORY_ROUTES.includes(name);
  },
);

function isGroupOpen(key) {
  if (key === 'fbr') return fbrPortalOpen.value;
  if (key === 'sales') return salesOpen.value;
  if (key === 'inventory') return inventoryOpen.value;
  return false;
}
function toggleGroup(key) {
  if (key === 'fbr') fbrPortalOpen.value = !fbrPortalOpen.value;
  else if (key === 'sales') salesOpen.value = !salesOpen.value;
  else if (key === 'inventory') inventoryOpen.value = !inventoryOpen.value;
}

// Desktop-aligned admin nav: Sales / Inventory / Directory / FBR / Credit / Portal.
const mainItems = [
  { perm: 'view_dashboard', label: 'Dashboard', icon: 'fas fa-tachometer-alt', routeName: 'admin-dashboard' },
  {
    type: 'group', label: 'Sales', icon: 'fas fa-receipt', openKey: 'sales',
    children: [
      { perm: 'create_invoices', label: 'Create Invoice', icon: 'fas fa-file-invoice-dollar', routeName: 'admin-invoice-create' },
      { perm: 'view_sales_reports', label: 'Sales & FBR Reports', icon: 'fas fa-chart-line', routeName: 'admin-sales-reports' },
      { perm: 'view_advance_bookings', label: 'Advance Booking', icon: 'fas fa-calendar-check', routeName: 'admin-advance-bookings' },
      { perm: 'view_quotations', label: 'Quotations', icon: 'fas fa-file-alt', routeName: 'admin-quotations' },
      { perm: 'view_print_document', label: 'Print Document', icon: 'fas fa-print', routeName: 'admin-print-document' },
      { perm: 'view_sales', label: 'Credit Sales', icon: 'fas fa-shopping-cart', routeName: 'admin-sales' },
      { perm: 'view_payments', label: 'Payments', icon: 'fas fa-credit-card', routeName: 'admin-payments' },
    ],
  },
  {
    type: 'group', label: 'Inventory', icon: 'fas fa-warehouse', openKey: 'inventory',
    children: [
      { perm: 'view_inventory', label: 'Motorcycle Stock', icon: 'fas fa-motorcycle', routeName: 'admin-inventory' },
      { perm: 'view_prices', label: 'Prices', icon: 'fas fa-tags', routeName: 'admin-prices' },
      { perm: 'view_captured_data', label: 'Captured Data', icon: 'fas fa-camera', routeName: 'admin-captured-data' },
    ],
  },
  { perm: 'view_customers', label: 'Customers', icon: 'fas fa-users', routeName: 'admin-customers' },
  { perm: 'view_dealers', label: 'Dealers', icon: 'fas fa-handshake', routeName: 'admin-dealers' },
  { perm: 'view_customer_summary', label: 'Customer Summary', icon: 'fas fa-chart-pie', routeName: 'admin-customer-summary' },
  {
    type: 'group', label: 'FBR Portal', icon: 'fas fa-file-invoice', openKey: 'fbr',
    children: [
      { perm: 'view_invoices', label: 'Invoices', icon: 'fas fa-file-invoice', routeName: 'admin-invoices' },
      { perm: 'manage_fbr_config', label: 'FBR Configuration', icon: 'fas fa-cog', routeName: 'admin-fbr-config' },
    ],
  },
  { perm: 'view_transactions', label: 'Transactions', icon: 'fas fa-history', routeName: 'admin-transactions' },
  { perm: 'view_portal_accounts', label: 'Portal Accounts', icon: 'fas fa-user-shield', routeName: 'admin-portal-accounts' },
];

const ledgerItems = [
  { perm: 'view_old_credit_ledger', label: 'Old Running Credit', icon: 'fas fa-book-open', routeName: 'admin-old-credit-ledger' },
  { perm: 'view_finance_credit_ledger', label: 'Advance Separate Finance', icon: 'fas fa-wallet', routeName: 'admin-finance-credit-ledger' },
  { perm: 'view_combined_ledger', label: 'Combined Ledger', icon: 'fas fa-layer-group', routeName: 'admin-combined-ledger' },
  { perm: 'view_spare_ledger', label: 'Spare Parts Ledger', icon: 'fas fa-exchange-alt', routeName: 'admin-spare-ledger-transactions' },
  { perm: 'view_spare_ledger', label: 'Monthly Report', icon: 'fas fa-calendar-alt', routeName: 'admin-spare-ledger-monthly-report' },
  { perm: 'view_spare_ledger', label: 'Monthly Summary', icon: 'fas fa-calendar', routeName: 'admin-spare-ledger-monthly-summary' },
];

const manageItems = [
  { perm: 'manage_customers', label: 'Customers', icon: 'fas fa-address-book', routeName: 'admin-manage-customers' },
  { perm: 'manage_product_models', label: 'Product Models', icon: 'fas fa-cogs', routeName: 'admin-manage-product-models' },
  { perm: 'manage_finance_installments', label: 'Finance Installments', icon: 'fas fa-hand-holding-usd', routeName: 'admin-manage-finance-installments' },
  { perm: 'manage_finance_ledger', label: 'Finance Ledger', icon: 'fas fa-book', routeName: 'admin-manage-finance-ledger' },
];

async function logout() {
  await auth.logout();
  router.push({ name: 'admin-login' });
}
</script>

<template>
  <div class="flex min-h-screen bg-gray-50">
    <div
      v-if="sidebarOpen"
      class="sidebar-overlay fixed inset-0 z-40 md:hidden"
      @click="sidebarOpen = false"
    ></div>

    <aside
      class="sidebar-gradient text-white flex flex-col fixed md:relative z-50 h-screen transition-all duration-300"
      :class="[collapsed ? 'md:w-20' : 'md:w-64', 'w-64', sidebarOpen ? 'translate-x-0' : '-translate-x-full md:translate-x-0']"
    >
      <div class="p-6 border-b border-white/10 relative">
        <template v-if="!collapsed">
          <h1 class="text-2xl font-bold flex items-center">
            <i class="fas fa-motorcycle mr-3"></i>
            BikeZone
          </h1>
          <p class="text-sm text-white/60 mt-1">Admin Portal</p>
        </template>
        <div v-else class="flex justify-center">
          <i class="fas fa-motorcycle text-2xl"></i>
        </div>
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
        <template v-for="item in mainItems" :key="item.label">
          <template v-if="item.type === 'group'">
            <template v-if="collapsed">
              <router-link
                v-for="child in item.children.filter((c) => auth.can(c.perm))"
                :key="child.label"
                :to="{ name: child.routeName }"
                class="sidebar-link flex items-center justify-center px-2 py-3 rounded-lg mb-2"
                :class="{ 'active bg-white/15': route.name === child.routeName }"
                :title="child.label"
              >
                <i :class="child.icon"></i>
              </router-link>
            </template>
            <template v-else>
              <button
                v-if="item.children.some((c) => auth.can(c.perm))"
                type="button"
                @click="toggleGroup(item.openKey)"
                class="sidebar-link w-full flex items-center justify-between px-4 py-3 rounded-lg mb-2"
              >
                <span class="flex items-center"><i :class="item.icon" class="w-6 mr-3"></i>{{ item.label }}</span>
                <i class="fas fa-chevron-down text-xs transition-transform" :class="{ 'rotate-180': isGroupOpen(item.openKey) }"></i>
              </button>
              <template v-if="isGroupOpen(item.openKey)">
                <router-link
                  v-for="child in item.children.filter((c) => auth.can(c.perm))"
                  :key="child.label"
                  :to="{ name: child.routeName }"
                  class="sidebar-link flex items-center pl-10 pr-4 py-2 rounded-lg mb-2 text-sm text-white/80"
                  :class="{ 'active bg-white/15': route.name === child.routeName }"
                >
                  <i :class="child.icon" class="w-5 mr-2"></i>{{ child.label }}
                </router-link>
              </template>
            </template>
          </template>
          <router-link
            v-else-if="item.routeName && auth.can(item.perm)"
            :to="{ name: item.routeName }"
            class="sidebar-link flex items-center rounded-lg mb-2"
            :class="[collapsed ? 'justify-center px-2 py-3' : 'px-4 py-3', { 'active bg-white/15': route.name === item.routeName }]"
            :title="collapsed ? item.label : ''"
          >
            <i :class="[item.icon, { 'w-6 mr-3': !collapsed }]"></i>
            <span v-if="!collapsed">{{ item.label }}</span>
          </router-link>
          <a
            v-else-if="auth.can(item.perm)"
            :href="item.href"
            class="sidebar-link flex items-center rounded-lg mb-2"
            :class="collapsed ? 'justify-center px-2 py-3' : 'px-4 py-3'"
            :title="collapsed ? item.label : ''"
          >
            <i :class="[item.icon, { 'w-6 mr-3': !collapsed }]"></i>
            <span v-if="!collapsed">{{ item.label }}</span>
          </a>
        </template>

        <template v-if="ledgerItems.some((i) => auth.can(i.perm))">
          <div class="border-t border-white/10 my-4"></div>
          <div v-if="!collapsed" class="text-xs uppercase text-white/50 font-semibold mb-2 px-2">Ledgers</div>
        </template>
        <template v-for="item in ledgerItems" :key="item.label">
          <router-link
            v-if="item.routeName && auth.can(item.perm)"
            :to="{ name: item.routeName }"
            class="sidebar-link flex items-center rounded-lg mb-2"
            :class="[collapsed ? 'justify-center px-2 py-3' : 'px-4 py-3', { 'active bg-white/15': route.name === item.routeName }]"
            :title="collapsed ? item.label : ''"
          >
            <i :class="[item.icon, { 'w-6 mr-3': !collapsed }]"></i>
            <span v-if="!collapsed">{{ item.label }}</span>
          </router-link>
          <a
            v-else-if="auth.can(item.perm)"
            :href="item.href"
            class="sidebar-link flex items-center rounded-lg mb-2"
            :class="collapsed ? 'justify-center px-2 py-3' : 'px-4 py-3'"
            :title="collapsed ? item.label : ''"
          >
            <i :class="[item.icon, { 'w-6 mr-3': !collapsed }]"></i>
            <span v-if="!collapsed">{{ item.label }}</span>
          </a>
        </template>

        <template v-if="manageItems.some((i) => auth.can(i.perm))">
          <div class="border-t border-white/10 my-4"></div>
          <div v-if="!collapsed" class="text-xs uppercase text-white/50 font-semibold mb-2 px-2">Manage Data</div>
        </template>
        <router-link
          v-for="item in manageItems.filter((i) => auth.can(i.perm))"
          :key="item.label"
          :to="{ name: item.routeName }"
          class="sidebar-link flex items-center rounded-lg mb-2"
          :class="[collapsed ? 'justify-center px-2 py-3' : 'px-4 py-3', { 'active bg-white/15': route.name === item.routeName }]"
          :title="collapsed ? item.label : ''"
        >
          <i :class="[item.icon, { 'w-6 mr-3': !collapsed }]"></i>
          <span v-if="!collapsed">{{ item.label }}</span>
        </router-link>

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
        <h1 class="text-xl font-bold text-gray-800">BikeZone Admin</h1>
        <div class="w-10"></div>
      </header>

      <div class="p-4 md:p-8">
        <router-view />
      </div>
    </main>
  </div>
</template>
