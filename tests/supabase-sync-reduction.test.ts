import assert from "node:assert/strict";
import test from "node:test";
import { mergeWithLocal, pullDetailIds } from "../scripts/pull-merge.mjs";
import { planRevalidation } from "../scripts/sync-revalidation.mjs";

const earlier = "2026-12-11T04:00:00Z";
const later = "2026-12-12T04:00:00Z";

test("pull fetches missing, newer and unverifiable rows; equal and older versions reuse local payloads", () => {
  const local = [
    { id: "equal", updatedAt: earlier },
    { id: "newer", updatedAt: earlier },
    { id: "older", updatedAt: later },
    { id: "invalid", updatedAt: "unknown" },
  ];
  const index = [
    { id: "equal", updated_at: "2026-12-11T04:00:00+00:00" },
    { id: "newer", updated_at: later },
    { id: "older", updated_at: earlier },
    { id: "invalid", updated_at: earlier },
    { id: "missing", updated_at: null },
  ];
  assert.deepEqual(pullDetailIds(index, local), ["newer", "invalid", "missing"]);
});

test("pull merge keeps pending local edits and new rows, drops known remote deletions", () => {
  const remote = [
    { id: "edited", updatedAt: earlier, description: "remote" },
    { id: "invalid", updatedAt: null, description: "remote" },
  ];
  const local = [
    { id: "edited", updatedAt: later, description: "local" },
    { id: "invalid", updatedAt: later, description: "local" },
    { id: "pending", updatedAt: later, description: "new" },
    { id: "deleted", updatedAt: earlier, description: "drop" },
  ];
  assert.deepEqual(mergeWithLocal(remote, local, ["edited", "invalid", "deleted"]), {
    merged: [local[0], remote[1], local[2]],
    kept: 2,
  });
});

function synced<T extends { id: string }>(rows: T[], remoteIds = rows.map(row => row.id)) {
  return { rows, remoteIds: new Set(remoteIds) };
}

const oldArticle = { id: "a", slug: "old-article", category_id: "old-category", content: "old" };
const oldProduct = { id: "p", price: 1000, specs: { b: 2, a: 1 } };
const oldCategory = { id: "old-category", slug: "old-category" };
const base = {
  articles: synced([oldArticle]),
  products: synced([oldProduct]),
  categories: synced([oldCategory]),
};

test("seed invalidates only the shared pages; an unchanged resync sends no request", () => {
  const seed = planRevalidation(undefined, base, [], []);
  assert.equal(seed.changedCount, 0);
  assert.equal(seed.targetCount, 0);
  assert.deepEqual(seed.seeded, ["articles", "products", "categories"]);
  assert.deepEqual(seed.request, { slugs: [], categoryIds: [], categorySlugs: [], seedOnly: true });
  const unchanged = planRevalidation({ snapshots: seed.snapshots }, {
    ...base,
    products: synced([{ ...oldProduct, specs: { a: 1, b: 2 } }]),
  }, [], []);
  assert.equal(unchanged.request, null);
});

test("changes refresh prior and new URLs, changed categories, and articles that use changed products", () => {
  const seed = planRevalidation(undefined, base, [], []);
  const result = planRevalidation({ snapshots: seed.snapshots }, {
    articles: synced([{ ...oldArticle, slug: "new-article", category_id: "new-category" }]),
    products: synced([{ ...oldProduct, price: 1100 }]),
    categories: synced([{ ...oldCategory, slug: "renamed-category" }, { id: "new-category", slug: "new-category" }]),
  }, [
    { id: "b", slug: "references-product", categoryId: "new-category", productIds: ["p"] },
    { id: "c", slug: "category-breadcrumb", categoryId: "old-category", productIds: [] },
  ], [
    { id: "old-category", slug: "renamed-category" }, { id: "new-category", slug: "new-category" },
  ]);
  assert.equal(result.changedCount, 4);
  assert.equal(result.targetCount, 7);
  assert.deepEqual(result.request, {
    slugs: ["category-breadcrumb", "new-article", "old-article", "references-product"],
    categoryIds: [],
    categorySlugs: ["new-category", "old-category", "renamed-category"],
  });
});

test("an articles-only sync carries other hashes and retries pending targets; local omission is not a delete", () => {
  const seed = planRevalidation(undefined, base, [], []);
  const pending = { slugs: ["pending"], categoryIds: [], categorySlugs: ["pending-category"] };
  const localOmission = planRevalidation(
    { snapshots: seed.snapshots, pending }, { articles: synced([], ["a"]) }, [], [],
  );
  assert.deepEqual(localOmission.snapshots, seed.snapshots);
  assert.deepEqual(localOmission.request, pending);
  const removed = planRevalidation({ snapshots: seed.snapshots }, { articles: synced([]) }, [], []);
  assert.equal(removed.changedCount, 1);
  assert.deepEqual(removed.request, {
    slugs: ["old-article"], categoryIds: ["old-category"], categorySlugs: [],
  });
});

test("more than 30 per-page targets use the compatible all-pages request", () => {
  const seed = planRevalidation(undefined, base, [], []);
  const rows = Array.from({ length: 31 }, (_, i) => ({ id: String(i), slug: `article-${i}` }));
  const update = planRevalidation({ snapshots: seed.snapshots }, { articles: synced(rows, ["a"]) }, [], []);
  assert.equal(update.targetCount, 31);
  assert.deepEqual(update.request, { all: true });
});
