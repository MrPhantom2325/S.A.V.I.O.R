"use client";
// The story, in order. Each beat: a card (left), a map scene, and optionally a DOM visual over the
// map or a chart panel under it. All numbers are <M>/<Stat> elements bound to metrics.json.
import { CloudRain, Mountain, Route as RouteIcon } from "lucide-react";
import type { ReactNode } from "react";
import type { Scene } from "@/components/StoryMap";
import { Caveat, Exploratory, M, Stat, Swatch, Wordmark } from "@/components/ui";
import { RouteKey } from "@/components/marks";
import {
  Credits, DateTicker, DebrisChart, DepthChart, ImageCompare, IndiaCards, Limits, LiveDemo, PanelStepper,
  Pipeline, SideBySide, UnitBugGrid, WhatIfControl, ZoneList, ZoneTable,
} from "@/components/visuals";
import { getMetric } from "@/lib/core";
import { C, cutZone, heroZone } from "@/lib/zones";

export type Chapter = "intro" | "assam" | "routing" | "wayanad" | "close";
export const CHAPTERS: { id: Chapter; label: string }[] = [
  { id: "intro", label: "Intro" },
  { id: "assam", label: "Assam" },
  { id: "routing", label: "Routing" },
  { id: "wayanad", label: "Wayanad" },
  { id: "close", label: "Close" },
];

export interface Beat {
  id: string;
  chapter: Chapter;
  kicker: string;
  title: ReactNode;
  body: ReactNode;
  scene: Scene;
  visual?: ReactNode;   // DOM visual over the map area
  panel?: ReactNode;    // chart under the map
  overlay?: ReactNode;  // small caption over the map (e.g. the date ticker)
  wide?: boolean;       // hero card
  optional?: boolean;   // can be skipped in a short slot (S on the beat before)
  interstitial?: boolean; // chapter title card: full width while the camera travels
  legend?: ReactNode;   // map key, inside the card
  panelOnSelect?: boolean; // show the chart panel only once a zone is picked
}

const HZ = heroZone();
const CZ = cutZone() ?? HZ;

const P = ({ children }: { children: ReactNode }) => <p className="text-[clamp(15px,0.95vw,18px)] leading-relaxed text-ink-2">{children}</p>;
const Small = ({ children }: { children: ReactNode }) => <p className="text-[13.5px] leading-relaxed text-ink-3">{children}</p>;
const Big = ({ children, sub, tone = "ink" }: { children: ReactNode; sub: ReactNode; tone?: "ink" | "blind" | "savior" }) => (
  <div className="my-1">
    <div className={`text-[44px] leading-none font-semibold tracking-tight ${tone === "blind" ? "text-blind" : tone === "savior" ? "text-savior" : "text-ink"}`}>{children}</div>
    <div className="mt-1.5 text-[clamp(13.5px,0.8vw,15px)] leading-snug text-ink-3">{sub}</div>
  </div>
);
const Notice = ({ children }: { children: ReactNode }) => (
  <div className="rounded-xl border border-flood/30 bg-flood/[0.07] px-3.5 py-2.5 text-[13px] leading-relaxed text-ink-2">{children}</div>
);
const Illustration = () => (
  <Small>Vehicles move at a nominal <M id="viz.vehicle_kmh" /> along the routes the router returned: an illustration, sped up.</Small>
);

/** overview beats: one radar backdrop (feathered chips) and the routing window */
const ASSAM_BASE: Scene["layers"] = ["a-sar2016-win", "a-window"];
/** zone-focused beats: no radar squares and no window outline; smooth water, the router's roads
 *  (flooded edges by depth, closed edges dashed red), the rest of the scene dimmed */
const ZONE_BASE: Scene["layers"] = ["a-focus", "a-water", "a-roads", "a-roads-wet"];

const Dot = ({ color, label }: { color: string; label: ReactNode }) => (
  <span className="inline-flex items-center gap-2 text-[13px] text-ink-2">
    <span className="size-3 rounded-full border border-black/60" style={{ background: color }} aria-hidden />{label}
  </span>
);
const Ring = ({ color, label }: { color: string; label: ReactNode }) => (
  <span className="inline-flex items-center gap-2 text-[13px] text-ink-2">
    <span className="size-3.5 rounded-full border-2" style={{ borderColor: color }} aria-hidden />{label}
  </span>
);

export const BEATS: Beat[] = [
  // ------------------------------------------------------------------ intro
  {
    id: "intro", chapter: "intro", kicker: "", wide: true,
    title: <Wordmark large size={56} />,
    body: (
      <>
        <p className="-mt-1 text-[13px] tracking-wide text-ink-3">Strategic AI for Vision-based Incident Observation &amp; Rescue</p>
        <p className="text-[22px] leading-snug font-medium text-ink">When disaster strikes, where do rescuers go, and how do they get there safely?</p>
        <div className="grid grid-cols-3 gap-2.5">
          <div className="rounded-2xl border border-white/10 bg-white/[0.03] p-3">
            <div className="text-[26px] font-semibold text-savior"><Stat id="route.da_zones_gt2m" /> <span className="text-[15px] text-ink-3">of</span> <M id="mos.n_zones" className="text-[20px] text-ink" /></div>
            <div className="mt-1 text-[13.5px] leading-snug text-ink-3">zones routed into &gt; <M id="route.danger_m" /> water</div>
          </div>
          <div className="rounded-2xl border border-white/10 bg-white/[0.03] p-3">
            <div className="text-[26px] font-semibold"><Stat id="ls28.blind_pct" className="text-blind" /> <span className="text-[15px] text-ink-3">→</span> <M id="chart.ls_savior_pct" className="text-[20px] text-savior" /></div>
            <div className="mt-1 text-[13.5px] leading-snug text-ink-3">routes through debris (<M id="ls28.n_scenes" /> events)</div>
          </div>
          <div className="rounded-2xl border border-white/10 bg-white/[0.03] p-3">
            <div className="text-[26px] font-semibold text-flood"><Stat id="a24.inference_s" /></div>
            <div className="mt-1 text-[13.5px] leading-snug text-ink-3">for a full radar scene</div>
          </div>
        </div>
        <div className="text-[13.5px] text-ink-2">
          {(getMetric("team.authors").value as string[]).filter((a) => a !== getMetric("team.guide").value).join(" · ")}
          <span className="block text-ink-3">Guide: {String(getMetric("team.guide").value)} · {String(getMetric("team.dept").value)}</span>
        </div>
        <p className="text-[12px] text-ink-3"><kbd>→</kbd> / <kbd>←</kbd> to step · <kbd>P</kbd> step counter · <kbd>F</kbd> fullscreen</p>
      </>
    ),
    scene: { camera: "india", layers: ["sites"], anim: "hero" },
  },
  {
    id: "problem", chapter: "intro", kicker: "The problem", title: "Three things go wrong in the first hours",
    body: (
      <ul className="space-y-4">
        {([
          [CloudRain, C.flood, "Clouds hide the flood.", "Monsoon floods come with monsoon cloud: optical satellites see the cloud tops, not the water."],
          [Mountain, C.slide, "Landslides cut the roads.", "The road a map app suggests may be under debris."],
          [RouteIcon, C.blind, "The shortest path is not the safe path.", "Routing that ignores the hazard sends teams straight through deep water or debris."],
        ] as const).map(([Icon, color, t, d]) => (
          <li key={t} className="flex gap-3.5">
            <span className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04]"><Icon className="size-[18px]" style={{ color }} /></span>
            <span className="text-[15px] leading-relaxed text-ink-2"><b className="font-semibold text-ink">{t}</b> {d}</span>
          </li>
        ))}
      </ul>
    ),
    scene: { camera: "india", layers: [] },
    optional: true,
  },
  {
    id: "how-it-works", chapter: "intro", kicker: "How S.A.V.I.O.R works", title: "Two hazard models, one routing layer",
    body: (
      <>
        <P>A <b className="text-flood">flood model</b> reads Sentinel-1 radar; a <b className="text-slide">landslide model</b> compares Landsat images from before and after. Each writes a map of the hazard.</P>
        <P>Both maps feed the <b className="text-ink">same</b> zoning and routing layer. It groups affected places into priority zones, ranks them, and routes every zone to safe ground on the real road network, around deep water <em>and</em> debris.</P>
      </>
    ),
    scene: { camera: "india", layers: [], dim: true },
    visual: <Pipeline />,
  },

  // ------------------------------------------------------------------ chapter 1: Assam
  {
    id: "chapter-1", chapter: "assam", kicker: "", interstitial: true,
    title: (
      <div className="space-y-2">
        <p className="kicker">Chapter 1</p>
        <p className="text-[clamp(28px,2.6vw,44px)] leading-tight font-semibold tracking-tight text-ink">Assam floods, <M id="a24.post_date" /></p>
        <p className="text-[15px] text-ink-2">Monsoon floods on the Brahmaputra: radar through the cloud, a flood map, then zones and routes to safe ground.</p>
      </div>
    ),
    body: null,
    scene: { camera: "assam-region", layers: ["a-window"], title: true },
  },
  {
    id: "assam", chapter: "assam", kicker: "Chapter 1 · Assam floods", title: "Monsoon floods on the Brahmaputra",
    body: (
      <>
        <P>On <b className="text-ink"><M id="a24.post_date" /></b>, during the monsoon floods, Sentinel-1 passed over the Brahmaputra valley in Assam.</P>
        <Big sub={<>people affected across <M id="a24.context_districts" /> districts that day</>}><Stat id="a24.context" /></Big>
        <Small>Assam State Disaster Management Authority bulletin, as reported by PTI. Hover the number for the source.</Small>
      </>
    ),
    scene: { camera: "assam-region", layers: ["a-window"] },
  },
  {
    id: "assam-radar", chapter: "assam", kicker: "What the satellite saw", title: "Radar sees through cloud",
    body: (
      <>
        <P>Drag the divider: <b className="text-ink"><M id="a24.pre_date" /></b> on the left, <b className="text-ink"><M id="a24.post_date" /></b> on the right.</P>
        <P>Radar sends its own microwave pulse. Calm water reflects it away like a mirror, so <b className="text-ink">water looks dark</b>, cloud or no cloud.</P>
      </>
    ),
    scene: { camera: "assam-window", layers: [], dim: true },
    visual: (
      <ImageCompare before="data/assam/sar_pre.jpg" after="data/assam/sar_post.jpg" beforeId="a24.pre_date" afterId="a24.post_date"
        note="Display imagery: the same two Sentinel-1A passes, terrain-corrected (Sentinel-1 RTC, Microsoft Planetary Computer). Not the model's input." />
    ),
  },
  {
    id: "assam-model", chapter: "assam", kicker: "What the model found", title: <>One full scene, in <M id="a24.inference_s" /></>,
    body: (
      <>
        <div className="grid grid-cols-2 gap-4">
          <Big sub="mapped as active flood"><Stat id="a24.flood_km2" /></Big>
          <Big sub={<>permanent water, from the <M id="a24.pre_date" /> baseline</>}><Stat id="a24.perm_km2" /></Big>
        </div>
        <P>The model ran over a scene of more than <M id="a24.area_km2" /> on one GPU.</P>
        <Caveat>These areas are a <b className="text-ink">model estimate</b>; they have not been checked against an independent reference map.</Caveat>
      </>
    ),
    scene: { camera: "assam-region", layers: [], dim: true },
    visual: <PanelStepper />,
  },
  {
    id: "unit-bug", chapter: "assam", kicker: "How we made it trustworthy", title: "The radar band that disappeared",
    body: (
      <>
        <P>Preprocessing decided &ldquo;is this band in decibels?&rdquo; by checking for any pixel above <M id="model.bug_threshold" />. Bright buildings exceed that, so decibel images were log-transformed <b className="text-ink">a second time</b> and wiped out: <M id="model.bug_chips" /> Assam chips were hit.</P>
        <Big sub={<>Sen1Floods11 test IoU, <M id="model.n_test" /> chips, same weights, unit check fixed</>}>
          <Stat id="model.test_iou_old" className="text-ink-3" /> <span className="text-ink-3">→</span> <Stat id="model.test_iou_fixed" className="text-savior" />
        </Big>
        <P>On Assam: IoU <b className="text-ink"><M id="mos.iou_all68" /></b> over all <M id="mos.n_chips" /> chips, <b className="text-ink"><M id="mos.iou_test14" /></b> on the <M id="unitbug.n_chips" /> chips the model never saw.</P>
        <Small>The chip on the right is one example. <M id="unitbug.test14_old" /> → <M id="unitbug.test14_fixed" /> is the average over those unseen chips, re-run here.</Small>
      </>
    ),
    scene: { camera: "assam-window", layers: [], dim: true },
    visual: <UnitBugGrid />,
  },
  {
    id: "response-scene", chapter: "assam", kicker: "Switching to the response scene", title: "From a flood map to a rescue plan",
    body: (
      <>
        <Notice>
          <b className="text-ink">Different acquisition.</b> The zones and routes that follow were computed on the Sen1Floods11 India event (Sentinel-1, <M id="mos.event_date" />): <M id="mos.n_chips" /> hand-labelled chips across central Assam, mosaicked and run through the model. The <M id="a24.month" /> scene has not been routed yet.
        </Notice>
        <P>The backdrop is now the radar of those chips themselves, so results are never drawn on imagery from another date. The dashed box is the routing window: <M id="mos.n_chips_in_window" /> of the chips fall inside it, with <M id="mos.flood_km2" /> of flood.</P>
      </>
    ),
    scene: { camera: "assam-chips", layers: ["a-sar2016-all", "a-chips", "a-window"], overlay: true },
    overlay: (
      <div className="flex flex-col items-center gap-2">
        <DateTicker />
        <span className="glass rounded-full px-3 py-1 text-[12px] text-ink-2">The model ran only on these <M id="mos.n_chip_footprints" /> labelled chips</span>
      </div>
    ),
  },
  {
    id: "depth", chapter: "assam", kicker: "How deep, and where", title: "Depth from the terrain",
    body: (
      <>
        <P>The model says <em>where</em> the water is, not how deep. S.A.V.I.O.R takes the ground height at the nearest dry edge as the water surface and subtracts the ground underneath, from a <M id="ls.dem_res_m" /> DEM.</P>
        <P><M id="mos.n_marks" /> flooded cells; <M id="mos.n_exposed" /> of them lie within reach of a road, places rescuers can actually get to.</P>
        <div>
          <div className="h-2.5 w-full rounded-full" style={{ background: "linear-gradient(90deg,#1d4e89,#2a7fb8,#3fb1d6,#8fdcea,#e6fbff)" }} />
          <div className="mt-1 flex justify-between text-[11.5px] text-ink-3"><span>shallow</span><span>deeper</span></div>
        </div>
        <Small>Each square on the map is one flood-mark cell, about <M id="mos.cell_m" /> across; later steps draw the same depths smoothed.</Small>
        <Caveat>Estimated, not measured: a coarse DEM is rough on a flat floodplain.</Caveat>
      </>
    ),
    scene: { camera: "assam-window", layers: [...ASSAM_BASE, "a-depth"] },
  },
  {
    id: "zones", chapter: "assam", kicker: "Priority zones", title: <><M id="mos.n_zones" /> zones, ranked</>,
    body: (
      <>
        <P>DBSCAN groups nearby flooded cells into zones; each gets a severity score from depth and density, then a tier. Click a row to fly to that zone.</P>
        <ZoneList />
        <Small>Scores are relative within this scene.</Small>
      </>
    ),
    scene: { camera: "assam-window", layers: [...ASSAM_BASE, "a-water", "a-zones", "a-zone-num"], zone: "table" },
  },

  // ------------------------------------------------------------------ routing (Assam)
  {
    id: "shortest-trap", chapter: "routing", kicker: "Getting people out · the shortest path", title: "The quickest route is a trap",
    body: (
      <>
        <Big tone="blind" sub={<>zones where the shortest path enters water deeper than <M id="route.danger_m" /></>}>
          <Stat id="route.sp_zones_gt2m" /> <span className="text-[24px] text-ink-3">of <M id="route.n_zones_compared" /></span>
        </Big>
        <P>Here, from the Critical zone in <b className="text-ink"><M id={`zone.${HZ}.name`} /></b>, routing by distance alone drives into deep water and stops where it passes <M id="route.danger_m" />: up to <M id={`zone.${HZ}.sp_max_cm`} /> on this route.</P>
        <Illustration />
      </>
    ),
    scene: { camera: "assam-zone", layers: [...ZONE_BASE, "a-zones", "a-zone-num"], anim: "flood-naive", zone: "hero" },
    panel: <DepthChart zone={HZ} kinds={["naive"]} header />,
    legend: <RouteKey naive />,
  },
  {
    id: "savior-route", chapter: "routing", kicker: "Getting people out · S.A.V.I.O.R", title: "A depth-aware route",
    body: (
      <>
        <Big tone="savior" sub={<>deepest water on our route from the same zone, against <M id={`zone.${HZ}.sp_max_cm`} /> on the shortest path</>}>
          <Stat id={`zone.${HZ}.da_max_cm`} />
        </Big>
        <P>Every road segment costs its length × (1 + <M id="route.wade" /> × depth in cm), and roads deeper than <b className="text-ink"><M id="route.block_cm" /></b> are closed. One multi-source Dijkstra from all safe points routes every zone at once.</P>
      </>
    ),
    scene: { camera: "assam-zone", layers: [...ZONE_BASE, "a-zones", "a-zone-num", "a-safe"], anim: "flood-both", zone: "hero" },
    panel: <DepthChart zone={HZ} kinds={["naive", "savior"]} header />,
    legend: <RouteKey naive />,
  },
  {
    id: "all-zones", chapter: "routing", kicker: "All zones at a glance", title: "Nobody sent into deep water",
    body: (
      <>
        <Big tone="savior" sub={<>zones routed into water deeper than <M id="route.danger_m" /> (<M id="mos.n_routed" /> routed, <M id="mos.n_cutoff" /> flagged for boat or air rescue)</>}>
          <Stat id="route.da_zones_gt2m" /> <span className="text-[24px] text-ink-3">of <M id="mos.n_zones" /></span>
        </Big>
        <ZoneTable />
        <Small>Click a row to see that zone&rsquo;s routes, safe point and depth profile.</Small>
      </>
    ),
    scene: { camera: "assam-window", layers: [...ASSAM_BASE, "a-water", "a-zones", "a-zone-num", "a-routes", "a-routes-naive", "a-cutoff", "a-safe"], zone: "table" },
    panel: <DepthChart kinds={["naive", "savior"]} animated={false} header />,
    panelOnSelect: true,
    legend: <RouteKey naive cut closed={false} water={false} />,
  },
  {
    id: "cut-off", chapter: "routing", kicker: "When there is no road out", title: <><M id="mos.cutoff_name" />: flagged for boat or air rescue</>,
    body: (
      <>
        <P>The highest-scoring zone sits in water averaging <b className="text-ink"><M id="mos.cutoff_mean_cm" /></b>. Every road out crosses water above the block depth, so S.A.V.I.O.R reports it <b className="text-danger">cut off</b> instead of drawing a route into it. (The shortest path happily drew one.)</P>
        <Caveat>This zone lies on the Brahmaputra channel itself: the mosaic has no dry-season baseline, so the river counts as flood. The flag should be read with the map.</Caveat>
      </>
    ),
    scene: { camera: "assam-cut", layers: [...ZONE_BASE, "a-zones", "a-zone-num", "a-routes-naive", "a-cutoff"], zone: CZ },
    legend: <RouteKey naive cut />,
  },
  {
    id: "trade-off", chapter: "routing", kicker: "The trade-off", title: "Longer, but drier",
    body: (
      <>
        <Big tone="savior" sub={<>km driven through water deeper than <M id="route.wet_m" /> (<M id="route.wet100_change_pct" />)</>}>
          <Stat id="route.wet100_sp_km" unit={false} className="text-ink-3" /> <span className="text-ink-3">→</span> <Stat id="route.wet100_da_km" unit={false} />
        </Big>
        <div className="grid grid-cols-2 gap-4">
          <Big sub="longer routes overall"><Stat id="route.len_change_pct" /></Big>
          <Big sub="zoning + routing, this scene, on a CPU"><Stat id="speed.zoning_routing_s" /></Big>
        </div>
        <Small>Over the <M id="route.n_common" /> zones both methods route. Some wet distance remains because each route starts inside the flood; that first leg may need a boat.</Small>
      </>
    ),
    scene: { camera: "assam-window", layers: [...ASSAM_BASE, "a-water", "a-zones", "a-zone-num", "a-routes", "a-routes-naive", "a-safe"], zone: "all" },
    legend: <RouteKey naive closed={false} water={false} />,
  },
  {
    id: "what-if", chapter: "routing", kicker: "What if?", title: "Move the block depth",
    body: (
      <>
        <Exploratory />
        <P>The same scene re-routed with roads closed above a different depth; nothing else changes. Lower, and more zones are cut off; higher, and routes start to enter deep water.</P>
        <WhatIfControl />
        <Small><M id="whatif.b250.block_m" /> is the published setting; the other runs are new and not in the papers.</Small>
      </>
    ),
    scene: { camera: "assam-window", layers: [...ASSAM_BASE, "a-water", "a-zones", "a-zone-num", "a-whatif", "a-cutoff"] },
    optional: true,
    legend: <RouteKey naive={false} cut closed={false} water={false} />,
  },
  {
    id: "chapter-2", chapter: "wayanad", kicker: "", interstitial: true,
    title: (
      <div className="space-y-2">
        <p className="kicker">Chapter 2</p>
        <p className="text-[clamp(28px,2.6vw,44px)] leading-tight font-semibold tracking-tight text-ink">Wayanad landslide, <M id="ls.wayanad_date" /></p>
        <p className="text-[15px] text-ink-2">From floodwater in the Brahmaputra valley to debris in the Western Ghats: the same routing layer, a different hazard.</p>
      </div>
    ),
    body: null,
    scene: { camera: "wayanad-3d", layers: ["arc", "w-hillshade", "w-landsat"], terrain: true, title: true },
  },

  // ------------------------------------------------------------------ chapter 2: Wayanad
  {
    id: "wayanad", chapter: "wayanad", kicker: "Chapter 2 · Wayanad landslide", title: "A debris flow down the valley",
    body: (
      <>
        <P>On <b className="text-ink"><M id="ls.wayanad_date" /></b> a debris flow started above Punchirimattam in Wayanad, Kerala, and ran down the valley through Mundakkai and Chooralmala.</P>
        <div className="grid grid-cols-2 gap-4">
          <Big sub="bodies found"><Stat id="ls.wayanad_dead" /></Big>
          <Big sub="reported missing"><Stat id="ls.wayanad_missing" /></Big>
        </div>
        <Small>As on <M id="ls.toll_date" />, Kerala State Disaster Management Authority.</Small>
      </>
    ),
    scene: { camera: "wayanad-3d", layers: ["w-hillshade", "w-landsat"], terrain: true },
  },
  {
    id: "wayanad-landsat", chapter: "wayanad", kicker: "What the satellite saw", title: "A scar down the valley",
    body: (
      <>
        <P>Landsat, same dry season, a year apart: <b className="text-ink"><M id="ls.landsat_pre" /></b> on the left, <b className="text-ink"><M id="ls.landsat_post" /></b> on the right.</P>
        <P>The after image is the clearest scene of the next dry season, so both images share a season and the valley is free of cloud.</P>
      </>
    ),
    // the valley stays draped under the swipe (when the swipe leaves, the map is already there) and
    // the camera stays where the previous beat left it: no 3D frames under a full-screen visual
    scene: { camera: "wayanad-3d", layers: ["w-hillshade", "w-landsat"], dim: true, terrain: true },
    optional: true,
    visual: (
      <ImageCompare before="data/wayanad/landsat_pre.png" after="data/wayanad/landsat_post.png" beforeId="ls.landsat_pre" afterId="ls.landsat_post"
        note={<>Display imagery: Landsat 8/9 Collection 2 Level-2, <M id="ls.landsat_res_m" /> pixels (Microsoft Planetary Computer). The model ran on Earth Engine composites.</>} />
    ),
  },
  {
    id: "wayanad-model", chapter: "wayanad", kicker: "What the model found", title: "Strict and relaxed slides",
    body: (
      <>
        <P>The landslide model compares before and after composites and keeps two versions of its answer:</P>
        <ul className="space-y-2 text-[14.5px] leading-relaxed text-ink-2">
          <li><b className="text-ink">Strict</b> (solid), precision-first: becomes <b className="text-ink">priority zones</b>. A false slide would send rescuers to the wrong slope.</li>
          <li><b className="text-ink">Relaxed</b> (dashed), recall-first: <b className="text-ink">blocks roads</b>. A missed slide would send evacuees into debris.</li>
        </ul>
        <P>Here: <M id="ls.n_strict" /> strict slides covering <M id="ls.slide_km2" />, <M id="ls.n_relaxed" /> relaxed; <M id="ls.roads_cut" /> cut a road.</P>
        <Small>Benchmark, human labels: Landslide4Sense F1 <b className="text-ink-2"><M id="ls.l4s_f1" /></b> on a clean train/val/test split (ensemble of models: <M id="ls.l4s_f1_ensemble" />); a random patch split, not region-held-out.</Small>
      </>
    ),
    scene: { camera: "wayanad-valley", layers: ["w-hillshade", "w-landsat", "w-slides"], terrain: true },
  },
  {
    id: "ndvi", chapter: "wayanad", kicker: "Why not just NDVI?", title: "Vegetation loss is not a landslide",
    body: (
      <>
        <P>A drop in NDVI, a vegetation index, between the two dates highlights the stripped slopes: <M id="ls.ndvi_loss_km2" /> drops by more than <M id="ls.ndvi_threshold" />.</P>
        <P>But the index flags <em>any</em> vegetation loss. <b className="text-amber"><M id="ls.ndvi_fp_n" /> of <M id="ls.ndvi_patches_n" /></b> patches (<M id="ls.ndvi_fp_km2" />; the largest circled) touch no mapped slide and no runout path: fields and clearings. That is why a trained model is needed.</P>
        <div className="flex flex-col gap-1.5">
          <span className="inline-flex items-center gap-2 text-[13px] text-ink-2">
            <span className="h-3 w-5 rounded-sm" style={{ background: "linear-gradient(90deg,#f2b27a,#e07b39,#b5521b)" }} aria-hidden />
            NDVI drop &gt; <M id="ls.ndvi_threshold" /> (display layer)
          </span>
          <Swatch color="#ffd2ad" label="mapped slide (outline; dashed = relaxed)" />
          <Ring color={C.amber} label="amber ring = loss that touches no slide or runout" />
        </div>
        <Exploratory>Display layer and patch count: exploratory, not in the papers</Exploratory>
      </>
    ),
    scene: { camera: "wayanad-top", layers: ["w-hillshade", "w-landsat", "w-ndvi", "w-ndvi-fp", "w-slides-line"], terrain: true },
  },
  {
    id: "runout", chapter: "wayanad", kicker: "Where the debris goes", title: "Blocked roads and the runout path",
    body: (
      <>
        <P>Roads within <M id="ls.block_buffer_m" /> of debris are blocked (<M id="ls.blocked_edges" /> segments here, red); within <M id="ls.risk_m" /> they cost <M id="ls.risk_factor" /> more.</P>
        <P>Debris runs downhill along the drainage. From every slide, S.A.V.I.O.R traces steepest descent for <M id="ls.runout_km" /> on the terrain (blue). The faint red halo marks road junctions on that path, which can no longer be safe points.</P>
      </>
    ),
    scene: { camera: "wayanad-runout", layers: ["w-hillshade", "w-landsat", "w-slides", "w-roads", "w-blocked", "w-runout-cells", "w-runout-nodes"], terrain: true, anim: "runout" },
  },
  {
    id: "refuge", chapter: "wayanad", kicker: "The runout guard", title: "The obvious refuge is the danger zone",
    body: (
      <>
        <P>Picked on distance and slope alone, the best safe point was a flat, well-connected junction in <b className="text-danger"><M id="ls.safe_old" /></b>, on the valley floor the debris flow destroyed.</P>
        <P>With the runout guard, <M id="ls.runout_nodes" /> of <M id="ls.graph_nodes" /> road junctions are ruled out, and the safe point moves to <b className="text-savior"><M id="ls.safe_new" /></b>, across the spur in the next drainage.</P>
        <Caveat><M id="ls.safe_new" /> is outside this debris path, but was itself hit by a deadly landslide on <M id="ls.puthumala_date" /> (<M id="ls.puthumala_dead" /> lives lost). Safe points are geometric; checking them against official relief camps is a next step.</Caveat>
      </>
    ),
    scene: { camera: "wayanad-3d", layers: ["w-hillshade", "w-landsat", "w-slides", "w-roads", "w-runout-cells", "w-runout-nodes", "w-safe-old", "w-safe-new", "w-move"], terrain: true, anim: "safe-move" },
    legend: (
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[12.5px] text-ink-2">
        <span className="inline-flex items-center gap-1.5"><span className="size-2.5 rounded-full bg-[#6ec8ff]" />runout path</span>
        <span className="inline-flex items-center gap-1.5"><span className="size-3 rounded-full bg-danger/40" />junctions ruled out</span>
        <span className="inline-flex items-center gap-1.5"><span className="size-3 rounded-sm bg-slide/70" />mapped slide</span>
      </div>
    ),
  },
  {
    id: "debris-routes", chapter: "wayanad", kicker: "Getting people out", title: "Debris-blind vs S.A.V.I.O.R",
    body: (
      <>
        <div className="grid grid-cols-2 gap-4">
          <Big tone="blind" sub="debris-blind routes cross mapped debris"><M id="ls.wayanad_blind_cross" /></Big>
          <Big tone="savior" sub="S.A.V.I.O.R routes do"><M id="ls.wayanad_aware_cross" /></Big>
        </div>
        <P>The debris-blind route starts on the debris itself, so its vehicle never gets out. S.A.V.I.O.R moves the start to the nearest junction off the debris and keeps the whole route outside the <M id="ls.block_buffer_m" /> buffer.</P>
        <Illustration />
      </>
    ),
    scene: { camera: "wayanad-zone", layers: ["w-hillshade", "w-landsat", "w-slides", "w-roads", "w-blocked", "w-routes", "w-zone-num", "w-safe-new"], terrain: true, anim: "way-both" },
    panel: <DebrisChart />,
    legend: <RouteKey naive blindLabel="debris-blind route" water={false} />,
  },
  {
    id: "28-events", chapter: "wayanad", kicker: "Not just Wayanad", title: <><M id="ls28.n_scenes" /> landslide events worldwide</>,
    body: (
      <>
        <div className="grid grid-cols-2 gap-4">
          <Big tone="blind" sub={<>debris-blind routes through debris (<M id="ls28.blind_pct" />)</>}><Stat id="ls28.blind_cross" /> <span className="text-[22px] text-ink-3">of <M id="ls28.blind_routes" /></span></Big>
          <Big tone="savior" sub="S.A.V.I.O.R routes through debris"><Stat id="ls28.aware_cross" /> <span className="text-[22px] text-ink-3">of <M id="ls28.aware_routes" /></span></Big>
        </div>
        <P>Avoiding debris made routes only <b className="text-ink"><M id="ls28.len_change_pct" /></b> longer. Hover a dot for its numbers; dot size grows with the number of routes.</P>
        <div className="flex flex-wrap gap-x-5 gap-y-1.5">
          <Dot color={C.blind} label="a debris-blind route crossed debris" />
          <Dot color="#5b6577" label="it didn't" />
        </div>
      </>
    ),
    scene: { camera: "ls28", layers: ["ls28"] },
  },
  {
    id: "honest-wayanad", chapter: "wayanad", kicker: "Being honest about Wayanad", title: "We see only part of the disaster",
    body: (
      <>
        <P>The model mapped <M id="ls.n_strict" /> slides covering <M id="ls.slide_km2" />. That very likely <b className="text-ink">underestimates</b> the real event:</P>
        <ul className="list-disc space-y-1.5 pl-5 text-[14.5px] leading-relaxed text-ink-2">
          <li><b className="text-ink"><M id="ls.landsat_res_m" /> Landsat pixels</b> are coarse for a long, narrow debris channel.</li>
          <li><b className="text-ink"><M id="ls.composite_days" /> composites</b> before and after blend many dates, diluting the change.</li>
          <li><b className="text-ink">The scene is centred on the town</b>, not the slide source higher up the valley.</li>
        </ul>
        <Small>Across all events, the ensembles mapped slides in <M id="ls.n_events_mapped" /> events (<M id="ls.n_strict_all" /> strict, <M id="ls.n_relaxed_all" /> relaxed polygons).</Small>
      </>
    ),
    scene: { camera: "wayanad-top", layers: ["w-hillshade", "w-landsat", "w-slides"], terrain: true },
  },

  // ------------------------------------------------------------------ close
  {
    id: "side-by-side", chapter: "close", kicker: "Side by side", title: "Same idea, two hazards",
    body: (
      <>
        <P>For both disasters, routing that ignores the hazard sends a large share of routes into it. The shared routing layer sends none.</P>
        <Small>The measures differ: for floods, routes entering water deeper than <M id="route.danger_m" />; for landslides, routes passing within <M id="ls.block_buffer_m" /> of mapped debris.</Small>
      </>
    ),
    scene: { camera: "india", layers: ["sites"], dim: true },
    visual: <SideBySide />,
  },
  {
    id: "live", chapter: "close", kicker: "Try it live", title: "Ask the running system",
    body: <LiveDemo />,
    scene: { camera: "assam-window", layers: [...ASSAM_BASE, "a-water", "a-zones", "a-zone-num", "a-safe"] },
  },
  {
    id: "limits", chapter: "close", kicker: "What we learned", title: "Limits, and what's next",
    body: (
      <>
        <P>What the numbers in this story can and cannot support, and the work that would close each gap.</P>
        <P><b className="text-amber">Left</b>: limits a reviewer should hold us to. <b className="text-savior">Right</b>: the next step that answers each one.</P>
      </>
    ),
    scene: { camera: "india", layers: [], dim: true },
    visual: <Limits />,
  },
  {
    id: "india-next", chapter: "close", kicker: "Already under way", title: "India-focused experiments",
    body: (
      <>
        <P>New landslide work on Indian regions, on a separate branch. None of it is in the papers yet, and only results with a clean evaluation are shown.</P>
        <Exploratory />
      </>
    ),
    scene: { camera: "india", layers: [], dim: true },
    optional: true,
    visual: <IndiaCards />,
  },
  {
    id: "thanks", chapter: "close", kicker: "Credits", title: "Thank you",
    body: <P>Every number in this story is read from metrics.json, with its source file and status a hover away.</P>,
    scene: { camera: "india", layers: ["sites"], dim: true },
    visual: <Credits />,
  },
];
