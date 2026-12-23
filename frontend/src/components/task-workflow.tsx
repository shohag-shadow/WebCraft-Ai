"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ApprovalForm } from "@/components/approval-form";
import { BrandGuidelineView } from "@/components/brand-guideline-view";
import { SiteWorkspace } from "@/components/site-workspace";
import { TaskActions } from "@/components/task-actions";
import type { GeneratedWebsite, PollStep, TaskPoll } from "@/lib/types";

const STATE_BADGE: Record<string, { label: string; className: string }> = {
  queued: { label: "Queued", className: "bg-slate-100 text-slate-600" },
  running: { label: "Running", className: "bg-indigo-50 text-indigo-700" },
  retrying: { label: "Retrying", className: "bg-amber-50 text-amber-700" },
  cancelling: { label: "Cancelling", className: "bg-amber-50 text-amber-700" },
  awaiting_approval: {
    label: "Needs review",
    className: "bg-violet-50 text-violet-700",
  },
  completed: { label: "Completed", className: "bg-emerald-50 text-emerald-700" },
  failed: { label: "Failed", className: "bg-rose-50 text-rose-700" },
  cancelled: { label: "Cancelled", className: "bg-slate-100 text-slate-600" },
};

function StepIcon({ status }: { status: PollStep["status"] }) {
  if (status === "completed") {
    return (
      <span className="flex h-5 w-5 items-center justify-center rounded-full bg-indigo-600 text-xs font-bold text-white">
        ✓
      </span>
    );
  }
  if (status === "running") {
    return (
      <span className="flex h-5 w-5 items-center justify-center rounded-full border-2 border-indigo-500 border-t-transparent animate-spin" />
    );
  }
  if (status === "failed") {
    return (
      <span className="flex h-5 w-5 items-center justify-center rounded-full bg-rose-600 text-xs font-bold text-white">
        !
      </span>
    );
  }
  return (
    <span className="flex h-5 w-5 items-center justify-center rounded-full border border-slate-300 bg-white" />
  );
}

function StepList({ steps }: { steps: PollStep[] }) {
  return (
    <ol className="space-y-1.5">
      {steps.map((step) => (
        <li
          key={step.id}
          className="flex items-start gap-3 rounded-xl px-3 py-2"
        >
          <StepIcon status={step.status} />
          <div className="min-w-0 flex-1">
            <p
              className={`text-sm font-medium ${
                step.status === "pending" ? "text-slate-500" : "text-slate-800"
              }`}
            >
              {step.label}
            </p>
            {step.message &&
              (step.status === "running" || step.status === "failed") && (
                <p className="mt-0.5 text-xs leading-relaxed text-slate-500">
                  {step.message}
                </p>
              )}
          </div>
        </li>
      ))}
    </ol>
  );
}

export function TaskWorkflow({ taskId }: { taskId: string }) {
  const router = useRouter();
  const [poll, setPoll] = useState<TaskPoll | null>(null);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function tick() {
      try {
        const res = await fetch(`/api/workflow/tasks/${taskId}`, {
          cache: "no-store",
        });
        if (!res.ok) {
          let message = `Request failed (${res.status})`;
          try {
            const data = (await res.json()) as { detail?: string };
            if (data.detail) message = data.detail;
          } catch {
            // Keep default message.
          }
          if (!cancelled) {
            setFetchError(message);
            setPoll((prev) => prev);
          }
          timer = setTimeout(tick, 4000);
          return;
        }
        const data = (await res.json()) as TaskPoll;
        if (cancelled) return;
        setPoll(data);
        setFetchError(null);

        const terminal = ["completed", "failed", "cancelled"].includes(data.state);
        if (!terminal) {
          const delay =
            data.state === "awaiting_approval" ? 4000 : 2000;
          timer = setTimeout(tick, delay);
        }
      } catch {
        if (!cancelled) {
          setFetchError("Cannot reach the server. Retrying...");
          timer = setTimeout(tick, 3000);
        }
      }
    }

    tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [taskId, refreshKey]);

  const handleSubmitted = useCallback(() => {
    setPoll((prev) =>
      prev
        ? {
            ...prev,
            state: "queued",
            phase: "site_generation",
            phase_label: "Submitting your review",
            message: "Sending your answers...",
          }
        : prev,
    );
    setRefreshKey((key) => key + 1);
  }, []);

  if (fetchError && !poll) {
    return (
      <div className="rounded-2xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-700">
        <p>{fetchError}</p>
        <Link
          href="/dashboard"
          className="mt-3 inline-block font-semibold text-rose-800 underline"
        >
          Back to dashboard
        </Link>
      </div>
    );
  }

  if (!poll) {
    return (
      <div className="space-y-4" aria-hidden="true">
        <div className="h-28 animate-pulse rounded-2xl bg-white shadow-sm" />
        <div className="h-64 animate-pulse rounded-2xl bg-white shadow-sm" />
      </div>
    );
  }

  const isSitePhase =
    poll.phase === "site_generation" &&
    (poll.state === "running" ||
      poll.state === "queued" ||
      poll.state === "retrying");
  const brandGuidelineApproved = Boolean(
    poll.result && (poll.result as { brand_guideline_approved?: boolean }).brand_guideline_approved,
  );
  const resultRecord = (poll.result ?? {}) as {
    generated_website?: GeneratedWebsite;
  };
  const generatedPages = Array.isArray(resultRecord.generated_website?.pages)
    ? resultRecord.generated_website.pages.filter(
        (page): page is string => typeof page === "string" && page.length > 0,
      )
    : [];
  const generatedWebsite =
    resultRecord.generated_website &&
    (generatedPages.length > 0 ||
      (typeof resultRecord.generated_website.html === "string" &&
        resultRecord.generated_website.html.length > 0))
      ? resultRecord.generated_website
      : null;
  const siteIsUpdating =
    poll.state === "queued" ||
    poll.state === "running" ||
    poll.state === "retrying";
  const latestChatMessage = poll.chat_messages[poll.chat_messages.length - 1];
  const completedEditFailure =
    latestChatMessage?.role === "assistant" &&
    poll.state === "completed" &&
    latestChatMessage.manager_response?.intent === "edit_failed"
      ? latestChatMessage.manager_response.message
      : undefined;
  const failedFollowUpWithWebsite =
    poll.state === "failed" &&
    Boolean(generatedWebsite) &&
    latestChatMessage?.role === "user";
  const editFailureMessage = completedEditFailure
    ? completedEditFailure
    : failedFollowUpWithWebsite
      ? poll.error || poll.message
      : null;
  const editFailed = Boolean(editFailureMessage);
  const badge = editFailed
    ? { label: "Edit not applied", className: "bg-rose-50 text-rose-700" }
    : STATE_BADGE[poll.state] ?? STATE_BADGE.queued;
  const isUpdatingExistingWebsite = Boolean(generatedWebsite) && siteIsUpdating;
  const researchSteps = poll.steps.filter((step) => step.phase !== "site_generation");

  return (
    <div className="space-y-6">
      <Link
        href="/dashboard"
        className="inline-block text-sm font-medium text-slate-600 hover:text-slate-900"
      >
        ← Dashboard
      </Link>

      {/* Task header + progress */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            {poll.business.business_type && (
              <p className="text-xs font-semibold uppercase tracking-wider text-indigo-600">
                {poll.business.business_type}
              </p>
            )}
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">
              {poll.business.business_name || "Your task"}
            </h1>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <span
              className={`inline-flex w-fit items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${badge.className}`}
            >
              <span className="h-1.5 w-1.5 rounded-full bg-current" />
              {badge.label}
            </span>
            <TaskActions
              taskId={taskId}
              state={poll.state}
              onAction={(action) => {
                if (action === "delete") {
                  router.push("/dashboard");
                } else {
                  setRefreshKey((key) => key + 1);
                }
              }}
            />
          </div>
        </div>

        <div className="mt-5">
          {editFailed ? (
            <div
              className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
              role="alert"
            >
              <p className="font-semibold">The edit was not applied.</p>
              <p className="mt-1">{editFailureMessage}</p>
              <p className="mt-1 text-xs text-rose-700">
                Your existing website preview is unchanged.
              </p>
            </div>
          ) : isUpdatingExistingWebsite ? (
            <div
              className="flex items-center gap-2 text-sm text-indigo-700"
              role="status"
              aria-live="polite"
            >
              <span className="h-4 w-4 rounded-full border-2 border-indigo-500 border-t-transparent animate-spin" />
              <span>
                Working on your request. Your existing website preview remains available.
              </span>
            </div>
          ) : (
            <>
              <div className="flex items-center justify-between gap-3 text-sm">
                <span className="font-medium text-slate-800">
                  {poll.phase_label}
                </span>
                <span className="font-semibold text-indigo-600">
                  {poll.progress}%
                </span>
              </div>
              <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-100">
                <div
                  className={`h-full rounded-full transition-all duration-500 ${
                    poll.state === "failed" ? "bg-rose-500" : "bg-indigo-600"
                  }`}
                  style={{ width: `${Math.max(4, poll.progress)}%` }}
                />
              </div>
              <p className="mt-2 text-sm text-slate-600">{poll.message}</p>
            </>
          )}
          {poll.state === "retrying" && (
            <p className="mt-1 text-xs font-medium text-amber-700">
              Retry {poll.retry_count} of {poll.max_retries}
            </p>
          )}
          {fetchError && poll && (
            <p className="mt-1 text-xs text-amber-600">{fetchError}</p>
          )}
        </div>
      </section>

      {/* Failed state */}
      {poll.state === "failed" && !editFailed && (
        <section className="rounded-2xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-700">
          <h2 className="text-base font-semibold text-rose-800">
            The workflow failed
          </h2>
          <p className="mt-2">
            {poll.error || "An unexpected error stopped the workflow."}
          </p>
          <div className="mt-4">
            <StepList steps={poll.steps} />
          </div>
          <Link
            href="/tasks/new"
            className="mt-4 inline-flex rounded-xl bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-500"
          >
            Start a new task
          </Link>
        </section>
      )}

      {poll.state === "cancelled" && (
        <section className="rounded-2xl border border-slate-200 bg-slate-50 p-6 text-sm text-slate-700">
          <h2 className="text-base font-semibold text-slate-900">
            The workflow was cancelled
          </h2>
          <p className="mt-2">
            You can retry this task or remove it using the controls above.
          </p>
        </section>
      )}

      {/* Brand guideline review */}
      {poll.state === "awaiting_approval" && poll.brand_guideline && (
        <>
          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
            <h2 className="text-lg font-semibold tracking-tight text-slate-900">
              Your brand guidelines
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              Review the guideline, then answer the questions below.
            </p>
            <div className="mt-5">
              <BrandGuidelineView guideline={poll.brand_guideline} />
            </div>
            {researchSteps.length > 0 && (
              <details className="mt-6 border-t border-slate-100 pt-4">
                <summary className="cursor-pointer text-sm font-medium text-slate-600 hover:text-slate-900">
                  Show completed steps
                </summary>
                <div className="mt-3">
                  <StepList steps={researchSteps} />
                </div>
              </details>
            )}
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
            <h2 className="text-lg font-semibold tracking-tight text-slate-900">
              Review & approve
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              Pick the options you like or ask for changes.
            </p>
            <div className="mt-5">
              <ApprovalForm
                key={`${poll.job_id ?? ""}-${poll.approval_questions.length}`}
                taskId={taskId}
                questions={poll.approval_questions}
                onSubmitted={handleSubmitted}
              />
            </div>
          </section>
        </>
      )}

      {/* Progress while analysis or site generation runs */}
      {poll.state !== "awaiting_approval" &&
        poll.state !== "completed" &&
        poll.state !== "failed" &&
        !isUpdatingExistingWebsite && (
          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-lg font-semibold tracking-tight text-slate-900">
                {isSitePhase ? "Generating website" : "Running analysis"}
              </h2>
              <span className="inline-flex items-center gap-2 text-xs font-medium text-indigo-600">
                <span className="h-3.5 w-3.5 rounded-full border-2 border-indigo-500 border-t-transparent animate-spin" />
                {poll.state === "queued" ? "Queued" : "In progress"}
              </span>
            </div>
            <div className="mt-4">
              <StepList steps={poll.steps} />
            </div>
          </section>
        )}

      {/* Website preview + chat */}
      {generatedWebsite && poll.state !== "awaiting_approval" && (
        <SiteWorkspace
          taskId={taskId}
          website={generatedWebsite}
          messages={poll.chat_messages ?? []}
          running={siteIsUpdating}
          brandName={poll.business.business_name}
          onDispatched={handleSubmitted}
        />
      )}

      {/* Completed without a website */}
      {poll.state === "completed" && !generatedWebsite && (
        <section className="rounded-2xl border border-emerald-200 bg-emerald-50/60 p-6 shadow-sm sm:p-8">
          <h2 className="text-lg font-semibold tracking-tight text-slate-900">
            {brandGuidelineApproved
              ? "No website was returned"
              : "Workflow complete"}
          </h2>
          <p className="mt-2 text-sm leading-relaxed text-slate-600">
            {brandGuidelineApproved
              ? "The workflow finished but did not return a website. Start a new task to try again."
              : "The workflow finished without brand guidelines or a website."}
          </p>
          <Link
            href="/tasks/new"
            className="mt-4 inline-flex rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 shadow-sm hover:bg-slate-50"
          >
            Start a new task
          </Link>
        </section>
      )}
    </div>
  );
}
