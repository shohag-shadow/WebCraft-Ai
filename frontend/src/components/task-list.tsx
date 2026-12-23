"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { TaskActions } from "@/components/task-actions";
import type { TaskListItem } from "@/lib/types";

function formatDate(value?: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

function statusBadge(task: TaskListItem) {
  if (
    task.state === "running" ||
    task.state === "queued" ||
    task.state === "retrying" ||
    task.state === "cancelling"
  ) {
    return {
      label:
        task.state === "queued"
          ? "Queued"
          : task.state === "retrying"
            ? "Retrying"
            : task.state === "cancelling"
              ? "Cancelling"
              : "Running",
      className: "bg-indigo-50 text-indigo-700",
    };
  }
  if (task.state === "failed") {
    return { label: "Failed", className: "bg-rose-50 text-rose-700" };
  }
  if (task.state === "cancelled") {
    return { label: "Cancelled", className: "bg-slate-100 text-slate-600" };
  }
  if (task.state === "awaiting_approval") {
    return { label: "Needs review", className: "bg-violet-50 text-violet-700" };
  }
  if (task.has_website) {
    return {
      label: "Website ready",
      className: "bg-emerald-50 text-emerald-700",
    };
  }
  if (task.brand_guideline_approved) {
    return {
      label: "Building website",
      className: "bg-indigo-50 text-indigo-700",
    };
  }
  return {
    label: "Brand guidelines",
    className: "bg-violet-50 text-violet-700",
  };
}

export function TaskList() {
  const [tasks, setTasks] = useState<TaskListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadTasks = useCallback(async (signal?: AbortSignal) => {
    try {
      const res = await fetch("/api/workflow/tasks", {
        cache: "no-store",
        signal,
      });
      if (!res.ok) {
        let message = `Request failed (${res.status})`;
        try {
          const data = (await res.json()) as { detail?: string };
          if (data.detail) message = data.detail;
        } catch {
          // Keep default message.
        }
        if (!signal?.aborted) setError(message);
        return;
      }
      const data = (await res.json()) as TaskListItem[];
      if (!signal?.aborted) {
        setTasks(Array.isArray(data) ? data : []);
        setError(null);
      }
    } catch {
      if (!signal?.aborted) setError("Cannot reach the server.");
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const initialLoad = setTimeout(() => {
      void loadTasks(controller.signal);
    }, 0);
    const interval = setInterval(() => {
      void loadTasks();
    }, 5000);
    return () => {
      clearTimeout(initialLoad);
      controller.abort();
      clearInterval(interval);
    };
  }, [loadTasks]);

  if (error) {
    return (
      <div className="rounded-2xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-700">
        {error}
      </div>
    );
  }

  if (!tasks) {
    return (
      <div className="space-y-3" aria-hidden="true">
        {Array.from({ length: 3 }).map((_, index) => (
          <div
            key={index}
            className="h-16 animate-pulse rounded-2xl bg-white shadow-sm"
          />
        ))}
      </div>
    );
  }

  if (tasks.length === 0) {
    return (
      <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center shadow-sm">
        <p className="text-sm font-medium text-slate-800">No tasks yet</p>
        <p className="mt-1 text-sm text-slate-500">
          Start a task to create brand guidelines and a website.
        </p>
        <Link
          href="/tasks/new"
          className="mt-4 inline-flex rounded-xl bg-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-indigo-500"
        >
          Create your first task
        </Link>
      </div>
    );
  }

  return (
    <ul className="space-y-3">
      {tasks.map((task) => {
        const badge = statusBadge(task);
        const date = formatDate(task.created_at);
        return (
          <li
            key={task.task_id}
            className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:flex-row sm:items-center sm:justify-between sm:px-5"
          >
            <Link
              href={`/tasks/${task.task_id}`}
              className="flex min-w-0 flex-1 items-center justify-between gap-4 rounded-xl transition hover:text-indigo-700"
            >
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="truncate text-base font-semibold text-slate-900">
                    {task.business_name || "Untitled task"}
                  </h3>
                  <span
                    className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${badge.className}`}
                  >
                    <span className="h-1.5 w-1.5 rounded-full bg-current" />
                    {badge.label}
                  </span>
                </div>
                <p className="mt-1 truncate text-xs text-slate-500">
                  {[task.business_type, date].filter(Boolean).join(" · ")}
                </p>
              </div>
              <span className="shrink-0 text-sm font-semibold text-indigo-600">
                Open →
              </span>
            </Link>
            <TaskActions
              taskId={task.task_id}
              state={task.state}
              onAction={(action) => {
                if (action === "delete") {
                  setTasks((items) =>
                    items?.filter((item) => item.task_id !== task.task_id) ?? [],
                  );
                } else {
                  void loadTasks();
                }
              }}
            />
          </li>
        );
      })}
    </ul>
  );
}
