import { Clock3, LibraryBig, MessageSquare, MessagesSquare, Network, Plug } from "lucide-react";

export const workspaceViews = [
  {
    id: "ask",
    label: "Ask Continuum",
    description: "Find the approved decision, why it changed, and the evidence behind it.",
    icon: MessageSquare,
  },
  {
    id: "chat",
    label: "Conversation",
    description: "Ask in everyday language and explore the evidence with follow-up questions.",
    icon: MessagesSquare,
  },
  {
    id: "decisions",
    label: "Decision Explorer",
    description: "Browse approved decisions and their supporting records.",
    icon: LibraryBig,
  },
  {
    id: "timeline",
    label: "Time Machine",
    description: "Reconstruct the decision history at a selected point in time.",
    icon: Clock3,
  },
  {
    id: "graph",
    label: "Knowledge Graph",
    description: "Explore connections between projects, evidence and people.",
    icon: Network,
  },
  {
    id: "connectors",
    label: "Connectors",
    description: "Authorize read-only connections to your organizational sources.",
    icon: Plug,
  },
] as const;

export type WorkspaceView = (typeof workspaceViews)[number]["id"];

export function readWorkspaceView(): WorkspaceView {
  if (window.location.pathname !== "/app") return "ask";
  const requested = window.location.hash.slice(1);
  return workspaceViews.find((view) => view.id === requested)?.id ?? "ask";
}
