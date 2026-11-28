import { useCallback, useEffect, useState } from "react";
import { errorMessage, isUnauthorized } from "../../api/client";

type ResourceState<T> =
  | { key: string; kind: "loading" }
  | { key: string; kind: "ready"; value: T }
  | { key: string; kind: "error"; message: string };

export function useResource<T>(
  key: string,
  load: (signal: AbortSignal) => Promise<T>,
  onSessionExpired: () => void,
) {
  const [state, setState] = useState<ResourceState<T>>({ key, kind: "loading" });
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setState({ key, kind: "loading" });
    load(controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) setState({ key, kind: "ready", value });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (isUnauthorized(error)) onSessionExpired();
        else setState({ key, kind: "error", message: errorMessage(error) });
      });
    return () => controller.abort();
  }, [key, load, onSessionExpired, revision]);

  const retry = useCallback(() => {
    setState({ key, kind: "loading" });
    setRevision((value) => value + 1);
  }, [key]);
  const current: ResourceState<T> = state.key === key ? state : { key, kind: "loading" };
  return { state: current, retry };
}
