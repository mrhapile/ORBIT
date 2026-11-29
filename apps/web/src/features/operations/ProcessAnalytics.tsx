import type { RecordItem } from "./api";

function records(value: unknown): Record<string, unknown>[] {
  if (!Array.isArray(value)) return [];
  return value.filter(
    (record): record is Record<string, unknown> =>
      record !== null && typeof record === "object" && !Array.isArray(record),
  );
}

function minutes(value: unknown) {
  return typeof value === "number"
    ? value.toLocaleString(undefined, { maximumFractionDigits: 1 })
    : "—";
}

export function ProcessAnalytics({
  metrics,
  procedures,
  processId,
}: {
  metrics: Record<string, unknown>;
  procedures: RecordItem[];
  processId: string;
}) {
  const stages = records(metrics.stage_waiting).sort(
    (a, b) => Number(b.total_waiting_minutes) - Number(a.total_waiting_minutes),
  );
  const variants = records(metrics.variants).sort((a, b) => Number(b.count) - Number(a.count));
  const transitions = records(metrics.directly_follows).sort(
    (a, b) => Number(b.count) - Number(a.count),
  );
  const intended = procedures.find((procedure) => procedure.data.status === "active");
  const activities = new Map(
    records(intended?.data.activities).map((item) => [String(item.id), String(item.name)]),
  );
  const activityName = (id: unknown) => activities.get(String(id)) ?? String(id);
  const highestWait = stages[0];
  return (
    <>
      <section className="orbit-card">
        <h2>Intended and observed workflow</h2>
        {!processId && (
          <p className="orbit-muted">
            Select a process to compare its active SOP with observed routes.
          </p>
        )}
        {processId && intended && (
          <div>
            <h3>
              {String(intended.data.name)} · version {String(intended.data.version)}
            </h3>
            {Array.isArray(intended.data.route) && intended.data.route.length ? (
              <ol className="orbit-workflow-preview">
                {intended.data.route.map((id, index) => (
                  <li key={index}>{activityName(id)}</li>
                ))}
              </ol>
            ) : (
              <p>Precedence-based procedure</p>
            )}
          </div>
        )}
        {processId && !intended && <p className="orbit-muted">This process has no active SOP.</p>}
        <h3>Most common observed routes</h3>
        {variants.length ? (
          <ul className="orbit-observed-routes">
            {variants.slice(0, 8).map((variant, index) => (
              <li key={index}>
                <span>
                  {Array.isArray(variant.sequence) && variant.sequence.length
                    ? variant.sequence.map(activityName).join(" → ")
                    : "No verified sequence"}
                </span>
                <strong>{String(variant.count)} cases</strong>
              </li>
            ))}
          </ul>
        ) : (
          <p className="orbit-muted">Run analysis on operational records to see observed routes.</p>
        )}
        {transitions.length > 0 && (
          <details>
            <summary>Observed transitions</summary>
            <ul>
              {transitions.slice(0, 20).map((transition) => (
                <li key={JSON.stringify([transition.from, transition.to])}>
                  {String(transition.from)} → {String(transition.to)} · {String(transition.count)}
                </li>
              ))}
            </ul>
          </details>
        )}
      </section>
      <section className="orbit-card">
        <h2>Stage waiting and bottlenecks</h2>
        <p className="orbit-muted">
          Complete sequential cases only. Long waits identify stages to investigate.
        </p>
        {highestWait && Number(highestWait.total_waiting_minutes) > 0 && (
          <p className="orbit-bottleneck">
            <strong>{activityName(highestWait.activity)}</strong> recorded the most waiting across
            eligible cases, totaling {minutes(highestWait.total_waiting_minutes)} minutes.
          </p>
        )}
        {stages.length ? (
          <div className="orbit-table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Stage</th>
                  <th>Total wait (min)</th>
                  <th>Median (min)</th>
                  <th>90th percentile (min)</th>
                  <th>Cases with wait</th>
                </tr>
              </thead>
              <tbody>
                {stages.map((stage) => (
                  <tr key={String(stage.activity)}>
                    <th scope="row">{activityName(stage.activity)}</th>
                    <td>{minutes(stage.total_waiting_minutes)}</td>
                    <td>{minutes(stage.median_waiting_minutes)}</td>
                    <td>{minutes(stage.p90_waiting_minutes)}</td>
                    <td>
                      {String(stage.affected_cases)} / {String(stage.eligible_cases)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="orbit-muted">Waiting measurements require completed sequential cases.</p>
        )}
      </section>
    </>
  );
}
