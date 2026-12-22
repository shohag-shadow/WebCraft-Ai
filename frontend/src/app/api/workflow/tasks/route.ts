import { NextResponse } from "next/server";
import { authorizedBackendFetch } from "@/lib/server/workflow";
import { setAuthCookies } from "@/lib/server/cookies";

async function forward(res: Response, tokens: Parameters<typeof setAuthCookies>[1] | null) {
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

export async function GET() {
  const { res, tokens } = await authorizedBackendFetch("/workflow/tasks");
  return forward(res, tokens);
}

export async function POST(request: Request) {
  let body: {
    business_name?: unknown;
    business_type?: unknown;
    description?: unknown;
  };
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Invalid request body" }, { status: 400 });
  }

  const businessName =
    typeof body.business_name === "string" ? body.business_name.trim() : "";
  const businessType =
    typeof body.business_type === "string" ? body.business_type.trim() : "";
  const description =
    typeof body.description === "string" ? body.description.trim() : "";

  if (!businessName || !businessType || !description) {
    return NextResponse.json(
      {
        detail:
          "Business name, business type and description are all required.",
      },
      { status: 400 },
    );
  }

  const { res, tokens } = await authorizedBackendFetch("/workflow/tasks", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      business_name: businessName,
      business_type: businessType,
      description,
    }),
  });
  return forward(res, tokens);
}
