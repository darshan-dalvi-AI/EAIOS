/* Notes — private notes and saved web links. Private by default (not even
   admins or the AI can read them); "Share to knowledge base" puts a copy where
   search and chat can cite it, and unsharing takes it back out. */
import { BookOpenCheck, Link2, Loader2, Lock, NotebookPen, Pin, PinOff, Plus, Search, Share2, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { apiNoteClip, apiNoteCreate, apiNoteDelete, apiNotePatch, apiNotes, type NoteRow } from "../lib/api";

function hostOf(url: string): string {
  try { return new URL(url).hostname; } catch { return "link"; }
}

function ago(iso: string): string {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export default function NotesApp() {
  const [notes, setNotes] = useState<NoteRow[] | null>(null);
  const [q, setQ] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  const [draft, setDraft] = useState<{ title: string; body: string }>({ title: "", body: "" });
  const [saving, setSaving] = useState<"idle" | "saving" | "saved">("idle");
  const [url, setUrl] = useState("");
  const [clipping, setClipping] = useState(false);
  const [err, setErr] = useState("");
  const timer = useRef<number | null>(null);

  const load = (query = q) => apiNotes(query).then((rows) => {
    setNotes(rows);
    if (!sel && rows[0]) pick(rows[0]);
  }).catch((e) => { setNotes([]); setErr(e instanceof Error ? e.message : "Couldn't load notes."); });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { void load(""); }, []);
  useEffect(() => {
    const t = window.setTimeout(() => void load(q), 250);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);

  const current = useMemo(() => notes?.find((n) => n.id === sel) ?? null, [notes, sel]);

  function pick(n: NoteRow) {
    flush();
    setSel(n.id);
    setDraft({ title: n.title, body: n.body });
    setSaving("idle");
  }

  /* Autosave: a short pause after typing saves the note. */
  function edit(patch: Partial<typeof draft>) {
    const next = { ...draft, ...patch };
    setDraft(next);
    setSaving("saving");
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void save(next), 700);
  }
  async function save(d = draft) {
    if (!sel) return;
    timer.current = null;
    try {
      const updated = await apiNotePatch(sel, { title: d.title, body: d.body });
      setNotes((list) => list?.map((n) => (n.id === updated.id ? updated : n)) ?? list);
      setSaving("saved");
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Couldn't save.");
      setSaving("idle");
    }
  }
  function flush() {
    if (timer.current) { window.clearTimeout(timer.current); void save(); }
  }

  async function create() {
    flush();
    setErr("");
    try {
      const n = await apiNoteCreate({ title: "Untitled", body: "" });
      setNotes((list) => [n, ...(list ?? [])]);
      pick(n);
    } catch (e) { setErr(e instanceof Error ? e.message : "Couldn't create a note."); }
  }
  async function clip(e: React.FormEvent) {
    e.preventDefault();
    if (!url.trim()) return;
    setClipping(true); setErr("");
    try {
      const n = await apiNoteClip(url.trim());
      setNotes((list) => [n, ...(list ?? [])]);
      pick(n);
      setUrl("");
    } catch (e2) { setErr(e2 instanceof Error ? e2.message : "Couldn't save that link."); }
    finally { setClipping(false); }
  }
  async function toggle(field: "pinned" | "shared") {
    if (!current) return;
    flush();
    try {
      const updated = await apiNotePatch(current.id, { [field]: !current[field] });
      setNotes((list) => {
        const next = list?.map((n) => (n.id === updated.id ? updated : n)) ?? [];
        return field === "pinned" ? [...next].sort((a, b) => Number(b.pinned) - Number(a.pinned)) : next;
      });
    } catch (e) { setErr(e instanceof Error ? e.message : "Couldn't update."); }
  }
  async function remove() {
    if (!current || !window.confirm(`Delete “${current.title}”?${current.shared ? " Its copy in the knowledge base is removed too." : ""}`)) return;
    await apiNoteDelete(current.id).catch(() => {});
    const rest = notes?.filter((n) => n.id !== current.id) ?? [];
    setNotes(rest);
    setSel(null);
    if (rest[0]) pick(rest[0]); else setDraft({ title: "", body: "" });
  }

  return (
    <div className="app-pane">
      <div className="app-toolbar" style={{ gap: 8 }}>
        <span className="pill info"><NotebookPen size={11} /> {notes?.length ?? 0} notes</span>
        <div className="field" style={{ flex: 1, minWidth: 140 }}>
          <Search size={13} className="faint" aria-hidden />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search notes…" aria-label="Search notes" />
        </div>
        <form onSubmit={clip} style={{ display: "flex", gap: 6, flex: 1.3, minWidth: 220 }}>
          <div className="field" style={{ flex: 1 }}>
            <Link2 size={13} className="faint" aria-hidden />
            <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="Save a web page… https://" aria-label="Web page to save" />
          </div>
          <button className="btn sm" disabled={clipping || !url.trim()}>
            {clipping ? <Loader2 size={13} className="spin" /> : <Link2 size={13} />} Save link
          </button>
        </form>
        <button className="btn primary sm" onClick={create} data-testid="new-note"><Plus size={13} /> New note</button>
      </div>
      {err && <div className="form-error" role="alert" style={{ margin: "0 14px" }}>{err}</div>}

      <div className="app-content" style={{ display: "grid", gridTemplateColumns: "minmax(200px, 280px) 1fr", gap: 12, minHeight: 0 }}>
        <div className="card" style={{ padding: 6, overflow: "auto" }} role="listbox" aria-label="Notes">
          {notes === null && <p className="faint" style={{ padding: 12 }}><Loader2 size={13} className="spin" /> Loading…</p>}
          {notes?.length === 0 && (
            <div className="faint" style={{ padding: 16, fontSize: 12, lineHeight: 1.6 }}>
              No notes yet. Write one, or paste a link above to save a web page for later.
            </div>
          )}
          {notes?.map((n) => (
            <button key={n.id} role="option" aria-selected={n.id === sel} onClick={() => pick(n)}
                    className={`note-item ${n.id === sel ? "sel" : ""}`}
                    style={{ display: "block", width: "100%", textAlign: "left", padding: "9px 10px", borderRadius: 10,
                             border: 0, background: n.id === sel ? "var(--accent-soft)" : "transparent", color: "inherit", cursor: "pointer" }}>
              <div style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 12.5, fontWeight: 600 }}>
                {n.pinned && <Pin size={11} style={{ color: "var(--accent)" }} aria-label="Pinned" />}
                <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", flex: 1 }}>{n.title || "Untitled"}</span>
                {n.shared ? <Share2 size={11} className="faint" aria-label="In knowledge base" /> : <Lock size={11} className="faint" aria-label="Private" />}
              </div>
              <div className="faint" style={{ fontSize: 11, marginTop: 3, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {n.source_url ? hostOf(n.source_url) + " · " : ""}{n.body.slice(0, 80) || "Empty note"}
              </div>
              <div className="faint" style={{ fontSize: 10, marginTop: 2 }}>{ago(n.updated_at)}</div>
            </button>
          ))}
        </div>

        {current ? (
          <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10, minHeight: 0 }}>
            <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              <input value={draft.title} onChange={(e) => edit({ title: e.target.value })} aria-label="Note title"
                     className="h-display" placeholder="Title"
                     style={{ flex: 1, fontSize: 18, background: "transparent", border: 0, outline: "none", color: "inherit", minWidth: 160 }} />
              <span className="faint" style={{ fontSize: 11 }} aria-live="polite">
                {saving === "saving" ? "Saving…" : saving === "saved" ? "Saved" : ""}
              </span>
              <button className="btn sm" onClick={() => toggle("pinned")} title={current.pinned ? "Unpin" : "Pin to top"}>
                {current.pinned ? <PinOff size={12} /> : <Pin size={12} />} {current.pinned ? "Unpin" : "Pin"}
              </button>
              <button className={`btn sm ${current.shared ? "primary" : ""}`} onClick={() => toggle("shared")} data-testid="share-note"
                      title={current.shared ? "Remove from the knowledge base (back to private)" : "Add to the knowledge base so search and AI Chat can use it"}>
                {current.shared ? <><BookOpenCheck size={12} /> In knowledge base</> : <><Share2 size={12} /> Share to knowledge base</>}
              </button>
              <button className="btn sm danger" onClick={remove} aria-label="Delete note"><Trash2 size={12} /></button>
            </div>
            {current.source_url && (
              <a href={current.source_url} target="_blank" rel="noopener noreferrer" className="faint" style={{ fontSize: 11.5 }}>
                <Link2 size={11} /> {current.source_url}
              </a>
            )}
            <p className="faint" style={{ fontSize: 11, margin: 0 }}>
              {current.shared
                ? "Shared: everyone in this workspace can find this through search and AI Chat."
                : "Private: only you can see this note — not admins, not the AI."}
            </p>
            <textarea value={draft.body} onChange={(e) => edit({ body: e.target.value })} aria-label="Note text"
                      placeholder="Write anything… meeting thoughts, a checklist, a draft."
                      style={{ flex: 1, minHeight: 240, resize: "none", background: "transparent", border: "1px solid var(--hairline)",
                               borderRadius: 12, padding: 12, color: "inherit", font: "inherit", fontSize: 13.5, lineHeight: 1.6 }} />
          </div>
        ) : (
          <div className="card" style={{ display: "grid", placeItems: "center", textAlign: "center" }}>
            <div className="faint" style={{ fontSize: 12.5, lineHeight: 1.7 }}>
              <NotebookPen size={28} style={{ opacity: 0.6 }} /><br />
              Pick a note, or create one.
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
