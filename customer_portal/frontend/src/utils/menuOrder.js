export function menuItemKey(item) {
  return item.openKey || item.routeName || item.name || item.label;
}

export function applyMenuOrder(list, savedKeys) {
  if (!Array.isArray(savedKeys) || !savedKeys.length) return list.slice();
  const remaining = new Map(list.map((item) => [menuItemKey(item), item]));
  const ordered = [];
  for (const key of savedKeys) {
    if (remaining.has(key)) {
      ordered.push(remaining.get(key));
      remaining.delete(key);
    }
  }
  for (const item of remaining.values()) ordered.push(item);
  return ordered;
}

export function moveMenuItem(list, fromKey, toKey) {
  const from = list.findIndex((item) => menuItemKey(item) === fromKey);
  const to = list.findIndex((item) => menuItemKey(item) === toKey);
  if (from < 0 || to < 0 || from === to) return list;
  const next = list.slice();
  const [moved] = next.splice(from, 1);
  next.splice(to, 0, moved);
  return next;
}

function flattenDefaults(list, parentKey, into) {
  for (const item of list) {
    const key = menuItemKey(item);
    const node = item.children ? { ...item, children: [] } : { ...item };
    into.push({ key, node, defaultParent: parentKey });
    if (item.children) flattenDefaults(item.children, key, into);
  }
}

function destinationFor(entry, flat, placement, groupKeys) {
  const requested = typeof placement?.[entry.key] === 'string' ? placement[entry.key] : entry.defaultParent;
  if (requested === entry.key) return entry.defaultParent;
  const seen = new Set([entry.key]);
  let cursor = requested;
  while (cursor && cursor !== 'main') {
    if (seen.has(cursor) || !groupKeys.has(cursor)) return entry.defaultParent;
    seen.add(cursor);
    const parent = flat.find((item) => item.key === cursor);
    cursor = typeof placement?.[cursor] === 'string' ? placement[cursor] : (parent?.defaultParent || 'main');
  }
  return requested;
}

// Rebuild the sidebar from the default tree plus a saved placement.
// placement maps an item key to 'main' or the parent openKey it was dragged under.
// Items with no placement stay in their original parent. A parent menu can sit
// under another parent menu. A cycle falls back to the original parent.
export function applyMenuTree(defaultItems, saved) {
  const flat = [];
  flattenDefaults(defaultItems, 'main', flat);
  const groupKeys = new Set(flat.filter((entry) => entry.node.type === 'group').map((entry) => entry.key));
  const placement = saved?.placement;
  const buckets = new Map();
  for (const entry of flat) {
    const dest = destinationFor(entry, flat, placement, groupKeys);
    if (!buckets.has(dest)) buckets.set(dest, []);
    buckets.get(dest).push(entry.node);
  }
  function orderList(parentKey) {
    const savedKeys = parentKey === 'main' ? saved?.main : saved?.children?.[parentKey];
    return applyMenuOrder(buckets.get(parentKey) || [], savedKeys).map((node) => (
      node.type === 'group'
        ? { ...node, children: orderList(node.openKey) }
        : node
    ));
  }
  return orderList('main');
}
