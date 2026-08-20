# AEGIS Design Language

> Product Bible — Document 11
> Status: Approved draft — Phase 1 addendum (documentation & foundation).
> The single source of truth for AEGIS's visual identity — for every designer and frontend
> developer. Works alongside `09_UI_UX_AUDIT.md` (tokens baseline) and `12_MOTION_SYSTEM.md`
> (how it moves). Numbers here are **intent**, not decoration; when in doubt, ask the
> philosophy (`02`) and the principles (`03`).

---

## 1. What "premium" means at AEGIS

Premium is not expensive decoration. For a security product, premium means:

- **Calm authority.** The product is never alarmed for attention. It states the truth with
  the quiet confidence of a specialist who has seen worse and handled it. Fear is earned,
  not shouted.
- **Precision over volume.** Every pixel, word, and number earns its place. Density is
  allowed but never clutter. One clear primary action per screen.
- **Consistency as trust.** Same tokens, same motions, same words everywhere — dashboard,
  extension, report. Inconsistency reads as unreliability, which is fatal in security.
- **Craft in the details.** Alignment, baseline rhythm, 1px hairlines, correct
  micro-interactions. Users may not name it, but they feel the difference between "built"
  and "crafted."
- **Restraint.** AEGIS is not a consumer toy. Few colors, few animations, generous whitespace,
  deliberate typography. Premium security UI is the difference between an ICU monitor and a
  slot machine — both display numbers; one is designed to inform, the other to excite.

**Anti-patterns**: neon gradients, glassmorphism for its own sake, drop-shadows that float,
confetti for successes, red flashing for everything, "hacker green" terminal clichés, and
any visual that competes with the information it is meant to carry.

## 2. Space & rhythm

- **Base unit**: 4px. All spacing is a multiple of 4 (4, 8, 12, 16, 20, 24, 32, 40, 48, 64).
- **Feel**: generous. Content breathes; cards are not packed edge-to-edge. Default card
  padding 20px (24px on large surfaces). Section gaps 32–48px.
- **Grid**: 12-column fluid grid with 24px gutters (8px on mobile). Max content width 1200px
  for reading surfaces; chat stream keeps a centered ~800px column for conversation comfort.
- **Rhythm rule**: related elements share 4–8px gaps; grouped elements 16–24px; distinct
  surfaces 32px+. A viewer should be able to *see* the grouping at a glance.

## 3. Corner radius system

| Token | Value | Use |
|---|---|---|
| `radius-xs` | 4px | Chips, severity tags, inline badges |
| `radius-sm` | 8px | Inputs, buttons, small cards, code blocks |
| `radius-md` | 12px | Cards, panels, modals, dropdowns |
| `radius-lg` | 16px | Featured/hero surfaces, empty-state panels |
| `radius-full` | 999px | Pills, progress bars, toggle, avatar |

- Rule: **consistent per component type.** A finding card is always `radius-md`. Never mix
  two radii on one component. Radii stay small enough to feel precise — 16px is the ceiling
  for UI chrome; full only for pills/progress.

## 4. Shadow philosophy

Shadows exist to **explain elevation**, not to decorate.

- **Two elevations max per surface** — a resting state and a raised/focused state.
- Use **softer, lower-opacity shadows** than consumer apps. Cool tint (navy) preferred over
  pure black: `0 1px 2px rgba(11,34,57,0.06)`, `0 4px 12px rgba(11,34,57,0.10)`,
  `0 12px 32px rgba(11,34,57,0.14)`.
- **Borders over shadows** for containment: 1px `#D8DEE6` border on cards; shadows only to
  lift (modals, dropdowns, drag states, sticky headers).
- **No glow** around severity colors. Severity is conveyed by chip color + icon + text, not
  by luminous halos.
- Hover: raise by one step (e.g. resting → `4px` shadow), never more. Motion in `12`.

## 5. Motion philosophy

Full detail in `12_MOTION_SYSTEM.md`. In short:

- Motion is **short, subtle, purposeful** — it guides attention and confirms state, it never
  performs.
- Standard duration 150–240ms; large surface transitions ≤ 320ms. Easing is calm and natural
  (ease-out for entering, ease-in-out for loops).
- Every animation has a **reason** (reveal, focus, state change, feedback) — no "random"
  motion. Reduced-motion users get instant/static equivalents.

## 6. Animation duration standards (summary)

| Intent | Duration | Easing |
|---|---|---|
| Micro-interaction (hover, focus) | 120–150ms | ease-out |
| State change (toggle, chip) | 150–200ms | ease-out |
| Element reveal (card, message) | 200–240ms | ease-out |
| Panel / modal / sidebar | 240–320ms | ease-out |
| Streaming text cursor | 300–400ms | ease-in-out (loop) |
| Loading shimmer sweep | 1.2–1.6s | linear (loop) |

## 7. Typography scale

Type is the product's main instrument — security is words. Use a **neutral, highly legible
sans** (system stack: `Inter, -apple-system, Segoe UI, Roboto, Arial, sans-serif`), and
`Consolas, Menlo, monospace` for commands, evidence, and raw findings.

| Token | Size/Weight | Use |
|---|---|---|
| `text-xs` | 12px / 500 | Metadata, timestamps, captions |
| `text-sm` | 14px / 400 | Secondary text, table cells |
| `text-base` | 15–16px / 400 | Body, chat messages |
| `text-md` | 18px / 600 | Card titles, section headers |
| `text-lg` | 22px / 600 | Screen headers |
| `text-xl` | 28px / 700 | Risk gauge number, page title |
| `text-display` | 36–40px / 700 | Welcome hero, executive summary |

- Line-height 1.5 (body), 1.3 (headings); max reading measure ~75ch.
- **Numbers**: tabular figures (`font-variant-numeric: tabular-nums`) for risk scores,
  losses, and findings counts — they must not jitter while streaming.
- Text never sits directly on a photo or gradient; minimum contrast 4.5:1 body, 3:1 large.

## 8. Color semantics

Baseline from `09_UI_UX_AUDIT.md` §5 and the report palette (`report.py`).

| Role | Token | Value |
|---|---|---|
| Brand ink (dark) | `--aegis-ink` | `#0B2239` |
| Brand ink light | `--aegis-ink-2` | `#16334F` |
| Brand soft tint | `--aegis-soft` | `#EAF0F6` |
| Surface | `--aegis-surface` | `#FFFFFF` |
| Surface alt | `--aegis-surface-alt` | `#F4F7FA` |
| Dark surface | `--aegis-dark` | `#16222E` |
| Line / hairline | `--aegis-line` | `#D8DEE6` |
| Text primary | `--aegis-text` | `#16222E` |
| Text secondary | `--aegis-text-2` | `#5A6672` |
| Accent (action) | `--aegis-accent` | `#0B2239` |
| Code bg / fg | `--aegis-code-bg` / `--aegis-code-fg` | `#F0F5F3` / `#0B3D2E` |

**Severity semantics (semantic, not decorative — always color + icon + label):**

| Severity | Color | Meaning |
|---|---|---|
| critical | `#B00020` | Exploitable now, catastrophic impact. Act today. |
| high | `#E53935` | Exploitable unauthenticated or major business impact. Act within days. |
| medium | `#E67E00` | Requires conditions or leaks meaningful data. This sprint. |
| low | `#B8860B` | Hygiene gap, defense-in-depth. Normal hardening. |
| info | `#5A6672` | Observation, not a vulnerability. Context. |

Success / warning / error:

| State | Color | Usage |
|---|---|---|
| Success | `#2E7D32` | Fix verified, certificate PASS, safe host (pill OK) |
| Warning | `#E67E00` | Partial, review needed, WARN |
| Error / fail | `#B00020` | Failed scan, certificate FAIL, HIGH |
| Neutral | `#5A6672` | Offline, skipped, OFF |

- **Critical must never be the default color** of anything. Red is reserved: it always
  accompanies an actual critical/high state and always carries an action or explanation
  pair (Explain Everything).
- Dark theme (later): keep the same semantic hues but shift surfaces to ink scale. Severity
  hues stay the same *meaning*, slightly lifted for contrast.

## 9. Iconography

- **Style**: outlined, geometric, 1.5px stroke, rounded caps, 24px grid (render at 16/20/24).
- **Source**: one consistent set (e.g. Lucide / Phosphor style) everywhere — dashboard,
  extension, docs. Do not mix icon families.
- **Severity/state icons**: fixed glyphs — shield (OK), shield-alert (WARN), shield-x
  (HIGH), activity (running), check-circle (success), alert-triangle (warning), x-circle
  (error), sparkle/brain (AI), lab-flask (engine), file-text (report).
- **Icon + label always together** for state (never icon-only for critical status).
- Icons are **decoration for navigation, evidence for status** — status icons carry the
  meaning, nav icons can be purely ornamental.

## 10. Empty-state philosophy

An empty state is a **diagnosis**, not a void.

- Always: what's here, why it's empty, and one clear next action.
- No-findings scan → "clean bill of health" card: honest narrative, hardening
  observations, "what to watch" — never a bare "no vulnerabilities" line (UX-02).
- No sessions yet → welcome hero: what AEGIS is (doctor + lab metaphor), the legal
  boundary, a suggested first action (try DVWA / paste a URL).
- Empty list (e.g. no reports) → explain, then point to where to create one.
- Tone: calm, helpful, never apologetic, never "nothing found!" triumphant.

## 11. Error-state philosophy

An error is a **sentence, not a shout**.

- Structure: **What failed** (plain language) → **Why it likely happened** → **What to do**
  (one action) → **How to get help** (where to look).
- Never raw stack traces to end users — collapsible "technical details" at L3.
- Errors are always paired with a recoverable action: retry, edit input, check the engine,
  view offline mode note.
- If the LLM is unavailable, show capability honestly ("AI offline — using deterministic
  fallbacks; findings are still from live engines") instead of a generic failure (UX-12).
- Input validation errors: inline, specific, and correct on the field in question. Example
  of a valid value shown, not just "invalid".

## 12. Success-state philosophy

Success is **confirmation, not celebration**.

- Fix-verified certificate PASS: a composed panel with the number of findings before/after
  and remaining items — the facts are the reward.
- Completed scan: "Security Assessment Completed" (see `13_BRAND_GUIDELINES.md`) with the
  headline numbers — no confetti, no fireworks. The product's confidence *is* the premium
  feeling.
- Use success color and check icon, but keep the message informative: what improved, what
  is next.
- Persistent successes (safe host pill, passing certificate) are quiet and stable — no
  blinking, no auto-dismissing.

## 13. Component guidelines (condensed)

- **Buttons**: one primary per view (ink-filled). Secondary = outlined. Tertiary = text.
  Danger actions = text with red label, never a red-filled primary unless it *is* the task.
- **Cards**: radius-md, 1px line border, resting shadow only when elevated. Title row,
  content, footer actions aligned to the 4px grid.
- **Chips**: radius-full, tinted background at 12–15% of the severity hue, colored text +
  dot icon, 4px inner gap.
- **Inputs**: 1px line border, radius-sm, 40px height, focus ring = 2px ink at 20% + 1px ink
  border (focus states in `12`).
- **Tables (reports/data)**: hairline separators, 8px row padding, sticky header, severity
  dot + text, tabular numbers.
- **Modals**: radius-md, elevated shadow, scrim at `rgba(11,34,57,0.4)`, focus trapped
  (a11y per `09` UX-08).

## 14. Implementation rules

- All values above are **CSS custom properties** on `:root` (e.g. `--aegis-ink`,
  `--aegis-space-4`, `--aegis-radius-md`, `--aegis-duration-200`). Components consume
  tokens; they never hard-code values.
- One token source shared by dashboard, extension, and the report palette constants (the
  report currently uses near-identical hex — Phase 2 aligns them, UX-11).
- Motion tokens live in `12_MOTION_SYSTEM.md`; timing/curves are consumed the same way.

## 15. Cross-references

- Principles: `03` (Explain Everything, Progressive Disclosure, Beautiful Engineering).
- UI audit + token baseline: `09` (UX-01…UX-12 feed Phase 2).
- Motion detail: `12_MOTION_SYSTEM.md`.
- Words & voice: `13_BRAND_GUIDELINES.md`.
- Personas these serve: `04` (P2/P3 especially benefit from calm, low-density surfaces).
