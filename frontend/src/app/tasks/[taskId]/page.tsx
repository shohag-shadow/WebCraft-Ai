import { Suspense } from "react";
import { redirect } from "next/navigation";
import type { Metadata } from "next";
import { SiteHeader } from "@/components/site-header";
import { TaskWorkflow } from "@/components/task-workflow";
import { getCurrentUser } from "@/lib/server/session";

export const metadata: Metadata = {
  title: "Task progress",
};

async function TaskContent({
  params,
}: {
  params: Promise<{ taskId: string }>;
}) {
  const { taskId } = await params;
  const user = await getCurrentUser();
  if (!user) {
    redirect("/login");
  }
  return <TaskWorkflow taskId={taskId} />;
}

export default function TaskPage({
  params,
}: {
  params: Promise<{ taskId: string }>;
}) {
  return (
    <div className="flex min-h-screen flex-col">
      <SiteHeader />
      <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-10 sm:px-6">
        <Suspense
          fallback={
            <div className="space-y-4" aria-hidden="true">
              <div className="h-28 animate-pulse rounded-2xl bg-white shadow-sm" />
              <div className="h-64 animate-pulse rounded-2xl bg-white shadow-sm" />
            </div>
          }
        >
          <TaskContent params={params} />
        </Suspense>
      </main>
    </div>
  );
}
