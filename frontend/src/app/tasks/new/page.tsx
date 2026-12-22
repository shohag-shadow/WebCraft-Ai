import { Suspense } from "react";
import { redirect } from "next/navigation";
import type { Metadata } from "next";
import { SiteHeader } from "@/components/site-header";
import { NewTaskForm } from "@/components/new-task-form";
import { getCurrentUser } from "@/lib/server/session";

export const metadata: Metadata = {
  title: "New task",
};

async function NewTaskContent() {
  const user = await getCurrentUser();
  if (!user) {
    redirect("/login");
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
          New task
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Describe the business to create brand guidelines and a website.
        </p>
      </div>
      <NewTaskForm />
    </div>
  );
}

export default function NewTaskPage() {
  return (
    <div className="flex min-h-screen flex-col">
      <SiteHeader />
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-10 sm:px-6">
        <Suspense
          fallback={
            <div className="h-96 animate-pulse rounded-2xl bg-white shadow-sm" />
          }
        >
          <NewTaskContent />
        </Suspense>
      </main>
    </div>
  );
}
