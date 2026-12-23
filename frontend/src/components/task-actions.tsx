"use client";

import { useState } from "react";

type TaskAction = "retry" | "cancel" | "delete";

type TaskActionsProps = {
  taskId: string;
  state: string;
  onAction?: (action: TaskAction) => void;
};

const ACTIVE_STATES = new Set(["queued", "running", "retrying", "cancelling"]);

export function TaskActions({ taskId, state, onAction }: TaskActionsProps) {
  const [busy, setBusy] = useState<TaskAction | null>(null);
  const [error, setError] = useState<string | null>(null);
  const active = ACTIVE_STATES.has(state);
  const canRetry = state === "failed" || state === "cancelled";

  async function runAction(action: TaskAction) {
    if (busy) return;
    if (action === "delete" && !window.confirm("Remove this task and its saved data?")) {
      return;
    }

    setBusy(action);
    setError(null);
    try {
      const method = action === "delete" ? "DELETE" : "POST";
      const suffix = action === "delete" ? "" : `/${action}`;
      const response = await fetch(
        `/api/workflow/tasks/${encodeURIComponent(taskId)}${suffix}`,
        { method },
      );
      if (!response.ok) {
        let message = `Request failed (${response.status})`;
        try {
          const body = (await response.json()) as { detail?: string };
          if (body.detail) message = body.detail;
        } catch {
          // Keep the default message.
        }
        throw new Error(message);
      }
      onAction?.(action);
    } catch (actionError) {
      setError(
        actionError instanceof Error
          ? actionError.message
          : "The task action failed.",
      );
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex shrink-0 flex-wrap items-center gap-2">
      {canRetry && (
        <button
          type="button"
          disabled={busy !== null}
          onClick={() => void runAction("retry")}
          className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          {busy === "retry" ? "Retrying…" : "Retry"}
        </button>
      )}
      {active && state !== "cancelling" && (
        <button
          type="button"
          disabled={busy !== null}
          onClick={() => void runAction("cancel")}
          className="rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs font-semibold text-amber-800 hover:bg-amber-50 disabled:opacity-50"
        >
          {busy === "cancel" ? "Cancelling…" : "Cancel"}
        </button>
      )}
      {state === "cancelling" && (
        <span className="text-xs font-medium text-amber-700" role="status">
          Cancelling…
        </span>
      )}
      {!active && (
        <button
          type="button"
          disabled={busy !== null}
          onClick={() => void runAction("delete")}
          className="rounded-lg border border-rose-200 bg-white px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
        >
          {busy === "delete" ? "Removing…" : "Remove"}
        </button>
      )}
      {error && (
        <p className="basis-full text-xs text-rose-700" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
