# AEGIS Interaction Principles

> Product Bible — Document 21
> Status: Approved draft — Phase 2 (blueprint; no code changes yet).
> How users move, how AI responds, how loading behaves, how interruptions work, how
> recovery works. The behavioral contract that complements the spatial layout (`18`),
> motion (`12`), and visual language (`11`).

---

## 1. How users move

1. **Conversation-first.** The composer is the home action. Move to the palette (⌘K) for
   speed; the sidebar for context switching; deep links for restoration. Never force a
   user through a menu when language works (`15`, `20`).
2. **Keyboard-forward.** Palette (⌘K), slash commands (`/`), arrow navigation, Enter/Esc
   semantics everywhere. Mouse is optional, not required.
3. **Context over repetition.** The user never repeats what the product already knows
   (`17`). "Scan", "explain finding 3", "open last assessment" all resolve from context.
4. **Progressive disclosure.** L1 outcome → L2 structure → L3 raw. The default depth is
   always the shallowest that answers the user's question; deeper is one click (`03`).

## 2. How AI responds

1. **Stream real work.** Responses render as the work actually happens — stages, findings,
   artifacts — never fabricated progress (`16` §3, `12` §2.6).
2. **Expose reasoning.** Observation → Evidence → Reasoning → Conclusion →
   Recommendation, collapsible, evidence-linked (`16` §8). The conclusion is shown by
   default; layers expand on request.
3. **Honesty first.** Findings come from engines, never invented (`02` golden rule). If the
   model generalizes, it says so ("hypothesis"/"general guidance"). If the LLM is offline,
   deterministic fallbacks run and the status says so (`13` §10).
4. **Acknowledge and echo.** The AI states what it understood ("Starting a security
   assessment of microsoft.com.") before acting, so intent is verifiable and correctable.
5. **One question at a time.** When a slot is missing, ask the *minimum*; prefer chips over
   free text; never a six-question wizard (`15` §5).

## 3. How loading behaves

1. **Real progress or nothing.** Every loading state reflects actual engine activity
   (`12` §2.2 three tiers). No fake typing, no indeterminate spinners for deterministic
   steps.
2. **Sentence + stream.** Long work shows a status sentence ("Nuclei is probing 148 URLs…")
   and streams per-stage results; not a blank bar.
3. **Skeletons for predictable blocks** only, never > 800ms by design; then a status
   sentence + skeleton (`12` §2.4).
4. **Loading never blocks.** The user can keep reading prior messages, open artifacts, and
   issue new intents in other threads while work runs (multi-tasking `16` §10).

## 4. How interruptions work

1. **Cancel the workflow, not the thread.** Interrupting a running assessment stops the
   active engine work for that session; the conversation, history, and partial results
   remain. Cancel is available for any running workflow (`16` §10, `09` UX-07).
2. **Graceful stop.** A cancel request is honored at the next safe checkpoint (engine
   completion / subprocess boundary), not mid-write. Partial findings already produced stay
   attached and are clearly labeled "assessment interrupted — partial results."
3. **Redirect.** If a user changes intent mid-flow ("actually, compare with last week"),
   the AI acknowledges, records the state, and starts the new intent in the same thread —
   the old thread's messages are history, not a broken modal.
4. **Permission gates honor interruption.** A running gate prompt can be answered "skip"
   and the workflow continues the remaining stages (the CLI already behaves this way via
   `promo.gate`; the workspace preserves it).

## 5. How recovery works

1. **Resume, never restart.** Sessions persist (`driver.py`) and restore on reload.
   Returning to a thread shows the last state and re-surfaces any pending gate
   (`16` §6, `09` UX-07).
2. **Replay after reload/network.** The events cursor (`?since=`) replays history for a
   late-joining tab or after a refresh — the thread is rebuilt from the persisted log, not
   from memory.
3. **Failures are recoverable.** Every error message carries a next action (retry, skip,
   open raw, use classic view) per `11` §error philosophy. Engine failures degrade
   gracefully (skip + warn) exactly as today (`05` §7 offline-resilient).
4. **Undo/redo for state, not for scans.** Where actions mutate UI state (context changes,
   pins, preferences), undo is available. Scan actions are destructive-by-consent only —
   gated, echoed, and never silently re-run.
5. **Deep links restore context.** `?sid=` / `?art=` reload the thread and open the
   artifact/panel, reconstructing the context stack (`17`) without user input.

## 6. Cross-cutting rules

- **Consistency across surfaces.** Dashboard, CLI, extension, reports share the same voice
  (`13`), tokens (`11`), and motion (`12`). A status in one surface matches the same status
  everywhere.
- **Accessibility is interaction.** Keyboard-only operation, focus order, reduced motion,
  color+icon+text for severity (`09` UX-08, `11` §8).
- **No silent magic.** The AI never does something the user didn't see coming: echo before
  acting, gate destructive steps, mark hypotheses.

## 7. Success criteria

- A new user can complete "audit my site, explain the top issue, give me a board report"
  entirely through conversation, never opening a menu.
- An interrupted assessment resumes in one click with context intact.
- Every AI statement is expandable to its evidence.
- Reduced-motion and keyboard-only users are fully functional.

## 8. Cross-references

- Layout: `18`; commands: `15`; conversation/streaming: `16`; context: `17`; artifacts:
  `19`; navigation: `20`; migration: `22`; motion/loading: `12`; error/success copy: `13`.
