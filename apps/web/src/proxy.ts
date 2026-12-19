import { NextResponse, type NextRequest } from "next/server";
import { getTool } from "@/lib/tools";

// With Cache Components the page shell streams with a 200 before the page can
// call notFound(), so unknown tool slugs are rejected here, before streaming,
// to return a real 404 status.
export const config = {
  matcher: "/tools/:slug",
};

export function proxy(request: NextRequest) {
  const slug = request.nextUrl.pathname.split("/")[2] ?? "";
  if (!getTool(decodeURIComponent(slug))) {
    // No route matches this path, so Next.js renders app/not-found.tsx with a 404 status.
    return NextResponse.rewrite(new URL("/__unknown-tool__", request.url));
  }
}
