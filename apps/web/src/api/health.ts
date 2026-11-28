export async function getHealth(signal: AbortSignal): Promise<void> {
  const response = await fetch("/api/v1/live", { signal, cache: "no-store" });
  if (!response.ok) throw new Error("API health check failed");
  const data: unknown = await response.json();
  if (typeof data !== "object" || data === null || !("status" in data) || data.status !== "ok") {
    throw new Error("Invalid API health response");
  }
}
