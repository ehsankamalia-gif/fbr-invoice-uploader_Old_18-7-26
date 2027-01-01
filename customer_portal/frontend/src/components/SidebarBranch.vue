<script setup>
import { computed, inject } from 'vue';

defineOptions({ name: 'SidebarBranch' });

defineProps({
  items: { type: Array, required: true },
  parentKey: { type: String, default: 'main' },
  depth: { type: Number, default: 0 },
});

const menu = inject('sidebarMenu');
const collapsed = menu.collapsed;
const dragOverKey = menu.dragOverKey;
const authorityUnread = computed(() => {
  const value = menu.authorityUnread;
  const count = value && typeof value === 'object' && 'value' in value ? value.value : value;
  return Number(count || 0);
});

function sectionFor(parentKey) {
  return parentKey === 'main' ? 'main' : `child:${parentKey}`;
}

function visible(item) {
  if (item.type === 'group') {
    return (item.children || []).some((child) => visible(child));
  }
  return menu.canNav(item);
}

function flatLinks(list) {
  const links = [];
  for (const item of list) {
    if (item.type === 'group') links.push(...flatLinks(item.children || []));
    else if (item.routeName && menu.canNav(item)) links.push(item);
  }
  return links;
}
</script>

<template>
  <template v-if="collapsed && depth === 0">
    <router-link
      v-for="link in flatLinks(items)"
      :key="link.routeName"
      :to="{ name: link.routeName }"
      class="sidebar-link relative flex items-center justify-center px-2 py-3 rounded-lg mb-2"
      :class="{ 'active bg-white/15': menu.route.name === link.routeName }"
      :title="link.label"
    >
      <i :class="link.icon"></i>
      <span
        v-if="link.routeName === 'admin-authority-letter-requests' && authorityUnread > 0"
        data-al-badge
        class="al-nav-badge al-nav-badge-collapsed"
      >{{ authorityUnread }}</span>
    </router-link>
  </template>
  <template v-else>
    <template v-for="item in items" :key="menu.menuItemKey(item)">
      <div
        v-if="item.type === 'group' && visible(item)"
        class="sidebar-group mb-1 rounded-lg"
        :class="{
          'sidebar-group-parent': depth === 0,
          'sidebar-group-open': menu.isGroupOpen(item.openKey),
          'ring-1 ring-white/50': dragOverKey === menu.menuItemKey(item),
        }"
        :style="depth ? { marginLeft: `${depth * 12}px` } : null"
        @dragover.prevent="menu.onDragOver(item)"
        @drop.prevent="menu.onDrop(sectionFor(parentKey), item)"
      >
        <div class="flex items-center">
          <span
            class="cursor-grab text-white/40 hover:text-white px-1"
            draggable="true"
            title="Drag to move. Drop here to place a menu beside this one."
            @click.prevent.stop
            @dragstart.stop="menu.onDragStart(sectionFor(parentKey), item, $event)"
            @dragend="menu.onDragEnd"
            @dragover.prevent.stop="menu.onDragOver(item)"
            @drop.prevent.stop="menu.onDrop(sectionFor(parentKey), item)"
          ><i class="fas fa-grip-vertical text-xs"></i></span>
          <button
            type="button"
            title="Drop a menu here to place it inside"
            @click="menu.toggleGroup(item.openKey)"
            @dragover.prevent.stop="menu.onDragOver(item)"
            @drop.prevent.stop="menu.onNest(item)"
            class="sidebar-link sidebar-parent-btn flex-1 flex items-center justify-between px-3 py-3 rounded-lg"
            :class="depth ? 'text-sm' : ''"
          >
            <span class="flex items-center"><i :class="item.icon" class="sidebar-parent-icon w-6 mr-3"></i>{{ item.label }}</span>
            <i class="fas fa-chevron-down text-xs transition-transform" :class="{ 'rotate-180': menu.isGroupOpen(item.openKey) }"></i>
          </button>
        </div>
        <div v-if="menu.isGroupOpen(item.openKey)" class="sidebar-sub-panel">
          <SidebarBranch
            :items="(item.children || []).filter(visible)"
            :parent-key="item.openKey"
            :depth="depth + 1"
          />
        </div>
      </div>
      <div
        v-else-if="item.routeName && menu.canNav(item)"
        class="sidebar-item flex items-center min-w-0 rounded-lg mb-1"
        :class="{
          'sidebar-sub-item': depth > 0,
          'ring-1 ring-white/50': dragOverKey === menu.menuItemKey(item),
        }"
        :style="depth ? { marginLeft: `${depth * 8}px` } : null"
        @dragover.prevent.stop="menu.onDragOver(item)"
        @drop.prevent.stop="menu.onDrop(sectionFor(parentKey), item)"
      >
        <span
          class="cursor-grab text-white/40 hover:text-white px-1"
          draggable="true"
          title="Drag to reorder"
          @click.prevent.stop
          @dragstart.stop="menu.onDragStart(sectionFor(parentKey), item, $event)"
          @dragend="menu.onDragEnd"
        ><i class="fas fa-grip-vertical text-xs"></i></span>
        <router-link
          :to="{ name: item.routeName }"
          class="sidebar-link flex-1 min-w-0 flex items-center pr-2 py-2 rounded-lg"
          :class="[depth ? 'sidebar-sub-link text-sm' : 'sidebar-root-link py-3', { 'active bg-white/15': menu.route.name === item.routeName }]"
        >
          <i :class="[item.icon, depth ? 'w-5 mr-2 shrink-0' : 'w-6 mr-3 shrink-0']"></i>
          <span class="min-w-0 flex-1 leading-snug">{{ item.label }}</span>
          <span
            v-if="item.routeName === 'admin-authority-letter-requests' && authorityUnread > 0"
            data-al-badge
            class="al-nav-badge"
          >{{ authorityUnread }}</span>
        </router-link>
      </div>
      <a
        v-else-if="menu.canNav(item)"
        :href="item.href"
        class="sidebar-link flex items-center rounded-lg mb-2"
        :class="depth ? 'px-3 py-2 text-sm' : 'px-4 py-3'"
      >
        <i :class="[item.icon, depth ? 'w-5 mr-2' : 'w-6 mr-3']"></i>
        <span>{{ item.label }}</span>
      </a>
    </template>
  </template>
</template>
