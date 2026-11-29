import type { components } from "../../api/schema";
export type Organization = components["schemas"]["Organization"];
export type OperationalSession = components["schemas"]["OperationalSession"];
export type RecordItem = components["schemas"]["Record"];
export type ResourcePage = components["schemas"]["Page"];
export type WorkspaceState = components["schemas"]["WorkspaceState"];
export type SOP = components["schemas"]["SOP"];
export type Event = components["schemas"]["Event"];
export const base = "/api/v1/operations";
export class OperationalError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(base + path, {
    credentials: "same-origin",
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") message = body.detail;
    } catch {
      /* Preserve the safe status message. */
    }
    throw new OperationalError(response.status, message);
  }
  return response.status === 204 ? (undefined as T) : (response.json() as Promise<T>);
}
export const post = <T>(path: string, payload: unknown, signal?: AbortSignal) =>
  request<T>(path, { method: "POST", body: JSON.stringify(payload), signal });
