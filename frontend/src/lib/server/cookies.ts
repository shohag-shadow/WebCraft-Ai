import type { NextResponse } from "next/server";
import type { TokenPair } from "@/lib/types";
import {
  ACCESS_COOKIE,
  ACCESS_MAX_AGE,
  REFRESH_COOKIE,
  REFRESH_MAX_AGE,
} from "./config";

const isProd = process.env.NODE_ENV === "production";

function cookieOptions(maxAge: number) {
  return {
    httpOnly: true,
    sameSite: "lax" as const,
    secure: isProd,
    path: "/",
    maxAge,
  };
}

export function setAuthCookies(
  response: NextResponse,
  tokens: TokenPair,
): void {
  response.cookies.set({
    name: ACCESS_COOKIE,
    value: tokens.access_token,
    ...cookieOptions(ACCESS_MAX_AGE),
  });
  response.cookies.set({
    name: REFRESH_COOKIE,
    value: tokens.refresh_token,
    ...cookieOptions(REFRESH_MAX_AGE),
  });
}

export function clearAuthCookies(response: NextResponse): void {
  response.cookies.set({
    name: ACCESS_COOKIE,
    value: "",
    ...cookieOptions(0),
  });
  response.cookies.set({
    name: REFRESH_COOKIE,
    value: "",
    ...cookieOptions(0),
  });
}
