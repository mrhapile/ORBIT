import type { components } from "./schema";

type Schemas = components["schemas"];
export type ViewerRole = "Staff" | "Manager" | "External";
export type Session = Omit<Schemas["SessionResponse"], "role"> & { role: ViewerRole };
export type Project = Schemas["Project"];
export type DecisionAnswer = Schemas["DecisionAnswer"];
export type Citation = Schemas["Citation"];
export type QueryRequest = Schemas["QueryRequest"];
export type ChatRequest = Schemas["ChatRequest"];
export type ConversationAnswer = Schemas["ConversationAnswer"];
export type ConversationContext = NonNullable<ChatRequest["context"]>;
export type SourceView = Schemas["SourceView"];
export type DecisionCatalog = Schemas["DecisionCatalog"];
export type DecisionSummary = Schemas["DecisionSummary"];
export type HistoryView = Schemas["HistoryView"];
export type HistoryVersion = Schemas["HistoryVersion"];
export type GraphView = Schemas["GraphView"];
export type GraphNode = Schemas["GraphNode"];
export type GraphRelationship = Schemas["GraphRelationship"];
export type EvidenceReference = Pick<Citation, "source_id" | "source_type">;

export type EvidenceContext = {
  projectId: string;
  asOf: string;
  snapshotId: string;
};

const API = "/api/v1";
const roles = new Set(["Staff", "Manager", "External"]);
const answerStatuses = new Set([
  "answered",
  "partial",
  "ambiguous",
  "insufficient_evidence",
  "needs_clarification",
  "unavailable",
]);

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly requestId?: string,
  ) {
    super("Request failed");
    this.name = "ApiError";
  }
}

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isSession(value: unknown): value is Session {
  return (
    object(value) &&
    typeof value.username === "string" &&
    typeof value.role === "string" &&
    roles.has(value.role)
  );
}

function isProject(value: unknown): value is Project {
  return object(value) && typeof value.project_id === "string" && typeof value.name === "string";
}

function isCitation(value: unknown): value is Citation {
  return (
    object(value) &&
    ["source_id", "source_type", "relationship", "timestamp"].every(
      (key) => typeof value[key] === "string",
    )
  );
}

function isAnswer(value: unknown): value is DecisionAnswer {
  if (
    !object(value) ||
    typeof value.status !== "string" ||
    !answerStatuses.has(value.status) ||
    typeof value.message !== "string" ||
    typeof value.as_of !== "string"
  )
    return false;
  const optional = [
    "project_id",
    "project",
    "topic",
    "value",
    "previous_value",
    "business_reason",
    "business_reason_source_id",
    "selection_reason",
    "author_id",
    "author_name",
    "effective_at",
    "snapshot_id",
  ];
  if (!optional.every((key) => value[key] == null || typeof value[key] === "string")) return false;
  const arraysValid =
    (value.citations === undefined ||
      (Array.isArray(value.citations) && value.citations.every(isCitation))) &&
    (value.alternatives === undefined ||
      (Array.isArray(value.alternatives) &&
        value.alternatives.every(
          (item: unknown) =>
            object(item) && typeof item.value === "string" && typeof item.source_id === "string",
        )));
  if (!arraysValid) return false;
  if (value.status === "unavailable") {
    return (
      optional.every((key) => value[key] == null) &&
      (!Array.isArray(value.citations) || value.citations.length === 0) &&
      (!Array.isArray(value.alternatives) || value.alternatives.length === 0)
    );
  }
  if (value.status === "answered" || value.status === "partial") {
    return (
      typeof value.value === "string" &&
      Boolean(value.value) &&
      typeof value.project_id === "string" &&
      typeof value.topic === "string" &&
      Array.isArray(value.citations) &&
      value.citations.length > 0
    );
  }
  return true;
}

function isSource(value: unknown): value is SourceView {
  return (
    object(value) &&
    [
      "source_id",
      "project_id",
      "kind",
      "title",
      "timestamp",
      "actor_id",
      "actor_name",
      "visibility",
      "as_of",
      "snapshot_id",
    ].every((key) => typeof value[key] === "string") &&
    (value.state === null || typeof value.state === "string") &&
    (value.excerpt === null || typeof value.excerpt === "string") &&
    typeof value.excerpt_truncated === "boolean"
  );
}

function scopedView(value: unknown): value is Record<string, unknown> & {
  project_id: string;
  as_of: string;
  snapshot_id: string;
} {
  return (
    object(value) &&
    typeof value.project_id === "string" &&
    typeof value.as_of === "string" &&
    typeof value.snapshot_id === "string" &&
    Number.isFinite(Date.parse(value.as_of))
  );
}

function isDecisionCatalog(value: unknown): value is DecisionCatalog {
  return (
    scopedView(value) &&
    Array.isArray(value.decisions) &&
    value.decisions.every((entry: unknown) => {
      if (
        !object(entry) ||
        typeof entry.topic !== "string" ||
        !["answered", "partial", "ambiguous"].includes(String(entry.status))
      )
        return false;
      const fields = ["value", "source_id", "effective_at", "business_reason", "author_name"];
      if (!fields.every((field) => entry[field] === null || typeof entry[field] === "string"))
        return false;
      if (entry.status === "ambiguous") return fields.every((field) => entry[field] === null);
      return (
        typeof entry.value === "string" &&
        typeof entry.source_id === "string" &&
        typeof entry.effective_at === "string" &&
        Date.parse(entry.effective_at) <= Date.parse(value.as_of)
      );
    })
  );
}

function isHistory(value: unknown): value is HistoryView {
  if (
    !scopedView(value) ||
    typeof value.topic !== "string" ||
    !["answered", "partial", "ambiguous", "insufficient_evidence"].includes(String(value.status)) ||
    !Array.isArray(value.versions) ||
    typeof value.total !== "number" ||
    typeof value.offset !== "number" ||
    typeof value.limit !== "number" ||
    ![value.total, value.offset, value.limit].every(Number.isInteger) ||
    value.total < 0 ||
    value.offset < 0 ||
    value.limit < 1 ||
    value.limit > 50 ||
    value.versions.length > value.limit
  )
    return false;
  const ids = new Set<string>();
  return value.versions.every((entry: unknown) => {
    if (
      !object(entry) ||
      typeof entry.source_id !== "string" ||
      ids.has(entry.source_id) ||
      typeof entry.value !== "string" ||
      typeof entry.effective_at !== "string" ||
      !(Date.parse(entry.effective_at) <= Date.parse(value.as_of)) ||
      !["active", "historical", "competing"].includes(String(entry.state)) ||
      !(entry.business_reason === null || typeof entry.business_reason === "string") ||
      !(entry.previous_source_id === null || typeof entry.previous_source_id === "string")
    )
      return false;
    ids.add(entry.source_id);
    return true;
  });
}

function isGraph(value: unknown): value is GraphView {
  if (
    !scopedView(value) ||
    !Array.isArray(value.nodes) ||
    !Array.isArray(value.edges) ||
    typeof value.truncated !== "boolean" ||
    value.nodes.length > 200 ||
    value.edges.length > 500
  )
    return false;
  const nodes = new Map<string, string>();
  for (const node of value.nodes) {
    if (
      !object(node) ||
      typeof node.id !== "string" ||
      nodes.has(node.id) ||
      typeof node.label !== "string" ||
      typeof node.kind !== "string" ||
      !["project", "person", "document", "message", "meeting"].includes(node.kind)
    )
      return false;
    nodes.set(node.id, node.kind);
  }
  if (nodes.get(value.project_id) !== "project") return false;
  return value.edges.every(
    (edge: unknown) =>
      object(edge) &&
      typeof edge.source_id === "string" &&
      nodes.has(edge.source_id) &&
      typeof edge.target_id === "string" &&
      nodes.has(edge.target_id) &&
      typeof edge.evidence_id === "string" &&
      ["document", "message", "meeting"].includes(nodes.get(edge.evidence_id) ?? "") &&
      typeof edge.relation === "string" &&
      typeof edge.derivation === "string",
  );
}

function checkContext(
  result: { project_id: string; as_of: string },
  projectId: string,
  asOf: string,
) {
  if (result.project_id !== projectId || Date.parse(result.as_of) !== Date.parse(asOf)) {
    throw new Error("Response context mismatch");
  }
}

async function response(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  const result = await fetch(API + path, {
    ...init,
    credentials: "same-origin",
    cache: "no-store",
    headers,
  });
  if (!result.ok)
    throw new ApiError(result.status, result.headers.get("X-Request-ID") ?? undefined);
  return result;
}

async function checked<T>(
  path: string,
  guard: (value: unknown) => value is T,
  init: RequestInit = {},
): Promise<T> {
  const result = await response(path, init);
  const body: unknown = await result.json();
  if (!guard(body)) throw new Error("Invalid API response");
  return body;
}

function jsonPost(body: unknown, signal: AbortSignal): RequestInit {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  };
}

export function getSession(signal: AbortSignal): Promise<Session> {
  return checked("/session", isSession, { signal });
}

export function signIn(username: string, password: string, signal: AbortSignal): Promise<Session> {
  const body: Schemas["LoginRequest"] = { username, password };
  return checked("/session", isSession, jsonPost(body, signal));
}

export async function signOut(signal: AbortSignal): Promise<void> {
  await response("/session", { method: "DELETE", signal });
}

export type ConnectorStatus = Schemas["ConnectorStatus"];
export type ConnectorProvider = ConnectorStatus["provider"];
export type GmailSearchResult = Schemas["GmailSearchResponse"];

export async function searchGmail(
  body: Schemas["GmailSearchRequest"],
  signal: AbortSignal,
): Promise<GmailSearchResult> {
  const result = await checked(
    "/connectors/gmail/search",
    (value): value is GmailSearchResult =>
      object(value) &&
      value.provider === "gmail" &&
      typeof value.as_of === "string" &&
      typeof value.scanned === "number" &&
      Number.isInteger(value.scanned) &&
      value.scanned >= 0 &&
      value.scanned <= 20 &&
      typeof value.skipped === "number" &&
      Number.isInteger(value.skipped) &&
      value.skipped >= 0 &&
      value.skipped <= value.scanned &&
      typeof value.limited === "boolean" &&
      Array.isArray(value.hits) &&
      value.hits.length <= 10 &&
      value.hits.every(
        (hit) =>
          object(hit) &&
          typeof hit.source_id === "string" &&
          typeof hit.occurred_at === "string" &&
          Number.isFinite(Date.parse(hit.occurred_at)) &&
          Date.parse(hit.occurred_at) <= Date.parse(body.as_of) &&
          typeof hit.title === "string" &&
          typeof hit.excerpt === "string" &&
          typeof hit.truncated === "boolean" &&
          typeof hit.matched_terms === "number" &&
          Number.isInteger(hit.matched_terms) &&
          hit.matched_terms > 0,
      ),
    jsonPost(body, signal),
  );
  if (Date.parse(result.as_of) !== Date.parse(body.as_of))
    throw new Error("Response context mismatch");
  return result;
}

export function connectorStatus(
  provider: ConnectorProvider,
  signal: AbortSignal,
): Promise<ConnectorStatus> {
  return checked(
    `/connectors/${provider}`,
    (value): value is ConnectorStatus =>
      object(value) &&
      value.provider === provider &&
      typeof value.configured === "boolean" &&
      (value.account === null || typeof value.account === "string") &&
      (value.origin == null || typeof value.origin === "string"),
    { signal },
  );
}

export async function startConnector(
  provider: ConnectorProvider,
  signal: AbortSignal,
): Promise<string> {
  const result = await checked(
    `/connectors/${provider}/start`,
    (value): value is Schemas["AuthorizationStart"] =>
      object(value) && typeof value.authorization_url === "string",
    { method: "POST", signal },
  );
  const url = new URL(result.authorization_url);
  const expected = new URL(
    {
      gmail: "https://accounts.google.com/o/oauth2/v2/auth",
      slack: "https://slack.com/oauth/v2/authorize",
      jira: "https://auth.atlassian.com/authorize",
    }[provider],
  );
  if (
    url.origin !== expected.origin ||
    url.pathname !== expected.pathname ||
    url.username ||
    url.password
  ) {
    throw new Error("Invalid authorization URL");
  }
  return url.href;
}

export async function disconnectConnector(
  provider: ConnectorProvider,
  signal: AbortSignal,
): Promise<void> {
  await response(`/connectors/${provider}`, { method: "DELETE", signal });
}

export async function getProjects(asOf: string, signal: AbortSignal): Promise<Project[]> {
  const result = await checked(
    "/projects?" + new URLSearchParams({ as_of: asOf }),
    (value): value is Schemas["ProjectView"] =>
      object(value) &&
      typeof value.as_of === "string" &&
      Array.isArray(value.projects) &&
      value.projects.every(isProject),
    { signal },
  );
  if (Date.parse(result.as_of) !== Date.parse(asOf)) throw new Error("Response context mismatch");
  return result.projects;
}

export async function ask(question: QueryRequest, signal: AbortSignal): Promise<DecisionAnswer> {
  const result = await checked("/query", isAnswer, jsonPost(question, signal));
  if (
    Date.parse(result.as_of) !== Date.parse(question.as_of) ||
    (question.project_id && result.project_id && question.project_id !== result.project_id)
  ) {
    throw new Error("Response context mismatch");
  }
  return result;
}

export async function chat(
  question: ChatRequest,
  signal: AbortSignal,
): Promise<ConversationAnswer> {
  const result = await checked(
    "/chat",
    (value): value is ConversationAnswer => {
      if (
        !object(value) ||
        !isAnswer(value.answer) ||
        typeof value.reply !== "string" ||
        !["verified", "local_model", "gemini_model", "fallback"].includes(String(value.mode))
      )
        return false;
      const context = value.context;
      return (
        context == null ||
        (object(context) &&
          ["project_id", "topic", "as_of", "snapshot_id"].every(
            (key) => typeof context[key] === "string",
          ) &&
          context.project_id === value.answer.project_id &&
          context.topic === value.answer.topic &&
          context.snapshot_id === value.answer.snapshot_id &&
          context.as_of === value.answer.as_of)
      );
    },
    jsonPost(question, signal),
  );
  if (
    Date.parse(result.answer.as_of) !== Date.parse(question.as_of) ||
    (result.answer.project_id && result.answer.project_id !== question.project_id)
  )
    throw new Error("Response context mismatch");
  return result;
}

export async function chatCapabilities(signal: AbortSignal): Promise<boolean> {
  const result = await checked(
    "/chat/capabilities",
    (value): value is Schemas["ChatCapabilities"] =>
      object(value) && typeof value.gemini_available === "boolean",
    { signal },
  );
  return result.gemini_available;
}

export async function getSource(
  id: string,
  projectId: string,
  asOf: string,
  signal: AbortSignal,
): Promise<SourceView> {
  const params = new URLSearchParams({ project_id: projectId, as_of: asOf });
  const result = await checked("/sources/" + encodeURIComponent(id) + "?" + params, isSource, {
    signal,
  });
  if (
    result.source_id !== id ||
    result.project_id !== projectId ||
    Date.parse(result.as_of) !== Date.parse(asOf)
  ) {
    throw new Error("Response context mismatch");
  }
  return result;
}

export async function getDecisions(
  projectId: string,
  asOf: string,
  signal: AbortSignal,
): Promise<DecisionCatalog> {
  const params = new URLSearchParams({ project_id: projectId, as_of: asOf });
  const result = await checked("/decisions?" + params, isDecisionCatalog, { signal });
  checkContext(result, projectId, asOf);
  return result;
}

export async function getHistory(
  projectId: string,
  topic: string,
  asOf: string,
  signal: AbortSignal,
  offset = 0,
): Promise<HistoryView> {
  const params = new URLSearchParams({
    project_id: projectId,
    topic,
    as_of: asOf,
    offset: String(offset),
    limit: "50",
  });
  const result = await checked("/history?" + params, isHistory, { signal });
  checkContext(result, projectId, asOf);
  if (result.topic !== topic || result.offset !== offset || result.limit !== 50) {
    throw new Error("Response context mismatch");
  }
  return result;
}

export async function getGraph(
  projectId: string,
  asOf: string,
  signal: AbortSignal,
): Promise<GraphView> {
  const params = new URLSearchParams({ as_of: asOf });
  const result = await checked("/graph/" + encodeURIComponent(projectId) + "?" + params, isGraph, {
    signal,
  });
  checkContext(result, projectId, asOf);
  return result;
}

export function isUnauthorized(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    switch (error.status) {
      case 401:
        return "Your session has ended. Please sign in again.";
      case 403:
        return "This request is not permitted.";
      case 404:
        return "This resource is unavailable.";
      case 422:
        return "Check the question and date, then try again.";
      case 429:
        return "Too many requests. Please try again in a moment.";
      case 503:
        return "The service is temporarily unavailable. Please try again.";
    }
  }
  return "We could not complete that request. Check your connection and try again.";
}
