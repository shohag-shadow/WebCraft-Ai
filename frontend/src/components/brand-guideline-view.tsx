import type { BrandGuideline, ColorSwatch } from "@/lib/types";

function ListSection({ title, items }: { title: string; items?: string[] }) {
  if (!items || items.length === 0) return null;
  return (
    <div>
      <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
      <ul className="mt-2 list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-slate-600">
        {items.map((item, index) => (
          <li key={index}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

function Swatch({ label, swatch }: { label: string; swatch?: ColorSwatch }) {
  if (!swatch) return null;
  const hex = swatch.hex_code ?? "";
  return (
    <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-3">
      <span
        className="h-8 w-8 shrink-0 rounded-lg border border-slate-200"
        style={{ backgroundColor: hex || undefined }}
        aria-hidden="true"
      />
      <div className="min-w-0">
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          {label}
        </p>
        <p className="font-mono text-xs text-slate-700">{hex}</p>
      </div>
    </div>
  );
}

export function BrandGuidelineView({
  guideline,
}: {
  guideline: BrandGuideline;
}) {
  const palette = guideline.color_palette;
  const messaging = guideline.brand_messaging;
  const typography = guideline.typography;

  const hasContent =
    guideline.brand_positioning ||
    guideline.brand_personality_and_tone_of_voice?.length ||
    guideline.color_palette ||
    guideline.brand_messaging ||
    guideline.typography ||
    guideline.visual_style_guidelines?.length;

  if (!hasContent) {
    return (
      <p className="text-sm text-slate-500">
        Brand guideline details are not available yet.
      </p>
    );
  }

  return (
    <div className="space-y-6">
      {guideline.brand_positioning && (
        <div>
          <h3 className="text-sm font-semibold text-slate-900">
            Brand positioning
          </h3>
          <p className="mt-2 text-sm leading-relaxed text-slate-600">
            {guideline.brand_positioning}
          </p>
        </div>
      )}

      <ListSection
        title="Personality & tone of voice"
        items={guideline.brand_personality_and_tone_of_voice}
      />

      {messaging && (messaging.tagline || messaging.key_messaging_points?.length) && (
        <div>
          <h3 className="text-sm font-semibold text-slate-900">
            Brand messaging
          </h3>
          <div className="mt-2 space-y-2 text-sm leading-relaxed text-slate-600">
            {messaging.tagline && (
              <p>
                <span className="font-medium text-slate-800">Tagline: </span>
                {messaging.tagline}
              </p>
            )}
            {messaging.key_messaging_points &&
              messaging.key_messaging_points.length > 0 && (
                <ul className="list-disc space-y-1 pl-5">
                  {messaging.key_messaging_points.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              )}
          </div>
        </div>
      )}

      {palette && (
        <div>
          <h3 className="text-sm font-semibold text-slate-900">
            Color palette
          </h3>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            <Swatch label="Primary" swatch={palette.primary} />
            <Swatch label="Secondary" swatch={palette.secondary} />
            <Swatch label="Accent" swatch={palette.accent} />
            <Swatch label="Background" swatch={palette.background} />
          </div>
        </div>
      )}

      {typography && (typography.heading_font || typography.body_font) && (
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Typography</h3>
          <div className="mt-2 space-y-1.5 text-sm leading-relaxed text-slate-600">
            {typography.heading_font && (
              <p>
                <span className="font-medium text-slate-800">Headings: </span>
                {typography.heading_font}
              </p>
            )}
            {typography.body_font && (
              <p>
                <span className="font-medium text-slate-800">Body: </span>
                {typography.body_font}
              </p>
            )}
          </div>
        </div>
      )}

      <ListSection
        title="Visual style guidelines"
        items={guideline.visual_style_guidelines}
      />
    </div>
  );
}
