import { NextResponse } from "next/server";
import { authorizedBackendFetch } from "@/lib/server/workflow";
import { setAuthCookies } from "@/lib/server/cookies";

export async function GET(
  request: Request,
  ctx: { params: Promise<{ taskId: string }> },
) {
  const { taskId } = await ctx.params;
  const since = new URL(request.url).searchParams.get("since") ?? "0";
  const { res, tokens } = await authorizedBackendFetch(
    `/workflow/tasks/${encodeURIComponent(taskId)}?since=${encodeURIComponent(since)}`,
  );

  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = { detail: "Unexpected response from the API server." };
  }
  const response = NextResponse.json(body, { status: res.status });
  if (tokens) setAuthCookies(response, tokens);
  return response;
}

export async function DELETE(
  _request: Request,
  ctx: { params: Promise<{ taskId: string }> },
) {
  const { taskId } = await ctx.params;
  const { res, tokens } = await authorizedBackendFetch(
    `/workflow/tasks/${encodeURIComponent(taskId)}`,
    { method: "DELETE" },
  );

  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = { detail: "Unexpected response from the API server." };
  }
  const response = NextResponse.json(body, { status: res.status });
  if (tokens) setAuthCookies(response, tokens);
  return response;
}
