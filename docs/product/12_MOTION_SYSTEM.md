# AEGIS Motion System

> Product Bible — Document 12
> Status: Approved draft — Phase 1 addendum (documentation & foundation).
> Why ChatGPT, Cursor, Arc, and Linear feel premium: **motion, not color**. This document is
> the single source of truth for how AEGIS moves. Paired with `11_DESIGN_LANGUAGE.md`
> (identity) and `09_UI_UX_AUDIT.md` (UX findings that motion must satisfy).
>
> **The cardinal rule: no animation is ever "random."** Every motion has a role — guide,
> confirm, orient, or feedback — and a duration/easing from this system.

---

## 0. Motion philosophy

1. **Motion is information.** It tells the user *what changed*, *where to look*, and *what
   is happening*. If it does not do one of those, it should not move.
2. **Short and calm.** Security users are focused; motion is a whisper, not a performance.
   Defaults are 150–240ms.
3. **Reduce motion is honored.** All motion degrades to instant/static under
   `prefers-reduced-motion: reduce`. Streaming effects become subtle opacity fades.
4. **Choreography over chaos.** When several elements change at once (scan completes),
   they enter in a deliberate sequence (stagger), never all at once and never randomly.
5. **Never block content with motion.** Text must be readable mid-motion; no blur during
   reveal; no motion that delays task completion.

## 1. Tokens

### Durations

| Token | Value | Intent |
|---|---|---|
| `dur-fast` | 120ms | Micro-interaction: hover, focus, click, toggle |
| `dur-base` | 180ms | Default: state changes, chip updates, small reveals |
| `dur-med` | 240ms | Cards, messages, findings reveal |
| `dur-slow` | 320ms | Panels, modals, sidebar, full-view transitions |
| `dur-xslow` | 480ms | Large hero moments, welcome intro (once) |
| `dur-loop` | 1.2–1.6s | Looping: loading shimmer, streaming cursor, pulse |

### Easing

| Token | Curve | Intent |
|---|---|---|
| `ease-out` | `cubic-bezier(0.16, 1, 0.3, 1)` | Entering: reveals, panels, cards (fast start, gentle land) |
| `ease-in-out` | `cubic-bezier(0.65, 0, 0.35, 1)` | Loops, shuttle, indeterminate |
| `ease-in` | `cubic-bezier(0.7, 0, 0.84, 0)` | Exiting only (rare) |
| `spring` | `cubic-bezier(0.34, 1.56, 0.64, 1)` | Tiny delight (toggle, badge pop) — 1–2px amplitude max |

### Distance

- Elements move **≤ 8px** for micro-interactions; **≤ 24px** for enters/exits; slides for
  panels/modal translate full width (with scrim fade).
- Transform + opacity only (GPU-friendly); never animate `top/left/width/height`.

## 2. Motion inventory

### 2.1 Page transitions

- App is a single page; "navigation" is view/state change, not route reloads.
- View change: new view **fades in + 8px up** (`dur-med`, ease-out); departing content fades
  out 60ms earlier (`dur-fast`, ease-in). No cross-fade of two full layouts — this is a
  security tool, not a slideshow.
- Deep-link entry (`?target=` / `?sid=`): the dashboard fades in once; the resolved session
  streams into place rather than snapping.

### 2.2 Loading states

Three tiers, in order of preference:

1. **Real content** — stream actual findings/stages as they arrive (already the case for
   scan events). Best loading state is no skeleton.
2. **Skeleton + progress** — for a known block (report card, session list refresh).
3. **Spinner only** — for actions without predictable shape (report generation,
   `/api/reports` refresh). 24px, 1.5px stroke, ink color; spins `dur-loop`, ease-in-out.

Loading text is a **sentence** ("Nuclei engine is probing 148 URLs…"), not "Loading…".

### 2.3 Streaming animations

- Chat/scan stream: messages and stage chips appear as events arrive. Each new message
  enters with `dur-base` fade + 4px rise, left-aligned (AEGIS) vs. user right-aligned.
- **Streaming cursor** on AI text: a small "thinking" indicator while the LLM composes,
  then the reply types out (character reveal ~30–50ms/char, capped, no word jumps) OR
  appears as a block — pick per surface. In the dashboard, block reveal with a subtle
  caret is calmer than per-char type for long reports.
- Engine stage chips: a chip toggles to "active" (dot pulse), then "done" (check) —
  the pulse is the only looping motion besides loaders.

### 2.4 Skeleton loaders

- Shape = final component silhouette at 60% opacity; fill `#F4F7FA`, sweep highlight
  `#FFFFFF` gradient moving left→right on `dur-loop`, ease-in-out, masked to shape.
- Skeleton duration: never visible > 800ms by design; beyond that, surface a status
  sentence and keep the skeleton.
- Cards in a list: stagger 40ms between siblings, first card `dur-base`, no bounce.

### 2.5 Card reveal timing

- Findings cards, attack-path steps, report download rows: reveal sequentially with
  **40–60ms stagger**, each `dur-med` fade + 8px rise. Max stagger window 400ms — beyond
  that it feels slow.
- The risk gauge: animate the needle/arc **after** the number settles (see §2.7) —
  reveal the card first, then the gauge, then the narrative.

### 2.6 AI thinking animations

- When the LLM is reasoning (attack path, narrative, persona, chat), show a **subtle,
  non-blocking** indicator: the model label + three dots that breathe (opacity 0.3→1,
  staggered, `dur-loop`, ease-in-out) OR a soft ink pulse in the avatar.
- Never a fake "terminal typing" or a spinner that blocks the rest of the UI. The user can
  still read findings while the AI composes.
- Honest capability note: if the LLM is offline, the indicator says "offline mode —
  deterministic fallback" (UX-12), so the user knows the thinking was canned.

### 2.7 Risk graph animations

- Gauge arc: count the number up (tabular numerals, ~300–500ms, ease-out) *then* sweep the
  arc to value (~400ms, ease-out). Total ≤ 700ms.
- Severity chart (report exec summary): bars rise once on first render, `dur-med`, staggered
  30ms, ease-out. No re-animation on scroll into view (avoid motion sickness on a report).
- Risk-trend timeline (Phase 7): points draw in sequence along time, `dur-med` per point,
  line easing ease-out.

### 2.8 Expand/collapse rules

- Accordions, "technical details" (L3), command examples: expand via max-height/opacity
  (`dur-med`, ease-out); collapse same duration ease-in-out. Content inside never re-lays
  out mid-animation (measure then animate).
- **Never** auto-expand on hover. Expand only on explicit click. Hover may *preview*
  (small hint) but not change layout.
- Default state is collapsed for anything L3; expanded for the L1/L2 surface.

### 2.9 Micro-interactions

- **Hover**: background tint + 1px border emphasis + optional raise (shadow step), all
  `dur-fast` ease-out. Affected element only — no group ripple.
- **Click/press**: 1–2px scale-down (`0.98`), `dur-fast`, spring release. Buttons and
  clickable cards only.
- **Toggle / auto-approve**: knob slides `dur-base` with spring settle; 1–2px travel.
- **Copy button**: on success, icon swaps to check + green tint for 1.2s then fades back —
  the only "state celebration," kept quiet.
- **Severity chip**: new chip enters with a tiny spring pop (`dur-fast`, spring) then
  holds still. Chips never bounce continuously.

### 2.10 Focus states

- Keyboard focus: **2px ink ring at 20% opacity + 1px solid ink border** on the element,
  `dur-fast` fade-in. Never remove outline; never rely on color alone (a11y, `09` UX-08).
- Focus moves are instantaneous (no slow scroll) with `scroll-behavior` matching a 300ms
  eased scroll when the user uses keyboard navigation.
- Focused card: ring replaces shadow. Modal open: focus moves in at `dur-fast`, trap
  active; scrim fades in `dur-med`.

### 2.11 Scroll behavior

- In-viewport reveals for below-the-fold cards: IntersectionObserver, one reveal per
  element, `dur-med` fade + 8px rise, **never** after the first visit (persist "seen" so
  re-scroll doesn't replay).
- Smooth scroll for anchor jumps only under keyboard nav; normal scroll is native.
- Sticky headers (sidebar session filter, reports modal header): background blur/tint in
  on scroll, `dur-fast`. Sidebar does not autohide.

## 3. Reduced motion

- `@media (prefers-reduced-motion: reduce)`: all `dur-*` collapse to `0ms` or `60ms` fade
  only; loops (pulse, shimmer, dots) become static; streaming reveals become instant
  blocks; gauges jump to value (no sweep). Functionality identical, only motion removed.
- App default (no preference): motion on. Do not add a separate in-app toggle in Phase 2 —
  honor the OS setting, which is the enterprise-correct behavior.

## 4. Rules of thumb (the "no random" checklist)

Every animation must answer all four:

1. **What triggered it?** (state change, reveal, feedback, orientation)
2. **What does it tell the user?** (new info here / this changed / please wait / done)
3. **Which token?** (duration + easing from §1 — no bespoke values)
4. **Is it the only motion right now?** (choreograph; never two competing animations)

If an animation cannot be justified, delete it.

## 5. Implementation notes

- Implement as CSS custom properties (`--aegis-dur-base`, `--aegis-ease-out`) consumed by
  all surfaces; JS-driven motion (gauge, stream) uses the same values via a shared constants
  module — one source, no drift between dashboard and extension.
- Extension motion: even more restrained — the pill never animates except state change
  (`dur-fast`); the popup uses standard tokens.
- Report (PDF/DOCX/XLSX): **static by nature** — no animation tokens apply; the report's
  "motion" is its ordered narrative flow.

## 6. Cross-references

- Visual identity: `11_DESIGN_LANGUAGE.md` (§5–6 duration/easing summary).
- UX findings this satisfies: `09` UX-02 (honest-empty screen), UX-04 (state/SSE), UX-07
  (session lifecycle), UX-08 (focus states), UX-12 (offline banner).
- Personas: P2/P3 benefit most from restrained motion; P1 needs no motion at all on raw
  evidence (L3 stays static).
