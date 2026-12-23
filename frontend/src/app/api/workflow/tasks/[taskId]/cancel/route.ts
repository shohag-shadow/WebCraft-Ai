import { NextResponse } from "next/server";
import { authorizedBackendFetch } from "@/lib/server/workflow";
import { setAuthCookies } from "@/lib/server/cookies";

export async function POST(
  _request: Request,
  ctx: { params: Promise<{ taskId: string }> },
) {
  const { taskId } = await ctx.params;
  const { res, tokens } = await authorizedBackendFetch(
    `/workflow/tasks/${encodeURIComponent(taskId)}/cancel`,
    { method: "POST" },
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
