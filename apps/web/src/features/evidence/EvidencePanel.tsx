import { Clock3, FileText, MessageSquare, ShieldCheck, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { EvidenceReference, SourceView } from "../../api/client";
import { ErrorNotice, Loading } from "../../ui/Feedback";
import { displayIst } from "../../ui/time";

export type PreviewState =
  | { kind: "loading"; citation: EvidenceReference }
  | { kind: "ready"; citation: EvidenceReference; source: SourceView }
  | { kind: "error"; citation: EvidenceReference; message: string };

function useDesktop(): boolean {
  const [desktop, setDesktop] = useState(() => window.matchMedia("(min-width: 1200px)").matches);
  useEffect(() => {
    const media = window.matchMedia("(min-width: 1200px)");
    const update = () => setDesktop(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return desktop;
}

export function EvidencePanel({
  preview,
  onClose,
  onRetry,
}: {
  preview: PreviewState;
  onClose: () => void;
  onRetry: () => void;
}) {
  const desktop = useDesktop();
  const dialog = useRef<HTMLDialogElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const element = dialog.current;
    if (!desktop && element && !element.open) element.showModal();
    closeButton.current?.focus();
    return () => {
      if (element?.open) element.close();
    };
  }, [desktop]);

  const content = (
    <>
      <header className="evidence-header">
        <div>
          <p>SUPPORTING EVIDENCE</p>
          <h2 id="source-preview-title">Source preview</h2>
        </div>
        <button
          type="button"
          className="icon-button"
          aria-label="Close source preview"
          onClick={onClose}
          ref={closeButton}
        >
          <X size={21} aria-hidden="true" />
        </button>
      </header>
      <div className="evidence-content">
        <div className="source-id">
          {preview.citation.source_type === "meeting" ? (
            <MessageSquare size={18} aria-hidden="true" />
          ) : (
            <FileText size={18} aria-hidden="true" />
          )}
          <span className="mono">{preview.citation.source_id}</span>
        </div>
        {preview.kind === "loading" && <Loading label="Loading source…" />}
        {preview.kind === "error" && <ErrorNotice message={preview.message} retry={onRetry} />}
        {preview.kind === "ready" && (
          <>
            <h3 className="source-title">{preview.source.title}</h3>
            {preview.source.state && (
              <span
                className={
                  "source-state" +
                  (preview.source.state === "Approved"
                    ? " source-state-approved"
                    : preview.source.state === "Unapproved"
                      ? " source-state-unapproved"
                      : "")
                }
              >
                {preview.source.state}
              </span>
            )}
            <dl className="source-details">
              <div>
                <dt>Type</dt>
                <dd className="capitalize">{preview.source.kind}</dd>
              </div>
              <div>
                <dt>Recorded</dt>
                <dd>
                  <Clock3 size={15} aria-hidden="true" /> {displayIst(preview.source.timestamp)}
                </dd>
              </div>
              <div>
                <dt>Recorded by</dt>
                <dd>
                  {preview.source.actor_name}{" "}
                  <span className="mono">{preview.source.actor_id}</span>
                </dd>
              </div>
              <div>
                <dt>Visibility</dt>
                <dd>
                  <ShieldCheck size={15} aria-hidden="true" /> {preview.source.visibility}
                </dd>
              </div>
            </dl>
            <div className="source-excerpt">
              <h3>Excerpt</h3>
              {preview.source.excerpt !== null ? (
                <blockquote>{preview.source.excerpt}</blockquote>
              ) : (
                <p className="muted">A preview is unavailable for this source.</p>
              )}
              {preview.source.excerpt_truncated && <p className="muted">Excerpt shortened.</p>}
            </div>
          </>
        )}
      </div>
    </>
  );

  if (desktop)
    return (
      <aside
        className="evidence-panel"
        aria-labelledby="source-preview-title"
        onKeyDown={(event) => {
          if (event.key === "Escape") onClose();
        }}
      >
        {content}
      </aside>
    );
  return (
    <dialog
      ref={dialog}
      className="evidence-dialog"
      aria-labelledby="source-preview-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      {content}
    </dialog>
  );
}
