import type { TokenPair, User } from "@/lib/types";
import { API_URL } from "./config";
import { serverLog } from "./log";

export class BackendError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "BackendError";
    this.status = status;
  }
}

async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  const method = init?.method ?? "GET";
  try {
    const res = await fetch(`${API_URL}${path}`, { ...init, cache: "no-store" });
    if (res.status >= 500) {
      serverLog.error("Backend auth request failed", {
        method,
        path,
        status: res.status,
        requestId: res.headers.get("X-Request-ID"),
      });
    }
    return res;
  } catch (error) {
    serverLog.error("Backend auth request could not reach API", {
      method,
      path,
      error: error instanceof Error ? error.message : String(error),
    });
    throw new BackendError(
      "Cannot reach the API server. Make sure the backend is running.",
      503,
    );
  }
}

type ErrorPayload = {
  detail?: string | { msg?: string }[];
};

export async function errorMessage(res: Response): Promise<string> {
  try {
    const data = (await res.json()) as ErrorPayload;
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) {
      return data.detail
        .map((item) => item.msg ?? "Invalid value")
        .join(", ");
    }
  } catch {
    // Ignore a non-JSON error body.
  }
  return `Request failed (${res.status})`;
}

export async function loginWithPassword(
  email: string,
  password: string,
): Promise<TokenPair> {
  const body = new URLSearchParams({ username: email, password });
  const res = await apiFetch("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body,
  });
  if (!res.ok) {
    throw new BackendError(await errorMessage(res), res.status);
  }
  return res.json();
}

export async function signupUser(input: {
  email: string;
  password: string;
  full_name: string;
}): Promise<User> {
  const res = await apiFetch("/auth/signup", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new BackendError(await errorMessage(res), res.status);
  }
  return res.json();
}

export async function refreshTokens(
  refreshToken: string,
): Promise<TokenPair | null> {
  try {
    const res = await apiFetch("/auth/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });
    if (!res.ok) return null;
    return (await res.json()) as TokenPair;
  } catch {
    return null;
  }
}

export async function fetchMe(accessToken: string): Promise<User | null> {
  try {
    const res = await apiFetch("/auth/me", {
      headers: { Authorization: `Bearer ${accessToken}` },
    });
    if (!res.ok) return null;
    return (await res.json()) as User;
  } catch {
    return null;
  }
}
