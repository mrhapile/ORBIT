import { useState } from "react";
import type { components } from "../../api/schema";
import type { SOP } from "./api";

type Activity = components["schemas"]["Activity"];
type Pair = [string, string];
type Constraint = "precedence" | "separation_of_duties";
const parseRoute = (value: string) =>
  value
    .split(",")
    .map((id) => id.trim())
    .filter(Boolean);

export function WorkflowPreview({ procedure }: { procedure: SOP }) {
  const names = new Map(procedure.activities.map(({ id, name }) => [id, name]));
  return (
    <section>
      <h3>Standard workflow</h3>
      {procedure.route?.length ? (
        <ol className="orbit-workflow-preview">
          {procedure.route.map((id, index) => (
            <li key={index}>{names.get(id) || id}</li>
          ))}
        </ol>
      ) : (
        <p className="orbit-muted">The procedure is defined by precedence rules.</p>
      )}
      {procedure.alternatives?.map((alternative, index) => (
        <p key={index}>
          <strong>{alternative.name}</strong> ·{" "}
          {alternative.route.map((id) => names.get(id) || id).join(" → ")}
        </p>
      ))}
    </section>
  );
}

export function ProcedureEditor({
  procedure,
  onSave,
}: {
  procedure: SOP;
  onSave: (procedure: SOP) => Promise<void>;
}) {
  const [draft, setDraft] = useState(procedure);
  const [route, setRoute] = useState(procedure.route?.join(", ") ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  function updateActivity(index: number, change: Partial<Activity>) {
    setDraft((prior) => ({
      ...prior,
      activities: prior.activities.map((activity, position) =>
        position === index ? { ...activity, ...change } : activity,
      ),
    }));
  }
  function changeConstraint(kind: Constraint, index: number, next?: Pair) {
    setDraft((prior) => {
      const values = [...(prior[kind] ?? [])];
      if (next) values[index] = next;
      else values.splice(index, 1);
      return { ...prior, [kind]: values };
    });
  }
  const flags = [
    ["required", "Required"],
    ["control", "Mandatory control"],
    ["approval", "Approval"],
    ["repeat_allowed", "Allow repetition"],
  ] as const;
  return (
    <form
      className="orbit-editor"
      onSubmit={(event) => {
        event.preventDefault();
        setBusy(true);
        setError("");
        void onSave({ ...draft, route: parseRoute(route) })
          .catch((error: unknown) =>
            setError(error instanceof Error ? error.message : "Could not save procedure."),
          )
          .finally(() => setBusy(false));
      }}
    >
      <h3>Edit workflow draft</h3>
      <div className="orbit-fields">
        <label>
          Procedure name{" "}
          <input
            required
            value={draft.name}
            onChange={(event) => setDraft({ ...draft, name: event.target.value })}
          />
        </label>
        <label>
          Trigger{" "}
          <input
            required
            value={draft.trigger}
            onChange={(event) => setDraft({ ...draft, trigger: event.target.value })}
          />
        </label>
        <label>
          Completion condition{" "}
          <input
            required
            value={draft.completion}
            onChange={(event) => setDraft({ ...draft, completion: event.target.value })}
          />
        </label>
        <label>
          Standard route IDs{" "}
          <input value={route} onChange={(event) => setRoute(event.target.value)} />
        </label>
      </div>
      <WorkflowPreview procedure={{ ...draft, route: parseRoute(route) }} />
      {draft.activities.map((activity, index) => (
        <fieldset key={index}>
          <legend>Activity {index + 1}</legend>
          <div className="orbit-fields">
            <label>
              Activity ID{" "}
              <input
                required
                value={activity.id}
                onChange={(event) => updateActivity(index, { id: event.target.value })}
              />
            </label>
            <label>
              Activity name{" "}
              <input
                required
                value={activity.name}
                onChange={(event) => updateActivity(index, { name: event.target.value })}
              />
            </label>
            <label>
              Evidence requirement{" "}
              <input
                value={activity.evidence_requirement}
                onChange={(event) =>
                  updateActivity(index, { evidence_requirement: event.target.value })
                }
              />
            </label>
            <label>
              SLA minutes{" "}
              <input
                type="number"
                min="0.01"
                step="any"
                value={activity.sla_minutes ?? ""}
                onChange={(event) =>
                  updateActivity(index, {
                    sla_minutes: event.target.value === "" ? null : event.target.valueAsNumber,
                  })
                }
              />
            </label>
          </div>
          {flags.map(([flag, label]) => (
            <label className="orbit-workflow-checkbox" key={flag}>
              <input
                type="checkbox"
                checked={activity[flag] ?? flag === "required"}
                onChange={(event) => updateActivity(index, { [flag]: event.target.checked })}
              />
              {label}
            </label>
          ))}
          <button
            type="button"
            disabled={draft.activities.length === 1}
            onClick={() =>
              setDraft({
                ...draft,
                activities: draft.activities.filter((_, position) => index !== position),
              })
            }
          >
            Remove activity
          </button>
        </fieldset>
      ))}
      <button
        type="button"
        onClick={() =>
          setDraft({
            ...draft,
            activities: [
              ...draft.activities,
              {
                id: "",
                name: "",
                required: true,
                approval: false,
                control: false,
                evidence_requirement: "recorded complete event",
                repeat_allowed: false,
              },
            ],
          })
        }
      >
        Add activity
      </button>
      {(["precedence", "separation_of_duties"] as const).map((kind) => (
        <section key={kind}>
          <h4>{kind === "precedence" ? "Precedence rules" : "Separation of duties"}</h4>
          {draft[kind]?.map((pair, index) => (
            <div className="orbit-fields" key={index}>
              {([0, 1] as const).map((position) => (
                <label key={position}>
                  {kind === "precedence"
                    ? position === 0
                      ? "Before"
                      : "After"
                    : `Duty ${position + 1}`}
                  <select
                    required
                    value={pair[position]}
                    onChange={(event) => {
                      const next: Pair = [...pair];
                      next[position] = event.target.value;
                      changeConstraint(kind, index, next);
                    }}
                  >
                    <option value="">Select activity</option>
                    {draft.activities
                      .filter(({ id }) => id)
                      .map(({ id, name }, i) => (
                        <option key={i} value={id}>
                          {name || id}
                        </option>
                      ))}
                  </select>
                </label>
              ))}
              <button type="button" onClick={() => changeConstraint(kind, index)}>
                Remove rule
              </button>
            </div>
          ))}
          <button
            type="button"
            onClick={() => changeConstraint(kind, draft[kind]?.length ?? 0, ["", ""])}
          >
            Add rule
          </button>
        </section>
      ))}
      <section>
        <h4>Authorized alternatives</h4>
        {draft.alternatives?.map((alternative, index) => (
          <fieldset key={index}>
            <legend>Alternative {index + 1}</legend>
            <div className="orbit-fields">
              <label>
                Alternative name{" "}
                <input
                  required
                  defaultValue={alternative.name}
                  onChange={(event) => updateAlternative(index, { name: event.target.value })}
                />
              </label>
              <label>
                Authorization reference{" "}
                <input
                  required
                  defaultValue={alternative.authorization}
                  onChange={(event) =>
                    updateAlternative(index, { authorization: event.target.value })
                  }
                />
              </label>
              <label>
                Alternative route IDs{" "}
                <input
                  required
                  defaultValue={alternative.route.join(", ")}
                  onChange={(event) =>
                    updateAlternative(index, { route: parseRoute(event.target.value) })
                  }
                />
              </label>
            </div>
            <button
              type="button"
              onClick={() =>
                setDraft({
                  ...draft,
                  alternatives: draft.alternatives?.filter((_, position) => index !== position),
                })
              }
            >
              Remove alternative
            </button>
          </fieldset>
        ))}
        <button
          type="button"
          onClick={() =>
            setDraft({
              ...draft,
              alternatives: [
                ...(draft.alternatives ?? []),
                { name: "", authorization: "", route: [] },
              ],
            })
          }
        >
          Add alternative
        </button>
      </section>
      <label>
        Procedure text
        <textarea
          value={draft.document}
          onChange={(event) => setDraft({ ...draft, document: event.target.value })}
        />
      </label>
      {error && (
        <p role="alert" className="orbit-error">
          {error}
        </p>
      )}
      <button className="orbit-primary" disabled={busy}>
        {busy ? "Saving…" : "Save workflow draft"}
      </button>
    </form>
  );

  function updateAlternative(index: number, change: Partial<components["schemas"]["Alternative"]>) {
    setDraft((prior) => ({
      ...prior,
      alternatives: prior.alternatives?.map((item, position) =>
        position === index ? { ...item, ...change } : item,
      ),
    }));
  }
}
