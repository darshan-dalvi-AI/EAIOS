import { Suspense, useEffect, useState } from "react";
import { connectRealtime, disconnectRealtime } from "../lib/ws";
import { useOS } from "../store";
import CommandPalette from "./CommandPalette";
import Dock from "./Dock";
import IndustryWizard from "./IndustryWizard";
import MobileShell from "./MobileShell";
import { APP_COMPONENTS } from "./appComponents";
import { useIsPhone } from "../lib/phone";
import MenuBar from "./MenuBar";
import SetupGuide from "./SetupGuide";
import DemoBanner from "./DemoBanner";
import Toasts from "./Toasts";
import UpgradeDialog from "./UpgradeDialog";
import Tour, { PHONE_STEPS } from "./Tour";
import WakeWord from "./WakeWord";
import Window from "./Window";


export default function Desktop() {
  const { windows, paletteOpen, setPalette, open, reclampWindows } = useOS();
  const [tour, setTour] = useState(() => localStorage.getItem("eaios-tour-done") !== "1");
  const [wake, setWake] = useState(() => localStorage.getItem("eaios-wake") === "1");

  // Settings can replay the tour / toggle the wake word via these events
  useEffect(() => {
    const onTour = () => setTour(true);
    const onWake = () => setWake(localStorage.getItem("eaios-wake") === "1");
    window.addEventListener("k-os:replay-tour", onTour);
    window.addEventListener("k-os:wake-changed", onWake);
    return () => { window.removeEventListener("k-os:replay-tour", onTour); window.removeEventListener("k-os:wake-changed", onWake); };
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette(!useOS.getState().paletteOpen);
      }
      if (e.key === "Escape") setPalette(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setPalette]);

  // Realtime: presence + live agent feed (live mode only; no-op in demo)
  useEffect(() => {
    connectRealtime();
    return () => disconnectRealtime();
  }, []);

  // Keep windows inside the viewport after a resize or a phone rotation —
  // otherwise a window can end up wider than, or off, the screen with no way
  // to drag it back. Debounced so a drag-resize doesn't thrash the layout.
  useEffect(() => {
    let t: number | undefined;
    const onResize = () => {
      window.clearTimeout(t);
      t = window.setTimeout(reclampWindows, 150);
    };
    window.addEventListener("resize", onResize);
    window.addEventListener("orientationchange", onResize);
    return () => {
      window.clearTimeout(t);
      window.removeEventListener("resize", onResize);
      window.removeEventListener("orientationchange", onResize);
    };
  }, [reclampWindows]);

  // First-run: open the chat app front and center — or the app an Android
  // home-screen shortcut asked for (?open=tasks, see manifest "shortcuts").
  useEffect(() => {
    let wanted: string | null = null;
    try {
      const url = new URL(location.href);
      wanted = url.searchParams.get("open");
      if (wanted) {
        url.searchParams.delete("open");
        history.replaceState(history.state, "", url.pathname + url.search + url.hash);
      }
    } catch { /* cosmetic */ }
    if (wanted && wanted in APP_COMPONENTS) open(wanted as keyof typeof APP_COMPONENTS);
    else if (useOS.getState().windows.length === 0) open("chat");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const allMinimized = windows.every((w) => w.minimized);
  const phone = useIsPhone();

  // Shared layers: the same dialogs, wizard, guide and tour on every device.
  const overlays = (
    <>
      <Toasts />
      {/* Raised by api.ts on any 402, so a plan limit is offered as an
          upgrade wherever it happens rather than surfacing as an error. */}
      <UpgradeDialog />
      {paletteOpen && <CommandPalette />}
      {wake && <WakeWord />}
      {tour && <Tour steps={phone ? PHONE_STEPS : undefined}
                     onDone={() => { localStorage.setItem("eaios-tour-done", "1"); setTour(false); }} />}
      {!tour && <IndustryWizard />}
      {!tour && <SetupGuide />}
    </>
  );

  // Phones get their own shell: one app at a time, bottom navigation, sheets.
  if (phone) {
    return (
      <>
        <MobileShell />
        {overlays}
      </>
    );
  }

  return (
    <>
      <a href="#main-content" className="skip-link">Skip to main content</a>
      <MenuBar />
      {(windows.length === 0 || allMinimized) && (
        <div className="empty" style={{ position: "fixed", inset: 0, pointerEvents: "none" }}>
          <div className="boot-logo" style={{ fontSize: 26, opacity: 0.7 }}>K-OS</div>
          <div className="hide-on-phone">
            Press <span className="kbd">Ctrl</span> + <span className="kbd">K</span> or pick an app from the taskbar
          </div>
          <div className="show-on-phone">Tap an app below to get started</div>
        </div>
      )}
      <main id="main-content" style={{ position: "fixed", inset: 0, zIndex: "var(--z-window)" as unknown as number }}>
        {windows.map((win) => {
          const Component = APP_COMPONENTS[win.id];
          // Unknown app id (stale session state from an older/newer bundle):
          // skip it instead of crashing the whole desktop.
          if (!Component) return null;
          return (
            <Window key={win.id} win={win}>
              <Suspense fallback={<div className="app-loading" style={{ padding: 24, opacity: 0.6 }}>Loading…</div>}>
                <Component />
              </Suspense>
            </Window>
          );
        })}
      </main>
      <Dock />
      <DemoBanner />
      {overlays}
    </>
  );
}
