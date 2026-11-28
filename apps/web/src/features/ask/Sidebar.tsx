import { LogOut, MessageSquare, Folder, ChevronRight, ShieldCheck } from "lucide-react";
import type { Project, Session } from "../../api/client";
import { Brand } from "../../ui/Brand";

type Props = {
  session: Session;
  projects: Project[];
  projectId: string | null;
  onSelect: (projectId: string) => void;
  onSignOut: () => void;
};

export function Sidebar({ session, projects, projectId, onSelect, onSignOut }: Props) {
  return (
    <aside className="sidebar" aria-label="Workspace navigation">
      <div className="sidebar-brand">
        <Brand />
      </div>
      <nav className="sidebar-nav" aria-label="Main navigation">
        <p className="nav-label">WORKSPACE</p>
        <div className="nav-item nav-item-active" aria-current="page">
          <MessageSquare size={19} aria-hidden="true" /> Ask Continuum
        </div>
      </nav>
      <div className="sidebar-projects">
        <div className="nav-label project-label">
          <span>PROJECTS</span>
          <span>{projects.length}</span>
        </div>
        <div className="project-list">
          {projects.map((project) => (
            <button
              type="button"
              key={project.project_id}
              className={
                "project-link" + (projectId === project.project_id ? " project-link-active" : "")
              }
              onClick={() => onSelect(project.project_id)}
              aria-pressed={projectId === project.project_id}
            >
              <Folder size={16} aria-hidden="true" />
              <span>{project.name}</span>
              {projectId === project.project_id && <ChevronRight size={14} aria-hidden="true" />}
            </button>
          ))}
          {projects.length === 0 && <p className="sidebar-empty">No projects in this context.</p>}
        </div>
      </div>
      <div className="sidebar-footer">
        <div className="identity">
          <div className="avatar" aria-hidden="true">
            {session.username.slice(0, 2).toUpperCase()}
          </div>
          <div className="identity-text">
            <strong>{session.username}</strong>
            <small>
              <ShieldCheck size={13} aria-hidden="true" /> {session.role}
            </small>
          </div>
        </div>
        <button type="button" className="sign-out" onClick={onSignOut}>
          <LogOut size={17} aria-hidden="true" /> Sign out
        </button>
      </div>
    </aside>
  );
}
