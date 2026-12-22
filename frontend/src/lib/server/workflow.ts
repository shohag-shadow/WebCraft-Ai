import { cookies } from "next/headers";
import type { TokenPair } from "@/lib/types";
import { refreshTokens } from "./backend";
import { ACCESS_COOKIE, API_URL, REFRESH_COOKIE } from "./config";
import { serverLog } from "./log";

type BackendResult = {
  res: Response;
  tokens: TokenPair | null;
};

async function rawFetch(
  path: string,
  init: RequestInit,
  token?: string,
): Promise<Response | null> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const method = init.method ?? "GET";
  try {
    const res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers,
      cache: "no-store",
    });
    if (res.status >= 500) {
      serverLog.error("Backend request failed", {
        method,
        path,
        status: res.status,
        requestId: res.headers.get("X-Request-ID"),
      });
    }
    return res;
  } catch (error) {
    serverLog.error("Backend request could not reach API", {
      method,
      path,
      error: error instanceof Error ? error.message : String(error),
    });
    return null;
  }
}

function unavailable(): Response {
  return new Response(
    JSON.stringify({
      detail: "Cannot reach the API server. Make sure the backend is running.",
    }),
    { status: 503, headers: { "Content-Type": "application/json" } },
  );
}

/**
 * Call the backend with the user's access token. If the token is expired,
 * refresh it once and retry. Returns the refreshed token pair when used.
 */
export async function authorizedBackendFetch(
  path: string,
  init: RequestInit = {},
): Promise<BackendResult> {
  const store = await cookies();
  const accessToken = store.get(ACCESS_COOKIE)?.value;
  const refreshToken = store.get(REFRESH_COOKIE)?.value;

  let res = await rawFetch(path, init, accessToken);
  if (res && res.status !== 401) {
    return { res, tokens: null };
  }

  if (refreshToken) {
    serverLog.info("Access token rejected; trying refresh", {
      method: init.method ?? "GET",
      path,
    });
    const tokens = await refreshTokens(refreshToken);
    if (tokens) {
      res = await rawFetch(path, init, tokens.access_token);
      if (res) {
        serverLog.info("Token refreshed and request retried", {
          method: init.method ?? "GET",
          path,
          status: res.status,
        });
        return { res, tokens };
      }
    } else {
      serverLog.warn("Token refresh failed", { path });
    }
  }

  if (!res) {
    return { res: unavailable(), tokens: null };
  }
  return { res, tokens: null };
}
