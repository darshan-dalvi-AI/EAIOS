import {
  Activity,
  BarChart3,
  Bot,
  Cloud,
  Code2,
  Database,
  FolderSearch,
  GraduationCap,
  NotebookPen,
  PenLine,
  LayoutDashboard,
  MessageSquare,
  Mic,
  Search,
  Settings,
  Share2,
  SquareKanban,
  ShieldCheck,
  TerminalSquare,
  Video,
  Wand2,
  Workflow,
  type LucideIcon,
} from "lucide-react";
import type { AppId } from "../types";

export const APP_META: Record<AppId, { name: string; hue: number; Icon: LucideIcon; tagline: string }> = {
  chat:        { name: "AI Chat",     hue: 200, Icon: MessageSquare,  tagline: "Multi-agent enterprise assistant" },
  knowledge:   { name: "Knowledge",   hue: 155, Icon: FolderSearch,   tagline: "Documents & RAG pipeline" },
  agents:      { name: "Agents",      hue: 265, Icon: Bot,            tagline: "Agent fleet & live activity" },
  graph:       { name: "Graph",       hue: 175, Icon: Share2,         tagline: "Knowledge graph explorer" },
  automations: { name: "Automations", hue: 95,  Icon: Workflow,       tagline: "Visual workflow builder" },
  traces:      { name: "Traces",      hue: 320, Icon: Activity,       tagline: "Observability & span waterfalls" },
  sql:         { name: "SQL Studio",  hue: 130, Icon: Database,       tagline: "Natural language database assistant" },
  search:      { name: "Search",      hue: 210, Icon: Search,         tagline: "One query across everything" },
  tasks:       { name: "Tasks",       hue: 120, Icon: SquareKanban,   tagline: "Kanban — auto-fed from meetings" },
  analytics:   { name: "Analytics",   hue: 38,  Icon: BarChart3,      tagline: "Usage metrics & insights" },
  dashboards:  { name: "Dashboards",  hue: 260, Icon: LayoutDashboard, tagline: "Natural-language BI charts" },
  studio:      { name: "Agent Studio", hue: 285, Icon: Wand2,         tagline: "Build custom AI agents, no code" },
  connectors:  { name: "Connectors",  hue: 175, Icon: Cloud,          tagline: "Gmail, Drive & more → knowledge" },
  meeting:     { name: "Meeting",     hue: 15,  Icon: Mic,            tagline: "Record → transcript → minutes" },
  video:       { name: "Video Call",  hue: 340, Icon: Video,          tagline: "AI video calls — captions, MoM, effects" },
  code:        { name: "Code",        hue: 205, Icon: Code2,          tagline: "Collaborative code editing, live" },
  notes:       { name: "Notes",       hue: 48,  Icon: NotebookPen,    tagline: "Private notes & saved links" },
  learn:       { name: "Learn",       hue: 300, Icon: GraduationCap,  tagline: "Quizzes & flashcards from your docs" },
  write:       { name: "Write",       hue: 12,  Icon: PenLine,        tagline: "Make any text clear & readable" },
  admin:       { name: "Admin",       hue: 350, Icon: ShieldCheck,    tagline: "Users, audit, models" },
  terminal:    { name: "Terminal",    hue: 220, Icon: TerminalSquare, tagline: "K-OS shell" },
  settings:    { name: "Settings",    hue: 285, Icon: Settings,       tagline: "System preferences" },
};

export const APP_ORDER: AppId[] = [
  "chat", "search", "knowledge", "connectors", "agents", "studio", "graph", "automations", "traces",
  "sql", "analytics", "dashboards", "tasks", "notes", "learn", "write", "code", "meeting", "video", "admin",
  "terminal", "settings",
];

export function AppTile({ id, size = "" }: { id: AppId; size?: "" | "sm" | "md" }) {
  const { hue, Icon, name } = APP_META[id];
  const iconSize = size === "sm" ? 12 : size === "md" ? 17 : 24;
  return (
    <div className={`app-icon ${size}`} style={{ "--hue": hue } as React.CSSProperties} role="img" aria-label={name}>
      <Icon size={iconSize} strokeWidth={2.2} />
    </div>
  );
}
