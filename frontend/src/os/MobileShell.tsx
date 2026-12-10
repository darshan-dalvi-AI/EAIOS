/* K-OS on a phone.

   The desktop metaphor — draggable windows, a taskbar, a menu bar — is the
   wrong idea on a 390px touch screen, and squeezing it down with CSS left
   real breakage: side panels that covered the whole app, toolbars whose main
   buttons scrolled out of sight, a banner over the title bar, and a back
   button that quit the app.

   This shell keeps every app and the same store, and changes the frame:

   • One app at a time, full screen, under a compact header.
   • A floating navigation capsule with four everyday apps and, in the middle,
     the Orb — one place to ask the AI, upload or scan a document, or open any
     of the 22 apps. Type a question and it goes to Chat; type an app's name
     and it opens.
   • Bottom sheets (account, notifications, launcher) you can drag down.
   • Side panels become drawers, detail panels become sheets.
   • Android's back button closes the top sheet/drawer, then returns home,
     then leaves — like a native app.
   • The navigation hides while the keyboard is up, so typing never fights it. */
import {
  ArrowUp, Bell, Camera, ChevronLeft, Compass, FileUp, LogOut, Mic, Moon, PanelLeft, PanelRight,
  Search, Settings as SettingsIcon, Sparkles, Sun,
} from "lucide-react";
import { Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { UPLOAD_ACCEPT } from "../lib/api";
import { haptic, pushBack, useBackClose, useKeyboardOpen } from "../lib/phone";
import { useOS } from "../store";
import type { AppId } from "../types";
import { APP_COMPONENTS } from "./appComponents";
import { APP_META, AppTile } from "./appRegistry";
import DemoBanner from "./DemoBanner";
import InstallButton from "./InstallButton";
import Mark from "./Mark";

const HOME: AppId = "chat";
/** Nav capsule: two apps, the Orb, two apps. */
const PRIMARY: AppId[] = ["chat", "knowledge", "tasks", "notes"];
/** Apps kept alive in the background so switching back keeps your place. */
const MAX_MOUNTED = 6;

/** Apps whose list/side panel becomes a drawer, opened from the header. */
const DRAWERS: Partial<Record<AppId, { label: string; right?: boolean; autoClose?: boolean }>> = {
  automations: { label: "Workflows", autoClose: true },
  traces: { label: "Runs", autoClose: true },
  studio: { label: "My agents", autoClose: true },
  sql: { label: "Tables" },
  agents: { label: "Activity", right: true },
};

const GROUPS: { title: string; apps: AppId[] }[] = [
  { title: "Everyday", apps: ["chat", "search", "knowledge", "tasks", "notes", "write", "learn", "meeting", "video"] },
  { title: "AI & data", apps: ["agents", "studio", "graph", "automations", "sql", "dashboards", "analytics", "traces"] },
  { title: "Workspace", apps: ["connectors", "code", "admin", "terminal", "settings"] },
];

type SheetKind = null | "launcher" | "me" | "bell";

const initials = (name?: string) =>
  (name ?? "").split(" ").map((p) => p[0]).filter(Boolean).slice(0, 2).join("").toUpperCase();

export default function MobileShell() {
  const windows = useOS((s) => s.windows);
  const open = useOS((s) => s.open);
  const close = useOS((s) => s.close);
  const user = useOS((s) => s.user);
  const orgName = useOS((s) => s.orgName);
  const busy = useOS((s) => s.agentBusy);
  const liveFeed = useOS((s) => s.liveFeed);

  const [sheet, setSheet] = useState<SheetKind>(null);
  const [sideOpen, setSideOpen] = useState(false);
  const [seen, setSeen] = useState(0);
  const kb = useKeyboardOpen();

  const visible = windows.filter((w) => !w.minimized);
  const active: AppId | null = visible.length
    ? visible.reduce((a, b) => (b.z > a.z ? b : a)).id
    : null;
  const drawer = active ? DRAWERS[active] : undefined;
  const unread = Math.max(0, liveFeed.length - seen);

  // Global styling hooks for things rendered outside the shell (toasts, the
  // setup guide, dialogs) and no pull-to-refresh while scrolling a list.
  useEffect(() => {
    document.documentElement.classList.add("is-phone");
    return () => document.documentElement.classList.remove("is-phone");
  }, []);

  // Never show an empty screen: closing the last app lands on home.
  useEffect(() => { if (!active) open(HOME); }, [active, open]);

  // Keep a handful of apps alive; drop the least recently used beyond that.
  useEffect(() => {
    if (windows.length <= MAX_MOUNTED) return;
    const stale = [...windows].sort((a, b) => a.z - b.z)
      .slice(0, windows.length - MAX_MOUNTED)
      .filter((w) => w.id !== active);
    stale.forEach((w) => close(w.id));
  }, [windows, active, close]);

  // Back from any app returns home; back at home leaves (Android convention
  // for bottom navigation). One history entry while away from home.
  const homeBack = useRef<null | (() => void)>(null);
  useEffect(() => {
    if (!active) return;
    if (active !== HOME && !homeBack.current) {
      homeBack.current = pushBack(() => { homeBack.current = null; useOS.getState().open(HOME); });
    } else if (active === HOME && homeBack.current) {
      homeBack.current();
      homeBack.current = null;
    }
  }, [active]);

  // A drawer belongs to the app it was opened in.
  useEffect(() => { setSideOpen(false); }, [active]);
  useBackClose(sideOpen, () => setSideOpen(false));

  function go(id: AppId) {
    haptic();
    setSheet(null);
    open(id);
  }

  function goHome() {
    haptic();
    if (homeBack.current) history.back();      // keeps the back stack honest
    else open(HOME);
  }

  // Drawer: tap the dimmed area to close; picking an item closes it too.
  function onMainClick(e: React.MouseEvent) {
    if (!sideOpen) return;
    const t = e.target as HTMLElement;
    if (t.classList.contains("m-app")) { setSideOpen(false); return; }
    if (drawer?.autoClose && t.closest(".m-drawer")
        && t.closest("button, a, [role='button'], .card, .tree-item")
        && !t.closest("input, select, textarea, label")) {
      window.setTimeout(() => setSideOpen(false), 140);
    }
  }

  const slot = active ? PRIMARY.indexOf(active) : -1;
  const inkSlot = slot < 0 ? -1 : slot < 2 ? slot : slot + 1;

  const navBtn = (id: AppId) => (
    <button key={id} className={`m-nav-item${active === id ? " on" : ""}`} onClick={() => go(id)}
            aria-label={APP_META[id].name} aria-current={active === id ? "page" : undefined}>
      <AppTile id={id} size="md" />
      <span>{APP_META[id].name.replace("AI ", "")}</span>
    </button>
  );

  return (
    <div className={`m-shell${kb ? " kb-open" : ""}`}>
      <header className="m-head">
        {active && active !== HOME ? (
          <button className="m-icon m-back" onClick={goHome} aria-label="Back to AI Chat">
            <ChevronLeft size={22} />
          </button>
        ) : (
          <span className="m-brand" aria-hidden><Mark size={22} busy={busy} /></span>
        )}
        <div className="m-head-title">
          <b>{active ? APP_META[active].name : "K-OS"}</b>
          <span>{orgName || "K-OS"}</span>
        </div>
        <div className="m-head-actions">
          {drawer && (
            <button className={`m-pill${sideOpen ? " on" : ""}`} onClick={() => { haptic(); setSideOpen((v) => !v); }}
                    aria-expanded={sideOpen} aria-label={`${sideOpen ? "Hide" : "Show"} ${drawer.label}`}>
              {drawer.right ? <PanelRight size={15} /> : <PanelLeft size={15} />}
              <span>{drawer.label}</span>
            </button>
          )}
          {active !== "search" && !drawer && (
            <button className="m-icon" onClick={() => go("search")} aria-label="Search everything">
              <Search size={19} />
            </button>
          )}
          <button className="m-icon" onClick={() => { haptic(); setSheet("bell"); setSeen(liveFeed.length); }}
                  aria-label={`Notifications${unread ? ` (${unread} new)` : ""}`}>
            <Bell size={19} />
            {unread > 0 && <i className="m-badge">{unread > 9 ? "9+" : unread}</i>}
          </button>
          <button className="m-avatar" data-tour="m-account" onClick={() => { haptic(); setSheet("me"); }}
                  aria-label="Your account">
            <span className="avatar sm" style={{ "--hue": user?.avatar_hue ?? 210 } as React.CSSProperties}>
              {initials(user?.full_name)}
            </span>
          </button>
        </div>
      </header>

      <DemoBanner />

      <main id="main-content" className="m-main" onClickCapture={onMainClick}>
        {windows.map((w) => {
          const App = APP_COMPONENTS[w.id];
          if (!App) return null;   // stale id from an older build
          const on = w.id === active;
          const d = DRAWERS[w.id];
          return (
            <section key={w.id} data-app={w.id} hidden={!on} aria-label={APP_META[w.id].name}
                     className={`m-app${on && sideOpen ? " side-open" : ""}${d?.right ? " drawer-right" : ""}`}>
              <div className="win-body">
                <Suspense fallback={<AppSkeleton id={w.id} />}>
                  <App />
                </Suspense>
              </div>
            </section>
          );
        })}
      </main>

      <nav className="m-nav" data-tour="m-nav" aria-label="Primary">
        <span className="m-nav-ink" aria-hidden
              style={{ transform: `translateX(${Math.max(inkSlot, 0) * 100}%)`, opacity: inkSlot < 0 ? 0 : 1 }} />
        {PRIMARY.slice(0, 2).map(navBtn)}
        <button className={`m-orb${busy ? " busy" : ""}${sheet === "launcher" ? " on" : ""}`} data-tour="m-orb"
                onClick={() => { haptic(10); setSheet((s) => (s === "launcher" ? null : "launcher")); }}
                aria-label="Ask K-OS or open any app" aria-expanded={sheet === "launcher"}>
          <span className="m-orb-ring" aria-hidden />
          <span className="m-orb-core"><Mark size={24} busy={busy} /></span>
        </button>
        {PRIMARY.slice(2).map(navBtn)}
      </nav>

      <Sheet open={sheet === "launcher"} onClose={() => setSheet(null)} label="Ask or open an app" tall>
        <Launcher active={active} onPick={go} />
      </Sheet>
      <Sheet open={sheet === "me"} onClose={() => setSheet(null)} label="Your account">
        <AccountPanel onPick={go} onClose={() => setSheet(null)} />
      </Sheet>
      <Sheet open={sheet === "bell"} onClose={() => setSheet(null)} label="Notifications">
        <NotificationsPanel />
      </Sheet>
    </div>
  );
}

/* ── Loading placeholder: the shape of an app, not a spinner ───────────── */
function AppSkeleton({ id }: { id: AppId }) {
  return (
    <div className="m-skel" aria-label={`Loading ${APP_META[id].name}`}>
      <i style={{ width: "62%" }} /><i /><i style={{ width: "84%" }} /><i style={{ width: "40%" }} />
    </div>
  );
}

/* ── Bottom sheet: drag the handle down, tap outside, or press back ────── */
function Sheet({ open, onClose, label, tall, children }: {
  open: boolean; onClose: () => void; label: string; tall?: boolean; children: ReactNode;
}) {
  useBackClose(open, onClose);
  const [dy, setDy] = useState(0);
  const start = useRef<number | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  if (!open) return null;

  const down = (e: React.PointerEvent) => {
    start.current = e.clientY;
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
  };
  const move = (e: React.PointerEvent) => {
    if (start.current == null) return;
    setDy(Math.max(0, e.clientY - start.current));
  };
  const up = () => {
    if (start.current == null) return;
    start.current = null;
    if (dy > 90) onClose();
    setDy(0);
  };

  return (
    <div className="m-sheet-veil" onClick={onClose}>
      <div className={`m-sheet-panel${tall ? " tall" : ""}`} role="dialog" aria-modal="true" aria-label={label}
           style={dy ? { transform: `translateY(${dy}px)`, transition: "none" } : undefined}
           onClick={(e) => e.stopPropagation()}>
        <div className="m-grab" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}>
          <span />
        </div>
        {children}
      </div>
    </div>
  );
}

/* ── The Orb's launcher: ask, act, or open ─────────────────────────────── */
function Launcher({ active, onPick }: { active: AppId | null; onPick: (id: AppId) => void }) {
  const windows = useOS((s) => s.windows);
  const [q, setQ] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const camRef = useRef<HTMLInputElement>(null);
  const term = q.trim().toLowerCase();

  const all = GROUPS.flatMap((g) => g.apps);
  const matches = term
    ? all.filter((id) => `${APP_META[id].name} ${APP_META[id].tagline}`.toLowerCase().includes(term))
    : [];
  const recent = [...windows].sort((a, b) => b.z - a.z).map((w) => w.id)
    .filter((id) => id !== active).slice(0, 4);

  function ask() {
    const text = q.trim();
    if (!text) return;
    useOS.getState().setChatDraft(text);
    onPick("chat");
  }
  function submit(e: React.FormEvent) {
    e.preventDefault();
    const exact = all.find((id) => APP_META[id].name.toLowerCase() === term);
    if (exact) onPick(exact);
    else ask();
  }
  function handOver(list: FileList | null) {
    if (!list || !list.length) return;
    useOS.getState().setPendingUploads(Array.from(list));
    onPick("knowledge");
  }

  return (
    <div className="m-launch">
      <form className="m-ask" onSubmit={submit}>
        <Sparkles size={18} className="m-ask-ico" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask anything, or find an app"
               aria-label="Ask K-OS or find an app" enterKeyHint="go" autoComplete="off" />
        <button type="submit" className="m-ask-go" disabled={!term} aria-label="Ask">
          <ArrowUp size={17} />
        </button>
      </form>

      {term ? (
        <div className="m-results">
          <button className="m-result ask" onClick={ask}>
            <span className="m-result-ico"><Sparkles size={17} /></span>
            <span><b>Ask the AI</b><small>“{q.trim()}”</small></span>
          </button>
          {matches.map((id) => (
            <button key={id} className="m-result" onClick={() => onPick(id)}>
              <AppTile id={id} size="md" />
              <span><b>{APP_META[id].name}</b><small>{APP_META[id].tagline}</small></span>
            </button>
          ))}
          {matches.length === 0 && <p className="m-hint">No app by that name — press Go to ask the AI.</p>}
        </div>
      ) : (
        <>
          <div className="m-quick">
            <button onClick={() => fileRef.current?.click()}><FileUp size={20} /><span>Upload file</span></button>
            <button onClick={() => camRef.current?.click()}><Camera size={20} /><span>Scan a page</span></button>
            <button onClick={() => onPick("meeting")}><Mic size={20} /><span>Record meeting</span></button>
            <button onClick={() => onPick("search")}><Search size={20} /><span>Search all</span></button>
          </div>

          {recent.length > 0 && (
            <section className="m-group">
              <h4>Recent</h4>
              <div className="m-grid">
                {recent.map((id) => (
                  <button key={id} className="m-tile" onClick={() => onPick(id)}>
                    <AppTile id={id} /><span>{APP_META[id].name}</span>
                  </button>
                ))}
              </div>
            </section>
          )}

          {GROUPS.map((g) => (
            <section key={g.title} className="m-group">
              <h4>{g.title}</h4>
              <div className="m-grid">
                {g.apps.map((id) => (
                  <button key={id} className={`m-tile${id === active ? " on" : ""}`} onClick={() => onPick(id)}>
                    <AppTile id={id} /><span>{APP_META[id].name}</span>
                  </button>
                ))}
              </div>
            </section>
          ))}
        </>
      )}

      <input ref={fileRef} type="file" multiple accept={UPLOAD_ACCEPT} hidden
             onChange={(e) => handOver(e.target.files)} />
      <input ref={camRef} type="file" accept="image/*" capture="environment" hidden
             onChange={(e) => handOver(e.target.files)} />
    </div>
  );
}

/* ── Account sheet ─────────────────────────────────────────────────────── */
function AccountPanel({ onPick, onClose }: { onPick: (id: AppId) => void; onClose: () => void }) {
  const { user, orgName, theme, setTheme, logout, live, online, wsConnected } = useOS();
  return (
    <div className="m-me">
      <div className="m-me-card">
        <span className="avatar" style={{ "--hue": user?.avatar_hue ?? 210 } as React.CSSProperties}>
          {initials(user?.full_name)}
        </span>
        <div>
          <b>{user?.full_name}</b>
          <span>{user?.email}</span>
          <span className="m-me-tags">
            <span className="pill info">{user?.role}</span>
            {orgName && <span className="pill dim">{orgName}</span>}
          </span>
        </div>
      </div>
      <div className="m-me-status">
        <span><i className={`dot ${live ? "pulse" : "off"}`} />{live ? "Connected" : "Demo data"}</span>
        {wsConnected && online.length > 0 && <span>{online.length} online now</span>}
      </div>
      <div className="m-rows">
        <button className="m-row" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
          {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
          <span>{theme === "dark" ? "Light mode" : "Dark mode"}</span>
        </button>
        <button className="m-row" onClick={() => onPick("settings")}>
          <SettingsIcon size={18} /><span>Settings</span>
        </button>
        <button className="m-row" onClick={() => { onClose(); window.dispatchEvent(new Event("k-os:replay-tour")); }}>
          <Compass size={18} /><span>Take the tour</span>
        </button>
        <InstallButton className="m-row" label="Install K-OS on this phone" />
        <button className="m-row danger" onClick={logout}>
          <LogOut size={18} /><span>Log out</span>
        </button>
      </div>
    </div>
  );
}

/* ── Notifications sheet ───────────────────────────────────────────────── */
function NotificationsPanel() {
  const liveFeed = useOS((s) => s.liveFeed);
  return (
    <div className="m-bell">
      <h3>Notifications</h3>
      {liveFeed.length === 0 && (
        <p className="m-hint">Nothing yet — agent runs, finished uploads, workflow results and security alerts show up here.</p>
      )}
      {liveFeed.slice(0, 30).map((e) => (
        <div key={e.id} className="m-bell-row">
          <i className="dot" style={{ background: e.kind === "auth" ? "var(--warn)" : e.kind === "index" ? "var(--good)" : "var(--accent)" }} />
          <span><b>{e.agent}</b>{e.text}</span>
          <small>{e.time}</small>
        </div>
      ))}
    </div>
  );
}
