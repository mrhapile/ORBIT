import type { EvidenceContext, EvidenceReference, Project } from "../../api/client";

export type OpenEvidence = (
  reference: EvidenceReference,
  context: EvidenceContext,
  trigger: HTMLButtonElement,
) => void;

export type ExplorerProps = {
  project: Project;
  asOf: string;
  onSessionExpired: () => void;
  openEvidence: OpenEvidence;
  clearPreview: () => void;
};

export const decisionTopics = [
  "release window",
  "retention period",
  "review requirement",
  "retry limit",
  "support coverage",
  "pilot size",
  "approval owner",
  "export format",
  "rollout region",
  "fallback policy",
] as const;

export function titleCase(value: string): string {
  return value.charAt(0).toUpperCase() + value.slice(1);
}
