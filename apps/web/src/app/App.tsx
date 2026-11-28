import { useEffect, useState } from "react";
import { getHealth } from "../api/health";

export function App() {
  const [status, setStatus] = useState("Checking API");

  useEffect(() => {
    const controller = new AbortController();
    getHealth(controller.signal)
      .then(() => setStatus("API connected"))
      .catch(() => {
        if (!controller.signal.aborted) setStatus("API unavailable");
      });
    return () => controller.abort();
  }, []);

  return (
    <main className="workspace">
      <header className="workspace-header">Continuum</header>
      <section className="surface" aria-labelledby="workspace-title">
        <h1 id="workspace-title">Organizational memory</h1>
        <p>The development workspace is ready for integration.</p>
        <p role="status" className="status">{status}</p>
      </section>
    </main>
  );
}
