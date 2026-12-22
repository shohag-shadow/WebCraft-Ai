import Link from "next/link";
import { SiteHeader } from "@/components/site-header";

const features = [
  {
    title: "Niche analysis",
    description:
      "Find a clear market position and the gaps your brand can own.",
    icon: "◎",
  },
  {
    title: "Competitor analysis",
    description:
      "Compare rival brands, their messages and their weaknesses.",
    icon: "⚔",
  },
  {
    title: "Audience analysis",
    description:
      "Define your target people, their needs and what makes them buy.",
    icon: "☺",
  },
  {
    title: "Brand guidelines",
    description:
      "Get a voice, tone, palette and visual direction in one place.",
    icon: "✦",
  },
  {
    title: "SEO analysis",
    description:
      "Find keywords, content ideas and a plan to rank on search.",
    icon: "↗",
  },
  {
    title: "Wireframes & website",
    description:
      "Turn the strategy into page layouts and a ready-to-use site.",
    icon: "▦",
  },
];

const steps = [
  {
    step: "01",
    title: "Describe your idea",
    text: "Tell the app your niche, goals and the audience you want to reach.",
  },
  {
    step: "02",
    title: "Run the analysis",
    text: "The agent studies the niche, competitors, audience, brand and SEO.",
  },
  {
    step: "03",
    title: "Get your brand kit",
    text: "Review brand guidelines, wireframes and a website draft in one place.",
  },
];

export default function HomePage() {
  return (
    <div className="flex min-h-screen flex-col">
      <SiteHeader />

      <main className="flex-1">
        {/* Hero */}
        <section className="relative overflow-hidden">
          <div
            className="pointer-events-none absolute inset-x-0 top-0 -z-10 h-[520px] bg-gradient-to-b from-indigo-50 via-violet-50/60 to-transparent"
            aria-hidden="true"
          />
          <div className="mx-auto grid w-full max-w-6xl items-center gap-12 px-4 pb-20 pt-16 sm:px-6 lg:grid-cols-[1.1fr_0.9fr] lg:pt-24">
            <div>
              <span className="inline-flex items-center gap-2 rounded-full border border-indigo-200 bg-white px-3 py-1 text-xs font-semibold uppercase tracking-wider text-indigo-700 shadow-sm">
                <span className="h-1.5 w-1.5 rounded-full bg-indigo-500" />
                AI brand strategist
              </span>
              <h1 className="mt-5 text-4xl font-semibold leading-tight tracking-tight text-slate-900 sm:text-5xl">
                Build a full brand and website plan from one idea.
              </h1>
              <p className="mt-5 max-w-xl text-lg leading-relaxed text-slate-600">
                WebFlow Ai research your niche, competitors, audience, brand
                voice and SEO. Then it turns the result into wireframes and a
                website draft you can launch.
              </p>
              <div className="mt-8 flex flex-col gap-3 sm:flex-row">
                <Link
                  href="/signup"
                  className="inline-flex items-center justify-center rounded-xl bg-indigo-600 px-6 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500 focus:outline-none focus-visible:ring-4 focus-visible:ring-indigo-500/30"
                >
                  Get started free
                </Link>
                <Link
                  href="/login"
                  className="inline-flex items-center justify-center rounded-xl border border-slate-300 bg-white px-6 py-3 text-sm font-semibold text-slate-700 shadow-sm transition hover:bg-slate-50"
                >
                  Sign in to your account
                </Link>
              </div>
              <p className="mt-4 text-sm text-slate-500">
                Free to start. No credit card needed.
              </p>
            </div>

            {/* Product preview card */}
            <div className="relative">
              <div
                className="absolute -inset-6 -z-10 rounded-[2rem] bg-gradient-to-br from-indigo-200/60 to-violet-200/50 blur-2xl"
                aria-hidden="true"
              />
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xl shadow-indigo-900/5">
                <div className="flex items-center justify-between border-b border-slate-100 pb-4">
                  <div>
                    <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
                      Project
                    </p>
                    <p className="text-sm font-semibold text-slate-900">
                      Specialty coffee brand
                    </p>
                  </div>
                  <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700">
                    Strategy ready
                  </span>
                </div>
                <ul className="mt-4 space-y-3">
                  {[
                    ["Niche analysis", "Done"],
                    ["Competitor analysis", "Done"],
                    ["Audience analysis", "Done"],
                    ["Brand guidelines", "Done"],
                    ["SEO analysis", "Done"],
                    ["Wireframes & website", "In progress"],
                  ].map(([label, state]) => (
                    <li
                      key={label}
                      className="flex items-center justify-between rounded-xl border border-slate-100 bg-slate-50/70 px-3.5 py-2.5"
                    >
                      <span className="flex items-center gap-2.5 text-sm font-medium text-slate-700">
                        <span
                          className={`flex h-5 w-5 items-center justify-center rounded-full text-[10px] font-bold ${
                            state === "Done"
                              ? "bg-indigo-600 text-white"
                              : "border border-indigo-200 bg-white text-indigo-600"
                          }`}
                        >
                          {state === "Done" ? "✓" : "…"}
                        </span>
                        {label}
                      </span>
                      <span
                        className={`text-xs font-semibold ${
                          state === "Done"
                            ? "text-slate-500"
                            : "text-indigo-600"
                        }`}
                      >
                        {state}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </section>

        {/* Features */}
        <section id="features" className="border-t border-slate-200/70 bg-white py-20">
          <div className="mx-auto w-full max-w-6xl px-4 sm:px-6">
            <div className="max-w-2xl">
              <p className="text-sm font-semibold uppercase tracking-widest text-indigo-600">
                Features
              </p>
              <h2 className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">
                Everything you need to launch a brand
              </h2>
              <p className="mt-3 text-slate-600">
                Each step feeds the next. You get one connected plan, not six
                separate reports.
              </p>
            </div>

            <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
              {features.map((feature) => (
                <div
                  key={feature.title}
                  className="rounded-2xl border border-slate-200 bg-slate-50/60 p-6 transition hover:border-indigo-200 hover:bg-white hover:shadow-md hover:shadow-indigo-900/5"
                >
                  <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-indigo-50 text-xl text-indigo-600">
                    {feature.icon}
                  </span>
                  <h3 className="mt-4 text-base font-semibold text-slate-900">
                    {feature.title}
                  </h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-slate-600">
                    {feature.description}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Steps */}
        <section className="py-20">
          <div className="mx-auto w-full max-w-6xl px-4 sm:px-6">
            <div className="max-w-2xl">
              <p className="text-sm font-semibold uppercase tracking-widest text-indigo-600">
                How it works
              </p>
              <h2 className="mt-2 text-3xl font-semibold tracking-tight text-slate-900">
                Three steps from idea to launch
              </h2>
            </div>
            <div className="mt-10 grid gap-5 md:grid-cols-3">
              {steps.map((item) => (
                <div
                  key={item.step}
                  className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm"
                >
                  <span className="text-sm font-bold tracking-widest text-indigo-500">
                    {item.step}
                  </span>
                  <h3 className="mt-3 text-lg font-semibold text-slate-900">
                    {item.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-slate-600">
                    {item.text}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* CTA */}
        <section className="px-4 pb-20 sm:px-6">
          <div className="mx-auto w-full max-w-6xl overflow-hidden rounded-3xl bg-gradient-to-br from-indigo-700 via-indigo-600 to-violet-600 px-6 py-14 text-center shadow-xl shadow-indigo-900/10 sm:px-12">
            <h2 className="text-3xl font-semibold tracking-tight text-white">
              Ready to shape your brand?
            </h2>
            <p className="mx-auto mt-3 max-w-xl text-indigo-100">
              Create a free account, start your first project and see the full
              strategy in one place.
            </p>
            <div className="mt-7 flex flex-col justify-center gap-3 sm:flex-row">
              <Link
                href="/signup"
                className="inline-flex items-center justify-center rounded-xl bg-white px-6 py-3 text-sm font-semibold text-indigo-700 shadow-sm transition hover:bg-indigo-50"
              >
                Create free account
              </Link>
              <Link
                href="/login"
                className="inline-flex items-center justify-center rounded-xl border border-white/30 px-6 py-3 text-sm font-semibold text-white transition hover:bg-white/10"
              >
                Sign in
              </Link>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-slate-200 bg-white py-8">
        <div className="mx-auto flex w-full max-w-6xl flex-col items-center justify-between gap-4 px-4 text-sm text-slate-500 sm:flex-row sm:px-6">
          <p>© WebFlow Ai. Brand strategy and website wireframes.</p>
          <div className="flex gap-5">
            <Link href="/login" className="hover:text-slate-800">
              Sign in
            </Link>
            <Link href="/signup" className="hover:text-slate-800">
              Get started
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
