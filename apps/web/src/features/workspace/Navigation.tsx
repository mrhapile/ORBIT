import { workspaceViews, type WorkspaceView } from "./views";

const compactLabels: Record<WorkspaceView, string> = {
  ask: "Ask",
  chat: "Chat",
  decisions: "Decisions",
  timeline: "Timeline",
  graph: "Graph",
  connectors: "Connect",
};

export function Navigation({
  current,
  onNavigate,
  mobile = false,
}: {
  current: WorkspaceView;
  onNavigate: (view: WorkspaceView) => void;
  mobile?: boolean;
}) {
  return (
    <nav
      className={mobile ? "mobile-navigation" : "sidebar-nav"}
      aria-label={mobile ? "Mobile workspace navigation" : "Main navigation"}
    >
      {!mobile && <p className="nav-label">WORKSPACE</p>}
      {workspaceViews.map(({ id, label, icon: Icon }) => (
        <button
          key={id}
          type="button"
          className={"nav-item" + (id === current ? " nav-item-active" : "")}
          aria-current={id === current ? "page" : undefined}
          aria-label={id === "ask" ? "Open Ask Continuum" : label}
          title={label}
          onClick={() => onNavigate(id)}
        >
          <Icon size={19} aria-hidden="true" />
          <span>{mobile ? compactLabels[id] : label}</span>
        </button>
      ))}
    </nav>
  );
}
