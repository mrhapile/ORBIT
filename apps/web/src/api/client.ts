import type { components } from "./schema";

type Schemas = components["schemas"];
export type ViewerRole = "Staff" | "Manager" | "External";
export type Session = Omit<Schemas["SessionResponse"], "role"> & { role: ViewerRole };
export type Project = Schemas["Project"];
export type DecisionAnswer = Schemas["DecisionAnswer"];
export type Citation = Schemas["Citation"];
export type QueryRequest = Schemas["QueryRequest"];
export type SourceView = Schemas["SourceView"];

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
