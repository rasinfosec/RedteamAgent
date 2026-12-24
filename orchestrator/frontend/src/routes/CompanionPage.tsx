import { useEffect, useState } from "react";
import {
  getCompanionAccount, getCompanionDocument, getCompanionNotes,
  listCompanionEngagements, saveCompanionNotes,
  type CompanionDocument, type CompanionEngagement, type CompanionList,
} from "../lib/api";
import "./CompanionPage.css";
import { CompanionChat } from "./CompanionChat";

const REFRESH_MS = 5000;
function formatTime(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Unknown" : date.toLocaleString();
}

function downloadText(name: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], { type: "text/plain;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function EngagementDetail({ token, engagement, onDirtyChange }: { token: string; engagement: CompanionEngagement; onDirtyChange: (dirty: boolean) => void }) {
  const [selectedDoc, setSelectedDoc] = useState(engagement.documents[0]?.name ?? "");
  const [preview, setPreview] = useState<CompanionDocument | null>(null);
  const [docError, setDocError] = useState("");
  const [notes, setNotes] = useState("");
  const [savedNotes, setSavedNotes] = useState("");
  const [notesReady, setNotesReady] = useState(false);
  const [notesError, setNotesError] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState("");

  useEffect(() => {
    onDirtyChange(notes !== savedNotes);
    return () => onDirtyChange(false);
  }, [notes, savedNotes, onDirtyChange]);

  // Clear stale previews if a document disappears or the selection changes.
  useEffect(() => {
    if (!engagement.documents.some((doc) => doc.name === selectedDoc)) {
      setSelectedDoc(engagement.documents[0]?.name ?? "");
    }
  }, [engagement.documents, selectedDoc]);

  useEffect(() => {
    let cancelled = false;
    let inFlight = false;
    setPreview(null);
    setDocError("");
    if (!selectedDoc) return;
    async function refresh() {
      if (inFlight || cancelled) return;
      inFlight = true;
      try {
        const doc = await getCompanionDocument(token, engagement.id, selectedDoc);
        if (!cancelled) { setPreview(doc); setDocError(""); }
      } catch (error) {
        if (!cancelled) { setPreview(null); setDocError(String(error)); }
      } finally { inFlight = false; }
    }
    void refresh();
    const interval = window.setInterval(() => void refresh(), REFRESH_MS);
    return () => { cancelled = true; window.clearInterval(interval); };
  }, [token, engagement.id, selectedDoc]);

  useEffect(() => {
    let cancelled = false;
    setNotesReady(false);
    setNotes("");
    setSavedNotes("");
    setNotesError("");
    setSaveMessage("");
    getCompanionNotes(token, engagement.id).then(({ content }) => {
      if (!cancelled) { setNotes(content); setSavedNotes(content); setNotesReady(true); }
    }).catch((error) => {
      if (!cancelled) setNotesError(String(error));
    });
    return () => { cancelled = true; };
  }, [token, engagement.id]);

  async function save() {
    setSaving(true);
    setNotesError("");
    setSaveMessage("");
    try {
      const result = await saveCompanionNotes(token, engagement.id, notes);
      setSavedNotes(result.content);
      setSaveMessage("Notes saved in the web application.");
    } catch (error) { setNotesError(String(error)); }
    finally { setSaving(false); }
  }

  return (
    <div className="companion__detail">
      <section className="companion__panel">
        <h2>{engagement.target}</h2>
        <dl className="companion__facts">
          <div><dt>Status</dt><dd>{engagement.status}</dd></div>
          <div><dt>Current phase</dt><dd>{engagement.current_phase}</dd></div>
          <div><dt>Testing started</dt><dd>{engagement.testing_started === null ? "Not recorded" : engagement.testing_started ? "Yes" : "No"}</dd></div>
          <div><dt>Last file update</dt><dd>{formatTime(engagement.updated_at)}</dd></div>
        </dl>
        <p className="companion__muted">
          Completed phases: {engagement.phases_completed.join(", ") || "None recorded"}
          {engagement.active ? " · CLI selected engagement" : ""}
        </p>
      </section>
      <CompanionChat token={token} engagement={engagement} />
      <section className="companion__panel">
        <h2>Documents</h2>
        <p className="companion__muted">Previews may contain confidential material. Contents are shown as plain text, not executed or rendered as HTML.</p>
        {engagement.documents.length ? (
          <div className="companion__toolbar">
            <label>Document
              <select value={selectedDoc} onChange={(e) => setSelectedDoc(e.target.value)}>
                {engagement.documents.map((doc) => <option key={doc.name} value={doc.name}>{doc.label}</option>)}
              </select>
            </label>
            <button type="button" disabled={!preview || preview.truncated || preview.name !== selectedDoc}
              onClick={() => { if (preview && preview.name === selectedDoc) downloadText(preview.name, preview.content); }}>
              Download document
            </button>
          </div>
        ) : <p>No supported documents yet.</p>}
        {docError && <p role="alert" className="companion__error">{docError}</p>}
        {preview && preview.name === selectedDoc ? (
          <>
            {preview.truncated && <p role="status">Preview limited to 512 KiB. Open the complete document in your CLI workspace.</p>}
            <pre className="companion__preview">{preview.content || "(Empty document)"}</pre>
          </>
        ) : selectedDoc && !docError ? <p>Loading document…</p> : null}
      </section>
      <section className="companion__panel">
        <h2>Tester notes</h2>
        <label className="companion__muted" htmlFor="companion-notes">Notes are saved only in the web application, not in CLI engagement files.</label>
        <textarea id="companion-notes" rows={7} maxLength={20000} value={notes}
          disabled={!notesReady || saving} onChange={(e) => { setNotes(e.target.value); setSaveMessage(""); }} />
        <div className="companion__toolbar">
          <button type="button" disabled={!notesReady || saving || notes === savedNotes} onClick={() => void save()}>
            {saving ? "Saving…" : "Save notes"}
          </button>
          <button type="button" disabled={!notesReady || !savedNotes}
            onClick={() => downloadText("tester-notes.txt", savedNotes)}>Download saved notes</button>
          {notes !== savedNotes && <span className="companion__muted">Unsaved changes</span>}
          {saveMessage && <span role="status">{saveMessage}</span>}
        </div>
        {notesError && <p role="alert" className="companion__error">{notesError}</p>}
      </section>
    </div>
  );
}

export function CompanionPage({ token }: { token: string }) {
  const [records, setRecords] = useState<CompanionList | null>(null);
  const [error, setError] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [accountId, setAccountId] = useState<number | null>(null);
  const [notesDirty, setNotesDirty] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getCompanionAccount(token).then((account) => {
      if (!cancelled) setAccountId(account.id);
    }).catch(() => { if (!cancelled) setAccountId(null); });
    return () => { cancelled = true; };
  }, [token]);

  useEffect(() => {
    let cancelled = false;
    let inFlight = false;
    async function refresh() {
      if (inFlight || cancelled) return;
      inFlight = true;
      try {
        const next = await listCompanionEngagements(token);
        if (!cancelled) {
          setRecords(next);
          setError("");
          setSelectedId((id) => next.engagements.some((e) => e.id === id)
            ? id : next.engagements.find((e) => e.active)?.id ?? next.engagements[0]?.id ?? "");
        }
      } catch (err) {
        // Fail closed on authorization, unavailable root or deleted data.
        if (!cancelled) { setRecords(null); setError(String(err)); }
      } finally { inFlight = false; }
    }
    void refresh();
    const interval = window.setInterval(() => void refresh(), REFRESH_MS);
    return () => { cancelled = true; window.clearInterval(interval); };
  }, [token]);

  const selected = records?.engagements.find((e) => e.id === selectedId);
  return (
    <div className="companion">
      <header className="companion__header">
        <div><h1>CLI engagements</h1><p>Monitor OpenCode engagements without changing their files.</p></div>
        <span className="companion__mode">CLI companion · refreshes every 5s</span>
      </header>
      {error ? (
        <section className="companion__panel" role="alert">
          <h2>CLI companion unavailable</h2>
          <p>{error}</p>
          {accountId !== null && <p>Your web account ID: <strong>{accountId}</strong></p>}
          <p>See the CLI companion section of the orchestrator README for local setup.</p>
        </section>
      ) : !records ? <p>Loading engagements…</p> : (
        <>
          {records.limited && <p role="status">Showing a limited selection of engagements.</p>}
          {records.engagements.length === 0 ? <section className="companion__panel"><h2>No engagements found</h2><p>Engagements initialized in the configured CLI directory will appear here.</p></section> : (
            <div className="companion__layout">
              <nav className="companion__list" aria-label="CLI engagements">
                {records.engagements.map((entry) => (
                  <button type="button" key={entry.id} aria-current={entry.id === selectedId ? "true" : undefined}
                    onClick={() => {
                      if (entry.id !== selectedId && (!notesDirty || window.confirm("Switch engagement? Unsaved tester notes will be discarded."))) setSelectedId(entry.id);
                    }}>
                    <strong>{entry.target}</strong>
                    <span>{entry.status} · {entry.current_phase}{entry.active ? " · selected in CLI" : ""}</span>
                    <small>{entry.id}</small>
                  </button>
                ))}
              </nav>
              {selected && <EngagementDetail key={selected.id} token={token} engagement={selected} onDirtyChange={setNotesDirty} />}
            </div>
          )}
        </>
      )}
    </div>
  );
}
