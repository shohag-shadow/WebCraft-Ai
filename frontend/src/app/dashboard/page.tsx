import { Suspense } from "react";
import Link from "next/link";
import { redirect } from "next/navigation";
import type { Metadata } from "next";
import { SiteHeader } from "@/components/site-header";
import { TaskList } from "@/components/task-list";
import { getCurrentUser } from "@/lib/server/session";

export const metadata: Metadata = {
  title: "Dashboard",
};

function DashboardSkeleton() {
  return (
    <div className="space-y-6" aria-hidden="true">
      <div className="h-24 animate-pulse rounded-2xl bg-white shadow-sm" />
      <div className="h-40 animate-pulse rounded-2xl bg-white shadow-sm" />
    </div>
  );
}

async function DashboardContent() {
  const user = await getCurrentUser();
  if (!user) {
    redirect("/login");
  }

  const initials = user.full_name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-4">
          <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-indigo-600 text-base font-bold text-white">
            {initials || "U"}
          </span>
          <div>
            <h1 className="text-xl font-semibold tracking-tight text-slate-900">
              {user.full_name}
            </h1>
            <p className="text-sm text-slate-600">{user.email}</p>
          </div>
        </div>
        <Link
          href="/tasks/new"
          className="inline-flex w-fit items-center rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500"
        >
          New task
        </Link>
      </section>

      <section>
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-slate-900">
            Your tasks
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            Open a task to see progress and the website.
          </p>
        </div>
        <div className="mt-4">
          <TaskList />
        </div>
      </section>
    </div>
  );
}

export default function DashboardPage() {
  return (
    <div className="flex min-h-screen flex-col">
      <SiteHeader />
      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-10 sm:px-6">
        <Suspense fallback={<DashboardSkeleton />}>
          <DashboardContent />
        </Suspense>
      </main>
    </div>
  );
}
