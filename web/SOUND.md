# Sound

The story has procedural sound: UI ticks and whooshes plus a few story cues. There are no audio
files. Every cue is built in `src/lib/sound.ts` from Web Audio oscillators, filtered noise and
gain envelopes, so it works offline and needs no licences. A quiet background music loop, built the
same way, plays under it (see [Background music](#background-music)).

## Controls

- **On by default.** Browsers only allow audio after a user gesture, so sound starts on the first
  key press or click.
- **`M` mutes and unmutes.** The speaker icon at the right of the top bar does the same. The setting
  is stored in `localStorage` (`savior-muted`), and the toggle still works if storage is blocked.
- **`B` turns the background music on and off.** The note icon next to the speaker does the same.
  It is stored in `localStorage` (`savior-music`); `?music=0` starts with it off. `M` still mutes
  everything, music included.
- **`?mute=1` turns sound off completely.** Playwright and the screen recordings use it.
- **`prefers-reduced-motion` drops the whooshes.** The story cues stay.

## Mixing rules

- There is one `AudioContext` and one master gain of **0.25**.
- UI cues (tick, whoosh, count-up, pop) and story cues go to separate buses. While a story cue
  plays, the UI bus is ducked to 35%.
- At most **2** cues sound at once:
  - a new UI cue is dropped when two are already playing;
  - a new story cue replaces a UI cue if one is playing, and is dropped otherwise.

  The short ticks and pops are exempt from this limit.
- No cue is longer than **2.5 s**.
- Count-up ticks are limited to **12 per second**.

## Cues

The relative gain is set in `CUE_GAIN` in `src/lib/sound.ts` (the master gain is 0.25). The output
peak is measured from the rendered cue sheet: full scale is 1.0.

| Cue | Trigger | Sound | Relative gain | Output peak | Length |
|---|---|---|---|---|---|
| `tick` | Every beat change | 25 ms soft click, band-passed noise at 3.2 kHz | 0.32 | 0.03 | 0.03 s |
| `whoosh` | Every camera flight (`fly()` in StoryMap) | Band-passed noise sweep, 320 → 1900 → 520 Hz. Length = flight duration (max 2.5 s). Gain grows with the zoom change | 0.5 (× 0.45–1.0) | 0.06 | 0.5–2.5 s |
| `swell` | Chapter changes: Assam ↔ Wayanad, intro → Assam, Wayanad → Close, and switching scenes in the live beat | Three detuned triangle tones through a rising low-pass | 0.5 | 0.12 | 1.5 s |
| `count` | Big numbers counting up (`<Stat>`) | 20 ms sine at 1.5 kHz | 0.22 | 0.05 | 0.03 s |
| `countEnd` | The count reaches its final value | Slightly brighter blip: 2.1 kHz + 3.15 kHz | 0.32 | 0.11 | 0.08 s |
| `radar` | Radar and Landsat swipes start (assam-radar, wayanad-landsat) | Sine chirp 620 → 1900 Hz, then a faint 2.4 kHz ping | 0.45 | 0.11 | 1.05 s |
| `water` | A water layer fades in (depth cells or smoothed water) | Low-passed noise swell, 380 → 720 Hz | 0.95 | 0.08 | 1.2 s |
| `stop` | A hazard-blind vehicle stops: at the 2 m line (flood) or on debris (Wayanad) | Two falling triangle tones, 520 → 370 Hz | 0.6 | 0.14 | 0.4 s |
| `chime` | A S.A.V.I.O.R vehicle reaches its safe point | Two rising notes, G5 → C6, with a soft octave | 0.5 | 0.16 | 0.9 s |
| `cutoff` | Arrival at the Silghat cut-off beat | Two soft siren blips, 760 → 540 Hz | 0.5 | 0.12 | 0.55 s |
| `rumble` | The debris runout animation | Low-passed noise at 150 → 90 Hz, plus a 46 Hz sub sine | 0.75 | 0.15 | 1.5 s |
| `move` | The safe point moves from Chooralmala to Puthumala | Small whoosh (dropped with reduced motion), then the chime | 0.45 | 0.13 | 1.4 s |
| `pop` | The 28 event dots appear, 45 ms apart | Sine pop, 900 → 320 Hz | 0.3 (× 0.8) | 0.07 | 0.08 s |
| `tick` (intro) | Each corner bracket of the logo lands (loader and Enter transition) | The same 25 ms click | 0.32 | 0.03 | 0.03 s |
| `scan` | The scan line passes over the emblem (loader) | Band-passed noise, 900 → 3200 Hz | 0.4 | – | 0.7 s |
| `lock` | The reticle locks onto the person (loader) | Two square blips, 880 then 1320 Hz | 0.3 | – | 0.26 s |
| `shimmer` | The sheen crosses the wordmark (loader) | Two sines gliding up, 2600 → 3400 and 1950 → 2600 Hz | 0.3 | – | 0.6 s |
| `whoosh` (intro) | Enter on the start page | The flight whoosh, 1.1 s | 0.5 | 0.06 | 1.1 s |
| `arrive` | The story appears after the Enter transition | C5 then G5, sine | 0.5 | – | 0.8 s |

The loader is silent on a cold load: the browser allows audio only after the first click or key
press. Enter (or any key or click before it) unlocks it, so the transition and the story have
sound. The output peaks of the new cues are measured by re-rendering the cue sheet
(`node scripts/record.mjs --audio`).

Levels are set for a projector room. Story cues (0.08–0.16) sit clearly above the UI ticks
(0.03–0.07), and no cue peaks above 0.16 of full scale, so nothing should startle. The swell sums three
tones, so its envelope is scaled by 0.4 to keep it level with the others. To adjust a level, change `CUE_GAIN` and
re-render the audio check.

## Background music

A slow ambient loop in A minor, `musicChord()` in `src/lib/sound.ts`:

- **Chords:** Am(add9) → Fmaj7 → C(add9) → G(add9), 8 s each, so one cycle is 32 s. Each chord is a
  pad of four notes, each played by two triangle oscillators detuned −7 and +6 cents, through a soft
  low-pass that opens 700 → 1100 Hz and closes again. A sine bass sits under it. Chords fade in over
  2.5 s and overlap the next one by 2.5 s, so there are no gaps or clicks.
- **Bells:** a sparse sine bell (with a quiet octave) from the A minor pentatonic, A4–A5, on 8 of the
  16 two-second steps in a cycle. The pattern is fixed, so every cycle sounds the same.
- **Level:** the music bus is **0.4** of the master (`MUSIC_GAIN`). One cycle measures peak **0.083**
  and RMS **0.020** of full scale; the story cues peak at 0.08–0.16 and are short, so they stand out.
- **Start:** with the first key press or click (the browser rule), fading in over about 4 s. On the
  intro this is usually Enter on the start page, so the music rises with the transition.
- **Ducking:** while a story cue sounds, the music drops to 45% and comes back over about 1.5 s.
- **Hidden tab:** the music fades out in 0.6 s and back in over 2 s when the tab is shown again.
  Chords missed while the tab was hidden are skipped, never played late.

## Audio check

`node scripts/record.mjs --audio` renders every cue in sequence through an `OfflineAudioContext`.
It writes `screenshots/audio/cue_sheet.wav` (mono, 44.1 kHz) and `cue_sheet.json`, which lists
when each cue starts in the file, its length and its gain. You can review the whole set without
opening the page. It also writes `music.wav`, one full 32 s cycle of the background music at its
playing level, and `music.json` with its length, peak and RMS.
