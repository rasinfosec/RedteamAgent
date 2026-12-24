import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  askCompanionChat, clearCompanionChat, getCompanionChat, saveCompanionPriorities,
  type CompanionChatState, type CompanionEngagement,
} from "../lib/api";
import "./CompanionChat.css";

export function CompanionChat({ token, engagement }: { token: string; engagement: CompanionEngagement }) {
  const [state, setState] = useState<CompanionChatState | null>(null);
  const [question, setQuestion] = useState("");
  const [selected, setSelected] = useState<string[]>(() =>
    engagement.documents.some((doc) => doc.name === "findings.md") ? ["findings.md"] : [],
  );
  const [priority, setPriority] = useState("");
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState("");
  const [error, setError] = useState("");
  const [expanded, setExpanded] = useState(true);
  const thread = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (thread.current) thread.current.scrollTop = thread.current.scrollHeight;
  }, [state?.messages, pending, expanded]);

  useEffect(() => {
    let cancelled = false;
    setState(null);
    setError("");
    getCompanionChat(token, engagement.id).then((result) => {
      if (!cancelled) setState(result);
    }).catch((err) => {
      if (!cancelled) setError(String(err));
    });
    return () => { cancelled = true; };
  }, [token, engagement.id]);

  const chosen = selected.filter((name) => engagement.documents.some((doc) => doc.name === name));

  function toggleDocument(name: string) {
    setSelected((old) => old.includes(name) ? old.filter((entry) => entry !== name) : [...old, name]);
  }

  async function ask(event: FormEvent) {
    event.preventDefault();
    const text = question.trim();
    if (!text || !state?.enabled || busy) return;
    setBusy(true);
    setPending(text);
    setError("");
    try {
      const result = await askCompanionChat(token, engagement.id, text, chosen);
      setState(result);
      setQuestion("");
    } catch (err) { setError(String(err)); }
    finally { setPending(""); setBusy(false); }
  }

  async function updatePriorities(items: string[]) {
    if (!state || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await saveCompanionPriorities(token, engagement.id, items);
      setState(result);
      setPriority("");
    } catch (err) { setError(String(err)); }
    finally { setBusy(false); }
  }

  async function reset() {
    if (!state || busy || !window.confirm("Clear this engagement's saved chat history? Review priorities and CLI files will be retained.")) return;
    setBusy(true);
    setError("");
    try { setState(await clearCompanionChat(token, engagement.id)); }
    catch (err) { setError(String(err)); }
    finally { setBusy(false); }
  }

  return (
    <section className="companion__panel companion-chat" aria-label="Engagement assistant">
      <header className="companion-chat__header">
        <div><h2>Engagement assistant</h2><p className="companion__muted">Review existing findings, evidence and reports with local Ollama.</p></div>
        <button className="companion-chat__button" type="button" aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}>{expanded ? "Collapse" : "Expand"}</button>
      </header>
      {!expanded ? null : (
        <>
          {error && <p role="alert" className="companion__error">{error}</p>}
          {!state && !error ? <p>Loading chat…</p> : state && (
            <>
              <div className="companion-chat__mode">
                <span>{state.enabled ? `Local model: ${state.model}` : "Local model not configured"}</span>
                <button className="companion-chat__button" type="button" disabled={busy || !state.messages.length} onClick={() => void reset()}>
                  Clear chat
                </button>
              </div>
              {!state.enabled && <p role="status">See the orchestration README to enable the independently configured local chat model. Review priorities remain available.</p>}
              <div ref={thread} className="companion-chat__thread" aria-label="Conversation" aria-live="polite">
                {!state.messages.length && !pending && <p className="companion__muted">Ask about a finding, gaps in its evidence, or a draft report.</p>}
                {state.messages.map((message, index) => (
                  <article key={index} className={`companion-chat__message companion-chat__message--${message.role}`}>
                    <strong>{message.role === "user" ? "Tester" : "Assistant"}</strong>
                    <div className="companion-chat__content">{message.content}</div>
                    {message.model && <small className="companion__muted">{message.model}</small>}
                    {message.sources && message.sources.length > 0 && (
                      <small className="companion__muted">Context supplied: {message.sources.map((source) => source.name + (source.truncated ? " (excerpt limited)" : "")).join(", ")}</small>
                    )}
                    {message.truncated && <small className="companion__muted">Response reached a length limit.</small>}
                  </article>
                ))}
                {pending && <article className="companion-chat__message companion-chat__message--user"><strong>Tester</strong><div className="companion-chat__content">{pending}</div><small role="status">Waiting for local Ollama…</small></article>}
              </div>
              <form onSubmit={ask} className="companion-chat__form">
                <fieldset disabled={busy || !state.enabled}>
                  <legend>Include documents for this question</legend>
                  <div className="companion-chat__sources">
                    {engagement.documents.map((doc) => (
                      <label key={doc.name}><input type="checkbox" checked={chosen.includes(doc.name)}
                        onChange={() => toggleDocument(doc.name)} />{doc.label}</label>
                    ))}
                    {!engagement.documents.length && <span className="companion__muted">No supported documents yet.</span>}
                  </div>
                  <p className="companion__muted">Only selected document prefixes (12 KiB total), engagement metadata and recent chat history are sent to the configured model. Previous replies may contain earlier evidence. Content is not automatically redacted.</p>
                  <label htmlFor="companion-chat-question">Question</label>
                  <textarea id="companion-chat-question" rows={3} maxLength={4000} value={question}
                    onChange={(event) => setQuestion(event.target.value)} placeholder="Ask about a recorded finding or report…" />
                </fieldset>
                <button className="companion-chat__button companion-chat__send" type="submit" disabled={!state.enabled || busy || !question.trim()}>
                  {pending ? "Waiting…" : "Ask assistant"}
                </button>
              </form>
              <section className="companion-chat__priorities">
                <h3>Review priorities</h3>
                <p className="companion__muted">Tester-owned review items. They are not commands and are never sent to the CLI for execution.</p>
                {state.priorities.length ? (
                  <ul>{state.priorities.map((item, i) => (
                    <li key={i}><span>{item}</span><button className="companion-chat__button" type="button" disabled={busy}
                      aria-label={`Remove review priority ${i + 1}`}
                      onClick={() => void updatePriorities(state.priorities.filter((_, index) => index !== i))}>Remove</button></li>
                  ))}</ul>
                ) : <p className="companion__muted">No review priorities yet.</p>}
                <form className="companion-chat__priority-form" onSubmit={(event) => {
                  event.preventDefault();
                  if (priority.trim()) void updatePriorities([...state.priorities, priority.trim()]);
                }}>
                  <label htmlFor="companion-chat-priority">Add a review priority</label>
                  <input id="companion-chat-priority" type="text" maxLength={800} value={priority} disabled={busy}
                    onChange={(event) => setPriority(event.target.value)} placeholder="Evidence or reporting item to review…" />
                  <button className="companion-chat__button" type="submit" disabled={busy || !priority.trim() || state.priorities.length >= 25}>Add priority</button>
                </form>
              </section>
            </>
          )}
          {state === null && error && <button className="companion-chat__button" type="button" onClick={() => {
            setError("");
            getCompanionChat(token, engagement.id).then(setState).catch((err) => setError(String(err)));
          }}>Retry loading chat</button>}
        </>
      )}
    </section>
  );
}
