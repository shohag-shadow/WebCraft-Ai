import { NextResponse } from "next/server";
import { BackendError, loginWithPassword } from "@/lib/server/backend";
import { setAuthCookies } from "@/lib/server/cookies";
import { serverLog } from "@/lib/server/log";

export async function POST(request: Request) {
  let body: { email?: unknown; password?: unknown };
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Invalid request body" }, { status: 400 });
  }

  const email = typeof body.email === "string" ? body.email.trim() : "";
  const password = typeof body.password === "string" ? body.password : "";

  if (!email || !password) {
    return NextResponse.json(
      { detail: "Email and password are required" },
      { status: 400 },
    );
  }

  try {
    const tokens = await loginWithPassword(email, password);
    const response = NextResponse.json({ ok: true });
    setAuthCookies(response, tokens);
    return response;
  } catch (error) {
    if (error instanceof BackendError) {
      const status = error.status >= 500 ? 503 : error.status;
      serverLog.warn("Login request failed", { email, status: error.status });
      return NextResponse.json({ detail: error.message }, { status });
    }
    serverLog.error("Login request crashed", {
      email,
      error: error instanceof Error ? error.message : String(error),
    });
    return NextResponse.json(
      { detail: "Something went wrong. Try again." },
      { status: 500 },
    );
  }
}
