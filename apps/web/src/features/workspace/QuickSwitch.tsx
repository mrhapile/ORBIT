import { ArrowRight, Folder, Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Project } from "../../api/client";
import { workspaceViews, type WorkspaceView } from "./views";

export function QuickSwitch({
  projects,
  onNavigate,
  onProject,
  onClose,
}: {
  projects: Project[];
  onNavigate: (view: WorkspaceView) => void;
  onProject: (id: string) => void;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [highlighted, setHighlighted] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const buttons = useRef<Array<HTMLButtonElement | null>>([]);
  const options = [
    ...workspaceViews.map((view) => ({
      id: view.id,
      label: view.label,
      type: "View",
      icon: view.icon,
      select: () => onNavigate(view.id),
    })),
    ...projects.map((project) => ({
      id: project.project_id,
      label: project.name,
      type: "Project",
      icon: Folder,
      select: () => onProject(project.project_id),
    })),
  ].filter((option) =>
    `${option.label} ${option.id}`.toLowerCase().includes(query.trim().toLowerCase()),
  );
  const selected = Math.min(highlighted, Math.max(0, options.length - 1));
  useEffect(() => {
    const previous = document.activeElement;
    const element = dialog.current;
    if (element && !element.open) element.showModal();
    input.current?.focus();
    return () => {
      if (element?.open) element.close();
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus();
    };
  }, []);
  function choose(index: number) {
    const option = options[index];
    if (!option) return;
    option.select();
    onClose();
  }
  return (
    <dialog
      ref={dialog}
      className="quick-switch"
      aria-label="Quick switch"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="quick-switch-search">
        <Search size={20} aria-hidden="true" />
        <input
          ref={input}
          aria-label="Search views and projects"
          placeholder="Jump to a view or project…"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setHighlighted(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
              event.preventDefault();
              const next = Math.max(
                0,
                Math.min(options.length - 1, selected + (event.key === "ArrowDown" ? 1 : -1)),
              );
              setHighlighted(next);
              buttons.current[next]?.scrollIntoView({ block: "nearest" });
            } else if (event.key === "Enter") {
              event.preventDefault();
              choose(selected);
            }
          }}
        />
        <button
          type="button"
          className="icon-button"
          aria-label="Close quick switch"
          onClick={onClose}
        >
          <X size={17} />
        </button>
      </div>
      <div className="quick-switch-results">
        {options.length ? (
          options.map(({ id, label, type, icon: Icon }, index) => (
            <button
              key={id}
              ref={(element) => {
                buttons.current[index] = element;
              }}
              type="button"
              data-highlighted={index === selected}
              onMouseEnter={() => setHighlighted(index)}
              onClick={() => choose(index)}
            >
              <Icon size={18} aria-hidden="true" />
              <span>{label}</span>
              <small>{type}</small>
              <ArrowRight size={15} aria-hidden="true" />
            </button>
          ))
        ) : (
          <p className="muted">No matching views or projects.</p>
        )}
      </div>
      <div className="quick-switch-footer">↑ ↓ Navigate · Enter open · Esc close</div>
    </dialog>
  );
}
