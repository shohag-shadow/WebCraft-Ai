"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import type { SyntheticEvent } from "react";
import type { ChatMessage, GeneratedWebsite } from "@/lib/types";

type PreviewPage = {
  html: string;
  slug: string;
  fileName: string;
};

function normalizeSlug(value: string): string {
  return value
    .trim()
    .replace(/^\/+|\/+$/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

function getPreviewPageList(website: GeneratedWebsite): PreviewPage[] {
  const metaList = Array.isArray(website.page_list) ? website.page_list : [];
  return getPreviewPages(website).map((html, index) => {
    const meta = metaList[index];
    const bodyMatch = html.match(
      /<body\b[^>]*data-page-slug\s*=\s*["']([^"']+)["']/i,
    );
    const slugMatch =
      bodyMatch || html.match(/data-page-slug\s*=\s*["']([^"']+)["']/i);
    const slug =
      normalizeSlug(meta?.slug || slugMatch?.[1] || "") ||
      (index === 0 ? "home" : `page-${index + 1}`);
    const fileName =
      meta?.file_name ||
      (index === 0 || slug === "home" || slug === "index"
        ? "index.html"
        : `${slug}.html`);
    return { html, slug, fileName };
  });
}

export function getPreviewPages(website: GeneratedWebsite): string[] {
  if (Array.isArray(website.pages)) {
    const pages = website.pages.filter(
      (page): page is string => typeof page === "string" && page.length > 0,
    );
    if (pages.length > 0) return pages;
  }
  return typeof website.html === "string" && website.html.length > 0
    ? [website.html]
    : [];
}

export function buildPreviewHtml(website: GeneratedWebsite): string {
  return getPreviewPages(website)[0] ?? "";
}

function formatTime(value?: number | null): string {
  if (!value) return "";
  return new Date(value * 1000).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  });
}

function ChatPanel({
  taskId,
  messages,
  running,
  onDispatched,
}: {
  taskId: string;
  messages: ChatMessage[];
  running: boolean;
  onDispatched: () => void;
}) {
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages.length, running]);

  async function handleSend() {
    const text = input.trim();
    if (!text || sending || running) return;
    setSending(true);
    setError(null);
    try {
      const res = await fetch(`/api/workflow/tasks/${taskId}/messages`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text }),
      });
      if (!res.ok) {
        let detail = `Request failed (${res.status})`;
        try {
          const data = (await res.json()) as { detail?: string };
          if (data.detail) detail = data.detail;
        } catch {
          // Keep default message.
        }
        setError(detail);
        return;
      }
      setInput("");
      onDispatched();
    } catch {
      setError("Cannot reach the server. Try again.");
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="border-b border-slate-100 px-4 py-3">
        <p className="text-sm font-semibold text-slate-900">Changes</p>
        <p className="mt-0.5 text-xs text-slate-500">
          Ask for layout, copy, or color changes.
        </p>
      </div>

      <div ref={listRef} className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-4">
        {messages.length === 0 && (
          <div className="rounded-xl bg-slate-50 px-3.5 py-3 text-xs leading-relaxed text-slate-500">
            Tell me what to change in the website.
          </div>
        )}
        {messages.map((message, index) => (
          <div
            key={`${message.created_at ?? index}-${index}`}
            className={`flex ${message.role === "user" ? "justify-end" : "justify-start"}`}
          >
            <div
              className={`max-w-[90%] whitespace-pre-wrap break-words rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed ${
                message.role === "user"
                  ? "bg-indigo-600 text-white"
                  : "border border-slate-200 bg-slate-50 text-slate-700"
              }`}
            >
              {message.content}
              {formatTime(message.created_at) && (
                <span
                  className={`mt-1 block text-[10px] ${
                    message.role === "user" ? "text-indigo-200" : "text-slate-400"
                  }`}
                >
                  {formatTime(message.created_at)}
                </span>
              )}
            </div>
          </div>
        ))}
        {running && (
          <div className="flex justify-start">
            <div className="inline-flex items-center gap-2 rounded-2xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-500">
              <span className="h-3.5 w-3.5 rounded-full border-2 border-indigo-500 border-t-transparent animate-spin" />
              Updating your website...
            </div>
          </div>
        )}
      </div>

      <div className="border-t border-slate-100 px-4 py-3">
        {error && <p className="mb-2 text-xs text-rose-600">{error}</p>}
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void handleSend();
          }}
          className="flex items-end gap-2"
        >
          <textarea
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void handleSend();
              }
            }}
            rows={2}
            placeholder={
              running ? "Wait for the update to finish..." : "Describe your changes..."
            }
            disabled={sending || running}
            className="min-h-[44px] flex-1 resize-none rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 outline-none placeholder:text-slate-400 focus:border-indigo-400 focus:ring-2 focus:ring-indigo-100 disabled:opacity-60"
          />
          <button
            type="submit"
            disabled={sending || running || !input.trim()}
            className="rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {sending ? "Sending..." : "Send"}
          </button>
        </form>
      </div>
    </div>
  );
}

export function SiteWorkspace({
  taskId,
  website,
  messages,
  running,
  brandName,
  onDispatched,
}: {
  taskId: string;
  website: GeneratedWebsite;
  messages: ChatMessage[];
  running: boolean;
  brandName?: string;
  onDispatched: () => void;
}) {
  const pages = useMemo(() => getPreviewPageList(website), [website]);
  const [activePage, setActivePage] = useState(0);
  const safePageIndex = Math.min(activePage, Math.max(pages.length - 1, 0));
  const previewHtml = pages[safePageIndex]?.html ?? "";
  const pagesRef = useRef<PreviewPage[]>(pages);
  const activePageRef = useRef(safePageIndex);
  const pendingHashRef = useRef("");
  useEffect(() => {
    pagesRef.current = pages;
  }, [pages]);
  useEffect(() => {
    activePageRef.current = safePageIndex;
  }, [safePageIndex]);

  const handleFrameLoad = (event: SyntheticEvent<HTMLIFrameElement>) => {
    const doc = event.currentTarget.contentDocument;
    if (!doc) return;

    const pendingHash = pendingHashRef.current;
    if (pendingHash) {
      pendingHashRef.current = "";
      doc.getElementById(pendingHash)?.scrollIntoView();
    }

    doc.addEventListener(
      "click",
      (clickEvent) => {
        if (
          clickEvent.defaultPrevented ||
          clickEvent.button !== 0 ||
          clickEvent.metaKey ||
          clickEvent.ctrlKey ||
          clickEvent.shiftKey ||
          clickEvent.altKey
        ) {
          return;
        }
        const target = clickEvent.target as Element | null;
        const anchor = target?.closest?.("a");
        if (!anchor) return;
        const rawHref = anchor.getAttribute("href") || "";
        if (
          !rawHref ||
          rawHref.startsWith("#") ||
          /^(https?:|mailto:|tel:|javascript:|data:)/i.test(rawHref)
        ) {
          return;
        }
        // Keep all relative links inside the preview. A bad link must not
        // replace the iframe with a broken page.
        clickEvent.preventDefault();
        const [pathPart, hashPart = ""] = rawHref.split("#");
        const pathOnly = pathPart.split("?")[0];
        const pathName = pathOnly.replace(/^.*\//, "").toLowerCase();
        const cleanPath = normalizeSlug(pathName.replace(/\.html?$/i, ""));
        const isHomePath = pathOnly === "/" || pathOnly === "" || pathName === "";
        const matchIndex = pagesRef.current.findIndex((page, index) => {
          if (isHomePath) return index === 0 || page.fileName === "index.html";
          if (!cleanPath) return false;
          const file = page.fileName.replace(/\.html?$/i, "").toLowerCase();
          return (
            page.fileName.toLowerCase() === pathName ||
            page.fileName.toLowerCase() === `${cleanPath}.html` ||
            page.slug === cleanPath ||
            file === cleanPath
          );
        });
        if (matchIndex < 0) return;
        if (matchIndex === activePageRef.current) {
          if (hashPart) doc.getElementById(hashPart)?.scrollIntoView();
          return;
        }
        if (hashPart) pendingHashRef.current = hashPart;
        setActivePage(matchIndex);
      },
      true,
    );
  };

  const openInNewTab = () => {
    if (!previewHtml) return;
    const blob = new Blob([previewHtml], { type: "text/html" });
    const url = URL.createObjectURL(blob);
    window.open(url, "_blank", "noopener,noreferrer");
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  };

  return (
    <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 px-4 py-3 sm:px-5">
        <h2 className="text-base font-semibold tracking-tight text-slate-900">
          Website
        </h2>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={openInNewTab}
            disabled={!previewHtml}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            Open in new tab
          </button>
        </div>
      </div>

      <div className="grid gap-0 lg:grid-cols-[minmax(320px,380px)_minmax(0,1fr)]">
        <div className="border-b border-slate-200 lg:border-b-0 lg:border-r">
          <div className="h-[62vh] min-h-[480px] lg:h-[74vh]">
            <ChatPanel
              taskId={taskId}
              messages={messages}
              running={running}
              onDispatched={onDispatched}
            />
          </div>
        </div>

        <div className="flex flex-col bg-slate-100">
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 bg-white px-4 py-2.5">
            <span className="truncate rounded-md bg-slate-100 px-2.5 py-1 text-xs text-slate-500">
              {brandName ? `${brandName} preview` : "Website preview"}
            </span>
          </div>
          <div className="relative min-h-[480px] flex-1 p-2 lg:h-[70vh] lg:p-3">
            {previewHtml ? (
              <iframe
                title="Generated website preview"
                srcDoc={previewHtml}
                onLoad={handleFrameLoad}
                sandbox="allow-scripts allow-same-origin allow-forms allow-popups"
                className="h-full min-h-[460px] w-full rounded-xl border border-slate-200 bg-white shadow-sm"
              />
            ) : (
              <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center text-sm text-slate-500">
                Preview is not ready.
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
