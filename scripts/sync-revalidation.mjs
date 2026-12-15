import { createHash } from "node:crypto";
import { stableJsonString } from "../src/lib/stable-json.mjs";

const TABLES = ["categories", "products", "articles"];
const MAX_TARGETS = 30;

function snapshot(row) {
  return {
    hash: createHash("sha256").update(stableJsonString(row)).digest("hex"),
    slug: row.slug,
    categoryId: row.category_id,
  };
}

export function planRevalidation(previous, syncedTables, articles, categories) {
  const snapshots = { ...previous?.snapshots };
  const seeded = [];
  const changes = Object.fromEntries(TABLES.map(table => [table, []]));

  for (const [table, { rows, remoteIds }] of Object.entries(syncedTables)) {
    const before = snapshots[table];
    // Local omission alone does not delete a row from Supabase.
    const after = new Map(Object.entries(before ?? {}).filter(([id]) => remoteIds.has(id)));
    for (const row of rows) after.set(row.id, snapshot(row));
    snapshots[table] = Object.fromEntries(after);
    if (!before) {
      seeded.push(table);
      continue;
    }
    for (const [id, current] of after) {
      const old = Object.hasOwn(before, id) ? before[id] : undefined;
      if (old?.hash !== current.hash) changes[table].push({ id, old, current });
    }
    for (const [id, old] of Object.entries(before)) {
      if (!after.has(id)) changes[table].push({ id, old });
    }
  }

  const changedCount = TABLES.reduce((total, table) => total + changes[table].length, 0);
  const pending = previous?.pending;
  const slugs = new Set(pending?.slugs);
  const categorySlugs = new Set(pending?.categorySlugs);
  const categoryIds = new Set();
  for (const { old, current } of changes.articles) {
    for (const article of [old, current]) {
      if (article?.slug) slugs.add(article.slug);
      if (article?.categoryId) categoryIds.add(article.categoryId);
    }
  }
  for (const { old, current } of changes.categories) {
    if (old?.slug) categorySlugs.add(old.slug);
    if (current?.slug) categorySlugs.add(current.slug);
  }
  const productIds = new Set(changes.products.map(({ id }) => id));
  const changedCategoryIds = new Set(changes.categories.map(({ id }) => id));
  for (const article of articles) {
    // Article breadcrumbs include the category's name and link.
    if (changedCategoryIds.has(article.categoryId) || article.productIds?.some(id => productIds.has(id))) {
      if (article.slug) slugs.add(article.slug);
      if (article.categoryId) categoryIds.add(article.categoryId);
    }
  }
  const categorySlugById = new Map(categories.map(category => [category.id, category.slug]));
  // Most categories can be resolved without any additional database reads.
  for (const id of categoryIds) {
    const slug = categorySlugById.get(id);
    if (slug) {
      categorySlugs.add(slug);
      categoryIds.delete(id);
    }
  }
  for (const id of pending?.categoryIds ?? []) categoryIds.add(id);

  const targetCount = slugs.size + categorySlugs.size + categoryIds.size;
  let request = null;
  if (pending?.all || targetCount > MAX_TARGETS) {
    request = { all: true };
  } else if (pending || changedCount || seeded.length) {
    request = { slugs: [...slugs].sort(), categoryIds: [...categoryIds].sort(), categorySlugs: [...categorySlugs].sort() };
    if (!changedCount && (!pending || pending.seedOnly)) request.seedOnly = true;
  }
  return { snapshots, seeded, request, changedCount, targetCount };
}
