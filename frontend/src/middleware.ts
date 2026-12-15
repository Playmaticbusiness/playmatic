import { NextResponse, type NextRequest } from "next/server";

const ACCESS_TOKEN_COOKIE = "playmatic_access_token";
const REFRESH_TOKEN_COOKIE = "playmatic_refresh_token";

/**
 * Extract normalized hostname (without port) from incoming request headers.
 */
function resolveHostname(request: NextRequest): string {
  const forwardedHost = request.headers.get("x-forwarded-host");
  const hostHeader = forwardedHost || request.headers.get("host") || "";
  const primaryHost = hostHeader.split(",")[0]?.trim() || "";
  return primaryHost.split(":")[0]?.toLowerCase() || "";
}

/**
 * Determine whether the request targets the SaaS application subdomain (`app.playmatic.es` or `app.*`).
 */
function isAppSubdomainHost(hostname: string): boolean {
  return hostname === "app.playmatic.es" || hostname.startsWith("app.");
}

/**
 * Check whether the request carries the HttpOnly session cookie set through
 * the BFF proxy. The refresh cookie is scoped to `/api/v1/auth`, so page
 * requests only ever present the access cookie; when it has expired the
 * login page silently renews the session via the refresh cookie.
 */
function hasActiveSession(request: NextRequest): boolean {
  const accessToken = request.cookies.get(ACCESS_TOKEN_COOKIE)?.value;
  const refreshToken = request.cookies.get(REFRESH_TOKEN_COOKIE)?.value;
  return Boolean(
    (accessToken && accessToken.trim().length > 0) ||
      (refreshToken && refreshToken.trim().length > 0)
  );
}

export function middleware(request: NextRequest): NextResponse {
  const { pathname } = request.nextUrl;
  const hostname = resolveHostname(request);
  const isAppHost = isAppSubdomainHost(hostname);
  const isAuthenticated = hasActiveSession(request);

  // 1. Traffic on `app.playmatic.es` (or any `app.*` subdomain):
  if (isAppHost) {
    if (pathname === "/") {
      const targetPath = isAuthenticated ? "/dashboard/reservations" : "/login";
      return NextResponse.redirect(new URL(targetPath, request.url));
    }

    if (
      (pathname.startsWith("/dashboard") || pathname.startsWith("/admin")) &&
      !isAuthenticated
    ) {
      const loginUrl = new URL("/login", request.url);
      loginUrl.searchParams.set("redirect", pathname);
      return NextResponse.redirect(loginUrl);
    }

    if (pathname === "/login" && isAuthenticated) {
      return NextResponse.redirect(
        new URL("/dashboard/reservations", request.url)
      );
    }

    return NextResponse.next();
  }

  // 2. Traffic on `playmatic.es`, `www.playmatic.es`, or `localhost` (without `app.` subdomain):
  //    Root `/` renders the public commercial landing page (`src/app/page.tsx`) without redirecting.
  return NextResponse.next();
}

export const config = {
  matcher: [
    /*
     * Match all request paths except static files, Next.js internals, and favicons
     */
    "/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico|css|js)$).*)",
  ],
};
