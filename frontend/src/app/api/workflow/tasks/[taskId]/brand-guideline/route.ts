import { NextResponse } from "next/server";
import { authorizedBackendFetch } from "@/lib/server/workflow";
import { setAuthCookies } from "@/lib/server/cookies";

export async function POST(
  request: Request,
  ctx: { params: Promise<{ taskId: string }> },
) {
  const { taskId } = await ctx.params;

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Invalid request body" }, { status: 400 });
  }

  const { res, tokens } = await authorizedBackendFetch(
    `/workflow/tasks/${encodeURIComponent(taskId)}/brand-guideline`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
  );

  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
    data = { detail: "Unexpected response from the API server." };
  }
  const response = NextResponse.json(data, { status: res.status });
  if (tokens) setAuthCookies(response, tokens);
  return response;
}
