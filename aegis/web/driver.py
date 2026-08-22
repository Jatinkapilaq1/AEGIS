import json
import os
import queue
import re
import secrets
import threading
import time

from config import settings
from aegis import ui
from aegis import agent
from aegis.execution import ExecutionContext, ExecutionController, EXECUTIONS
from aegis.intel import evidence
from aegis.intel.engines import cleanup_scan_workdir
from aegis.reasoning import freshness, graph as graph_mod
from aegis.observability.trace import set_session_id, reset_session_id


class StopRequested(BaseException):
    """Control-flow interrupt (CR2 R5): cooperative stop at the next stage boundary.

    Deliberately a BaseException (like KeyboardInterrupt) so ui._emit's `except Exception`
    swallow-guard cannot hide it - it must reach the Session._run checkpoint handler."""


class Session:
    def __init__(self, sid, target, restored=False, owner="anonymous"):
        self.sid = sid
        self.target = target
        self.owner = owner
        self.events = []
        self.data = {}
        self.state = "pending"          # pending | running | done | error
        self.report = None
        self.error = None
        self.cond = threading.Condition()
        self.answers = queue.Queue()
        self.thread = None
        self.created_at = time.time()
        self.finished_at = None
        # Architectural Correction #1: one execution per run of this session's pipeline.
        # Cancellation flows through the execution context's token, not a session flag.
        self.execution = ExecutionContext(session_id=sid)
        if not restored:
            self.attach_ui()

    # ---- ui hooks ----
    def emit(self, kind, text):
        if kind == "header" and self.execution.checkpoint("header"):
            # R5: cooperative stop at a header boundary - append the boundary + an
            # honest interrupted marker, keep partials, then abort the pipeline.
            self.data["interrupted"] = True
            self.execution.mark_canceled()
            self._append({"kind": "header", "text": text, "ts": time.time()})
            self._append({"kind": "interrupted",
                          "text": "Assessment interrupted at a checkpoint - partial "
                                  "results preserved.",
                          "ts": time.time()})
            raise StopRequested()
        self._append({"kind": kind, "text": text, "ts": time.time()})

    def emit_data(self, kind, payload):
        """Store one structured data snapshot and bump its durable snapshot version.

        CR3 (feature-gated): `data:findings` and `data:attack` are the normalization
        boundary where the evidence index and attack graph are deterministically derived
        and emitted in order (`data:findings` -> `data:evidence` ->
        `data:attack` -> `data:attack_graph`). Derivation runs **after** the source
        payload is stored, so projections always reflect the data they were derived from.
        The agent is untouched; the projection is additive and reversed when
        AEGIS_FEATURE_INVESTIGATE is off.
        """
        derived_kind = None
        derived_payload = None
        if settings.FEATURE_INVESTIGATE and kind in freshness.SNAPSHOT_KINDS:
            freshness.bump(self, kind)
        with self.cond:
            if kind == "engines" and isinstance(self.data.get("engines"), dict) \
                    and isinstance(payload, dict):
                self.data["engines"] = {**self.data["engines"], **payload}
            else:
                self.data[kind] = payload
            if settings.FEATURE_INVESTIGATE and kind == "findings":
                derived_kind, derived_payload = "evidence", _evidence_projection(self)
            elif settings.FEATURE_INVESTIGATE and kind == "attack":
                derived_kind, derived_payload = "attack_graph", _graph_projection(self)
            if derived_kind:
                self.data[derived_kind] = derived_payload
                freshness.bump(self, derived_kind)
                _publish_artifacts(self, derived_kind, derived_payload)
        self._append({"kind": f"data:{kind}", "text": kind, "ts": time.time()})
        if derived_kind:
            self._append({"kind": f"data:{derived_kind}", "text": derived_kind,
                          "ts": time.time()})

    def rederive(self):
        """Re-run the deterministic derivation from the latest session data (§5.3 step 4).

        Same algorithm as the emission-time derivation; re-emits `data:evidence` and
        `data:attack_graph` in order so the bus projects `evidence.updated` then
        `attack_graph.updated` and the render returns to `current`. No-op when the
        feature is off. Reuses emit_data so snapshot versions bump exactly as they do on
        the live path, and the graph envelope records the re-derived evidence version.
        """
        if not settings.FEATURE_INVESTIGATE:
            return False
        idx = _evidence_projection(self)
        self.emit_data("evidence", idx)
        _publish_artifacts(self, "evidence", idx)
        g = _graph_projection(self)
        self.emit_data("attack_graph", g)
        _publish_artifacts(self, "attack_graph", g)
        return True

    def ask(self, prompt, default=None, prompt_type=None):
        if "website link" in prompt.lower():
            return self.target          # target is set at session creation
        self._append({"kind": "prompt", "text": prompt, "default": default,
                      "prompt_type": prompt_type, "ts": time.time()})
        try:
            answer = self.answers.get(timeout=600)
        except queue.Empty:
            self._append({"kind": "error", "text": f"Timed out waiting for an answer to: {prompt}",
                          "ts": time.time()})
            return default or ""
        return answer

    def attach_ui(self):
        ui.attach(self.emit, self.ask, self.emit_data)

    # ---- lifecycle ----
    def start(self, on_finish=None):
        """Start the scan thread. `on_finish` (PR-SEC-04 concurrency slot release) is
        invoked once after _run returns — after persist, so the slot covers the scan's
        entire execution lifetime."""
        self.state = "running"
        self.execution.start()
        EXECUTIONS.attach(self)

        def _run_and_finish():
            try:
                self._run()
            finally:
                if on_finish is not None:
                    try:
                        on_finish()
                    except Exception:
                        pass

        self.thread = threading.Thread(target=_run_and_finish, daemon=True)
        self.thread.start()

    def _run(self):
        # PR-SEC-08 D-05: set session_id context var so engine functions
        # can create per-scan temp directories under scan_tmp/{sid}/.
        token = set_session_id(self.sid)
        try:
            agent.run()
            self.state = "done"
            self.execution.complete("done")
            self._append({"kind": "done", "text": "Scan complete.", "ts": time.time()})
        except StopRequested:
            self.state = "done"
            self.execution.complete("canceled")
            self._append({"kind": "done",
                          "text": "Scan interrupted - partial results preserved.",
                          "ts": time.time()})
        except Exception as exc:
            self.state = "error"
            self.error = str(exc)
            self.execution.complete("error", error=exc)
            self._append({"kind": "error", "text": f"Scan failed: {exc}", "ts": time.time()})
        finally:
            reset_session_id(token)
            self.finished_at = time.time()
            ui.detach()
            with self.cond:
                self.cond.notify_all()
            persist(self)
            # D-05: clean up per-scan temp directory after persist
            cleanup_scan_workdir(self.sid)

    def post_answer(self, answer):
        with self.cond:
            for ev in reversed(self.events):
                if ev.get("kind") == "prompt" and not ev.get("answered"):
                    ev["answered"] = answer
                    break
        self.answers.put(answer or "")

    def fail(self, message):
        self._append({"kind": "error", "text": message, "ts": time.time()})

    def _append(self, event):
        with self.cond:
            self.events.append(event)
            if len(self.events) > 4000:
                self.events = self.events[-2000:]
            self.cond.notify_all()

    def snapshot(self, since=0):
        with self.cond:
            return {
                "state": self.state,
                "error": self.error,
                "report": self.report,
                "data": {k: v for k, v in self.data.items() if k not in ("findings_raw",)},
                "events": self.events[since:],
                "next": len(self.events),
                "execution": {"execution_id": self.execution.execution_id,
                              "state": self.execution.state,
                              "active_stage": self.execution.active_stage,
                              "cancel_reason": self.execution.metadata.get("cancel_reason")},
            }

    # ---- persistence ----
    def to_dict(self):
        with self.cond:
            return {
                "sid": self.sid,
                "target": self.target,
                "owner": self.owner,
                "events": self.events,
                "data": self.data,
                "state": self.state,
                "report": self.report,
                "error": self.error,
                "created_at": self.created_at,
                "finished_at": self.finished_at,
                "execution": self.execution.to_dict(),
            }

    @classmethod
    def from_dict(cls, payload):
        s = cls(payload["sid"], payload["target"], restored=True,
                owner=payload.get("owner") or "anonymous")
        s.events = payload.get("events", [])
        s.data = payload.get("data", {})
        s.state = payload.get("state", "done")
        s.report = payload.get("report")
        s.error = payload.get("error")
        s.created_at = payload.get("created_at", time.time())
        s.finished_at = payload.get("finished_at")
        exec_payload = payload.get("execution")
        if exec_payload is None:
            # legacy persisted sessions carried a bare stop_requested flag
            exec_payload = {"state": "canceled" if payload.get("stop_requested") else "done",
                            "metadata": {"cancel_reason": "stop requested before restart"
                                         if payload.get("stop_requested") else None}}
        s.execution = ExecutionContext.from_dict(exec_payload, session_id=s.sid)
        return s


def session_path(sid):
    return settings.PATHS["sessions"] / f"{sid}.json"


def persist(session):
    """Persist a finished session to disk so it survives restarts (PR-4 SR-4: atomic).

    Writes to {sid}.json.tmp then atomically replaces the target, so a crash mid-write
    leaves the previous complete file and a torn file never lands in the store."""
    try:
        path = session_path(session.sid)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(session.to_dict(), ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except Exception as exc:
        ui.warn(f"Could not persist session {session.sid}: {exc}")


class Registry:
    def __init__(self):
        self.sessions = {}
        self.lock = threading.Lock()
        self._load()

    def _load(self):
        try:
            for path in settings.PATHS["sessions"].glob("*.json"):
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                    s = Session.from_dict(payload)
                    if s.state in ("running", "pending"):
                        s.state = "done"
                    self.sessions[s.sid] = s
                except (json.JSONDecodeError, OSError, KeyError) as exc:
                    ui.warn(f"skipping torn session file {path.name}: {exc} (SR-4)")
        except OSError:
            pass

    def create(self, target, owner="anonymous"):
        """Create a session, reusing an active session for the same target AND owner.

        PR-SEC-02 (§5.5): reuse is same-owner-only. A different owner requesting an
        active session's target MUST NOT receive that session — a new session owned by
        the requester is created. Session ids are 128-bit secrets (defense-in-depth
        only; ownership, not id strength, is the authorization control)."""
        target = target.strip()
        with self.lock:
            active = [s for s in self.sessions.values()
                      if s.state in ("pending", "running")
                      and s.target == target
                      and (getattr(s, "owner", None) or "anonymous") == owner]
            if active:
                return active[0].sid, True
            sid = secrets.token_hex(16)
            self.sessions[sid] = Session(sid, target, owner=owner)
            self._prune()
            return sid, False

    def get(self, sid):
        with self.lock:
            return self.sessions.get(sid)

    def list(self):
        """Deduplicated session list: one entry per (target, owner), most recent wins.

        PR-SEC-02 (§5.5/§5.6): the dedup key is (target, owner) so one identity's active
        scan of a target can never mask another identity's session for that target —
        the server's owner filter must see every candidate. In anonymous mode every
        owner is "anonymous", so the key collapses to target and this is byte-identical
        to the pre-PR-SEC-02 behavior."""
        with self.lock:
            sessions = list(self.sessions.values())
        by_target = {}
        for s in sessions:
            key = (s.target, getattr(s, "owner", None) or "anonymous")
            prev = by_target.get(key)
            if prev is None or s.created_at >= prev.created_at:
                by_target[key] = s
        ordered = sorted(by_target.values(), key=lambda s: s.created_at, reverse=True)
        result = []
        for s in ordered:
            findings = s.data.get("findings", []) or []
            sev = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
            for f in findings:
                sev[f.get("severity", "info")] = sev.get(f.get("severity", "info"), 0) + 1
            # Additive inventory fields (Slice 3): the session inventory describes each
            # session's outcome - risk score, finish time, and the report it produced.
            # None of these change existing fields; the dashboard/report-history journeys
            # read them without any new endpoint.
            risk = (s.data.get("risk") or {}).get("score")
            report = s.report or (s.data.get("report") or {}).get("path")
            if report:
                report = report.replace("\\", "/").rsplit("/", 1)[-1]
            result.append({
                "sid": s.sid, "target": s.target, "state": s.state,
                "findings": len(findings),
                "severity": sev,
                "risk": risk,
                "ts": s.created_at,
                "finished_at": s.finished_at,
                "report": report or None,
            })
        return result

    def persist(self, sid):
        """Durably write one session to data/sessions/{sid}.json (remediation contract
        §12: the additive `remediation` slice rides the session JSON). Safe to call on a
        live session; a no-op if the sid is unknown."""
        with self.lock:
            s = self.sessions.get(sid)
        if s is not None:
            persist(s)
        return s is not None

    def lookup(self, host):
        """Best matching finished session for a hostname (exact then subdomain)."""
        host = (host or "").strip().lower().rstrip(".").split(":")[0]
        if not host:
            return None
        exact, sub = [], []
        with self.lock:
            sessions = list(self.sessions.values())
        for s in sessions:
            try:
                thost = re.sub(r"^https?://", "", s.target).split("/")[0]
                thost = thost.split(":")[0].lower().rstrip(".")
            except Exception:
                continue
            if thost == host:
                exact.append(s)
            elif host.endswith("." + thost) or thost.endswith("." + host):
                sub.append(s)
        pool = exact or sub
        if not pool:
            return None
        return max(pool, key=lambda s: s.created_at)

    def _prune(self):
        # keep at most 12 distinct sessions; drop oldest finished ones
        if len(self.sessions) <= 12:
            return
        finished = [s for s in self.sessions.values() if s.state in ("done", "error")]
        for s in sorted(finished, key=lambda s: s.created_at)[:len(finished) - 6]:
            del self.sessions[s.sid]


REGISTRY = Registry()


def _graph_for_session(session):
    """Deterministic attack graph from the latest session data (no LLM)."""
    findings = session.data.get("findings") or []
    attack = session.data.get("attack") or {}
    evidence_index = (session.data.get("evidence") or {}) or {}
    attack_version = freshness.versions(session).get("attack", 0)
    return graph_mod.build_attack_graph(
        findings, attack, session.sid,
        evidence=evidence_index.get("evidence") or [],
        entry=session.target, attack_version=attack_version)


def _evidence_projection(session, derived_on_read=False):
    """Build the evidence index and attach its freshness envelope."""
    idx = evidence.evidence_for_session(session)
    freshness.attach(session, idx, "evidence", freshness.EVIDENCE_INPUTS,
                     partial_reason=(freshness.REASON_DERIVED_ON_READ
                                     if derived_on_read else None))
    return idx


def _graph_projection(session, derived_on_read=False):
    """Build the attack graph and attach its freshness envelope."""
    g = _graph_for_session(session)
    freshness.attach(session, g, "attack_graph", freshness.GRAPH_INPUTS,
                     partial_reason=(freshness.REASON_DERIVED_ON_READ
                                     if derived_on_read else None))
    return g


def _publish_artifacts(session, kind, payload):
    """Versioned/append-only artifacts for the investigation projections (§4.1)."""
    try:
        from aegis.artifacts import REGISTRY as artifact_registry
        if kind == "evidence":
            artifact_registry.create(session.sid, "evidence_index", payload=payload)
        elif kind == "attack_graph":
            artifact_registry.create(session.sid, "attack_graph", payload=payload)
    except Exception as exc:
        ui.warn(f"Could not publish {kind} artifact for {session.sid}: {exc}")
