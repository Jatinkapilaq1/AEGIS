// transport.js - SSE transport over the event bus (aegis.events.v1 envelopes).
//
// One EventSource per session. Envelopes are handed to a sink callback as they
// arrive; keepalive pings and terminal frames (stream.done / stream.failed) are
// handled here. The transport never renders anything - it only forwards structure.
//
// A done/error session is still interactive (composer/explain turns, control emits),
// so on a terminal frame the transport resumes from the last sequence after a short
// delay instead of dropping the page off the live stream.
//
// Connection state is reported through `onConn` so the shell can tell the truth about
// the live stream: connected, reconnecting (an automatic retry is in flight), or
// offline (the stream is closed for good). The transport never claims a state the
// underlying EventSource did not confirm.

export class SessionTransport {
  constructor(sid, onEnvelope, onError, onConn) {
    this.sid = sid;
    this.since = 0;
    this.es = null;
    this.closed = false;
    this._onEnvelope = onEnvelope || (() => {});
    this._onError = onError || (() => {});
    this._onConn = onConn || (() => {});
    this._bad = 0;
  }

  open() {
    if (this.closed || this.es) return;
    this.es = new EventSource(`/api/sessions/${encodeURIComponent(this.sid)}/events/stream?since=${this.since}`);
    this.es.addEventListener('open', () => this._conn({ connected: true, reconnecting: false }));
    this.es.addEventListener('aegis.events.v1', (msg) => {
      let env;
      try { env = JSON.parse(msg.data); } catch (e) {
        // A malformed frame is honest error surface, not a silent swallow. Report it
        // once per burst so a single bad frame toasts once, not once per frame.
        if (this._bad === 0) this._onError('Event stream delivered a malformed frame');
        this._bad++;
        return;
      }
      this._bad = 0;
      this.since = env.sequence + 1;
      this._onEnvelope(env);
    });
    this.es.addEventListener('stream.done', () => this._onTerminal());
    this.es.addEventListener('stream.failed', () => { this._onError('Event stream failed'); this._onTerminal(); });
    this.es.onerror = () => {
      // A stream.failed/_onTerminal path has already closed `this.es`; the close
      // triggers a trailing onerror that must not double-report a second disconnect.
      if (this.closed || !this.es) return;
      if (this.es.readyState === EventSource.CLOSED) {
        this._conn({ connected: false, reconnecting: false });
        this._onError('Event stream disconnected');
      } else {
        // CONNECTING: the browser is retrying on its own — say so, don't hide it.
        this._conn({ connected: false, reconnecting: true });
      }
    };
  }

  _conn(patch) {
    if (this.closed) return;
    this._onConn({ ...patch, since: this.since });
  }

  _onTerminal() {
    if (this.closed || !this.es) return;
    this._conn({ connected: false, reconnecting: true });
    this.es.close();
    this.es = null;
    setTimeout(() => {
      if (this.closed) return;
      this.open();
    }, 1000);
  }

  close() {
    this.closed = true;
    if (this.es) { this.es.close(); this.es = null; }
  }
}
