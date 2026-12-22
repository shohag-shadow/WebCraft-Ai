import { cookies } from "next/headers";
import type { User } from "@/lib/types";
import { fetchMe } from "./backend";
import { ACCESS_COOKIE } from "./config";

export async function getCurrentUser(): Promise<User | null> {
  const store = await cookies();
  const token = store.get(ACCESS_COOKIE)?.value;
  if (!token) return null;
  return fetchMe(token);
}
