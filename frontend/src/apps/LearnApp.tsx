/* Learn — turn any document in the knowledge base into a quiz or a deck of
   flashcards, for onboarding and training. Every question comes from the
   document itself; scores are kept so people can see their progress. */
import { Check, GraduationCap, Layers, Loader2, RotateCcw, Trophy, X } from "lucide-react";
import { useEffect, useState } from "react";
import {
  apiAttempts, apiDocuments, apiMakeCards, apiMakeQuiz, apiRecordAttempt,
  type Attempt, type Cards, type Quiz,
} from "../lib/api";
import type { Doc } from "../types";

type Mode = { kind: "pick" } | { kind: "quiz"; quiz: Quiz } | { kind: "cards"; deck: Cards };

export default function LearnApp() {
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [docId, setDocId] = useState("");
  const [mode, setMode] = useState<Mode>({ kind: "pick" });
  const [busy, setBusy] = useState<"" | "quiz" | "cards">("");
  const [err, setErr] = useState("");
  const [history, setHistory] = useState<Attempt[]>([]);

  const [pending, setPending] = useState(0);

  // Documents index in the background, so a fresh workspace can open this app
  // before any are ready. Poll until they are (for up to two minutes).
  useEffect(() => {
    let stop = false;
    let tries = 0;
    const load = () => apiDocuments().then((d) => {
      if (stop) return;
      const ready = d.filter((x) => x.status === "indexed");
      const waiting = d.filter((x) => x.status === "queued" || x.status === "processing").length;
      setDocs(ready);
      setPending(waiting);
      setDocId((cur) => cur || ready[0]?.id || "");
      if (waiting && tries++ < 24) window.setTimeout(load, 5000);
    }).catch(() => { if (!stop) setDocs([]); });
    void load();
    apiAttempts().then(setHistory).catch(() => {});
    return () => { stop = true; };
  }, []);

  async function start(kind: "quiz" | "cards") {
    if (!docId) return;
    setBusy(kind); setErr("");
    try {
      if (kind === "quiz") setMode({ kind: "quiz", quiz: await apiMakeQuiz(docId, 5) });
      else setMode({ kind: "cards", deck: await apiMakeCards(docId, 8) });
    } catch (e) { setErr(e instanceof Error ? e.message : "Couldn't build that from this document."); }
    finally { setBusy(""); }
  }

  async function finished(kind: "quiz" | "flashcards", score: number, total: number) {
    try {
      await apiRecordAttempt({ document_id: docId, kind, score, total });
      setHistory(await apiAttempts());
    } catch { /* progress is a nicety */ }
  }

  return (
    <div className="app-pane">
      <div className="app-toolbar" style={{ gap: 8 }}>
        <span className="pill info"><GraduationCap size={11} /> Learn</span>
        {mode.kind !== "pick" && (
          <button className="btn sm" onClick={() => setMode({ kind: "pick" })}><RotateCcw size={12} /> Choose another</button>
        )}
      </div>
      <div className="app-content" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        {err && <div className="form-error" role="alert">{err}</div>}

        {mode.kind === "pick" && (
          <section className="card">
            <h3 className="h-display" style={{ fontSize: 15, margin: "0 0 6px" }}>Learn from your company's documents</h3>
            <p className="muted" style={{ fontSize: 12.5, margin: "0 0 14px" }}>
              Pick a document — a policy, a runbook, a product manual — and K-OS turns it into a short quiz
              or a deck of flashcards. Every answer comes from that document.
            </p>
            {docs === null ? <p className="faint"><Loader2 size={13} className="spin" /> Loading documents…</p>
              : docs.length === 0 ? (
                <p className="faint" style={{ fontSize: 12.5 }}>
                  {pending
                    ? <><Loader2 size={12} className="spin" /> {pending} document(s) are still being processed — this updates by itself.</>
                    : "No indexed documents yet — upload one in Knowledge first."}
                </p>
              )
              : (
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                  <select className="plain" value={docId} onChange={(e) => setDocId(e.target.value)} aria-label="Document"
                          style={{ flex: 1, minWidth: 220 }}>
                    {docs.map((d) => <option key={d.id} value={d.id}>{d.title}</option>)}
                  </select>
                  <button className="btn primary sm" onClick={() => start("quiz")} disabled={!!busy} data-testid="make-quiz">
                    {busy === "quiz" ? <Loader2 size={13} className="spin" /> : <Trophy size={13} />} Quiz me
                  </button>
                  <button className="btn sm" onClick={() => start("cards")} disabled={!!busy} data-testid="make-cards">
                    {busy === "cards" ? <Loader2 size={13} className="spin" /> : <Layers size={13} />} Flashcards
                  </button>
                </div>
              )}
          </section>
        )}

        {mode.kind === "quiz" && <QuizRunner quiz={mode.quiz} onDone={(s, t) => void finished("quiz", s, t)} />}
        {mode.kind === "cards" && <CardRunner deck={mode.deck} onDone={(s, t) => void finished("flashcards", s, t)} />}

        {history.length > 0 && (
          <section className="card">
            <h3 className="h-display" style={{ fontSize: 13.5, margin: "0 0 10px" }}>Your progress</h3>
            <div style={{ display: "grid", gap: 6 }}>
              {history.slice(0, 8).map((a) => {
                const pct = Math.round((a.score / a.total) * 100);
                return (
                  <div key={a.id} style={{ display: "flex", gap: 10, alignItems: "center", fontSize: 12 }}>
                    <span className={`pill ${pct >= 80 ? "good" : pct >= 50 ? "warn" : "bad"}`} style={{ minWidth: 52, justifyContent: "center" }}>{pct}%</span>
                    <span style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{a.document_title}</span>
                    <span className="faint">{a.kind} · {a.score}/{a.total} · {new Date(a.created_at).toLocaleDateString()}</span>
                  </div>
                );
              })}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}

function QuizRunner({ quiz, onDone }: { quiz: Quiz; onDone: (score: number, total: number) => void }) {
  const [i, setI] = useState(0);
  const [chosen, setChosen] = useState<number | null>(null);
  const [score, setScore] = useState(0);
  const [done, setDone] = useState(false);
  const q = quiz.questions[i];
  const total = quiz.questions.length;

  function choose(k: number) {
    if (chosen !== null) return;
    setChosen(k);
    if (k === q.answer_index) setScore((s) => s + 1);
  }
  function next() {
    if (i + 1 < total) { setI(i + 1); setChosen(null); return; }
    setDone(true);
    onDone(score, total);
  }

  if (done) {
    const pct = Math.round((score / total) * 100);
    return (
      <section className="card" style={{ textAlign: "center", padding: 28 }} data-testid="quiz-result">
        <Trophy size={34} style={{ color: pct >= 80 ? "var(--good)" : "var(--warn)" }} />
        <h3 className="h-display" style={{ fontSize: 22, margin: "8px 0 4px" }}>{score} / {total}</h3>
        <p className="muted" style={{ fontSize: 13 }}>
          {pct === 100 ? "Perfect — you know this document." : pct >= 60 ? "Nice work. Review the ones you missed." : "Worth another read of the document."}
        </p>
      </section>
    );
  }
  return (
    <section className="card" data-testid="quiz">
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5 }} className="faint">
        <span>{quiz.title}</span><span>Question {i + 1} of {total} · score {score}</span>
      </div>
      <div style={{ height: 4, borderRadius: 4, background: "var(--hairline)", margin: "8px 0 14px" }}>
        <div style={{ height: 4, borderRadius: 4, width: `${(i / total) * 100}%`, background: "var(--accent)", transition: "width .3s" }} />
      </div>
      <p style={{ fontSize: 14.5, lineHeight: 1.55, margin: "0 0 14px" }}>{q.question}</p>
      <div style={{ display: "grid", gap: 8 }}>
        {q.options.map((o, k) => {
          const right = chosen !== null && k === q.answer_index;
          const wrong = chosen === k && k !== q.answer_index;
          return (
            <button key={k} onClick={() => choose(k)} disabled={chosen !== null} className="card hover"
                    style={{ textAlign: "left", padding: "10px 12px", cursor: chosen === null ? "pointer" : "default",
                             borderColor: right ? "var(--good)" : wrong ? "var(--bad)" : undefined,
                             display: "flex", gap: 8, alignItems: "center", fontSize: 13 }}>
              <span className="pill dim" style={{ minWidth: 22, justifyContent: "center" }}>{"ABCD"[k]}</span>
              <span style={{ flex: 1 }}>{o}</span>
              {right && <Check size={15} style={{ color: "var(--good)" }} />}
              {wrong && <X size={15} style={{ color: "var(--bad)" }} />}
            </button>
          );
        })}
      </div>
      {chosen !== null && (
        <div style={{ marginTop: 12, display: "flex", gap: 10, alignItems: "flex-start" }}>
          <p className="muted" style={{ fontSize: 12, flex: 1, margin: 0 }}>
            <b>{chosen === q.answer_index ? "Correct." : `Answer: ${q.options[q.answer_index]}.`}</b> {q.explanation}
          </p>
          <button className="btn primary sm" onClick={next} autoFocus>{i + 1 < total ? "Next" : "See score"}</button>
        </div>
      )}
      {quiz.engine === "rules" && <p className="faint" style={{ fontSize: 10.5, margin: "12px 0 0" }}>Built from the document's own sentences (no AI model needed).</p>}
    </section>
  );
}

function CardRunner({ deck, onDone }: { deck: Cards; onDone: (score: number, total: number) => void }) {
  const [i, setI] = useState(0);
  const [flipped, setFlipped] = useState(false);
  const [known, setKnown] = useState(0);
  const [done, setDone] = useState(false);
  const total = deck.cards.length;
  const c = deck.cards[i];

  function mark(knewIt: boolean) {
    const k = known + (knewIt ? 1 : 0);
    setKnown(k);
    if (i + 1 < total) { setI(i + 1); setFlipped(false); return; }
    setDone(true);
    onDone(k, total);
  }

  if (done) {
    return (
      <section className="card" style={{ textAlign: "center", padding: 28 }}>
        <Layers size={32} style={{ color: "var(--accent)" }} />
        <h3 className="h-display" style={{ fontSize: 20, margin: "8px 0 4px" }}>You knew {known} of {total}</h3>
        <p className="muted" style={{ fontSize: 13 }}>Run the deck again tomorrow — spaced repetition is how it sticks.</p>
      </section>
    );
  }
  return (
    <section className="card" data-testid="flashcards">
      <div className="faint" style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5 }}>
        <span>{deck.title}</span><span>Card {i + 1} of {total}</span>
      </div>
      <button onClick={() => setFlipped((f) => !f)} aria-label={flipped ? "Show question" : "Show answer"}
              className="card hover"
              style={{ width: "100%", minHeight: 170, margin: "12px 0", display: "grid", placeItems: "center", padding: 22,
                       cursor: "pointer", fontSize: flipped ? 13.5 : 16, lineHeight: 1.6, textAlign: "center",
                       background: flipped ? "var(--accent-soft)" : undefined }}>
        {flipped ? c.back : c.front}
        <span className="faint" style={{ fontSize: 10.5, display: "block", marginTop: 10 }}>{flipped ? "answer" : "tap to reveal"}</span>
      </button>
      {flipped && (
        <div style={{ display: "flex", gap: 8, justifyContent: "center" }}>
          <button className="btn sm" onClick={() => mark(false)}><X size={12} /> Still learning</button>
          <button className="btn primary sm" onClick={() => mark(true)}><Check size={12} /> I knew it</button>
        </div>
      )}
    </section>
  );
}
