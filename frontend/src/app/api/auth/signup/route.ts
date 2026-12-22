import { NextResponse } from "next/server";
import {
  BackendError,
  loginWithPassword,
  signupUser,
} from "@/lib/server/backend";
import { setAuthCookies } from "@/lib/server/cookies";
import { serverLog } from "@/lib/server/log";

export async function POST(request: Request) {
  let body: { email?: unknown; password?: unknown; full_name?: unknown };
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Invalid request body" }, { status: 400 });
  }

  const email = typeof body.email === "string" ? body.email.trim() : "";
  const password = typeof body.password === "string" ? body.password : "";
  const fullName = typeof body.full_name === "string" ? body.full_name.trim() : "";

  if (!email || !password || !fullName) {
    return NextResponse.json(
      { detail: "Name, email and password are required" },
      { status: 400 },
    );
  }
  if (password.length < 8) {
    return NextResponse.json(
      { detail: "Password must be at least 8 characters" },
      { status: 400 },
    );
  }

  try {
    const user = await signupUser({
      email,
      password,
      full_name: fullName,
    });
    // Log the new user in right away.
    const tokens = await loginWithPassword(email, password);
    const response = NextResponse.json({ user }, { status: 201 });
    setAuthCookies(response, tokens);
    return response;
  } catch (error) {
    if (error instanceof BackendError) {
      const status = error.status >= 500 ? 503 : error.status;
      serverLog.warn("Signup request failed", { email, status: error.status });
      return NextResponse.json({ detail: error.message }, { status });
    }
    serverLog.error("Signup request crashed", {
      email,
      error: error instanceof Error ? error.message : String(error),
    });
    return NextResponse.json(
      { detail: "Something went wrong. Try again." },
      { status: 500 },
    );
  }
}
