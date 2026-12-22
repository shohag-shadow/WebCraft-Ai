import { cookies } from "next/headers";
import { NextResponse } from "next/server";
import { fetchMe, refreshTokens } from "@/lib/server/backend";
import { ACCESS_COOKIE, REFRESH_COOKIE } from "@/lib/server/config";
import { clearAuthCookies, setAuthCookies } from "@/lib/server/cookies";

export async function GET() {
  const store = await cookies();
  const accessToken = store.get(ACCESS_COOKIE)?.value;
  const refreshToken = store.get(REFRESH_COOKIE)?.value;

  let user = accessToken ? await fetchMe(accessToken) : null;
  let response: NextResponse = NextResponse.json(user);

  if (!user && refreshToken) {
    const tokens = await refreshTokens(refreshToken);
    if (tokens) {
      user = await fetchMe(tokens.access_token);
      if (user) {
        response = NextResponse.json(user);
        setAuthCookies(response, tokens);
        return response;
      }
    }
  }

  if (!user) {
    response = NextResponse.json(
      { detail: "Not authenticated" },
      { status: 401 },
    );
    clearAuthCookies(response);
    return response;
  }

  return response;
}
