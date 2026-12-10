/* Write — paste an email, policy or report and see how hard it is to read:
   reading grade, hard sentences (yellow) and very hard ones (red), passive
   voice, adverbs and wordy phrases, each highlighted in place. "Make it
   clearer" rewrites it in plain words without changing the facts. */
import { Copy, Loader2, PenLine, Sparkles } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { apiAnalyzeWriting, apiRewrite, type WritingReport } from "../lib/api";

const SAMPLE = `It is important to note that the quarterly review was conducted by the finance team in order to identify a number of areas where costs could be reduced. Subsequent to the review, it was determined that the organization should utilize shared vendor contracts across all regional offices, which would facilitate approximately 12 percent savings. We really need everyone to commence planning immediately.`;

const KIND_STYLE: Record<string, { bg: string; label: string }> = {
  very_hard: { bg: "rgba(248,113,113,.28)", label: "Very hard to read" },
  hard: { bg: "rgba(251,191,36,.26)", label: "Hard to read" },
  passive: { bg: "rgba(96,165,250,.32)", label: "Passive voice" },
  adverb: { bg: "rgba(167,139,250,.32)", label: "Adverb" },
  phrase: { bg: "rgba(52,211,153,.30)", label: "Wordy phrase" },
};

type Span = { start: number; end: number; kind: string; tip: string };

function spans(r: WritingReport): Span[] {
  const out: Span[] = r.sentence_marks.filter((s) => s.level !== "ok")
    .map((s) => ({ start: s.start, end: s.end, kind: s.level, tip: `${KIND_STYLE[s.level].label} · grade ${s.grade}` }));
  return out;
}

function Highlighted({ text, report }: { text: string; report: WritingReport }) {
  // Sentence backgrounds underneath; word-level issues on top.
  const pieces = useMemo(() => {
    const marks = new Array<{ sent?: Span; word?: Span }>(text.length);
    for (const s of spans(report)) for (let i = s.start; i < Math.min(s.end, text.length); i++) marks[i] = { ...(marks[i] || {}), sent: s };
    for (const w of report.issues) {
      const sp = { start: w.start, end: w.end, kind: w.kind, tip: w.suggestion };
      for (let i = w.start; i < Math.min(w.end, text.length); i++) marks[i] = { ...(marks[i] || {}), word: sp };
    }
    const out: { text: string; sent?: Span; word?: Span }[] = [];
    for (let i = 0; i < text.length; i++) {
      const m = marks[i] || {};
      const last = out[out.length - 1];
      if (last && last.sent === m.sent && last.word === m.word) last.text += text[i];
      else out.push({ text: text[i], sent: m.sent, word: m.word });
    }
    return out;
  }, [text, report]);

  return (
    <div style={{ whiteSpace: "pre-wrap", lineHeight: 1.85, fontSize: 14 }} data-testid="write-highlighted">
      {pieces.map((p, k) => {
        const sentBg = p.sent ? KIND_STYLE[p.sent.kind].bg : undefined;
        if (p.word) {
          return (
            <mark key={k} title={p.word.tip}
                  style={{ background: KIND_STYLE[p.word.kind].bg, color: "inherit", borderRadius: 4, padding: "1px 0",
                           boxShadow: sentBg ? `0 0 0 100vmax ${sentBg} inset` : undefined }}>{p.text}</mark>
          );
        }
        return sentBg ? <span key={k} title={p.sent?.tip} style={{ background: sentBg, borderRadius: 3 }}>{p.text}</span> : <span key={k}>{p.text}</span>;
      })}
    </div>
  );
}

export default function WriteApp() {
  const [text, setText] = useState("");
  const [report, setReport] = useState<WritingReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [rewritten, setRewritten] = useState<{ text: string; engine: string; report: WritingReport } | null>(null);
  const [err, setErr] = useState("");
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | null>(null);

  // Re-analyse shortly after typing stops.
  useEffect(() => {
    if (timer.current) window.clearTimeout(timer.current);
    if (!text.trim()) { setReport(null); return; }
    timer.current = window.setTimeout(() => {
      apiAnalyzeWriting(text).then((r) => { setReport(r); setErr(""); })
        .catch((e) => setErr(e instanceof Error ? e.message : "Couldn't analyse."));
    }, 450);
  }, [text]);

  async function clearer() {
    setBusy(true); setErr("");
    try {
      const r = await apiRewrite(text.slice(0, 6000));
      setRewritten({ text: r.text, engine: r.engine, report: r.analysis });
    } catch (e) { setErr(e instanceof Error ? e.message : "Couldn't rewrite."); }
    finally { setBusy(false); }
  }

  const gradeColor = !report ? "var(--text-dim)" : report.label === "Good" ? "var(--good)" : report.label === "OK" ? "var(--warn)" : "var(--bad)";

  return (
    <div className="app-pane">
      <div className="app-toolbar" style={{ gap: 8 }}>
        <span className="pill info"><PenLine size={11} /> Write</span>
        <button className="btn sm" onClick={() => setText(SAMPLE)}>Try an example</button>
        <button className="btn primary sm" onClick={clearer} disabled={busy || !text.trim()} data-testid="make-clearer">
          {busy ? <Loader2 size={13} className="spin" /> : <Sparkles size={13} />} Make it clearer
        </button>
      </div>
      <div className="app-content" style={{ display: "grid", gridTemplateColumns: "1fr minmax(210px, 250px)", gap: 12, minHeight: 0 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 10, minHeight: 0 }}>
          {err && <div className="form-error" role="alert">{err}</div>}
          <textarea value={text} onChange={(e) => { setText(e.target.value); setRewritten(null); }}
                    placeholder="Paste an email, a policy or a report…" aria-label="Text to check"
                    style={{ minHeight: 150, resize: "vertical", background: "transparent", border: "1px solid var(--hairline)",
                             borderRadius: 12, padding: 12, color: "inherit", font: "inherit", fontSize: 13.5, lineHeight: 1.6 }} />
          {report && text.trim() && (
            <div className="card" style={{ overflow: "auto" }}>
              <Highlighted text={text} report={report} />
            </div>
          )}
          {rewritten && (
            <div className="card" style={{ borderColor: "var(--accent)" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
                <b style={{ fontSize: 12.5 }}>Clearer version</b>
                <span className="pill dim">grade {rewritten.report.grade} · {rewritten.report.label}</span>
                <span className="faint" style={{ fontSize: 10.5 }}>{rewritten.engine === "ai" ? "rewritten by AI" : "plain-word substitutions"}</span>
                <button className="btn sm" style={{ marginLeft: "auto" }}
                        onClick={() => navigator.clipboard?.writeText(rewritten.text).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); })}>
                  <Copy size={12} /> {copied ? "Copied" : "Copy"}
                </button>
                <button className="btn sm" onClick={() => { setText(rewritten.text); setRewritten(null); }}>Use this</button>
              </div>
              <p style={{ whiteSpace: "pre-wrap", fontSize: 13.5, lineHeight: 1.7, margin: 0 }}>{rewritten.text}</p>
            </div>
          )}
        </div>

        <aside className="card" style={{ display: "flex", flexDirection: "column", gap: 10, alignSelf: "start" }} aria-label="Readability">
          <div style={{ textAlign: "center" }}>
            <div className="faint" style={{ fontSize: 11 }}>Reading grade</div>
            <div className="h-display" style={{ fontSize: 40, color: gradeColor, lineHeight: 1.1 }} data-testid="grade">
              {report ? Math.max(0, Math.round(report.grade)) : "–"}
            </div>
            <div style={{ fontSize: 12.5, color: gradeColor, fontWeight: 600 }}>{report ? report.label : "Paste some text"}</div>
            <div className="faint" style={{ fontSize: 10.5, marginTop: 4 }}>Aim for 9 or lower for most business writing.</div>
          </div>
          {report && (
            <>
              <div className="faint" style={{ fontSize: 11.5 }}>
                {report.words} words · {report.sentences} sentences · ~{Math.max(1, Math.round(report.reading_time_s / 60))} min read
              </div>
              {([
                ["very_hard", report.counts.very_hard, "of", report.sentences, "sentences are very hard to read"],
                ["hard", report.counts.hard, "of", report.sentences, "sentences are hard to read"],
                ["passive", report.counts.passive, "", 0, "uses of passive voice"],
                ["adverb", report.counts.adverb, "", 0, "adverbs"],
                ["phrase", report.counts.phrase, "", 0, "phrases with simpler alternatives"],
              ] as const).map(([k, n, of, tot, label]) => (
                <div key={k} style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 12, padding: "6px 8px",
                                     borderRadius: 8, background: KIND_STYLE[k].bg }}>
                  <b style={{ minWidth: 18 }}>{n}</b>
                  <span>{of ? `of ${tot} ` : ""}{label}</span>
                </div>
              ))}
            </>
          )}
        </aside>
      </div>
    </div>
  );
}
