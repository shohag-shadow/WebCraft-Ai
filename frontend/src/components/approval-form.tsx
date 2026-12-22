"use client";

import { useState } from "react";
import type { ApprovalQuestion, QuestionAnswer } from "@/lib/types";

type AnswerState = {
  selected: string[];
  custom: string;
};

function emptyAnswers(questions: ApprovalQuestion[]): Record<string, AnswerState> {
  const result: Record<string, AnswerState> = {};
  for (const question of questions) {
    result[question.id] = { selected: [], custom: "" };
  }
  return result;
}

export function ApprovalForm({
  taskId,
  questions,
  onSubmitted,
}: {
  taskId: string;
  questions: ApprovalQuestion[];
  onSubmitted: () => void;
}) {
  const [answers, setAnswers] = useState<Record<string, AnswerState>>(() =>
    emptyAnswers(questions),
  );
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState<"approve" | "changes" | null>(null);

  function updateAnswer(questionId: string, updater: (prev: AnswerState) => AnswerState) {
    setAnswers((prev) => ({
      ...prev,
      [questionId]: updater(prev[questionId] ?? { selected: [], custom: "" }),
    }));
  }

  function toggleOption(question: ApprovalQuestion, optionId: string) {
    updateAnswer(question.id, (prev) => {
      if (question.type === "give_option_one") {
        return { ...prev, selected: [optionId] };
      }
      const exists = prev.selected.includes(optionId);
      return {
        ...prev,
        selected: exists
          ? prev.selected.filter((id) => id !== optionId)
          : [...prev.selected, optionId],
      };
    });
  }

  function setCustom(questionId: string, value: string) {
    updateAnswer(questionId, (prev) => ({ ...prev, custom: value }));
  }

  async function submit(approved: boolean) {
    setError(null);
    setSubmitting(approved ? "approve" : "changes");

    const payloadAnswers: QuestionAnswer[] = questions.map((question) => {
      const answer = answers[question.id] ?? { selected: [], custom: "" };
      const selectedLabels = answer.selected
        .map(
          (optionId) =>
            question.options.find((option) => option.id === optionId)?.label ??
            optionId,
        )
        .filter(Boolean);
      return {
        question_id: question.id,
        question: question.question,
        question_type: question.type,
        selected_option_ids: answer.selected,
        selected_labels: selectedLabels,
        custom: answer.custom.trim() || undefined,
        option_custom: {},
      };
    });

    try {
      const res = await fetch(`/api/workflow/tasks/${taskId}/brand-guideline`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ approved, answers: payloadAnswers }),
      });
      if (!res.ok) {
        let message = "Could not submit your review. Try again.";
        try {
          const data = (await res.json()) as { detail?: string };
          if (data.detail) message = data.detail;
        } catch {
          // Keep default message.
        }
        setError(message);
        return;
      }
      onSubmitted();
    } catch {
      setError("Cannot reach the server. Check your connection and try again.");
    } finally {
      setSubmitting(null);
    }
  }

  return (
    <div className="space-y-5">
      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
        >
          {error}
        </div>
      )}

      {questions.map((question) => {
        const answer = answers[question.id] ?? { selected: [], custom: "" };
        return (
          <fieldset
            key={question.id}
            className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm"
          >
            <legend className="text-sm font-semibold text-slate-900">
              {question.question}
            </legend>
            {question.description && (
              <p className="mt-1 text-xs leading-relaxed text-slate-500">
                {question.description}
              </p>
            )}

            {question.type === "ask_user_question" && (
              <textarea
                value={answer.custom}
                onChange={(event) => setCustom(question.id, event.target.value)}
                rows={3}
                placeholder="Type your answer..."
                className="mt-3 w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-sm outline-none transition placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/15"
              />
            )}

            {question.type !== "ask_user_question" && (
              <div className="mt-3 space-y-3">
                {question.options.map((option) => {
                  const checked = answer.selected.includes(option.id);
                  const inputId = `${question.id}-${option.id}`;
                  return (
                    <div
                      key={option.id}
                      className={`rounded-xl border p-3.5 transition ${
                        checked
                          ? "border-indigo-300 bg-indigo-50/50"
                          : "border-slate-200 bg-slate-50/50"
                      }`}
                    >
                      <label
                        htmlFor={inputId}
                        className="flex cursor-pointer items-start gap-3"
                      >
                        <input
                          id={inputId}
                          type={
                            question.type === "give_option_one"
                              ? "radio"
                              : "checkbox"
                          }
                          name={question.id}
                          checked={checked}
                          onChange={() => toggleOption(question, option.id)}
                          className="mt-0.5 h-4 w-4 accent-indigo-600"
                        />
                        <span>
                          <span className="block text-sm font-medium text-slate-900">
                            {option.label}
                          </span>
                          {option.description && (
                            <span className="mt-0.5 block text-xs leading-relaxed text-slate-500">
                              {option.description}
                            </span>
                          )}
                        </span>
                      </label>
                    </div>
                  );
                })}

                {question.allow_custom !== false && (
                  <div>
                    <label
                      htmlFor={`${question.id}-custom`}
                      className="mb-1 block text-xs font-medium text-slate-500"
                    >
                      Something else? (optional)
                    </label>
                    <textarea
                      id={`${question.id}-custom`}
                      value={answer.custom}
                      onChange={(event) =>
                        setCustom(question.id, event.target.value)
                      }
                      rows={2}
                      placeholder="Write your own answer..."
                      className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-sm text-slate-900 outline-none transition placeholder:text-slate-400 focus:border-indigo-500 focus:ring-4 focus:ring-indigo-500/15"
                    />
                  </div>
                )}
              </div>
            )}
          </fieldset>
        );
      })}

      <div className="flex flex-col gap-3 sm:flex-row">
        <button
          type="button"
          onClick={() => submit(true)}
          disabled={submitting !== null}
          className="inline-flex flex-1 items-center justify-center rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500 focus:outline-none focus-visible:ring-4 focus-visible:ring-indigo-500/30 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {submitting === "approve" ? "Approving..." : "Approve"}
        </button>
        <button
          type="button"
          onClick={() => submit(false)}
          disabled={submitting !== null}
          className="inline-flex flex-1 items-center justify-center rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 shadow-sm transition hover:bg-slate-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-indigo-500/20 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {submitting === "changes" ? "Sending..." : "Request changes"}
        </button>
      </div>
    </div>
  );
}
