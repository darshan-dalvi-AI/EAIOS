import { Bell, Brain, Cpu, Database, Download, Gem, KeyRound, Mic, Palette, PlayCircle, Rocket, ServerCog, ShieldCheck, Info, Swords, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import {
  apiBackupNow, apiChangePassword, apiCompare, apiDigestPreview, apiDownloadBackup, apiListBackups, apiPrefs, apiSetPrefs,
  apiTestEmail, type BackupItem, type Prefs, apiDeleteMyData, apiExportMyData, apiForgetMemory, apiHealth, apiModelConfig, apiMyMemories,
  apiSetModel, type CompareResult, type HealthInfo, type MemoryItem, type ModelConfig,
} from "../lib/api";
import { PlanPanel } from "../os/UpgradeDialog";
import { useOS } from "../store";

// Curated OpenRouter model catalog — one key, every major family.
const OPENROUTER = "https://openrouter.ai/api/v1";
/* Every id here was seen answering on the production key (Dec 2026), except
   Claude Sonnet 5, which is listed by the provider. The ":free" Llama entry
   is gone: free variants were withdrawn from this account and, while it was
   the default, every answer silently came from the extractive fallback. A
   choice that later disappears is no longer an outage — the server walks its
   fallback chain — but the menu should still only offer what works. */
const MODEL_CATALOG: { label: string; family: string; model: string }[] = [
  { label: "Llama 3.3 70B", family: "Llama", model: "meta-llama/llama-3.3-70b-instruct" },
  { label: "GPT-4o mini", family: "GPT", model: "openai/gpt-4o-mini" },
  { label: "GPT-4.1 mini", family: "GPT", model: "openai/gpt-4.1-mini" },
  { label: "DeepSeek Chat", family: "DeepSeek", model: "deepseek/deepseek-chat" },
  { label: "Qwen 2.5 72B", family: "Qwen", model: "qwen/qwen-2.5-72b-instruct" },
  { label: "Claude Sonnet 5", family: "Claude", model: "anthropic/claude-sonnet-5" },
];

const ACCENTS = [
  { name: "Aurora Cyan", accent: "#22d3ee", accent2: "#8b5cf6" },
  { name: "Violet Storm", accent: "#a78bfa", accent2: "#22d3ee" },
  { name: "Emerald Grid", accent: "#34d399", accent2: "#22d3ee" },
  { name: "Solar Amber", accent: "#fbbf24", accent2: "#f87171" },
  { name: "Rose Signal", accent: "#fb7185", accent2: "#a78bfa" },
];

const STACK = ["React 18", "TypeScript", "Vite", "Zustand", "Recharts", "FastAPI", "SQLAlchemy", "Qdrant", "PostgreSQL", "Redis", "Docker", "Ollama"];

export default function SettingsApp() {
  const { user, live, isOwner } = useOS();
  const [mailTest, setMailTest] = useState<{ busy: boolean; text: string; ok?: boolean }>({ busy: false, text: "" });
  async function testEmail() {
    setMailTest({ busy: true, text: "" });
    try {
      const r = await apiTestEmail();
      setMailTest({ busy: false, ok: r.ok, text: r.ok ? `Sent to ${r.to} via ${r.provider} — check the inbox (and spam).` : r.detail });
    } catch (e) {
      setMailTest({ busy: false, ok: false, text: e instanceof Error ? e.message : "Test failed." });
    }
  }
  const [accent, setAccent] = useState(0);

  const isAdmin = user?.role === "admin";
  const [cfg, setCfg] = useState<ModelConfig | null>(null);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [memories, setMemories] = useState<MemoryItem[] | null>(null);
  // Live: only a platform owner may change the deployment-wide model; the
  // server refuses everyone else, so don't offer controls that answer 403.
  // Demo mode is a local preview and keeps them.
  const canChangeModel = !live || cfg?.can_change_model === true;
  const [temp, setTemp] = useState(0.3);
  const [switching, setSwitching] = useState<string | null>(null);

  // Model Arena state
  const [arenaA, setArenaA] = useState(MODEL_CATALOG[0].model);
  const [arenaB, setArenaB] = useState(MODEL_CATALOG[1].model);
  const [arenaPrompt, setArenaPrompt] = useState("Summarize what a knowledge operating system does in two sentences.");
  const [arenaBusy, setArenaBusy] = useState(false);
  const [arena, setArena] = useState<{ prompt: string; results: CompareResult[] } | null>(null);

  async function runArena() {
    if (arenaBusy || arenaPrompt.trim().length < 3) return;
    setArenaBusy(true);
    setArena(null);
    try {
      setArena(await apiCompare(arenaPrompt.trim(), [arenaA, arenaB]));
    } catch (e) {
      setArena({ prompt: arenaPrompt, results: [
        { model: arenaA, ms: 0, answer: "", error: e instanceof Error ? e.message : String(e) },
        { model: arenaB, ms: 0, answer: "", error: "—" },
      ] });
    } finally {
      setArenaBusy(false);
    }
  }

  useEffect(() => {
    if (live) apiHealth().then(setHealth);
    apiMyMemories().then(setMemories).catch(() => setMemories([]));
  }, [live]);

  async function forget(id: string) {
    setMemories((m) => (m ? m.filter((x) => x.id !== id) : m));
    try { await apiForgetMemory(id); } catch { apiMyMemories().then(setMemories).catch(() => {}); }
  }

  useEffect(() => {
    if (!isAdmin) return;
    apiModelConfig().then((c) => { setCfg(c); setTemp(c.temperature); }).catch(() => {});
  }, [isAdmin]);

  async function pickModel(model: string) {
    setSwitching(model);
    try {
      const r = await apiSetModel({ provider: "openai", base_url: OPENROUTER, model, temperature: temp });
      setCfg((c) => (c ? { ...c, ...r, openai_base_url: OPENROUTER } : c));
    } catch (e) {
      alert(`Model switch failed: ${e instanceof Error ? e.message : e}`);
    } finally {
      setSwitching(null);
    }
  }

  async function commitTemp(v: number) {
    setTemp(v);
    try {
      await apiSetModel({ temperature: v });
      setCfg((c) => (c ? { ...c, temperature: v } : c));
    } catch { /* ignore */ }
  }

  function applyAccent(i: number) {
    setAccent(i);
    const root = document.documentElement.style;
    root.setProperty("--accent", ACCENTS[i].accent);
    root.setProperty("--accent-2", ACCENTS[i].accent2);
    root.setProperty("--accent-soft", `${ACCENTS[i].accent}1f`);
    root.setProperty("--glow", `0 0 24px ${ACCENTS[i].accent}40`);
  }

  return (
    <div className="app-pane">
      <div className="app-content" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        {/* Plan first: it is the thing people come here to check, and seeing
            the meters before they hit a wall is the point. */}
        <section className="card" data-testid="settings-plan">
          <h3 className="h-display" style={{ fontSize: 13.5, display: "flex", alignItems: "center", gap: 8 }}>
            <Gem size={14} style={{ color: "#a78bfa" }} /> Plan &amp; usage
          </h3>
          <div style={{ marginTop: 12 }}><PlanPanel /></div>
        </section>

        <section className="card">
          <h3 className="h-display" style={{ fontSize: 13.5, display: "flex", alignItems: "center", gap: 8 }}>
            <Palette size={14} style={{ color: "var(--accent)" }} /> Appearance
          </h3>
          <div style={{ display: "flex", gap: 10, marginTop: 12, flexWrap: "wrap" }}>
            {ACCENTS.map((a, i) => (
              <button
                key={a.name}
                onClick={() => applyAccent(i)}
                className="card hover"
                style={{ padding: "10px 13px", display: "flex", alignItems: "center", gap: 9, borderColor: accent === i ? a.accent : undefined, cursor: "pointer" }}
              >
                <span style={{ width: 18, height: 18, borderRadius: "50%", background: `linear-gradient(135deg, ${a.accent}, ${a.accent2})`, flex: "none" }} />
                <span style={{ fontSize: 12 }}>{a.name}</span>
              </button>
            ))}
          </div>
        </section>

        <section className="card">
          <h3 className="h-display" style={{ fontSize: 13.5, display: "flex", alignItems: "center", gap: 8 }}>
            <ServerCog size={14} style={{ color: "#c4b5fd" }} /> Connection
          </h3>
          <div style={{ display: "flex", gap: 8, marginTop: 12, flexWrap: "wrap" }}>
            <span className={`pill ${live ? "good" : "warn"}`}>{live ? "Connected · live workspace" : "Sample data"}</span>
            {live && health?.database && (
              <span className={`pill ${health.database === "postgresql" ? "good" : "warn"}`}>
                storage: {health.database === "postgresql" ? "PostgreSQL · durable" : health.database}
              </span>
            )}
            {live && health?.llm && (
              <span
                className={`pill ${health.llm.state === "ok" ? "good" : health.llm.state === "unknown" ? "dim" : "warn"}`}
                title={health.llm.last_error ? `last failure: ${health.llm.last_error}` : undefined}
              >
                AI: {health.llm.state === "ok"
                  ? `answering · ${(health.llm.answering_model ?? "").split("/").pop()}`
                  : health.llm.state === "unknown" ? "ready · no calls yet"
                  : health.llm.state === "mock" ? "no model configured · extractive answers"
                  : `degraded · ${health.llm.last_error ?? "unavailable"}`}
              </span>
            )}
            {!live && <span className="pill dim">AI: sample engine</span>}
            {live && health?.email && (
              <span className={`pill ${health.email === "none" ? "warn" : "good"}`}
                    title={health.email === "none" ? "Password-reset and verification emails can't be sent; admins issue reset codes instead." : undefined}>
                email: {health.email === "none" ? "not set up · admins issue reset codes" : health.email}
              </span>
            )}
            {live && health?.backups?.enabled && (
              <span className={`pill ${health.backups.last_ok === false ? "warn" : "good"}`}>
                backups: {health.backups.last_at ? `last ${health.backups.last_at.slice(0, 16).replace("T", " ")} UTC` : "scheduled · none yet"}
              </span>
            )}
            {live && health?.commit && <span className="pill dim mono">build {health.commit}</span>}
          </div>
          {live && isOwner && (
            <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 10, flexWrap: "wrap" }}>
              <button className="btn sm" onClick={testEmail} disabled={mailTest.busy} data-testid="test-email">
                {mailTest.busy ? "Sending…" : "Send test email to me"}
              </button>
              {mailTest.text && (
                <span style={{ fontSize: 11.5, color: mailTest.ok ? "var(--good)" : "var(--bad)" }} role="status">{mailTest.text}</span>
              )}
            </div>
          )}
          {!live && (
            <p className="faint" style={{ fontSize: 12, margin: "10px 0 0" }}>
              Running on sample data. Sign in to a workspace to work with your own documents.
            </p>
          )}
        </section>

        {isAdmin && (
          <section className="card">
            <h3 className="h-display" style={{ fontSize: 13.5, display: "flex", alignItems: "center", gap: 8 }}>
              <Cpu size={14} style={{ color: "#22d3ee" }} /> AI Model
              <span className="pill dim" style={{ marginLeft: 4 }}>admin</span>
              {cfg && (
                <span className={`pill ${cfg.active_provider === "mock" ? "warn" : "good"}`} style={{ marginLeft: "auto" }}>
                  {cfg.active_provider}{cfg.active_model ? ` · ${cfg.active_model.split("/").pop()}` : ""}
                </span>
              )}
            </h3>
            <p className="faint" style={{ fontSize: 12, margin: "8px 0 0" }}>
              {!live
                ? "Sample mode previews the switch; sign in to a live workspace to route real calls."
                : canChangeModel
                  ? (cfg?.openai_key_set ? "One OpenRouter key serves every family — switching is instant and applies to every workspace." : "Set OPENAI_API_KEY (OpenRouter) on the server, then pick a model.")
                  : "The AI model is managed by your platform provider and applies to every workspace on this deployment. If it is ever refused, the platform falls back automatically to another model so answers keep flowing."}
              {live && cfg?.openai_fallback_models && cfg.openai_fallback_models.length > 0 && (
                <> Fallbacks: <span className="mono">{cfg.openai_fallback_models.map((m) => m.split("/").pop()).join(" → ")}</span>.</>
              )}
            </p>
            {canChangeModel && (<>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 12 }}>
              {MODEL_CATALOG.map((m) => {
                const activeModel = cfg?.active_model === m.model;
                return (
                  <button
                    key={m.model}
                    onClick={() => pickModel(m.model)}
                    disabled={switching !== null}
                    className="card hover"
                    style={{ padding: "9px 12px", display: "flex", flexDirection: "column", gap: 2, cursor: "pointer",
                             borderColor: activeModel ? "var(--accent)" : undefined,
                             boxShadow: activeModel ? "var(--glow)" : undefined, minWidth: 120 }}
                  >
                    <span style={{ fontSize: 12.5, fontWeight: 600 }}>{m.family}</span>
                    <span className="faint" style={{ fontSize: 10.5 }}>{switching === m.model ? "switching…" : m.label}</span>
                  </button>
                );
              })}
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 12, marginTop: 14 }}>
              <span style={{ fontSize: 12, fontWeight: 600 }}>Temperature</span>
              <input type="range" min={0} max={1} step={0.1} value={temp}
                     onChange={(e) => setTemp(parseFloat(e.target.value))}
                     onMouseUp={(e) => commitTemp(parseFloat((e.target as HTMLInputElement).value))}
                     onTouchEnd={(e) => commitTemp(parseFloat((e.target as HTMLInputElement).value))}
                     style={{ flex: 1, accentColor: "var(--accent)" }} />
              <span className="pill dim mono" style={{ minWidth: 42, justifyContent: "center" }}>{temp.toFixed(1)}</span>
            </div>
            <p className="faint" style={{ fontSize: 10.5, margin: "6px 0 0" }}>
              Lower = precise & deterministic · higher = creative. Applies to every agent + the semantic router.
            </p>

            {/* ── Model Arena: same prompt, two models, side by side ── */}
            <div className="palette-section" style={{ padding: "14px 0 6px" }}>Model Arena — compare two models</div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <select className="input sm" value={arenaA} onChange={(e) => setArenaA(e.target.value)} aria-label="Arena model A" style={{ maxWidth: 190 }}>
                {MODEL_CATALOG.map((m) => <option key={m.model} value={m.model}>{m.label}</option>)}
              </select>
              <span className="faint" style={{ fontSize: 11 }}>vs</span>
              <select className="input sm" value={arenaB} onChange={(e) => setArenaB(e.target.value)} aria-label="Arena model B" style={{ maxWidth: 190 }}>
                {MODEL_CATALOG.map((m) => <option key={m.model} value={m.model}>{m.label}</option>)}
              </select>
            </div>
            <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
              <div className="field" style={{ flex: 1 }}>
                <input value={arenaPrompt} onChange={(e) => setArenaPrompt(e.target.value)}
                       placeholder="Ask both models the same question…" aria-label="Arena prompt"
                       onKeyDown={(e) => e.key === "Enter" && runArena()} />
              </div>
              <button className="btn primary sm" onClick={runArena} disabled={arenaBusy || arenaPrompt.trim().length < 3}>
                <Swords size={13} /> {arenaBusy ? "Running…" : "Compare"}
              </button>
            </div>
            {arena && (
              <div className="arena-grid">
                {arena.results.map((r) => (
                  <div key={r.model} className="card arena-card">
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <b style={{ fontSize: 12 }}>{r.model.split("/").pop()}</b>
                      <span className="pill dim mono" style={{ marginLeft: "auto" }}>{r.ms} ms</span>
                    </div>
                    {r.error
                      ? <p className="arena-answer" style={{ color: "var(--bad)" }}>{r.error}</p>
                      : <p className="arena-answer">{r.answer}</p>}
                  </div>
                ))}
              </div>
            )}
            </>)}
          </section>
        )}

        <section className="card">
          <h3 className="h-display" style={{ fontSize: 13.5, display: "flex", alignItems: "center", gap: 8 }}>
            <Brain size={14} style={{ color: "var(--good)" }} /> Long-term memory
          </h3>
          <div style={{ marginTop: 10, display: "flex", flexDirection: "column", gap: 8 }}>
            {memories === null && <span className="faint" style={{ fontSize: 12 }}>Loading…</span>}
            {memories?.length === 0 && (
              <span className="faint" style={{ fontSize: 12 }}>
                Nothing remembered yet. Tell the assistant "remember that …" and it will appear here — and only here, for you.
              </span>
            )}
            {memories?.map((m) => (
              <div key={m.id} style={{ display: "flex", gap: 9, alignItems: "center", fontSize: 12.5 }}>
                <span className={`pill ${m.kind === "preference" ? "info" : m.kind === "project" ? "warn" : "dim"}`}>{m.kind}</span>
                <span className="muted" style={{ minWidth: 0, overflowWrap: "anywhere" }}>{m.content}</span>
                <span className="faint mono" style={{ marginLeft: "auto", fontSize: 10.5, flex: "none" }}>{m.created_at.slice(0, 10)}</span>
                <button className="btn sm ghost" onClick={() => forget(m.id)} aria-label={`Forget: ${m.content}`} title="Forget this">
                  <Trash2 size={12} />
                </button>
              </div>
            ))}
          </div>
        </section>

        {live && <NotificationsSection />}
        {live && <PasswordSection />}
        {live && isOwner && <BackupSection />}

        <PrivacySection />

        <section className="card">
          <h3 className="h-display" style={{ fontSize: 13.5, display: "flex", alignItems: "center", gap: 8 }}>
            <Info size={14} className="muted" /> About K-OS
          </h3>
          <p className="muted" style={{ fontSize: 12.5, margin: "10px 0" }}>
            Knowledge Operating System 0.1.0 “Aurora” — hybrid multimodal RAG, 8-agent orchestration, and an OS-metaphor
            workspace. Signed in as {user?.full_name} ({user?.role}).
          </p>
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            {STACK.map((s) => <span key={s} className="pill dim">{s}</span>)}
          </div>
        </section>
      </div>
    </div>
  );
}

function NotificationsSection() {
  const [prefs, setPrefs] = useState<Prefs | null>(null);
  const [preview, setPreview] = useState<{ busy: boolean; text: string; ok?: boolean }>({ busy: false, text: "" });

  useEffect(() => { apiPrefs().then(setPrefs).catch(() => {}); }, []);

  async function toggle(key: "digest_enabled" | "reminders_enabled") {
    if (!prefs) return;
    const next = { ...prefs, [key]: !prefs[key] };
    setPrefs(next);
    try { setPrefs(await apiSetPrefs({ [key]: next[key] })); } catch { setPrefs(prefs); }
  }
  async function sendPreview() {
    setPreview({ busy: true, text: "" });
    try {
      const r = await apiDigestPreview(true);
      setPreview({ busy: false, ok: r.sent,
        text: r.sent ? `Sent “${r.subject}” — check your inbox.`
          : prefs?.email_available ? "Couldn't send it — check the email status under Connection." : "Email isn't set up on this deployment yet." });
    } catch (e) { setPreview({ busy: false, ok: false, text: e instanceof Error ? e.message : "Couldn't send." }); }
  }

  const row = (key: "digest_enabled" | "reminders_enabled", title: string, hint: string) => (
    <div style={{ display: "flex", gap: 12, alignItems: "center", padding: "8px 0" }}>
      <span style={{ flex: 1 }}>
        <b style={{ fontSize: 12.5, display: "block" }}>{title}</b>
        <span className="faint" style={{ fontSize: 11.5 }}>{hint}</span>
      </span>
      <button className={`toggle ${prefs?.[key] ? "on" : ""}`} onClick={() => void toggle(key)} disabled={!prefs}
              aria-pressed={!!prefs?.[key]} aria-label={title} data-testid={`pref-${key}`} />
    </div>
  );

  return (
    <section className="card" data-testid="settings-notifications">
      <h3 className="h-display" style={{ fontSize: 13.5, display: "flex", alignItems: "center", gap: 8 }}>
        <Bell size={14} style={{ color: "var(--accent)" }} /> Notifications
      </h3>
      {prefs && !prefs.email_available && (
        <p className="faint" style={{ fontSize: 11.5, margin: "6px 0 0" }}>Email isn't set up on this deployment yet, so nothing is sent.</p>
      )}
      {row("digest_enabled", "Morning digest", "One email each morning: your tasks due, new documents, what the team finished. Skipped on quiet days.")}
      {row("reminders_enabled", "Due-date reminders", "An email the day before a task assigned to you is due.")}
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginTop: 6 }}>
        <button className="btn sm" onClick={sendPreview} disabled={preview.busy}>{preview.busy ? "Sending…" : "Send me today's digest now"}</button>
        {preview.text && <span style={{ fontSize: 11.5, color: preview.ok ? "var(--good)" : "var(--text-dim)" }} role="status">{preview.text}</span>}
      </div>
    </section>
  );
}

function BackupSection() {
  const [items, setItems] = useState<BackupItem[] | null>(null);
  const [where, setWhere] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  function load() {
    apiListBackups()
      .then((r) => { setItems(r.backups); setWhere(r.status.remote ? "private Supabase Storage bucket “backups”" : "this server's disk (not durable — set SUPABASE_URL)"); })
      .catch((e) => setMsg({ ok: false, text: e instanceof Error ? e.message : "Couldn't list backups." }));
  }
  useEffect(load, []);

  async function now() {
    setBusy(true); setMsg(null);
    try {
      const r = await apiBackupNow();
      setMsg({ ok: true, text: `Backed up ${r.rows} rows from ${r.tables} tables (${Math.max(1, Math.round(r.size / 1024))} KB).` });
      load();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : "Backup failed." });
    } finally { setBusy(false); }
  }

  return (
    <section className="card" data-testid="settings-backups">
      <h3 className="h-display" style={{ fontSize: 13.5, display: "flex", alignItems: "center", gap: 8 }}>
        <Database size={14} style={{ color: "var(--accent)" }} /> Database backups
      </h3>
      <p className="muted" style={{ fontSize: 12, margin: "8px 0 12px" }}>
        Every workspace is backed up automatically once a day to the {where || "backup store"}; the newest 7 are kept.
        Restore into an empty database with <span className="mono">python -m app.services.backup restore &lt;file&gt;</span>.
      </p>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <button className="btn sm primary" onClick={now} disabled={busy}>{busy ? "Backing up…" : "Back up now"}</button>
        {items && items[0] && (
          <button className="btn sm" onClick={() => apiDownloadBackup(items[0].name).catch((e) => setMsg({ ok: false, text: String(e) }))}>
            <Download size={13} /> Download latest
          </button>
        )}
        <span className="faint" style={{ fontSize: 11.5 }}>
          {items === null ? "Loading…" : items.length ? `${items.length} stored · newest ${items[0].name}` : "None stored yet — the first runs shortly after start-up."}
        </span>
      </div>
      {msg && <p style={{ fontSize: 11.5, margin: "10px 0 0", color: msg.ok ? "var(--good)" : "var(--bad)" }} role="status">{msg.text}</p>}
    </section>
  );
}

function PasswordSection() {
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [next2, setNext2] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setMsg(null);
    if (next.length < 8) return setMsg({ ok: false, text: `The new password must be at least 8 characters — yours is ${next.length}.` });
    if (next !== next2) return setMsg({ ok: false, text: "The two new passwords don't match." });
    setBusy(true);
    try {
      const r = await apiChangePassword(cur, next);
      // This session continues with the fresh token; every other one ends.
      useOS.setState({ token: r.token.access_token });
      setCur(""); setNext(""); setNext2("");
      setMsg({ ok: true, text: r.detail });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : "Couldn't change your password." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card" data-testid="settings-password">
      <h3 className="h-display" style={{ fontSize: 13.5, display: "flex", alignItems: "center", gap: 8 }}>
        <KeyRound size={14} style={{ color: "var(--accent)" }} /> Change password
      </h3>
      <p className="muted" style={{ fontSize: 12, margin: "8px 0 12px" }}>
        Changing it signs you out on every other device. Signed up with Google? Use “Forgot password?” on the
        sign-in screen to set one.
      </p>
      <form onSubmit={save} style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 8 }}>
        <div className="field"><input type="password" value={cur} onChange={(e) => setCur(e.target.value)} placeholder="Current password" aria-label="Current password" autoComplete="current-password" /></div>
        <div className="field"><input type="password" value={next} onChange={(e) => setNext(e.target.value)} placeholder="New password (8+)" aria-label="New password" autoComplete="new-password" /></div>
        <div className="field"><input type="password" value={next2} onChange={(e) => setNext2(e.target.value)} placeholder="Repeat new password" aria-label="Repeat new password" autoComplete="new-password" /></div>
        <button className="btn primary sm" disabled={busy || !cur || !next} style={{ justifySelf: "start" }}>
          {busy ? "Saving…" : "Change password"}
        </button>
      </form>
      {msg && <p className={msg.ok ? "faint" : ""} style={{ fontSize: 11.5, margin: "10px 0 0", color: msg.ok ? undefined : "var(--bad)" }} role={msg.ok ? undefined : "alert"}>{msg.text}</p>}
    </section>
  );
}

function PrivacySection() {
  const [wake, setWake] = useState(() => localStorage.getItem("eaios-wake") === "1");
  const [busy, setBusy] = useState<"export" | "erase" | null>(null);
  const [msg, setMsg] = useState("");
  const [confirming, setConfirming] = useState(false);

  function toggleWake() {
    const next = !wake;
    setWake(next);
    localStorage.setItem("eaios-wake", next ? "1" : "0");
    window.dispatchEvent(new Event("k-os:wake-changed"));
  }
  async function doExport() {
    setBusy("export"); setMsg("");
    try { await apiExportMyData(); setMsg("Export downloaded ✓"); }
    catch (e) { setMsg(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(null); }
  }
  async function doErase() {
    if (!confirming) { setConfirming(true); return; }
    setConfirming(false); setBusy("erase"); setMsg("");
    try {
      const r = await apiDeleteMyData();
      setMsg(`Erased: ${Object.entries(r.removed).map(([k, v]) => `${v} ${k}`).join(", ")} ✓`);
    } catch (e) { setMsg(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(null); }
  }

  return (
    <section className="card">
      <h3 className="h-display" style={{ fontSize: 13.5, display: "flex", alignItems: "center", gap: 8 }}>
        <ShieldCheck size={14} style={{ color: "var(--accent)" }} /> Privacy & data
      </h3>
      <p className="muted" style={{ fontSize: 12, margin: "8px 0 12px" }}>
        GDPR-style self-service: take your data with you, or erase your conversations, tasks and usage
        history. Admins can also set <span className="mono">RETENTION_DAYS</span> to auto-purge old chats.
      </p>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button className="btn sm" onClick={doExport} disabled={busy !== null}>
          <Download size={13} /> {busy === "export" ? "Exporting…" : "Export my data (JSON)"}
        </button>
        <button className={`btn sm ${confirming ? "primary" : ""}`} onClick={doErase} disabled={busy !== null}>
          <Trash2 size={13} /> {busy === "erase" ? "Erasing…" : confirming ? "Click again to confirm erase" : "Delete my data"}
        </button>
        <button className="btn sm" onClick={() => window.dispatchEvent(new Event("k-os:replay-tour"))}>
          <PlayCircle size={13} /> Replay the guided tour
        </button>
        <button className="btn sm" onClick={() => window.dispatchEvent(new Event("k-os:open-setup"))}>
          <Rocket size={13} /> Open setup guide
        </button>
        <button className={`btn sm ${wake ? "primary" : ""}`} onClick={toggleWake} title="Say “Hey K-OS” to open the assistant">
          <Mic size={13} /> Wake word: {wake ? "on" : "off"}
        </button>
      </div>
      {msg && <p className="faint" style={{ fontSize: 11.5, margin: "10px 0 0" }}>{msg}</p>}
    </section>
  );
}
