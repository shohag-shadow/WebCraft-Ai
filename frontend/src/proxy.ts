import { NextResponse, type NextRequest } from "next/server";
import { refreshTokens } from "@/lib/server/backend";
import { ACCESS_COOKIE, REFRESH_COOKIE } from "@/lib/server/config";
import { clearAuthCookies, setAuthCookies } from "@/lib/server/cookies";
import type { TokenPair } from "@/lib/types";

const PROTECTED_PATHS = ["/dashboard", "/tasks"];
const AUTH_PAGES = ["/login", "/signup"];

function isTokenExpired(token: string): boolean {
  try {
    const payload = token.split(".")[1];
    if (!payload) return true;
    const data = JSON.parse(
      Buffer.from(payload, "base64url").toString("utf8"),
    ) as { exp?: number };
    if (typeof data.exp !== "number") return true;
    // Treat tokens that expire within 5 seconds as expired.
    return data.exp * 1000 <= Date.now() + 5000;
  } catch {
    return true;
  }
}

function redirectWithCookies(
  url: URL,
  tokens: TokenPair | null,
): NextResponse {
  const response = NextResponse.redirect(url);
  if (tokens) {
    setAuthCookies(response, tokens);
  } else {
    clearAuthCookies(response);
  }
  return response;
}

export async function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const accessToken = request.cookies.get(ACCESS_COOKIE)?.value;
  const refreshToken = request.cookies.get(REFRESH_COOKIE)?.value;

  const isProtected = PROTECTED_PATHS.some(
    (path) => pathname === path || pathname.startsWith(`${path}/`),
  );
  const isAuthPage = AUTH_PAGES.includes(pathname);
  const isHome = pathname === "/";

  if (!isProtected && !isAuthPage && !isHome) {
    return NextResponse.next();
  }

  const accessValid = !!accessToken && !isTokenExpired(accessToken);

  if (accessValid) {
    if (isAuthPage || isHome) {
      return NextResponse.redirect(new URL("/dashboard", request.url));
    }
    return NextResponse.next();
  }

  // Access token is missing or expired. Try to get a new pair.
  let tokens: TokenPair | null = null;
  if (refreshToken) {
    tokens = await refreshTokens(refreshToken);
  }

  if (tokens) {
    if (isAuthPage || isHome) {
      return redirectWithCookies(new URL("/dashboard", request.url), tokens);
    }
    const response = NextResponse.next();
    setAuthCookies(response, tokens);
    return response;
  }

  if (isProtected) {
    return redirectWithCookies(new URL("/login", request.url), null);
  }

  // Guest on the home page or an auth page: clear stale cookies and show the page.
  const response = NextResponse.next();
  if (accessToken || refreshToken) {
    clearAuthCookies(response);
  }
  return response;
}

export const config = {
  matcher: ["/", "/dashboard/:path*", "/tasks/:path*", "/login", "/signup"],
};
