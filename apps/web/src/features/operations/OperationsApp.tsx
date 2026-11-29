import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  Activity,
  ArrowUpRight,
  Building2,
  CheckCircle2,
  ChevronRight,
  CircleHelp,
  FileCheck2,
  Fingerprint,
  FlaskConical,
  Layers3,
  LogOut,
  Network,
  Plus,
  Search,
  ShieldCheck,
  Target,
  Upload,
  Users,
  X,
} from "lucide-react";
import {
  OperationalError,
  post,
  request,
  type OperationalSession,
  type RecordItem,
  type ResourcePage,
  type SOP,
  type WorkspaceState,
} from "./api";
import "./operations.css";
import { OrganizationMap } from "./OrganizationMap";

type View =
  | "overview"
  | "organization"
  | "processes"
  | "sops"
  | "ownership"
  | "imports"
  | "cases"
  | "investigations"
  | "targets"
  | "scenarios"
  | "analyst"
  | "settings";
const navigation = [
  ["overview", "Overview", Activity],
  ["organization", "Organization", Users],
  ["processes", "Processes", Network],
  ["sops", "SOP library", FileCheck2],
  ["ownership", "Ownership", Fingerprint],
  ["imports", "Data & evidence", Upload],
  ["cases", "Case explorer", Layers3],
  ["investigations", "Investigations", Search],
  ["targets", "Targets", Target],
  ["scenarios", "Optimization", FlaskConical],
  ["analyst", "Operational analyst", CircleHelp],
  ["settings", "Workspace settings", Building2],
] as const;
const labels: Record<View, string> = Object.fromEntries(
  navigation.map(([id, label]) => [id, label]),
) as Record<View, string>;
const kinds = [
  "evidence",
  "reviews",
  "people",
  "units",
  "processes",
  "assignments",
  "sops",
  "sources",
  "cases",
  "events",
  "analyses",
  "findings",
  "investigations",
  "targets",
  "scenarios",
] as const;
type Kind = (typeof kinds)[number];
type Data = Record<Kind, RecordItem[]>;
type FormValues = Record<
  | "provider"
  | "selected_resource"
  | "username"
  | "password"
  | "name"
  | "timezone"
  | "email"
  | "user_id"
  | "unit_id"
  | "kind"
  | "parent_id"
  | "objective"
  | "process_id"
  | "person_id"
  | "relationship"
  | "valid_from"
  | "valid_until"
  | "activities"
  | "route"
  | "document"
  | "complete_logging"
  | "sharing"
  | "source_id"
  | "dataset"
  | "value"
  | "period_start"
  | "period_end"
  | "assumptions"
  | "activity"
  | "reduction_fraction"
  | "operation"
  | "resource_id"
  | "role"
  | "action"
  | "effective_from"
  | "rationale"
  | "resolution_owner_id"
  | "status"
  | "corrective_action",
  string
>;
type Field = {
  name: string;
  label: string;
  type?: string;
  options?: { value: string; label: string }[];
  initial?: string;
  required?: boolean;
};
const text = (value: unknown): string =>
  value == null ? "—" : typeof value === "object" ? JSON.stringify(value) : String(value);
const readable = (value: unknown) => text(value).replaceAll("_", " ");
const entries = (rows: RecordItem[]) =>
  rows.map((r) => ({ value: r.id, label: text(r.data.name ?? r.data.external_id ?? r.id) }));
const localTime = (value: unknown, timezone: string) => {
  if (typeof value !== "string" || !/(Z|[+-]\d\d:\d\d)$/.test(value)) return text(value);
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? text(value)
    : `${new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: timezone }).format(parsed)} (${timezone})`;
};
const pretty = (value: unknown) => JSON.stringify(value, null, 2);
const blank: Data = Object.fromEntries(kinds.map((kind) => [kind, [] as RecordItem[]])) as Data;

function Editor({
  title,
  fields,
  submitLabel = "Create",
  onSave,
}: {
  title: string;
  fields: Field[];
  submitLabel?: string;
  onSave: (values: FormValues) => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form).entries()) as FormValues;
    setBusy(true);
    setError("");
    try {
      await onSave(values);
      form.reset();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="orbit-editor" onSubmit={submit}>
      <h3>{title}</h3>
      <div className="orbit-fields">
        {fields.map((field) => (
          <label key={field.name}>
            {field.label}
            {field.options ? (
              <select
                aria-label={field.label}
                name={field.name}
                defaultValue={field.initial ?? ""}
                required={field.required !== false}
              >
                <option value="">Select…</option>
                {field.options.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            ) : field.type === "textarea" ? (
              <textarea
                aria-label={field.label}
                name={field.name}
                defaultValue={field.initial}
                required={field.required !== false}
                rows={5}
              />
            ) : (
              <input
                aria-label={field.label}
                name={field.name}
                type={field.type ?? "text"}
                defaultValue={field.initial}
                required={field.required !== false}
                min={field.type === "number" ? 0 : undefined}
                step={field.type === "number" ? "any" : undefined}
              />
            )}
          </label>
        ))}
      </div>
      {error && (
        <p role="alert" className="orbit-error">
          {error}
        </p>
      )}
      <button className="orbit-primary" disabled={busy}>
        {busy ? "Saving…" : submitLabel}
        <Plus size={15} />
      </button>
    </form>
  );
}

export function OperationsApp() {
  const [session, setSession] = useState<OperationalSession | null>(null);
  const [checking, setChecking] = useState(true);
  const [orgId, setOrgId] = useState("");
  const [authError, setAuthError] = useState("");
  const sessionBus = useRef<BroadcastChannel | null>(null);
  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const channel = new BroadcastChannel("orbit-session");
    sessionBus.current = channel;
    channel.onmessage = () => {
      setSession(null);
      setOrgId("");
      setAuthError("Your session changed in another tab. Sign in again.");
    };
    return () => {
      channel.close();
      sessionBus.current = null;
    };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    request<OperationalSession>("/session", { signal: controller.signal })
      .then((value) => {
        if (!controller.signal.aborted) {
          setSession(value);
          setOrgId(value.organizations[0]?.id ?? "");
        }
      })
      .catch((error: unknown) => {
        if (
          !controller.signal.aborted &&
          (!(error instanceof OperationalError) || error.status !== 401)
        )
          setAuthError(error instanceof Error ? error.message : "Workspace unavailable");
      })
      .finally(() => {
        if (!controller.signal.aborted) setChecking(false);
      });
    return () => controller.abort();
  }, []);
  async function signOut() {
    setSession(null);
    setOrgId("");
    sessionBus.current?.postMessage("changed");
    await request<void>("/session", { method: "DELETE" }).catch(() =>
      setAuthError("Sign-out could not be confirmed. Retry before leaving this device."),
    );
  }
  if (checking)
    return (
      <main className="orbit-auth">
        <p>Opening ORBIT…</p>
      </main>
    );
  if (!session)
    return (
      <main className="orbit-auth">
        <div className="orbit-auth-copy">
          <span className="orbit-wordmark">◉ ORBIT</span>
          <p className="orbit-eyebrow">ORGANIZATIONAL INTELLIGENCE</p>
          <h1>
            Understand the work.
            <br />
            See the possibilities.
          </h1>
          <p>
            Connect your organization’s intended processes with the evidence of how work happens.
          </p>
          <a href="/login">
            Open legacy Decision Intelligence <ArrowUpRight size={16} />
          </a>
        </div>
        <section>
          <span className="orbit-eyebrow">YOUR ORGANIZATIONAL WORKSPACE</span>
          <Editor
            title="Sign in to ORBIT"
            fields={[
              { name: "username", label: "Username" },
              { name: "password", label: "Password", type: "password" },
            ]}
            submitLabel="Sign in"
            onSave={async (values) => {
              const value = await post<OperationalSession>("/session", values);
              sessionBus.current?.postMessage("changed");
              setSession(value);
              setOrgId(value.organizations[0]?.id ?? "");
            }}
          />
          {authError && <p role="alert">{authError}</p>}
          <p className="orbit-muted">
            Accounts are provisioned by your organization administrator.
          </p>
        </section>
      </main>
    );
  return (
    <OperationalWorkspace
      key={`${session.user_id}:${orgId}`}
      session={session}
      orgId={orgId}
      switchOrg={setOrgId}
      refreshSession={async () => {
        const value = await request<OperationalSession>("/session");
        setSession(value);
      }}
      signOut={signOut}
    />
  );
}

function OperationalWorkspace({
  session,
  orgId,
  switchOrg,
  refreshSession,
  signOut,
}: {
  session: OperationalSession;
  orgId: string;
  switchOrg: (id: string) => void;
  refreshSession: () => Promise<void>;
  signOut: () => Promise<void>;
}) {
  const [view, setView] = useState<View>("overview");
  const [data, setData] = useState<Data>(blank);
  const [metrics, setMetrics] = useState<Record<string, unknown>>({});
  const [permissions, setPermissions] = useState<string[]>([]);
  const [processId, setProcessId] = useState("");
  const [loading, setLoading] = useState(Boolean(orgId));
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [detail, setDetail] = useState<RecordItem | null>(null);
  const [result, setResult] = useState<unknown>(null);
  const [preview, setPreview] = useState<RecordItem | null>(null);
  const [jobId, setJobId] = useState("");
  const [jobState, setJobState] = useState("");
  const [revision, setRevision] = useState(0);
  const [members, setMembers] = useState<{ user_id: string; username: string; role: string }[]>([]);
  const [audit, setAudit] = useState<unknown[]>([]);
  const controller = useRef(new AbortController());
  const evidenceScope = useRef("");
  const path = `/organizations/${orgId}`;
  const organization = session.organizations.find((org) => org.id === orgId);
  const refresh = () => setRevision((value) => value + 1);
  const fail = useCallback(
    (e: unknown) => {
      if (e instanceof DOMException && e.name === "AbortError") return;
      if (e instanceof OperationalError && e.status === 401) {
        controller.current.abort();
        setData(blank);
        setDetail(null);
        setResult(null);
        void signOut();
        return;
      }
      setError(e instanceof Error ? e.message : "Request failed");
    },
    [signOut],
  );
  useEffect(() => {
    if (!orgId) return;
    const active = new AbortController();
    controller.current = active;
    setLoading(true);
    setError("");
    async function load() {
      const snapshot = await request<WorkspaceState>(
        `${path}/workspace${processId ? `?process_id=${processId}` : ""}`,
        { signal: active.signal },
      );
      const all = await Promise.all(
        kinds.map(async (kind) => {
          const initial = snapshot.resources[kind];
          const items: RecordItem[] = [...(initial?.items ?? [])];
          for (let offset = 200; offset < (initial?.total ?? 0); offset += 200) {
            const page = await request<ResourcePage>(
              `${path}/resources/${kind}?limit=200&offset=${offset}`,
              { signal: active.signal },
            );
            items.push(...page.items);
          }
          return [kind, items] as const;
        }),
      );
      if (!active.signal.aborted) {
        const updated = Object.fromEntries(all) as Data;
        const accessKey = [...updated.events, ...updated.evidence, ...updated.cases]
          .map((item) => item.id)
          .sort()
          .join(":");
        if (evidenceScope.current && evidenceScope.current !== accessKey) {
          setResult(null);
          setPreview(null);
        }
        evidenceScope.current = accessKey;
        setDetail((prior) =>
          prior && !updated[prior.kind as Kind]?.some((item) => item.id === prior.id)
            ? null
            : prior,
        );
        setData(updated);
        setMetrics(snapshot.metrics);
        setPermissions(snapshot.permissions);
        setMembers(snapshot.members);
        setAudit(snapshot.audit);
      }
    }
    load()
      .catch((error: unknown) => {
        if (active.signal.aborted) return;
        if (error instanceof OperationalError && error.status === 403) {
          setData(blank);
          setDetail(null);
          setPreview(null);
          setResult(null);
          setPermissions([]);
        }
        fail(error);
      })
      .finally(() => {
        if (!active.signal.aborted) setLoading(false);
      });
    return () => active.abort();
  }, [orgId, path, processId, revision, fail]);
  useEffect(() => {
    if (!jobId) return;
    const active = new AbortController();
    async function poll() {
      const job = await request<{ status: string; error?: string }>(`${path}/jobs/${jobId}`, {
        signal: active.signal,
      });
      if (active.signal.aborted) return;
      setJobState(job.status);
      if (["succeeded", "failed", "cancelled"].includes(job.status)) {
        setJobId("");
        refresh();
        if (job.error) setError(job.error);
        else setNotice(`Processing ${job.status}.`);
      }
    }
    const timer = window.setInterval(() => {
      poll().catch(fail);
    }, 500);
    poll().catch(fail);
    return () => {
      active.abort();
      window.clearInterval(timer);
    };
  }, [jobId, path, fail]);
  async function mutate<T>(url: string, payload: unknown): Promise<T> {
    setLoading(true);
    try {
      const value = await post<T>(path + url, payload, controller.current.signal);
      refresh();
      setNotice("Saved to this workspace.");
      return value;
    } catch (error) {
      setLoading(false);
      throw error;
    }
  }
  const save = async (kind: string, payload: unknown) => {
    await mutate(`/resources/${kind}`, payload);
  };
  const scoped = (kind: Kind) =>
    data[kind].filter((row) => !processId || row.data.process_id === processId);
  const can = (permission: string) => permissions.includes(permission);
  const processField: Field = {
    name: "process_id",
    label: "Process",
    options: entries(data.processes),
    initial: processId,
  };
  async function startAnalysis(id: string) {
    const job = await mutate<{ job_id: string }>(`/processes/${id}/analyze`, {});
    setJobId(job.job_id);
  }
  async function inspect(row: RecordItem) {
    setDetail(row);
    setResult(null);
  }
  const latestByCase = new Map<string, RecordItem>();
  for (const row of scoped("analyses")) latestByCase.set(text(row.data.case_id), row);
  const rows = (kind: Kind, columns: [string, string][]) => (
    <ResourceTable
      timezone={organization?.timezone}
      rows={scoped(kind)}
      columns={columns}
      onSelect={(row) => {
        void inspect(row);
      }}
    />
  );
  function switchView(next: View) {
    setView(next);
    setDetail(null);
    setResult(null);
    setNotice("");
  }
  return (
    <div className="orbit-app">
      <aside className="orbit-sidebar">
        <a className="orbit-wordmark" href="/operations">
          ◉ ORBIT<span>Organizational intelligence</span>
        </a>
        <label className="orbit-workspace-label">
          WORKSPACE
          <select aria-label="Workspace" value={orgId} onChange={(e) => switchOrg(e.target.value)}>
            <option value="">Create workspace</option>
            {session.organizations.map((org) => (
              <option key={org.id} value={org.id}>
                {org.name}
              </option>
            ))}
          </select>
        </label>
        <p className="orbit-nav-caption">OPERATIONAL INTELLIGENCE</p>
        <nav>
          {navigation.map(([id, label, Icon]) => (
            <button key={id} className={view === id ? "active" : ""} onClick={() => switchView(id)}>
              <Icon size={17} />
              {label}
              {view === id && <ChevronRight size={14} />}
            </button>
          ))}
        </nav>
        <a className="orbit-legacy" href="/app">
          <Layers3 size={17} />
          Decision Intelligence
          <ArrowUpRight size={14} />
        </a>
        <footer>
          <span className="orbit-avatar">{session.username.charAt(0).toUpperCase()}</span>
          <span>
            {session.username}
            <small>Authenticated workspace</small>
          </span>
          <button
            aria-label="Sign out"
            onClick={() => {
              void signOut();
            }}
          >
            <LogOut size={17} />
          </button>
        </footer>
      </aside>
      <main className="orbit-main">
        <header className="orbit-topbar">
          <span>
            {organization?.name ?? "New workspace"}
            <ChevronRight size={13} />
            {labels[view]}
          </span>
          <span>
            <ShieldCheck size={14} />
            Evidence first
          </span>
        </header>
        <section className="orbit-content">
          <div className="orbit-page-heading">
            <div>
              <p className="orbit-eyebrow">
                {organization?.synthetic
                  ? "SYNTHETIC DEMONSTRATION"
                  : "YOUR ORGANIZATION, IN FOCUS"}
              </p>
              <h1>{labels[view]}</h1>
              <p className="orbit-muted">
                {view === "overview"
                  ? "The intended organization. The observed work. A clearer path forward."
                  : "Grounded in your workspace’s records, rules and verifiable evidence."}
              </p>
            </div>
            {orgId && (
              <label className="orbit-process-filter">
                Process
                <select
                  aria-label="Process filter"
                  value={processId}
                  onChange={(e) => {
                    setProcessId(e.target.value);
                    setDetail(null);
                    setResult(null);
                  }}
                >
                  <option value="">All processes</option>
                  {entries(data.processes).map((p) => (
                    <option key={p.value} value={p.value}>
                      {p.label}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </div>
          {error && (
            <div role="alert" className="orbit-error">
              {error}
              <button onClick={refresh}>Retry</button>
            </div>
          )}
          {notice && (
            <p role="status" className="orbit-notice">
              <CheckCircle2 size={16} />
              {notice}
            </p>
          )}
          {jobId && (
            <p role="status" className="orbit-notice">
              Job {jobState || "queued"}
              <button
                onClick={() => {
                  request(`${path}/jobs/${jobId}`, { method: "DELETE" })
                    .then(() => {
                      setJobId("");
                      refresh();
                    })
                    .catch(fail);
                }}
              >
                Cancel processing
              </button>
            </p>
          )}
          {!orgId ? (
            <Editor
              title="Establish your organizational workspace"
              fields={[
                { name: "name", label: "Organization name" },
                { name: "timezone", label: "IANA timezone", initial: "Asia/Kolkata" },
              ]}
              onSave={async (values) => {
                const org = await post<{ id: string }>("/organizations", values);
                await refreshSession();
                switchOrg(org.id);
              }}
            />
          ) : loading ? (
            <p className="orbit-loading">Loading authorized operational records…</p>
          ) : (
            <>
              {view === "overview" && (
                <>
                  <div className="orbit-stat-grid">
                    {[
                      ["Observed cases", data.cases.length, "Authorized operational records"],
                      [
                        "Completed cases",
                        metrics.completed_cases ?? 0,
                        "Verified lifecycle completion",
                      ],
                      [
                        "Median elapsed",
                        metrics.median_elapsed_minutes == null
                          ? "—"
                          : `${text(metrics.median_elapsed_minutes)} min`,
                        "Completed cases only",
                      ],
                      ["Findings", data.findings.length, "Evidence-linked assessments"],
                    ].map(([label, value, hint]) => (
                      <article className="orbit-stat" key={text(label)}>
                        <span>{text(label)}</span>
                        <strong>{text(value)}</strong>
                        <small>{text(hint)}</small>
                      </article>
                    ))}
                  </div>
                  <div className="orbit-two-col">
                    <section className="orbit-card">
                      <div className="orbit-section-heading">
                        <h2>Your operational landscape</h2>
                        <button onClick={() => switchView("processes")}>
                          Explore processes <ArrowUpRight size={15} />
                        </button>
                      </div>
                      {data.processes.length ? (
                        data.processes.map((process) => (
                          <button
                            key={process.id}
                            className="orbit-process-row"
                            onClick={() => {
                              setProcessId(process.id);
                              switchView("cases");
                            }}
                          >
                            <span className="orbit-process-icon">
                              <Network size={20} />
                            </span>
                            <span>
                              <strong>{text(process.data.name)}</strong>
                              <small>{text(process.data.objective)}</small>
                            </span>
                            <span className="orbit-badge">
                              {data.cases.filter((c) => c.data.process_id === process.id).length}{" "}
                              cases
                            </span>
                            <ChevronRight size={16} />
                          </button>
                        ))
                      ) : (
                        <Empty
                          title="Your first process starts here"
                          body="Define a process, assign ownership and establish an approved SOP before importing execution records."
                          action={() => switchView("processes")}
                        />
                      )}
                    </section>
                    <section className="orbit-card">
                      <h2>Evidence & governance</h2>
                      <div className="orbit-health-row">
                        <span>Approved procedures</span>
                        <strong>
                          {
                            data.sops.filter((s) =>
                              ["approved", "active"].includes(text(s.data.status)),
                            ).length
                          }
                        </strong>
                      </div>
                      <div className="orbit-health-row">
                        <span>Authorized sources</span>
                        <strong>
                          {data.sources.filter((s) => s.data.status === "active").length}
                        </strong>
                      </div>
                      <div className="orbit-health-row">
                        <span>Recorded people</span>
                        <strong>{data.people.length}</strong>
                      </div>
                      <div className="orbit-health-row">
                        <span>Formal assignments</span>
                        <strong>{data.assignments.length}</strong>
                      </div>
                      <p className="orbit-muted">
                        Missing evidence is distinct from confirmed failure. Calendar intervals are
                        not active labor.
                      </p>
                    </section>
                  </div>
                  <section className="orbit-card">
                    <h2>Recent findings</h2>
                    <FindingCards
                      rows={data.findings.slice(-6)}
                      onSelect={(row) => {
                        switchView("investigations");
                        setDetail(row);
                      }}
                    />
                  </section>
                </>
              )}
              {view === "organization" && (
                <>
                  <OrganizationMap
                    people={data.people}
                    units={data.units}
                    processes={data.processes}
                    assignments={data.assignments}
                    onSelect={(record) => {
                      void inspect(record);
                    }}
                  />
                  <div className="orbit-two-col">
                    <section className="orbit-card">
                      <h2>People</h2>
                      {rows("people", [
                        ["name", "Person"],
                        ["email", "Email"],
                      ])}
                    </section>
                    <section className="orbit-card">
                      <h2>Units, teams & job roles</h2>
                      {rows("units", [
                        ["name", "Name"],
                        ["kind", "Type"],
                      ])}
                    </section>
                  </div>
                  {can("structure") && (
                    <div className="orbit-two-col">
                      <Editor
                        title="Add organizational person"
                        fields={[
                          { name: "name", label: "Full name" },
                          { name: "email", label: "Email", type: "email", required: false },
                          {
                            name: "user_id",
                            label: "Linked application member (optional)",
                            options: members.map((m) => ({ value: m.user_id, label: m.username })),
                            required: false,
                          },
                          {
                            name: "unit_id",
                            label: "Team or unit (optional)",
                            options: entries(data.units),
                            required: false,
                          },
                        ]}
                        onSave={async (v) => {
                          await save("people", {
                            name: v.name,
                            email: v.email || null,
                            user_id: v.user_id || null,
                            unit_ids: v.unit_id ? [v.unit_id] : [],
                          });
                        }}
                      />
                      <Editor
                        title="Add unit or job role"
                        fields={[
                          { name: "name", label: "Name" },
                          {
                            name: "kind",
                            label: "Type",
                            options: ["department", "team", "business_unit", "job_role"].map(
                              (value) => ({ value, label: readable(value) }),
                            ),
                          },
                          {
                            name: "parent_id",
                            label: "Parent unit (optional)",
                            options: entries(data.units),
                            required: false,
                          },
                        ]}
                        onSave={async (v) => {
                          await save("units", { ...v, parent_id: v.parent_id || null });
                        }}
                      />
                    </div>
                  )}
                </>
              )}
              {view === "processes" && (
                <>
                  <section className="orbit-card">
                    <h2>Defined processes</h2>
                    {data.processes.map((process) => (
                      <div className="orbit-process-row" key={process.id}>
                        <Network size={22} />
                        <span>
                          <strong>{text(process.data.name)}</strong>
                          <small>{text(process.data.objective)}</small>
                        </span>
                        {can("analyze") && (
                          <button
                            onClick={() => {
                              startAnalysis(process.id).catch(fail);
                            }}
                          >
                            Analyze records <ArrowUpRight size={15} />
                          </button>
                        )}
                      </div>
                    ))}
                    {!data.processes.length && (
                      <Empty
                        title="No processes defined"
                        body="Processes are configurable across industries. Create one to establish its operating model."
                      />
                    )}
                  </section>
                  {can("sop") && (
                    <Editor
                      title="Define a process"
                      fields={[
                        { name: "name", label: "Process name" },
                        {
                          name: "objective",
                          label: "Objective",
                          type: "textarea",
                          required: false,
                        },
                      ]}
                      onSave={async (v) => {
                        await save("processes", v);
                      }}
                    />
                  )}
                  <section className="orbit-card">
                    <h2>Observed process variants</h2>
                    <pre>{pretty(metrics.variants ?? [])}</pre>
                    <p className="orbit-muted">
                      Observed transitions describe sequence, not causal dependency.
                    </p>
                  </section>
                </>
              )}
              {view === "ownership" && (
                <>
                  <section className="orbit-card">
                    <h2>Effective-dated responsibilities & authority</h2>
                    <button
                      onClick={() => {
                        request(`${path}/ownership/validation`, {
                          signal: controller.current.signal,
                        })
                          .then(setResult)
                          .catch(fail);
                      }}
                    >
                      Validate ownership coverage
                    </button>
                    {rows("assignments", [
                      ["relationship", "Relationship"],
                      ["person_id", "Person reference"],
                      ["valid_from", "Valid from"],
                      ["valid_until", "Valid until"],
                      ["status", "Review status"],
                    ])}
                  </section>
                  {can("structure") && (
                    <Editor
                      title="Assign ownership or authority"
                      fields={[
                        processField,
                        { name: "person_id", label: "Person", options: entries(data.people) },
                        {
                          name: "relationship",
                          label: "Responsibility",
                          options: [
                            "accountable",
                            "process_owner",
                            "responsible",
                            "contributor",
                            "approver",
                            "decision_authority",
                            "dependency_owner",
                            "escalation",
                            "resolution_owner",
                            "coverage",
                          ].map((value) => ({ value, label: readable(value) })),
                        },
                        {
                          name: "valid_from",
                          label: "Valid from (ISO timestamp with offset)",
                          initial: new Date().toISOString(),
                        },
                        {
                          name: "valid_until",
                          label: "Valid until (optional, with offset)",
                          required: false,
                        },
                      ]}
                      onSave={async (v) => {
                        const { process_id, ...rest } = v;
                        await save("assignments", {
                          ...rest,
                          scope_id: process_id,
                          valid_until: v.valid_until || null,
                        });
                      }}
                    />
                  )}
                </>
              )}
              {view === "sops" && (
                <>
                  {can("sop") && (
                    <Editor
                      title="Import a text procedure as a draft"
                      submitLabel="Extract draft steps"
                      fields={[
                        processField,
                        { name: "name", label: "Imported procedure name" },
                        {
                          name: "document",
                          label: "Numbered or bulleted procedure text / Markdown",
                          type: "textarea",
                        },
                      ]}
                      onSave={async (values) => {
                        await mutate("/sops/from-text", {
                          process_id: values.process_id,
                          name: values.name,
                          document: values.document,
                        });
                      }}
                    />
                  )}
                  <section className="orbit-card">
                    <h2>Versioned procedure library</h2>
                    {rows("sops", [
                      ["name", "Procedure"],
                      ["version", "Version"],
                      ["status", "Governance"],
                      ["effective_from", "Effective from"],
                    ])}
                  </section>
                  {can("sop") && (
                    <Editor
                      title="Create structured SOP draft"
                      fields={[
                        processField,
                        { name: "name", label: "SOP name" },
                        {
                          name: "activities",
                          label:
                            "Activities: one per line — ID | Name | control or approval (optional)",
                          type: "textarea",
                          initial:
                            "request | Request received\nreview | Quality review | control\napprove | Approval | approval",
                        },
                        {
                          name: "route",
                          label: "Standard route (comma-separated activity IDs)",
                          initial: "request,review,approve",
                        },
                        {
                          name: "document",
                          label: "Procedure text / Markdown (optional)",
                          type: "textarea",
                          required: false,
                        },
                      ]}
                      onSave={async (v) => {
                        await save("sops", {
                          process_id: v.process_id,
                          name: v.name,
                          document: v.document,
                          route: v.route.split(",").map((s) => s.trim()),
                          activities: v.activities
                            .split("\n")
                            .filter(Boolean)
                            .map((line) => {
                              const [id, name, flags = ""] = line.split("|").map((s) => s.trim());
                              return {
                                id,
                                name,
                                control: flags.includes("control"),
                                approval: flags.includes("approval"),
                              };
                            }),
                        });
                      }}
                    />
                  )}
                </>
              )}
              {view === "imports" && (
                <>
                  <section className="orbit-card">
                    <h2>Retained connected evidence</h2>
                    {rows("evidence", [
                      ["title", "Record"],
                      ["evidence_class", "Classification"],
                      ["occurred_at", "Provider timestamp"],
                    ])}
                    <h2>Extraction review queue</h2>
                    {rows("reviews", [
                      ["status", "Review status"],
                      ["supporting_span", "Supporting text"],
                    ])}
                    <h2>Authorized evidence sources</h2>
                    {rows("sources", [
                      ["name", "Source"],
                      ["provider", "Provider"],
                      ["status", "Access"],
                      ["complete_logging", "Complete lifecycle logging"],
                    ])}
                  </section>
                  {can("sources") && (
                    <ConnectorControls path={path} sources={data.sources} onChanged={refresh} />
                  )}
                  {can("sources") && (
                    <Editor
                      title="Register a manual operational source"
                      fields={[
                        { name: "name", label: "Source name" },
                        {
                          name: "provider",
                          label: "Provider",
                          initial: "manual",
                          options: ["manual", "gmail", "slack", "jira"].map((value) => ({
                            value,
                            label: value,
                          })),
                        },
                        {
                          name: "selected_resource",
                          label:
                            "Selected Gmail label, Slack public channel ID, or Jira project key",
                          required: false,
                        },
                        {
                          name: "complete_logging",
                          label: "Logging declaration",
                          options: [
                            { value: "false", label: "Partial / unknown coverage" },
                            {
                              value: "true",
                              label: "Complete lifecycle logging (explicit declaration)",
                            },
                          ],
                        },
                        {
                          name: "sharing",
                          label: "Visibility and retention consent",
                          options: [
                            { value: "private", label: "Retain for my authorized access only" },
                            {
                              value: "shared",
                              label: "Retain and share with organization members",
                            },
                          ],
                        },
                      ]}
                      onSave={async (v) => {
                        await save("sources", {
                          name: v.name,
                          provider: v.provider,
                          selected_resource: v.selected_resource,
                          complete_logging: v.complete_logging === "true",
                          retention_consent: true,
                          sharing_consent: v.sharing === "shared",
                        });
                      }}
                    />
                  )}
                  {can("import") && (
                    <>
                      <Editor
                        title="Preview JSON operational dataset"
                        submitLabel="Validate & preview"
                        fields={[
                          processField,
                          {
                            name: "source_id",
                            label: "Authorized source",
                            options: entries(
                              data.sources.filter((s) => s.data.status === "active"),
                            ),
                          },
                          {
                            name: "dataset",
                            label:
                              "Dataset JSON: cases and events (case_ids use external case IDs)",
                            type: "textarea",
                            initial: '{"cases": [], "events": []}',
                          },
                        ]}
                        onSave={async (v) => {
                          const parsed: unknown = JSON.parse(v.dataset);
                          if (!parsed || typeof parsed !== "object" || Array.isArray(parsed))
                            throw new Error("Provide a dataset object");
                          const record = await post<RecordItem>(
                            `${path}/imports/preview`,
                            { ...parsed, source_id: v.source_id, process_id: v.process_id },
                            controller.current.signal,
                          );
                          setPreview(record);
                        }}
                      />
                      <FileUploader
                        processId={processId}
                        processes={data.processes}
                        sources={data.sources}
                        onPreview={async (payload) => {
                          const record = await post<RecordItem>(
                            `${path}/imports/file`,
                            payload,
                            controller.current.signal,
                          );
                          setPreview(record);
                        }}
                      />
                    </>
                  )}
                  {preview && (
                    <section className="orbit-card">
                      <h2>Validated import preview</h2>
                      <p>No operational records are published until confirmation.</p>
                      <pre>{pretty(preview.data)}</pre>
                      <button
                        className="orbit-primary"
                        onClick={() => {
                          mutate<{ job_id: string }>(`/imports/${preview.id}/confirm`, {})
                            .then((job) => {
                              setJobId(job.job_id);
                              setPreview(null);
                            })
                            .catch(fail);
                        }}
                      >
                        Confirm and import
                      </button>
                    </section>
                  )}
                </>
              )}
              {view === "cases" && (
                <>
                  <section className="orbit-card">
                    <div className="orbit-section-heading">
                      <h2>Observed cases</h2>
                      {can("analyze") && processId && (
                        <button
                          onClick={() => {
                            startAnalysis(processId).catch(fail);
                          }}
                        >
                          Analyze selected process
                        </button>
                      )}
                    </div>
                    {rows("cases", [
                      ["external_id", "Case"],
                      ["status", "Recorded status"],
                      ["opened_at", "Opened"],
                      ["sop_id", "Bound SOP version"],
                    ])}
                  </section>
                  <section className="orbit-card">
                    <h2>Reconstructed execution</h2>
                    <ResourceTable
                      rows={[...latestByCase.values()]}
                      columns={[
                        ["case_id", "Case reference"],
                        ["conformance", "Conformance"],
                        ["elapsed_minutes", "Elapsed minutes"],
                        ["total_waiting_minutes", "Waiting minutes"],
                        ["parallel", "Overlapping activities"],
                      ]}
                      onSelect={(row) => {
                        void inspect(row);
                      }}
                    />
                  </section>
                </>
              )}
              {view === "investigations" && (
                <>
                  <section className="orbit-card">
                    <h2>Evidence-backed findings</h2>
                    <FindingCards
                      rows={scoped("findings")}
                      onSelect={(row) => {
                        void inspect(row);
                      }}
                    />
                  </section>
                  <section className="orbit-card">
                    <h2>Investigation history</h2>
                    {rows("investigations", [
                      ["finding_id", "Finding reference"],
                      ["status", "Status"],
                      ["rationale", "Review rationale"],
                    ])}
                  </section>
                </>
              )}
              {view === "targets" && (
                <>
                  <section className="orbit-card">
                    <h2>Target versus actual</h2>
                    {rows("targets", [
                      ["name", "Target"],
                      ["value", "Completed cases"],
                      ["period_start", "Period start"],
                      ["period_end", "Period end"],
                    ])}
                  </section>
                  {can("scenario") && (
                    <Editor
                      title="Establish a target"
                      fields={[
                        processField,
                        { name: "name", label: "Target name" },
                        { name: "value", label: "Completed case target", type: "number" },
                        {
                          name: "period_start",
                          label: "Period start (with timezone)",
                          initial: new Date().toISOString(),
                        },
                        { name: "period_end", label: "Period end (with timezone)" },
                        {
                          name: "assumptions",
                          label: "Planning assumptions",
                          type: "textarea",
                          required: false,
                        },
                      ]}
                      onSave={async (v) => {
                        await save("targets", { ...v, value: Number(v.value) });
                      }}
                    />
                  )}
                </>
              )}
              {view === "scenarios" && (
                <>
                  <section className="orbit-card">
                    <h2>Conditional improvement scenarios</h2>
                    <p className="orbit-muted">
                      Scenarios preserve mandatory controls. Estimated waiting reductions are
                      conditional and do not represent labor or financial savings.
                    </p>
                    {rows("scenarios", [
                      ["name", "Scenario"],
                      ["activity", "Stage"],
                      ["reduction_fraction", "Assumed reduction"],
                      ["status", "Review"],
                    ])}
                  </section>
                  {can("scenario") && (
                    <Editor
                      title="Model a waiting-time intervention"
                      fields={[
                        processField,
                        { name: "name", label: "Scenario name" },
                        { name: "activity", label: "Eligible activity ID" },
                        {
                          name: "reduction_fraction",
                          label: "Assumed waiting reduction fraction (0–1)",
                          type: "number",
                          initial: "0.25",
                        },
                        {
                          name: "assumptions",
                          label: "Intervention and assumptions",
                          type: "textarea",
                        },
                      ]}
                      onSave={async (v) => {
                        await save("scenarios", {
                          ...v,
                          reduction_fraction: Number(v.reduction_fraction),
                        });
                      }}
                    />
                  )}
                </>
              )}
              {view === "analyst" && (
                <>
                  <section className="orbit-analyst-intro">
                    <span className="orbit-process-icon">
                      <CircleHelp size={24} />
                    </span>
                    <h2>Ask the evidence.</h2>
                    <p>
                      Read-only analytical operations, grounded in authorized records. Works without
                      an external model.
                    </p>
                  </section>
                  <Editor
                    title="Explore an operational question"
                    submitLabel="Get grounded answer"
                    fields={[
                      {
                        name: "operation",
                        label: "Question",
                        options: [
                          { value: "overview", label: "What does our operational overview show?" },
                          { value: "case", label: "What happened in this case?" },
                          { value: "ownership", label: "Who owns this process?" },
                          { value: "finding", label: "What evidence supports this finding?" },
                        ],
                      },
                      {
                        name: "resource_id",
                        label: "Case, process or finding internal ID (optional for overview)",
                        required: false,
                      },
                    ]}
                    onSave={async (v) => {
                      setResult(
                        await post(
                          `${path}/analyst/query`,
                          { ...v, resource_id: v.resource_id || null },
                          controller.current.signal,
                        ),
                      );
                    }}
                  />
                </>
              )}
              {view === "settings" && (
                <>
                  {can("settings") && (
                    <Editor
                      title="Organization settings"
                      submitLabel="Save settings"
                      fields={[
                        {
                          name: "name",
                          label: "Organization display name",
                          initial: organization?.name,
                        },
                        {
                          name: "timezone",
                          label: "Organization timezone",
                          initial: organization?.timezone,
                        },
                      ]}
                      onSave={async (values) => {
                        await request(path, {
                          method: "PUT",
                          body: JSON.stringify({
                            ...organization,
                            name: values.name,
                            timezone: values.timezone,
                          }),
                          signal: controller.current.signal,
                        });
                        await refreshSession();
                        refresh();
                      }}
                    />
                  )}
                  {can("structure") && (
                    <Editor
                      title="Import organizational structure"
                      submitLabel="Validate or import structure"
                      fields={[
                        {
                          name: "document",
                          label: "Structure bundle JSON (dry_run defaults to true)",
                          type: "textarea",
                          initial:
                            '{"units":[],"people":[],"processes":[],"assignments":[],"sops":[],"dry_run":true}',
                        },
                      ]}
                      onSave={async (values) => {
                        setResult(await mutate("/structure/import", JSON.parse(values.document)));
                      }}
                    />
                  )}

                  {can("members") ? (
                    <>
                      <section className="orbit-card">
                        <h2>Workspace membership</h2>
                        <table>
                          <thead>
                            <tr>
                              <th>Username</th>
                              <th>Application role</th>
                            </tr>
                          </thead>
                          <tbody>
                            {members.map((m) => (
                              <tr key={m.user_id}>
                                <td>{m.username}</td>
                                <td>{readable(m.role)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </section>
                      <Editor
                        title="Provision or update a member"
                        fields={[
                          { name: "username", label: "Username" },
                          {
                            name: "role",
                            label: "Application authorization role",
                            options: [
                              "owner",
                              "administrator",
                              "operations_manager",
                              "process_owner",
                              "analyst",
                              "member",
                              "viewer",
                              "remove",
                            ].map((value) => ({ value, label: readable(value) })),
                          },
                          {
                            name: "password",
                            label: "Initial password for new account (12+ characters)",
                            type: "password",
                            required: false,
                          },
                        ]}
                        onSave={async (v) => {
                          await mutate("/members", {
                            username: v.username,
                            role: v.role === "remove" ? null : v.role,
                            password: v.password || null,
                          });
                        }}
                      />
                      <section className="orbit-card">
                        <h2>Audit history</h2>
                        <pre>{pretty(audit)}</pre>
                      </section>
                    </>
                  ) : (
                    <Empty
                      title="Administrator access required"
                      body="Your current application role does not allow membership management."
                    />
                  )}
                </>
              )}
              {result != null && (
                <section className="orbit-card">
                  <h2>Evidence-grounded result</h2>
                  <pre>{pretty(result)}</pre>
                </section>
              )}
            </>
          )}
          <footer className="orbit-content-footer">
            <span>ORBIT · Organizational observability & intelligence</span>
            <span>{organization?.timezone ?? "Explicit timezones"} · Single-instance SQLite</span>
          </footer>
        </section>
      </main>
      {detail && (
        <div className="orbit-detail-backdrop" onClick={() => setDetail(null)}>
          <section
            className="orbit-detail"
            role="dialog"
            aria-modal="true"
            aria-label="Operational record detail"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              className="orbit-close"
              aria-label="Close detail"
              onClick={() => setDetail(null)}
            >
              <X size={20} />
            </button>
            <p className="orbit-eyebrow">{readable(detail.kind)}</p>
            <h2>
              {text(
                detail.data.name ?? detail.data.external_id ?? detail.data.kind ?? "Record detail",
              )}
            </h2>
            <p className="orbit-muted">Internal reference: {detail.id}</p>
            <RecordDetail record={detail} data={data} />
            {["sops", "assignments", "targets", "scenarios", "investigations"].includes(
              detail.kind,
            ) && (
              <button
                onClick={() => {
                  request(`${path}/resources/${detail.kind}/${detail.id}/versions`, {
                    signal: controller.current.signal,
                  })
                    .then(setResult)
                    .catch(fail);
                }}
              >
                View version history
              </button>
            )}
            {((detail.kind === "sops" && detail.data.status === "draft" && can("sop")) ||
              (["people", "units", "assignments", "processes"].includes(detail.kind) &&
                can("structure"))) && (
              <Editor
                key={detail.id + "edit"}
                title="Edit validated record"
                submitLabel="Save changes"
                fields={[
                  {
                    name: "document",
                    label: "Structured record JSON",
                    type: "textarea",
                    initial: pretty(detail.data),
                  },
                ]}
                onSave={async (values) => {
                  const updated = await request<RecordItem>(
                    `${path}/resources/${detail.kind}/${detail.id}`,
                    { method: "PUT", body: values.document, signal: controller.current.signal },
                  );
                  setDetail(updated);
                  refresh();
                }}
              />
            )}
            {detail.kind === "reviews" && detail.data.status === "pending" && can("review") && (
              <Editor
                title="Review extraction proposal"
                submitLabel="Record review"
                fields={[
                  {
                    name: "action",
                    label: "Decision",
                    options: [
                      { value: "accept", label: "Accept classification" },
                      { value: "reject", label: "Reject proposal" },
                    ],
                  },
                  { name: "rationale", label: "Review rationale", type: "textarea" },
                ]}
                onSave={async (values) => {
                  await mutate(`/reviews/${detail.id}/decision`, {
                    accept: values.action === "accept",
                    rationale: values.rationale,
                  });
                  setDetail(null);
                }}
              />
            )}
            {detail.kind === "evidence" && can("review") && (
              <Editor
                title="Propose an operational interpretation"
                submitLabel="Submit for review"
                fields={[
                  {
                    name: "document",
                    label:
                      "Candidate Event JSON (existing case_ids and non-observed evidence_class required)",
                    type: "textarea",
                  },
                  { name: "rationale", label: "Exact supporting source text", type: "textarea" },
                ]}
                onSave={async (values) => {
                  await mutate("/reviews", {
                    evidence_id: detail.id,
                    source_id: detail.data.source_id,
                    candidate: JSON.parse(values.document),
                    supporting_span: values.rationale,
                  });
                }}
              />
            )}

            {detail.kind === "sops" && can("sop") && (
              <>
                <Editor
                  key={detail.id + text(detail.data.status)}
                  title="SOP governance"
                  submitLabel="Apply governance action"
                  fields={[
                    {
                      name: "action",
                      label: "Action",
                      options: [
                        "submit-review",
                        "approve",
                        "activate",
                        "supersede",
                        "archive",
                        "new-version",
                      ].map((value) => ({ value, label: readable(value) })),
                    },
                    {
                      name: "effective_from",
                      label: "Effective from (required for approval, with offset)",
                      initial: new Date().toISOString(),
                      required: false,
                    },
                    {
                      name: "rationale",
                      label: "Review rationale",
                      type: "textarea",
                      required: false,
                    },
                  ]}
                  onSave={async (v) => {
                    const sop = await mutate<SOP>(`/sops/${detail.id}/${v.action}`, {
                      rationale: v.rationale,
                      effective_from: v.effective_from || null,
                    });
                    setDetail({
                      id: sop.id ?? detail.id,
                      kind: "sops",
                      data: sop as unknown as RecordItem["data"],
                    });
                  }}
                />
                <button
                  onClick={() => {
                    post(`${path}/sops/${detail.id}/validate`, {}, controller.current.signal)
                      .then(setResult)
                      .catch(fail);
                  }}
                >
                  Validate procedure
                </button>
              </>
            )}
            {detail.kind === "sources" && can("sources") && detail.data.status === "active" && (
              <button
                className="orbit-danger"
                onClick={() => {
                  request(`${path}/resources/sources/${detail.id}`, {
                    method: "PUT",
                    body: JSON.stringify({ ...detail.data, status: "withdrawn" }),
                    signal: controller.current.signal,
                  })
                    .then(() => {
                      setDetail(null);
                      refresh();
                    })
                    .catch(fail);
                }}
              >
                Withdraw source access
              </button>
            )}
            {detail.kind === "findings" && can("resolve") && (
              <Editor
                title="Open an investigation"
                fields={[
                  {
                    name: "resolution_owner_id",
                    label: "Resolution owner (optional)",
                    options: entries(data.people),
                    required: false,
                  },
                  { name: "rationale", label: "Review rationale", type: "textarea" },
                ]}
                onSave={async (v) => {
                  await save("investigations", {
                    ...v,
                    finding_id: detail.id,
                    resolution_owner_id: v.resolution_owner_id || null,
                  });
                }}
              />
            )}
            {detail.kind === "investigations" && can("resolve") && (
              <Editor
                title="Record investigation decision"
                fields={[
                  {
                    name: "status",
                    label: "Status",
                    options: [
                      "open",
                      "under_review",
                      "evidence_requested",
                      "confirmed",
                      "dismissed",
                      "corrective_action_proposed",
                      "resolved",
                      "reopened",
                    ].map((value) => ({ value, label: readable(value) })),
                  },
                  { name: "rationale", label: "Decision rationale", type: "textarea" },
                  {
                    name: "corrective_action",
                    label: "Corrective action",
                    type: "textarea",
                    required: false,
                  },
                ]}
                onSave={async (v) => {
                  await request(`${path}/resources/investigations/${detail.id}`, {
                    method: "PUT",
                    body: JSON.stringify({ ...detail.data, ...v }),
                    signal: controller.current.signal,
                  });
                  setDetail(null);
                  refresh();
                }}
              />
            )}
            {["targets", "scenarios"].includes(detail.kind) && (
              <button
                className="orbit-primary"
                onClick={() => {
                  request(
                    `${path}/${detail.kind}/${detail.id}/${detail.kind === "targets" ? "assessment" : "evaluation"}`,
                    { signal: controller.current.signal },
                  )
                    .then((value) => {
                      setResult(value);
                      setDetail(null);
                    })
                    .catch(fail);
                }}
              >
                Evaluate against evidence <ArrowUpRight size={16} />
              </button>
            )}
            {detail.kind === "cases" && (
              <section>
                <h3>Observed event timeline</h3>
                {data.events
                  .filter(
                    (e) => Array.isArray(e.data.case_ids) && e.data.case_ids.includes(detail.id),
                  )
                  .sort((a, b) => text(a.data.occurred_at).localeCompare(text(b.data.occurred_at)))
                  .map((event) => (
                    <button
                      className="orbit-timeline-row"
                      key={event.id}
                      onClick={() => setDetail(event)}
                    >
                      <span>
                        {text(event.data.activity)} · {text(event.data.lifecycle)}
                      </span>
                      <small>{text(event.data.occurred_at)}</small>
                      <span className="orbit-badge">{text(event.data.evidence_class)}</span>
                    </button>
                  ))}
              </section>
            )}
            {result != null && <pre>{pretty(result)}</pre>}
          </section>
        </div>
      )}
    </div>
  );
}

function ResourceTable({
  rows,
  columns,
  onSelect,
  timezone = "UTC",
}: {
  rows: RecordItem[];
  columns: [string, string][];
  onSelect: (row: RecordItem) => void;
  timezone?: string;
}) {
  const [page, setPage] = useState(0);
  const current = Math.min(page, Math.max(0, Math.ceil(rows.length / 20) - 1));
  if (!rows.length) return <p className="orbit-empty-small">No records yet in this workspace.</p>;
  return (
    <>
      <div className="orbit-table-scroll">
        <table>
          <thead>
            <tr>
              {columns.map(([key, label]) => (
                <th key={key}>{label}</th>
              ))}
              <th>Details</th>
            </tr>
          </thead>
          <tbody>
            {rows.slice(current * 20, current * 20 + 20).map((row) => (
              <tr key={row.id}>
                {columns.map(([key]) => (
                  <td key={key}>
                    {key === "status" || key === "conformance" ? (
                      <span className="orbit-badge">{readable(row.data[key])}</span>
                    ) : /(_at$|valid_from|valid_until|effective_from|effective_until|period_start|period_end)/.test(
                        key,
                      ) ? (
                      localTime(row.data[key], timezone)
                    ) : (
                      text(row.data[key])
                    )}
                  </td>
                ))}
                <td>
                  <button
                    aria-label={`Inspect ${text(row.data.name ?? row.data.external_id ?? row.id)}`}
                    onClick={() => onSelect(row)}
                  >
                    <ArrowUpRight size={16} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > 20 && (
        <div className="orbit-pagination">
          <button disabled={current === 0} onClick={() => setPage(current - 1)}>
            Previous
          </button>
          <span>
            Page {current + 1} · {rows.length} records
          </span>
          <button disabled={(current + 1) * 20 >= rows.length} onClick={() => setPage(current + 1)}>
            Next
          </button>
        </div>
      )}
    </>
  );
}
function FindingCards({
  rows,
  onSelect,
}: {
  rows: RecordItem[];
  onSelect: (row: RecordItem) => void;
}) {
  return rows.length ? (
    <div className="orbit-findings">
      {rows.map((row) => (
        <button className="orbit-finding" key={row.id} onClick={() => onSelect(row)}>
          <span className={`orbit-finding-dot ${text(row.data.classification)}`} />
          <span>
            <strong>{text(row.data.description)}</strong>
            <small>
              {readable(row.data.classification)} · {readable(row.data.kind)}
            </small>
          </span>
          <ArrowUpRight size={17} />
        </button>
      ))}
    </div>
  ) : (
    <Empty
      title="No findings to show"
      body="Import and analyze operational records to produce evidence-backed assessments."
    />
  );
}
function Empty({ title, body, action }: { title: string; body: string; action?: () => void }) {
  return (
    <div className="orbit-empty">
      <Layers3 size={28} />
      <h3>{title}</h3>
      <p>{body}</p>
      {action && (
        <button onClick={action}>
          Get started <ArrowUpRight size={15} />
        </button>
      )}
    </div>
  );
}
function RecordDetail({ record, data }: { record: RecordItem; data: Data }) {
  return (
    <>
      <dl className="orbit-record-fields">
        {Object.entries(record.data)
          .filter(([key]) => !["id", "organization_id"].includes(key))
          .map(([key, value]) => (
            <div key={key}>
              <dt>{readable(key)}</dt>
              <dd>
                {typeof value === "object" && value !== null ? (
                  <pre>{pretty(value)}</pre>
                ) : (
                  text(value)
                )}
              </dd>
            </div>
          ))}
      </dl>
      {Array.isArray(record.data.evidence_ids) && (
        <div>
          <h3>Supporting evidence</h3>
          {record.data.evidence_ids.map((id) => {
            const event = data.events.find((e) => e.id === id);
            return (
              <details key={text(id)}>
                <summary>
                  {event
                    ? `${text(event.data.activity)} · ${text(event.data.occurred_at)}`
                    : "Evidence unavailable"}
                </summary>
                {event && <pre>{pretty(event.data)}</pre>}
              </details>
            );
          })}
        </div>
      )}
    </>
  );
}
function FileUploader({
  processId,
  processes,
  sources,
  onPreview,
}: {
  processId: string;
  processes: RecordItem[];
  sources: RecordItem[];
  onPreview: (payload: unknown) => Promise<void>;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="orbit-editor"
      onSubmit={(e) => {
        e.preventDefault();
        const form = e.currentTarget;
        const values = new FormData(form);
        const file = values.get("file");
        if (!(file instanceof File) || file.size > 4 * 1024 * 1024) {
          setError("Select a file up to 4 MB");
          return;
        }
        setBusy(true);
        setError("");
        const reader = new FileReader();
        reader.onload = () => {
          Promise.resolve()
            .then(() =>
              onPreview({
                process_id: values.get("process_id"),
                source_id: values.get("source_id"),
                format: file.name.split(".").pop()?.toLowerCase(),
                content_base64: String(reader.result).split(",")[1],
                timezone: values.get("timezone") || null,
                mapping: JSON.parse(text(values.get("mapping") || "{}")),
              }),
            )
            .catch((err: unknown) => setError(err instanceof Error ? err.message : "Import failed"))
            .finally(() => setBusy(false));
        };
        reader.onerror = () => {
          setError("File could not be read");
          setBusy(false);
        };
        reader.readAsDataURL(file);
      }}
    >
      <h3>Upload CSV, XLSX or JSON</h3>
      <div className="orbit-fields">
        <label>
          Process
          <select name="process_id" required defaultValue={processId}>
            <option value="">Select…</option>
            {entries(processes).map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Source
          <select name="source_id" required>
            <option value="">Select…</option>
            {entries(sources.filter((s) => s.data.status === "active")).map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <label>
          Explicit import timezone
          <input name="timezone" defaultValue="Asia/Kolkata" />
        </label>
        <label>
          Column mapping JSON (canonical name → file header)
          <input name="mapping" defaultValue="{}" />
        </label>
        <label>
          Operational dataset
          <input name="file" type="file" accept=".csv,.xlsx,.json" required />
        </label>
      </div>
      {error && <p role="alert">{error}</p>}
      <button className="orbit-primary" disabled={busy}>
        {busy ? "Validating…" : "Validate file"}
        <Upload size={15} />
      </button>
    </form>
  );
}

function ConnectorControls({
  path,
  sources,
  onChanged,
}: {
  path: string;
  sources: RecordItem[];
  onChanged: () => void;
}) {
  const [states, setStates] = useState<
    Record<string, { configured: boolean; account: string | null }>
  >({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    Promise.all(
      ["gmail", "slack", "jira"].map(
        async (provider) =>
          [
            provider,
            await request<{ configured: boolean; account: string | null }>(
              `/connectors/${provider}`,
              { signal: controller.signal },
            ),
          ] as const,
      ),
    )
      .then((values) => {
        if (!controller.signal.aborted) setStates(Object.fromEntries(values));
      })
      .catch(() => {
        if (!controller.signal.aborted) setError("Provider status unavailable");
      });
    return () => controller.abort();
  }, []);
  return (
    <section className="orbit-card">
      <h2>Interactive provider authorization</h2>
      <p className="orbit-muted">
        Authorize your own account, then explicitly select and retain a source. No unattended
        synchronization or refresh tokens are stored.
      </p>
      <div className="orbit-connector-grid">
        {["gmail", "slack", "jira"].map((provider) => (
          <article key={provider}>
            <strong>{provider.toUpperCase()}</strong>
            <p>
              {states[provider]?.account ??
                (states[provider]?.configured ? "Authorization required" : "Not configured")}
            </p>
            <button
              disabled={!states[provider]?.configured}
              onClick={() => {
                post<{ authorization_url: string }>(`/connectors/${provider}/start`, {})
                  .then((result) => {
                    window.location.assign(result.authorization_url);
                  })
                  .catch((e: unknown) =>
                    setError(e instanceof Error ? e.message : "Authorization failed"),
                  );
              }}
            >
              Authorize {provider}
            </button>
            {states[provider]?.account && (
              <button
                onClick={() => {
                  request(`/connectors/${provider}`, { method: "DELETE" })
                    .then(() =>
                      setStates((prior) => ({
                        ...prior,
                        [provider]: { configured: true, account: null },
                      })),
                    )
                    .catch((e: unknown) => setError(text(e)));
                }}
              >
                Disconnect
              </button>
            )}
          </article>
        ))}
      </div>
      <form
        className="orbit-editor"
        onSubmit={(event) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          setBusy(true);
          setError("");
          post(`${path}/sources/${text(form.get("source_id"))}/retrieve`, {
            confirm_read: true,
            confirm_retention: true,
            confirm_visibility: true,
          })
            .then(onChanged)
            .catch((e: unknown) =>
              setError(e instanceof Error ? e.message : "Source retrieval failed"),
            )
            .finally(() => setBusy(false));
        }}
      >
        <h3>Retrieve a selected provider source</h3>
        <label>
          Selected provider source
          <select name="source_id" required>
            <option value="">Select…</option>
            {entries(
              sources.filter(
                (source) => source.data.provider !== "manual" && source.data.status === "active",
              ),
            ).map((source) => (
              <option key={source.value} value={source.value}>
                {source.label}
              </option>
            ))}
          </select>
        </label>
        <p>
          <label>
            <input type="checkbox" required /> I authorize retrieval of this selected source.
          </label>
        </p>
        <p>
          <label>
            <input type="checkbox" required /> I authorize retention of the returned content.
          </label>
        </p>
        <p>
          <label>
            <input type="checkbox" required /> I confirm the source’s configured organization
            visibility.
          </label>
        </p>
        <button className="orbit-primary" disabled={busy}>
          {busy ? "Retrieving…" : "Retrieve authorized evidence"}
        </button>
      </form>
      {error && (
        <p role="alert" className="orbit-error">
          {error}
        </p>
      )}
    </section>
  );
}
