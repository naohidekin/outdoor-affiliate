import { NextRequest, NextResponse } from "next/server";
import { isAuthenticated } from "@/lib/auth";
import {
  revalidateArticlePages,
  revalidateAllArticlePages,
  revalidateSyncedPages,
} from "@/lib/revalidate";

// 外部プロセス（Mac側の価格同期 price-monitor / sync-to-supabase 等）が
// Supabaseを直接更新した後にISRキャッシュを無効化するためのエンドポイント。
// 認証は管理画面セッション or REVALIDATE_SECRET ヘッダのどちらか。
// 秘密鍵が未設定の環境では外部からは叩けない（管理画面ログインのみ）
function hasValidSecret(request: NextRequest): boolean {
  const secret = process.env.REVALIDATE_SECRET || "";
  if (!secret) return false;
  return request.headers.get("x-revalidate-secret") === secret;
}

function isPathSegment(value: unknown): value is string {
  return typeof value === "string" && value.length > 0 && value.length <= 250
    && value !== "." && value !== ".." && !/[\s/%\\?#\[\]\p{Cc}]/u.test(value);
}

function isSegmentArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.length <= 30 && value.every(isPathSegment);
}

export async function POST(request: NextRequest) {
  if (!hasValidSecret(request) && !(await isAuthenticated())) {
    return NextResponse.json({ error: "認証が必要です" }, { status: 401 });
  }

  const parsed = await request.json().catch(() => null);
  const body = parsed && typeof parsed === "object" ? parsed : {};

  // { slug, categoryId } 指定で単一記事、{ all: true } で全記事を無効化
  if (body.all) {
    revalidateAllArticlePages();
    return NextResponse.json({ revalidated: "all" });
  }
  if (typeof body.slug === "string" && body.slug) {
    await revalidateArticlePages(body.slug, body.categoryId);
    return NextResponse.json({ revalidated: body.slug });
  }
  if ("slugs" in body || "categoryIds" in body || "categorySlugs" in body) {
    const { slugs = [], categoryIds = [], categorySlugs = [] } = body;
    if (isSegmentArray(slugs) && isSegmentArray(categoryIds) && isSegmentArray(categorySlugs)) {
      const seedOnly = body.seedOnly === true && slugs.length + categoryIds.length + categorySlugs.length === 0;
      await revalidateSyncedPages(slugs, categoryIds, categorySlugs, seedOnly);
      return NextResponse.json({ revalidated: "batch" });
    }
  }
  return NextResponse.json(
    { error: "slug、slugs、categoryIds、categorySlugs、または all を指定してください" },
    { status: 400 }
  );
}
