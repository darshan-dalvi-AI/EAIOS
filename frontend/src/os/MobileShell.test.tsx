/* K-OS on a phone must behave like an app, not a shrunken desktop.

   What these pin down, each one a real failure seen on an Android phone:
   - side panels covered the whole app (Agents, Automations, SQL, Traces,
     Studio showed only their list, never the content);
   - the back button closed K-OS from anywhere;
   - there was no single place to ask, upload or find an app. */
import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

// The real apps fetch data and draw charts; the shell only needs placeholders.
vi.mock("./appComponents", async () => {
  const React = await import("react");
  const make = (id: string) => () => React.createElement("div", { "data-testid": `app-${id}` }, id);
  const ids = ["chat", "knowledge", "agents", "graph", "automations", "traces", "search", "tasks", "notes",
    "learn", "write", "sql", "analytics", "dashboards", "studio", "connectors", "meeting", "video", "code",
    "admin", "terminal", "settings"];
  return { APP_COMPONENTS: Object.fromEntries(ids.map((id) => [id, make(id)])) };
});

import MobileShell from "./MobileShell";
import { pushBack } from "../lib/phone";
import { useOS } from "../store";

const user = { id: "u1", email: "asha@acme.test", full_name: "Asha Rao", role: "admin" as const, avatar_hue: 200 };

function reset() {
  useOS.setState({
    windows: [], topZ: 100, spawned: 0, user, orgName: "Acme", chatDraft: "", pendingUploads: [],
    liveFeed: [], demo: false, phase: "desktop",
  });
}

const activeApp = () => {
  const ws = useOS.getState().windows.filter((w) => !w.minimized);
  return ws.reduce((a, b) => (b.z > a.z ? b : a)).id;
};

beforeEach(reset);

describe("the phone shell", () => {
  it("opens home (AI Chat) full screen with a header and the navigation capsule", () => {
    render(<MobileShell />);
    expect(activeApp()).toBe("chat");
    expect(screen.getByRole("navigation", { name: "Primary" })).toBeTruthy();
    expect(document.querySelector(".m-head-title b")?.textContent).toBe("AI Chat");
    expect(screen.getByLabelText("Ask K-OS or open any app")).toBeTruthy();
  });

  it("switches apps from the capsule and shows one app at a time", () => {
    render(<MobileShell />);
    fireEvent.click(screen.getByRole("button", { name: "Tasks" }));
    expect(activeApp()).toBe("tasks");
    const sections = [...document.querySelectorAll("section.m-app")];
    expect(sections.filter((s) => !s.hasAttribute("hidden")).map((s) => s.getAttribute("data-app"))).toEqual(["tasks"]);
  });

  it("sends a question typed into the Orb to the AI", () => {
    render(<MobileShell />);
    fireEvent.click(screen.getByRole("button", { name: "Knowledge" }));
    fireEvent.click(screen.getByLabelText("Ask K-OS or open any app"));
    const box = screen.getByLabelText("Ask K-OS or find an app");
    fireEvent.change(box, { target: { value: "What is our leave policy?" } });
    fireEvent.submit(box.closest("form")!);
    expect(useOS.getState().chatDraft).toBe("What is our leave policy?");
    expect(activeApp()).toBe("chat");
    expect(screen.queryByRole("dialog", { name: "Ask or open an app" })).toBeNull();
  });

  it("opens an app when its name is typed into the Orb", () => {
    render(<MobileShell />);
    fireEvent.click(screen.getByLabelText("Ask K-OS or open any app"));
    const box = screen.getByLabelText("Ask K-OS or find an app");
    fireEvent.change(box, { target: { value: "sql studio" } });
    fireEvent.submit(box.closest("form")!);
    expect(activeApp()).toBe("sql");
    expect(useOS.getState().chatDraft).toBe("");
  });

  it("hands files picked in the Orb to Knowledge for upload", () => {
    render(<MobileShell />);
    fireEvent.click(screen.getByLabelText("Ask K-OS or open any app"));
    const input = document.querySelector<HTMLInputElement>('.m-launch input[type="file"][multiple]')!;
    const file = new File(["hello"], "policy.txt", { type: "text/plain" });
    fireEvent.change(input, { target: { files: [file] } });
    expect(useOS.getState().pendingUploads.map((f) => f.name)).toEqual(["policy.txt"]);
    expect(activeApp()).toBe("knowledge");
  });

  it("turns a side panel into a drawer the header opens and closes", () => {
    render(<MobileShell />);
    act(() => useOS.getState().open("automations"));
    const pill = screen.getByLabelText("Show Workflows");
    const section = document.querySelector('section[data-app="automations"]')!;
    expect(section.classList.contains("side-open")).toBe(false);
    fireEvent.click(pill);
    expect(section.classList.contains("side-open")).toBe(true);
    // Tapping the dimmed area closes it.
    fireEvent.click(section);
    expect(section.classList.contains("side-open")).toBe(false);
  });

  it("puts a right-hand panel (Agents' live activity) on the right", () => {
    render(<MobileShell />);
    act(() => useOS.getState().open("agents"));
    expect(document.querySelector('section[data-app="agents"]')!.classList.contains("drawer-right")).toBe(true);
  });

  it("keeps only a handful of apps alive in the background", () => {
    render(<MobileShell />);
    for (const id of ["knowledge", "tasks", "notes", "search", "graph", "sql", "traces", "settings"] as const) {
      act(() => useOS.getState().open(id));
    }
    expect(useOS.getState().windows.length).toBeLessThanOrEqual(6);
    expect(activeApp()).toBe("settings");
  });
});

describe("the back button", () => {
  it("runs the newest handler", () => {
    const first = vi.fn(), second = vi.fn();
    pushBack(first);
    pushBack(second);
    act(() => { window.dispatchEvent(new PopStateEvent("popstate")); });
    expect(second).toHaveBeenCalledTimes(1);
    expect(first).not.toHaveBeenCalled();
  });

  it("skips a layer that was already closed from the screen", () => {
    const back = vi.spyOn(history, "back").mockImplementation(() => {});
    const stale = vi.fn();
    const release = pushBack(stale);
    release();
    act(() => { window.dispatchEvent(new PopStateEvent("popstate")); });
    expect(stale).not.toHaveBeenCalled();
    expect(back).toHaveBeenCalled();          // steps past the dead entry
    back.mockRestore();
  });

  it("returns home from another app instead of leaving K-OS", () => {
    render(<MobileShell />);
    fireEvent.click(screen.getByRole("button", { name: "Notes" }));
    expect(activeApp()).toBe("notes");
    act(() => { window.dispatchEvent(new PopStateEvent("popstate")); });
    expect(activeApp()).toBe("chat");
  });

  it("closes an open sheet before anything else", () => {
    render(<MobileShell />);
    fireEvent.click(screen.getByLabelText("Your account"));
    expect(screen.getByRole("dialog", { name: "Your account" })).toBeTruthy();
    act(() => { window.dispatchEvent(new PopStateEvent("popstate")); });
    expect(screen.queryByRole("dialog", { name: "Your account" })).toBeNull();
    expect(activeApp()).toBe("chat");
  });
});

describe("every side panel has a phone layout", () => {
  it("marks each app's side panel as a drawer or a sheet", () => {
    // An unmarked .app-sidebar is exactly what covered whole apps on phones.
    const files = import.meta.glob("../apps/*.tsx", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
    const bare = Object.entries(files).flatMap(([file, src]) =>
      (src.match(/className="app-sidebar[^"]*"/g) ?? [])
        .filter((c) => !/\bm-(drawer|sheet)\b/.test(c))
        .map((c) => `${file}: ${c}`));
    expect(Object.keys(files).length).toBeGreaterThan(10);
    expect(bare).toEqual([]);
  });
});
