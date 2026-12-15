import { NextResponse, type NextRequest } from "next/server";

/**
 * BFF proxy: the browser only talks to the panel origin (`app.playmatic.es`),
 * and this handler forwards to the FastAPI backend server-side.
 *
 * Session model:
 * - The backend issues `playmatic_access_token` (path `/`) and
 *   `playmatic_refresh_token` (path `/api/v1/auth`) as HttpOnly cookies.
 *   Because responses pass through this origin, the cookies are stored for
 *   the panel domain, so Next middleware can see the access cookie and the
 *   browser sends both cookies back here automatically.
 * - Token values are stripped from JSON bodies (login / refresh / tenant
 *   switch) so JavaScript never sees a session token: nothing to persist in
 *   localStorage and nothing for an XSS payload to exfiltrate.
 * - Mutating requests with a cross-origin `Origin` header are rejected as a
 *   CSRF defence on top of the cookies' SameSite=Lax attribute.
 *
 * `BACKEND_API_URL` is server-only. In production (docker-compose) it points
 * at the internal `api` service; locally it defaults to the dev backend.
 */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const BACKEND_API_URL = (
  process.env.BACKEND_API_URL || "http://127.0.0.1:8000/api/v1"
).replace(/\/$/, "");

const MUTATING_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

/** Headers forwarded to the backend; everything else (host, connection…) is dropped. */
const FORWARDED_REQUEST_HEADERS = [
  "accept",
  "accept-language",
  "content-type",
  "cookie",
  "user-agent",
  "x-forwarded-for",
  "x-real-ip",
];

/** Response headers that must not be copied verbatim (hop-by-hop / recomputed). */
const SKIPPED_RESPONSE_HEADERS = new Set([
  "connection",
  "content-encoding",
  "content-length",
  "keep-alive",
  "set-cookie",
  "transfer-encoding",
]);

function isCrossOriginMutation(request: NextRequest): boolean {
  if (!MUTATING_METHODS.has(request.method)) return false;
  const origin = request.headers.get("origin");
  if (!origin) return false;
  // Compare against the Host the browser actually addressed (forwarded by
  // Caddy in production); `nextUrl.host` is normalized by the Next server.
  const requestHost = (
    request.headers.get("x-forwarded-host") ||
    request.headers.get("host") ||
    request.nextUrl.host
  )
    .split(",")[0]!
    .trim()
    .toLowerCase();
  try {
    return new URL(origin).host.toLowerCase() !== requestHost;
  } catch {
    return true;
  }
}

/**
 * Remove session tokens from a JSON payload before it reaches the browser.
 * The cookies carrying them are forwarded untouched via Set-Cookie.
 */
function stripSessionTokens(payload: unknown): unknown {
  if (payload && typeof payload === "object" && !Array.isArray(payload)) {
    const record = { ...(payload as Record<string, unknown>) };
    if ("access_token" in record || "refresh_token" in record) {
      delete record.access_token;
      delete record.refresh_token;
      return record;
    }
  }
  return payload;
}

async function proxy(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
): Promise<NextResponse> {
  if (isCrossOriginMutation(request)) {
    return NextResponse.json(
      {
        error: {
          message: "Origen no permitido.",
          code: "CROSS_ORIGIN_FORBIDDEN",
          details: {},
        },
      },
      { status: 403 }
    );
  }

  const { path } = await context.params;
  const targetUrl = new URL(
    `${BACKEND_API_URL}/${path.map(encodeURIComponent).join("/")}`
  );
  targetUrl.search = request.nextUrl.search;

  const headers = new Headers();
  for (const name of FORWARDED_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  // Preserve the real client IP chain for backend rate limiting / logs.
  const forwardedFor = request.headers.get("x-forwarded-for");
  const realIp = request.headers.get("x-real-ip");
  if (!forwardedFor && realIp) headers.set("x-forwarded-for", realIp);
  headers.set(
    "x-forwarded-host",
    request.headers.get("x-forwarded-host") ||
      request.headers.get("host") ||
      request.nextUrl.host
  );
  headers.set(
    "x-forwarded-proto",
    request.headers.get("x-forwarded-proto") || request.nextUrl.protocol.replace(":", "")
  );

  const hasBody = !["GET", "HEAD"].includes(request.method);
  let upstream: Response;
  try {
    upstream = await fetch(targetUrl, {
      method: request.method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      redirect: "manual",
      signal: request.signal,
      // Never cache authenticated API traffic (also keeps SSE unbuffered).
      cache: "no-store",
    });
  } catch {
    return NextResponse.json(
      {
        error: {
          message: "No se pudo conectar con el servidor de Playmatic.",
          code: "BACKEND_UNREACHABLE",
          details: {},
        },
      },
      { status: 502 }
    );
  }

  const responseHeaders = new Headers();
  upstream.headers.forEach((value, name) => {
    if (!SKIPPED_RESPONSE_HEADERS.has(name.toLowerCase())) {
      responseHeaders.set(name, value);
    }
  });
  // Forward every Set-Cookie (access + refresh) as its own header.
  for (const cookie of upstream.headers.getSetCookie()) {
    responseHeaders.append("set-cookie", cookie);
  }

  const contentType = upstream.headers.get("content-type") || "";
  if (contentType.includes("application/json") && upstream.status !== 204) {
    const payload: unknown = await upstream.json().catch(() => null);
    return NextResponse.json(stripSessionTokens(payload), {
      status: upstream.status,
      headers: responseHeaders,
    });
  }

  // Stream everything else through untouched (SSE realtime, 204, plain text).
  return new NextResponse(upstream.body, {
    status: upstream.status,
    headers: responseHeaders,
  });
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
