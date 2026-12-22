"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

export function NewTaskForm() {
  const router = useRouter();
  const [businessName, setBusinessName] = useState("");
  const [businessType, setBusinessType] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);

    if (!businessName.trim() || !businessType.trim() || !description.trim()) {
      setError("Please fill in all three fields.");
      return;
    }

    setSubmitting(true);
    try {
      const res = await fetch("/api/workflow/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          business_name: businessName.trim(),
          business_type: businessType.trim(),
          description: description.trim(),
        }),
      });

      if (!res.ok) {
        let message = "Could not create the task. Try again.";
        try {
          const data = (await res.json()) as { detail?: string };
          if (data.detail) message = data.detail;
        } catch {
          // Keep default message.
        }
        setError(message);
        return;
      }

      const data = (await res.json()) as { task_id: string };
      router.push(`/tasks/${data.task_id}`);
    } catch {
      setError("Cannot reach the server. Check your connection and try again.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="space-y-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8"
    >
      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
        >
          {error}
        </div>
      )}

      <div>
        <label
          htmlFor="business_name"
          className="mb-1.5 block text-sm font-medium text-slate-700"
        >
          Business name
        </label>
        <input
          id="business_name"
          name="business_name"
          type="text"
          value={businessName}
          onChange={(event) => setBusinessName(event.target.value)}
          placeholder="e.g. Blue Bottle Roasters"
          className="w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm text-slate-900 shadow-sm outline-none transition placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/15"
        />
      </div>

      <div>
        <label
          htmlFor="business_type"
          className="mb-1.5 block text-sm font-medium text-slate-700"
        >
          Business type
        </label>
        <input
          id="business_type"
          name="business_type"
          type="text"
          value={businessType}
          onChange={(event) => setBusinessType(event.target.value)}
          placeholder="e.g. Specialty coffee shop"
          className="w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm text-slate-900 shadow-sm outline-none transition placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/15"
        />
      </div>

      <div>
        <label
          htmlFor="description"
          className="mb-1.5 block text-sm font-medium text-slate-700"
        >
          Business description
        </label>
        <p className="mb-2 text-xs text-slate-500">
          What you sell, who your customers are, and what makes you different.
        </p>
        <textarea
          id="description"
          name="description"
          rows={7}
          value={description}
          onChange={(event) => setDescription(event.target.value)}
          placeholder="Describe the business in detail..."
          className="w-full rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm text-slate-900 shadow-sm outline-none transition placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/15"
        />
      </div>

      <button
        type="submit"
        disabled={submitting}
        className="flex w-full items-center justify-center rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500 focus:outline-none focus-visible:ring-4 focus-visible:ring-indigo-500/30 disabled:cursor-not-allowed disabled:opacity-60 sm:w-auto sm:px-6"
      >
        {submitting ? "Starting..." : "Start task"}
      </button>
    </form>
  );
}
