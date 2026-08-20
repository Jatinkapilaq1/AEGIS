# AEGIS Experience Specification

> Product Bible — Document 23
> Status: Approved draft — Phase 2.5 (experience & strategy; no code changes).
> The emotional blueprint of AEGIS. Not architecture. Not design. Not code. Not APIs.
> The **experience** — the way every moment feels, the way every surface makes the user feel.
>
> Every implementation milestone, from SSE to multi-agent workflows, is validated against
> this document. If an implementation decision makes a moment feel wrong, the
> implementation changes — not this document's intent.

---

## 0. Why this document exists

Apple did not begin by saying "build an iPhone." They began by describing how holding the
device should feel. Cursor did not begin by saying "make a code editor" — it said coding
should feel like pair programming. ChatGPT did not begin by saying "generate text" — it
said conversation should feel natural.

AEGIS is not "a scanner with a chat box," and it will not become one. AEGIS is a Security
Operating System that feels like a trusted specialist working beside you. This document
names how that feels, moment by moment, so that architecture (`14`), commands (`15`),
conversation (`16`), layout (`18`), artifacts (`19`), navigation (`20`), and interaction
(`21`) always serve a human feeling instead of a feature list.

**The founding statement:**

> Opening AEGIS should feel like walking into a modern Security Operations Center —
> calm, professional, capable — where a doctor who understands your infrastructure is
> already waiting, and every moment after that earns trust or rebuilds it.

---

## 1. Experience principles (the feel of every moment)

Six principles. Every screen, string, animation, latency, and error must obey them.

1. **Calm, professional, capable.** The room is quiet and organized. Nothing shouts. When
   something is dangerous, the calm deepens, it does not become loud. (Voice origin: `13`
   §1, "calm, composed urgency, not alarm".)
2. **Intelligence unfolding, not loading.** Waiting is transformed into watching the work
   happen. The user never stares at an empty progress bar; they watch evidence being
   gathered, probes running, reasoning building.
3. **A doctor, not a machine.** Never robotic, never theatrical, never pretending. AEGIS
   states what it knows, shows the evidence, says what it does not know, and always says
   what to do next.
4. **Honest in every silence.** When there is nothing wrong, it says so plainly — and it
   celebrates the good news honestly, without hype. No fabricated "all clear," no
   empty-screen dead end.
5. **Trust is rebuilt faster than it is lost.** Errors are framed as interruptions, not
   failures. Nothing is lost. Everything can be resumed. Every message reassures without
   lying.
6. **Every output is crafted.** Reports read like they were prepared by a senior analyst,
   not exported by a tool. Movement explains state, priority, and relationships — it never
   decorates.

---

## 2. The moments

AEGIS's experience is a sequence of moments. Each one has a scene, a feeling, and the craft
that produces the feeling.

### M1 — Opening

**Scene:** The user opens AEGIS. The window is composed, quiet, generously spaced. Nothing
blinks, nothing auto-runs, nothing demands attention. A single composed presence waits.

**Feeling:** *Calm. Professional. Like walking into a modern Security Operations Center —
not like opening another dashboard.*

**Craft:** The greeting state (`18` §2) is the first frame: "Good afternoon." — real words,
not a logo splash. One honest line about posture, one open question, and the tools to act
(sidebar, ⌘K, composer). No login wall, no onboarding quiz, no "welcome to our platform!"
banner. The user is a professional arriving at their own station.

### M2 — The greeting

**Scene:** AEGIS states, in plain words, the current state of the user's world: last
assessment, risk posture, what changed since then.

**Feeling:** *The AI actually understands my situation.*

**Craft:** The greeting is computed from context (`17`), not templated. It references real
history — "Your last assessment of `example.com` completed yesterday. Two findings were
confirmed." It proposes, never commands: "I can re-check it, or you can tell me what you're
worried about." (Voice: `13` §10 welcome line is the seed; the greeting is its living
form.)

### M3 — First intent

**Scene:** The user types a command, a question, or a URL — in the composer, via slash, or
via ⌘K. The workspace treats all three as the same act: expressing an intent (`15`).

**Feeling:** *The tool moves the moment I think of what I want.*

**Craft:** No form to fill, no wizard, no "please select a scan type." If context is
missing, AEGIS asks the *fewest* questions (one at a time, `15` §5), each in plain
language, each with a sensible default. The user is never interrogated.

### M4 — Assessment running

**Scene:** Engines are probing the target. The conversation shows real, named work —
"Nuclei is probing 148 URLs…", "DeepScan is checking authenticated pages…", a quiet
timeline of engines that finished and what each one found or cleared.

**Feeling:** *Intelligence unfolding. Multiple experts are investigating my infrastructure
at once — and I can watch them.*

**Craft:** The interaction principle is "real work in, progress out, never a guess" (`21`
§5). Stage chips (`18`) show where the assessment is in its journey. Completed stages are
records, not trivia. The stream (`16`) delivers events the moment they exist. Waiting is
never a blank bar — it is a sentence describing the actual probe, which is also the most
honest progress indicator there is (`13` §3.8).

### M5 — Findings arrive

**Scene:** Findings enter the conversation as they are verified, each one a calm, evidence-
backed statement: what was confirmed, why it matters in plain words, and the first step to
fix it.

**Feeling:** *Clarity, not panic. I understand the problem and what to do about it.*

**Craft:** Each finding is a "state + action" pair (`13` §3.3), lead with the outcome —
"An attacker can read your database" — before the mechanism. Findings are artifacts (`19`),
immediately linked to evidence, attack paths, and the report. Even a critical finding is
delivered with composed urgency, never with alarm (`13` §1).

### M6 — The AI speaks

**Scene:** AEGIS explains. It reasons in layers — observation, evidence, reasoning,
conclusion, recommendation (`16` §8) — and always ends by pointing forward.

**Feeling:** *Professional. Confident. Transparent. Honest. Never pretending, never
robotic, never theatrical.*

**Craft:** The AI's voice is the doctor's voice: second person, active, plain English
first, technical detail on request (L1→L3). It names its confidence honestly ("this is a
hypothesis — the live engines did not verify it"), cites the evidence behind every claim,
and never emits a finding the engines did not produce (golden rule, `10` §1). It does not
hedge into vagueness and does not bluff. When it generalizes beyond the scan, it says so.

### M7 — Silence (nothing found)

**Scene:** The assessment completes. There are no verified exploitable weaknesses.

**Feeling:** *Good security, honestly celebrated. Not an empty screen, not an "all clear!"
siren.*

**Craft:** The canonical message (fixed copy, matches `13` §10):

> No exploitable weaknesses were verified.
>
> Your infrastructure appears healthy based on the performed assessment. Continue
> monitoring to detect future exposure.

Then AEGIS adds observations and next steps — what to watch, what to re-check later, the
honest caveat that "no findings verified" is not "perfect" (`13` §2, honest uncertainty).
Healthy is a state worth recognizing, not a void.

### M8 — Errors

**Scene:** Something fails mid-assessment: a network drop, an engine crash, an interrupted
run.

**Feeling:** *An interruption, never a failure. Nothing lost. I can resume exactly where I
left off.*

**Craft:** AEGIS never shows `500 Internal Server Error`. The canonical copy:

> The assessment was interrupted.
> No data has been lost.
> You can resume exactly where you left off.

Every error follows the same shape: **what happened, what is safe, what happens next.**
Partial work is preserved and shown (stages completed stay completed). Resuming continues
from the last completed stage (`21` §5 recovery; `16` §6 history). Errors are a normal
part of the work — the doctor simply adjusts and continues, and says so calmly.

### M9 — Reports

**Scene:** The user opens the report. It is structured like a senior analyst prepared it:
executive summary first, business terms, then depth on request.

**Feeling:** *Crafted. Like McKinsey, BCG, Mandiant, or CrowdStrike prepared it — not
exported.*

**Craft:** The report is the formal register of the same voice (`13` §9): probability +
expected loss + top-3 actions for executives; framework names spelled out; controls labeled
tested-vs-claimed. It opens with the plain-English summary card (`08` Phase 2 commitment),
and every number in it earns its place (`13` §2). Formatting is a craft act: PDF/DOCX/XLSX
are generated with the report model's discipline, never dumped.

### M10 — Fix and verify

**Scene:** The user fixes a finding and asks AEGIS to verify. AEGIS re-runs the relevant
checks and returns a certificate: PASS, PARTIAL, or FAIL, with before/after.

**Feeling:** *Proven. I didn't just fix it — I know it's fixed.*

**Craft:** The certificate is front-and-center (`08` Phase 9), stated in the formal voice:
"Fix verified. Before: 4 findings. After: 0. Certificate: PASS." No confetti, no "All
done! 🎉" (`13` §2 voice table). Verified is its own reward.

### M11 — Closing and memory

**Scene:** The user closes AEGIS, or returns days later.

**Feeling:** *The AI actually understood security. It knows what I've done, what changed,
and what matters next.*

**Craft:** Memory (`16` §7) means the greeting on return is aware, never surprised: past
assessments, pinned context, open fixes, things "to watch." Sessions are resumable, not
restartable (`20`). What the user remembers is never "nice UI" — it is **that AI actually
understood security.** That is the only lasting impression that matters (`§7`).

---

## 3. What silence feels like

Silence is a design surface, not an absence of content. Three kinds:

- **No findings** → honest good news with a forward path (M7). Never an empty table.
- **Idle workspace** → the composed greeting (M2). The room is ready, not empty.
- **AI thinking** → reasoning layers unfolding (`16` §8), visible and skippable. Thinking
  is shown as work, never as a blank spinner.

The rule: **a quiet moment in AEGIS is a confident, informative moment.** If a screen has
nothing to say, the greeting says something useful instead.

---

## 4. What errors feel like

Errors are conversations about continuity, not confessions of failure. Shape of every
error message:

1. **What happened** — plain sentence, no jargon, no code.
2. **What is safe** — "No data has been lost." / "Completed stages are preserved."
3. **What happens next** — "Resume from where you left off" with the action visible.

Never: `500`, "something went wrong", stack traces in the UI, blame, or dead ends. Every
error ends with a next step (helpful, `13` §1). If AEGIS does not know why something
failed, it says so honestly and offers a retry or a resume — trusting the user is never
punished for an engine's failure.

---

## 5. What animations communicate

Motion (`12`) exists to explain, never to decorate. Every animation answers one of four
questions:

- **State** — what is happening now? (stage transitions, progress)
- **Priority** — how much does this matter? (severity hierarchy, not flashiness)
- **Relationships** — how does this connect? (attack path, context, artifacts)
- **Progress** — what is next? (streaming, engine timeline)

**Confidence, not decoration.** An animation that does not communicate one of these four
things is removed. No celebratory confetti, no brand theater, no "cool" micro-interactions
that slow the work down. The calm extends to motion: quiet, purposeful, fast enough to
never feel heavy (`12` timing philosophy).

---

## 6. What AI feels like

AEGIS's AI is a defined character (`13` §1 — the doctor who is also a security specialist),
and the experience spec makes the character's behavior contract:

- **Never robotic.** It writes like a person who knows their craft, not like a template
  engine. Sentences are short; ideas are connected; it varies its phrasing the way a good
  analyst does.
- **Never overly friendly.** It does not call the user "friend," does not emote, does not
  celebrate. Warmth is competence, not chat.
- **Never theatrical.** No dramatics, no doom, no hype adjectives ("revolutionary"
  never appears in product copy, `13` §3.6).
- **Never pretending.** It does not claim knowledge it lacks, does not pass off
  generalities as scan findings, does not claim the engines did something they didn't.
- **Professional.** Composed, prepared, on time.
- **Confident.** States and stands behind what it says; no "may or may not" hedging
  (`13` §1).
- **Transparent.** Shows its reasoning layers and its evidence. A claim without evidence
  is labeled a hypothesis.
- **Honest.** Says "I don't know" plainly, says "no findings verified" without spin, and
  marks hypotheses as hypotheses (`13` §5).

The one-sentence contract: **AEGIS talks with the user like a doctor who has read the
chart, never like a machine that ran a report.**

---

## 7. What users remember

When someone closes AEGIS, the product has one job:

> They should remember that **that AI actually understood security.**

Not "nice UI." Not "fast scanner." The moment of recognition — "it knew my infrastructure,
it explained my risk in my language, it told me what to do, and I believed it" — is the
entire brand. Every design decision in this document exists to make that one memory
possible, because that memory is what people repeat, what they trust, and what they
recommend.

---

## 8. Anti-experiences (never)

The inverse test. AEGIS must never feel like:

- **Another dashboard** — a grid of tiles and charts with no thread of understanding.
- **A chat bot bolted on** — a live scan UI with a text box attached as a gimmick.
- **A hacker tool** — edgy slang, green-on-black terminal theater, "owned" puns.
- **A security theater booth** — compliance checkmarks with no real posture.
- **A scared vendor** — blinking red banners, "YOUR SITE IS DOOMED", fake urgency.
- **A blank page** — an empty composer with no greeting, no posture, no path.
- **A machine confessing** — stack traces, raw exceptions, "An unexpected error occurred."

Each anti-experience maps to a positive invariant in `§9`. If a design review produces an
anti-experience, it fails the review regardless of engineering merit.

---

## 9. Experience invariants (non-negotiable)

These are the acceptance criteria for every milestone (M1–M7 and beyond):

1. The first thing a user sees is a composed, informed greeting — never a logo splash or
   an empty screen.
2. Waiting is watching: every long operation shows real, named work — never a bare
   spinner or a fake percentage.
3. Every finding is a state + action pair with evidence attached. No bare red item.
4. No finding ever appears that a live engine did not produce. Honest-empty always.
5. Every error is "what happened / what's safe / what's next" — never `500`, never a dead
   end, never a lost session.
6. Reports read crafted: executive summary first, business terms, tested-vs-claimed
   labels.
7. Motion communicates state, priority, relationship, or progress — never decoration.
8. The AI's voice is the doctor's voice (`13`): professional, confident, transparent,
   honest — never robotic, friendly, theatrical, or pretending.
9. "No exploitable weaknesses were verified" is a designed moment, not an empty state.
10. Returning to AEGIS feels like returning to a colleague who remembers the work.

## 10. How to use this document

- **In the review gate** (`10` §6): every proposal states which moments it touches and
  how the experience changes. If a proposal cannot name the moments, it is not ready.
- **In implementation (M1–M7, `22`):** milestones are validated against the moments they
  affect (M1 → M4 streaming; M3 → M3 intent; M5 → M1/M2 greeting). E2E validates function;
  this document validates feeling via persona walkthrough (P2/P3, `04`).
- **In content review:** copy is reviewed against `13` (voice) and this document (moment)
  before it ships. The review gate applies to words as well as code (`13` §11).
- **In roadmap planning (`08`):** a phase that would force an anti-experience (`§8`) is
  rejected or redesigned before implementation.

---

## 11. Cross-references

- Voice and personality: `13_BRAND_GUIDELINES.md` (the same character, in words).
- Visual atmosphere: `11_DESIGN_LANGUAGE.md`; motion: `12_MOTION_SYSTEM.md`.
- Experience principles origin: `03_PRODUCT_PRINCIPLES.md` (Explain Everything,
  Conversation First), `02_PRODUCT_PHILOSOPHY.md` (trust, honesty).
- The moments' mechanisms: architecture `14`, commands `15`, conversation `16`, context
  `17`, layout `18`, artifacts `19`, navigation `20`, interaction `21`.
- Enforcement: `10_ENGINEERING_STANDARDS.md` §1 (golden rule), §6 (review gate), §12 (DoD).
- How the experience is judged over time: `25_NORTH_STAR_METRICS.md`.
