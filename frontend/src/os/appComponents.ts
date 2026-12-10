import { lazy, type ComponentType, type LazyExoticComponent } from "react";
import type { AppId } from "../types";

// Each app is a separate chunk, fetched the first time it opens rather than
// baked into the initial bundle. Shared by the desktop (windows) and the phone
// shell (full-screen pages) so both open exactly the same apps.
export const APP_COMPONENTS: Record<AppId, LazyExoticComponent<ComponentType>> = {
  chat: lazy(() => import("../apps/ChatApp")),
  knowledge: lazy(() => import("../apps/KnowledgeApp")),
  agents: lazy(() => import("../apps/AgentsApp")),
  graph: lazy(() => import("../apps/GraphApp")),
  automations: lazy(() => import("../apps/AutomationsApp")),
  traces: lazy(() => import("../apps/TracesApp")),
  search: lazy(() => import("../apps/SearchApp")),
  tasks: lazy(() => import("../apps/TasksApp")),
  notes: lazy(() => import("../apps/NotesApp")),
  learn: lazy(() => import("../apps/LearnApp")),
  write: lazy(() => import("../apps/WriteApp")),
  sql: lazy(() => import("../apps/SQLApp")),
  analytics: lazy(() => import("../apps/AnalyticsApp")),
  dashboards: lazy(() => import("../apps/DashboardsApp")),
  studio: lazy(() => import("../apps/StudioApp")),
  connectors: lazy(() => import("../apps/ConnectorsApp")),
  meeting: lazy(() => import("../apps/MeetingApp")),
  video: lazy(() => import("../apps/VideoApp")),
  code: lazy(() => import("../apps/CodeApp")),
  admin: lazy(() => import("../apps/AdminApp")),
  terminal: lazy(() => import("../apps/TerminalApp")),
  settings: lazy(() => import("../apps/SettingsApp")),
};
