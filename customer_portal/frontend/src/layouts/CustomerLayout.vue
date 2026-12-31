<script setup>
import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useAuthStore } from '../stores/auth';
import { applyMenuOrder, menuItemKey, moveMenuItem } from '../utils/menuOrder';
import { useOrganization } from '../composables/useOrganization';

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const { organizationName, organizationLogo, loadOrganization } = useOrganization();
const sidebarOpen = ref(false);
loadOrganization();

let storedCollapsed = false;
try {
  storedCollapsed = localStorage.getItem('customer_sidebar_collapsed') === 'true';
} catch (e) {
  storedCollapsed = false;
}
const collapsed = ref(storedCollapsed);
function toggleCollapsed() {
  collapsed.value = !collapsed.value;
  try {
    localStorage.setItem('customer_sidebar_collapsed', String(collapsed.value));
  } catch (e) {
    // ignore (private browsing / storage blocked) - the toggle still works for this page view
  }
}

const defaultNavItems = [
  { name: 'customer-dashboard', label: 'Dashboard', icon: 'fas fa-home' },
  { name: 'customer-motorcycles', label: 'My Motorcycles', icon: 'fas fa-motorcycle' },
  { name: 'customer-authority-letter', label: 'Authority Letter', icon: 'fas fa-file-signature' },
  { name: 'customer-payments', label: 'Payment History', icon: 'fas fa-credit-card' },
  { name: 'customer-running-ledger', label: 'Running Ledger', icon: 'fas fa-book' },
  { name: 'customer-profile', label: 'My Profile', icon: 'fas fa-user' },
];
const ORDER_KEY = 'customer_sidebar_order_v2';
let savedKeys = null;
try {
  savedKeys = JSON.parse(localStorage.getItem(ORDER_KEY) || 'null');
} catch (e) {
  savedKeys = null;
}
const navItems = ref(applyMenuOrder(defaultNavItems, savedKeys));
const dragOverKey = ref('');

const customerName = computed(() => auth.customer?.name || 'Customer');
const customerInitials = computed(() => {
  const parts = String(customerName.value).trim().split(/\s+/).filter(Boolean);
  return ((parts[0]?.[0] || 'C') + (parts[1]?.[0] || '')).toUpperCase();
});
const accountLabel = computed(() => {
  const type = auth.customer?.type;
  if (!type) return 'Customer account';
  return `${type.charAt(0)}${type.slice(1).toLowerCase()} account`;
});

function saveOrder() {
  try {
    localStorage.setItem(ORDER_KEY, JSON.stringify(navItems.value.map(menuItemKey)));
  } catch (e) {
    // Order still applies for this visit when storage is blocked.
  }
}
function onDragStart(item, event) {
  event.dataTransfer.effectAllowed = 'move';
  event.dataTransfer.setData('text/plain', menuItemKey(item));
}
function onDrop(item, event) {
  const fromKey = event.dataTransfer.getData('text/plain');
  navItems.value = moveMenuItem(navItems.value, fromKey, menuItemKey(item));
  dragOverKey.value = '';
  saveOrder();
}

async function logout() {
  await auth.logout();
  router.push({ name: 'customer-login' });
}

watch(() => route.fullPath, () => {
  sidebarOpen.value = false;
});
</script>

<template>
  <div class="flex min-h-screen bg-slate-50">
    <div
      v-if="sidebarOpen"
      class="sidebar-overlay fixed inset-0 z-40 md:hidden"
      @click="sidebarOpen = false"
    ></div>

    <aside
      class="customer-sidebar text-white flex flex-col fixed md:relative z-50 h-screen transition-all duration-300"
      :class="[collapsed ? 'md:w-[4.75rem]' : 'md:w-72', 'w-72', sidebarOpen ? 'translate-x-0' : '-translate-x-full md:translate-x-0']"
    >
      <div class="customer-sidebar-brand relative">
        <template v-if="!collapsed">
          <div class="flex items-start gap-3 min-w-0 pr-4">
            <div class="customer-brand-mark">
              <img v-if="organizationLogo" :src="organizationLogo" alt="" />
              <i v-else class="fas fa-motorcycle"></i>
            </div>
            <div class="min-w-0">
              <h1 class="customer-brand-name">{{ organizationName }}</h1>
              <p class="customer-brand-sub">Customer Portal</p>
            </div>
          </div>
        </template>
        <div v-else class="flex justify-center">
          <div class="customer-brand-mark">
            <img v-if="organizationLogo" :src="organizationLogo" alt="" />
            <i v-else class="fas fa-motorcycle"></i>
          </div>
        </div>
        <button
          type="button"
          @click="toggleCollapsed"
          class="customer-collapse-btn hidden md:flex"
          :title="collapsed ? 'Expand sidebar' : 'Collapse sidebar'"
        >
          <i class="fas text-xs" :class="collapsed ? 'fa-chevron-right' : 'fa-chevron-left'"></i>
        </button>
      </div>

      <nav class="flex-1 px-3 py-4 overflow-y-auto">
        <p v-if="!collapsed" class="customer-nav-label">Account</p>
        <div
          v-for="item in navItems"
          :key="item.name"
          class="customer-nav-row"
          :class="{ 'is-drop': dragOverKey === menuItemKey(item) }"
          @dragover.prevent="dragOverKey = menuItemKey(item)"
          @drop.prevent="onDrop(item, $event)"
        >
          <span
            v-if="!collapsed"
            class="customer-drag"
            draggable="true"
            title="Drag to reorder"
            @click.prevent.stop
            @dragstart.stop="onDragStart(item, $event)"
            @dragend="dragOverKey = ''"
          ><i class="fas fa-grip-vertical"></i></span>
          <router-link
            :to="{ name: item.name }"
            class="customer-nav-link"
            :class="[collapsed ? 'is-collapsed' : '', { active: route.name === item.name }]"
            :title="collapsed ? item.label : ''"
          >
            <span class="customer-nav-icon"><i :class="item.icon"></i></span>
            <span v-if="!collapsed">{{ item.label }}</span>
          </router-link>
        </div>
      </nav>

      <div class="customer-sidebar-footer">
        <div v-if="!collapsed" class="customer-account-card">
          <div class="customer-avatar">{{ customerInitials }}</div>
          <div class="min-w-0">
            <p class="customer-account-name">{{ customerName }}</p>
            <p class="customer-account-type">{{ accountLabel }}</p>
          </div>
        </div>
        <button
          type="button"
          class="customer-logout"
          :class="{ 'is-collapsed': collapsed }"
          :title="collapsed ? 'Logout' : ''"
          @click="logout"
        >
          <i class="fas fa-sign-out-alt"></i>
          <span v-if="!collapsed">Logout</span>
        </button>
      </div>
    </aside>

    <main class="flex-1 min-w-0">
      <header class="md:hidden bg-white border-b border-slate-200 px-4 py-3 flex items-center justify-between sticky top-0 z-30">
        <button class="p-2 rounded-lg text-slate-600 hover:bg-slate-100 transition" @click="sidebarOpen = true">
          <i class="fas fa-bars text-xl"></i>
        </button>
        <h1 class="text-base font-semibold text-slate-800 truncate px-2">{{ organizationName }}</h1>
        <div class="customer-avatar customer-avatar-sm">{{ customerInitials }}</div>
      </header>

      <header class="hidden md:flex customer-topbar">
        <div class="min-w-0">
          <p class="customer-topbar-kicker">{{ accountLabel }}</p>
          <h2 class="customer-topbar-name">{{ customerName }}</h2>
        </div>
        <div class="customer-avatar">{{ customerInitials }}</div>
      </header>

      <div class="p-4 md:p-8">
        <router-view />
      </div>
    </main>
  </div>
</template>
