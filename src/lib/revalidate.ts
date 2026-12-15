import { revalidatePath, revalidateTag } from "next/cache";
import { getCategoryById } from "./db";

function revalidateSharedPages(seedOnly = false): void {
  revalidatePath("/");
  revalidatePath("/sitemap.xml");
  revalidatePath("/feed");
  revalidateTag("published-sitemap", { expire: 0 });
  // The shared caches from db.ts must expire once per regular request.
  // A seed has no known row changes, so it only refreshes the shared entry paths.
  if (!seedOnly) {
    revalidateTag("published-articles-list", { expire: 0 });
    revalidateTag("tracking-products", { expire: 0 });
  }
}

export async function revalidateArticlePages(slug: string, categoryId?: string): Promise<void> {
  revalidatePath(`/articles/${slug}`);
  revalidateSharedPages();
  if (categoryId) {
    try {
      const category = await getCategoryById(categoryId);
      if (category) revalidatePath(`/category/${category.slug}`);
    } catch {
      // A category lookup must not prevent the article refresh.
    }
  }
}

export async function revalidateSyncedPages(
  slugs: string[],
  categoryIds: string[],
  categorySlugs: string[],
  seedOnly: boolean,
): Promise<void> {
  const categories = new Set(categorySlugs);
  const resolvedCategories = await Promise.all([...new Set(categoryIds)].map(getCategoryById));
  for (const category of resolvedCategories) {
    if (category) categories.add(category.slug);
  }
  for (const slug of new Set(slugs)) revalidatePath(`/articles/${slug}`);
  for (const slug of categories) revalidatePath(`/category/${slug}`);
  revalidateSharedPages(seedOnly);
}

// 商品の管理画面には逆引き用の同期差分がないため、既存の全件経路を維持する。
export function revalidateAllArticlePages(): void {
  revalidatePath("/articles/[slug]", "page");
  revalidatePath("/category/[slug]", "page");
  revalidateSharedPages();
}
