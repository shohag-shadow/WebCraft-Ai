import Link from "next/link";
import type { ReactNode } from "react";

export function AuthLayout({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle: string;
  children: ReactNode;
}) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden flex-col justify-between overflow-hidden bg-gradient-to-br from-indigo-700 via-indigo-600 to-violet-600 p-12 text-white lg:flex">
        <div
          className="pointer-events-none absolute -right-24 -top-24 h-80 w-80 rounded-full bg-white/10 blur-3xl"
          aria-hidden="true"
        />
        <Link href="/" className="relative flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-white/15 text-sm font-bold">
            BF
          </span>
          <span className="text-lg font-semibold tracking-tight">WebFlow Ai</span>
        </Link>

        <div className="relative max-w-md">
          <p className="text-sm font-medium uppercase tracking-widest text-indigo-200">
            Brand strategy &amp; wireframes
          </p>
          <h2 className="mt-3 text-4xl font-semibold leading-tight tracking-tight">
            Turn a niche idea into a full brand and website plan.
          </h2>
          <p className="mt-4 text-indigo-100">
            Analyze your niche, competitors, audience, brand voice, SEO and
            wireframes in one guided workflow.
          </p>
        </div>

        <p className="relative text-sm text-indigo-200">
          © WebFlow Ai
        </p>
      </div>

      <div className="flex items-center justify-center bg-slate-50 px-4 py-12 sm:px-8">
        <div className="w-full max-w-md">
          <Link
            href="/"
            className="mb-8 inline-flex items-center gap-2 text-sm font-medium text-slate-500 hover:text-slate-800 lg:hidden"
          >
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-600 to-violet-500 text-xs font-bold text-white">
              BF
            </span>
            WebFlow Ai
          </Link>

          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              {title}
            </h1>
            <p className="mt-1.5 text-sm text-slate-600">{subtitle}</p>
            <div className="mt-6">{children}</div>
          </div>

          <p className="mt-6 text-center text-sm text-slate-500">
            <Link href="/" className="hover:text-slate-800">
              ← Back to home
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
