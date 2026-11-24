// Shared zod schema for web/public/data/metrics.json. Used by scripts/sync-data.mjs (build step,
// fails the build) and by src/lib/metrics.ts (parsed again when the page is prerendered).
import { z } from "zod";

/** story/build_story_data.py status -> page status. Anything else (e.g. "TODO") fails the build. */
export const STATUS_MAP = { verified: "REPRODUCED", sourced: "SOURCED" };

export const SourceSchema = z
  .object({
    path: z.string().min(1).nullable(),
    line: z.number().int().positive().nullable(),
    command: z.string().min(1).nullable(),
    url: z.url().optional(),
  })
  .refine((s) => Boolean(s.path || s.url || s.command), {
    message: "metric has no source: needs a repo path, a URL or a command",
  });

export const MetricSchema = z.object({
  value: z.union([z.number(), z.string(), z.array(z.string())]),
  display: z.string().min(1),
  label: z.string().min(1),
  unit: z.string().nullable(),
  status: z.enum(["REPRODUCED", "SOURCED"]),
  source: SourceSchema,
  note: z.string().nullable(),
  exploratory: z.boolean().optional(),
});

export const MetricsFileSchema = z.object({
  generated: z.string(),
  command: z.string(),
  git_head: z.string().nullable(),
  synced: z.string(),
  metrics: z.record(z.string(), MetricSchema),
});
