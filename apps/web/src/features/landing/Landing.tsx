import { useState } from "react";
import {
  BookOpen,
  CheckCircle2,
  Clock3,
  FileText,
  FolderOpen,
  Mail,
  MessagesSquare,
  Network,
  ShieldCheck,
  ListChecks,
  Menu,
  X,
  Sparkles,
  ArrowRight,
} from "lucide-react";
import { Brand } from "../../ui/Brand";

// All public examples are invented, not read from the workbook or API.
const revisions = [
  {
    date: "12 May",
    value: "Monday, 09:00",
    label: "Initial approval",
    reason: "Initial release plan",
    note: "The first approved schedule was Monday morning.",
  },
  {
    date: "15 May",
    value: "Thursday, 14:00",
    label: "Revised approval",
    reason: "Additional review required",
    note: "The review was recorded before the schedule was changed.",
  },
] as const;

function ArchiveDiagram({ revision, compact = false }: { revision: number; compact?: boolean }) {
  return (
    <svg
      className={`landing-archive-diagram${compact ? " diagram-compact" : ""}`}
      viewBox="0 0 590 360"
      role="img"
      aria-label="Illustrative relationship between a project, its approved revisions and a meeting note"
    >
      <defs>
        <pattern
          id={compact ? "archive-dots-small" : "archive-dots"}
          width="23"
          height="23"
          patternUnits="userSpaceOnUse"
        >
          <circle cx="2" cy="2" r=".7" fill="currentColor" opacity=".18" />
        </pattern>
      </defs>
      <rect
        width="590"
        height="360"
        fill={`url(#${compact ? "archive-dots-small" : "archive-dots"})`}
      />
      <g fill="none" stroke="currentColor" opacity=".16">
        <ellipse cx="295" cy="180" rx="210" ry="128" transform="rotate(-13 295 180)" />
        <ellipse cx="295" cy="180" rx="210" ry="128" transform="rotate(15 295 180)" />
        <circle cx="295" cy="180" r="113" strokeDasharray="3 7" />
      </g>
      <g fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
        <path d="M130 180C170 180 170 92 222 92" opacity=".55" />
        <path d="M130 180C170 180 170 268 222 268" opacity={revision ? ".8" : ".22"} />
        <path d="M295 123V237" strokeDasharray="4 6" opacity={revision ? ".9" : ".18"} />
        <path d="M369 268C420 268 415 180 460 180" opacity={revision ? ".75" : ".18"} />
        <path d="M369 92C420 92 415 180 460 180" opacity=".28" />
      </g>
      <g className="diagram-node">
        <rect x="25" y="147" width="105" height="66" rx="12" />
        <circle cx="46" cy="168" r="4" />
        <text x="43" y="190">
          Project
        </text>
        <text x="43" y="203" className="diagram-meta">
          Example
        </text>
      </g>
      <g className={`diagram-node${revision === 0 ? " diagram-active" : ""}`}>
        <rect x="222" y="60" width="147" height="64" rx="11" />
        <circle cx="242" cy="79" r="4" />
        <text x="239" y="98">
          Initial approval
        </text>
        <text x="239" y="112" className="diagram-meta">
          12 May
        </text>
      </g>
      <g className={`diagram-node${revision === 1 ? " diagram-active" : " diagram-future"}`}>
        <rect x="222" y="236" width="147" height="64" rx="11" />
        <circle cx="242" cy="255" r="4" />
        <text x="239" y="274">
          Revised approval
        </text>
        <text x="239" y="288" className="diagram-meta">
          15 May
        </text>
      </g>
      <g className={`diagram-node${revision === 0 ? " diagram-future" : ""}`}>
        <rect x="460" y="147" width="107" height="66" rx="11" />
        <circle cx="480" cy="168" r="4" />
        <text x="477" y="190">
          Review note
        </text>
        <text x="477" y="203" className="diagram-meta">
          15 May
        </text>
      </g>
      <circle cx="295" cy="180" r="15" fill="currentColor" opacity=".1" />
      <circle className="diagram-pulse" cx="295" cy="180" r="5" fill="currentColor" />
    </svg>
  );
}

function HeroDemo() {
  const [revision, setRevision] = useState(1);
  return (
    <div className="landing-hero-demo">
      <div className="demo-topline">
        <span>
          <span className="demo-indicator" /> ORGANIZATIONAL MEMORY
        </span>
        <span>Illustrative demo</span>
      </div>
      <ArchiveDiagram revision={revision} />
      <div className="demo-result" aria-live="polite">
        <div>
          <p className="demo-caption">Approved release schedule</p>
          <p className="demo-value">{revisions[revision === 0 ? 0 : 1].value}</p>
        </div>
        <span className="demo-status">
          <CheckCircle2 size={15} aria-hidden="true" /> Example record
        </span>
      </div>
      <div className="demo-time">
        <div className="demo-time-label">
          <Clock3 size={16} aria-hidden="true" /> Explore the timeline
        </div>
        <div className="demo-date-options" aria-label="Illustrative revision date">
          {revisions.map((item, index) => (
            <button
              type="button"
              key={item.date}
              className={revision === index ? "demo-date-active" : ""}
              aria-pressed={revision === index}
              onClick={() => setRevision(index)}
            >
              {item.date}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

const showcase = [
  {
    id: "conversation",
    title: "Conversation",
    text: "Ask in everyday language. Follow up without starting over. Each answer is grounded in the accessible decision records.",
    icon: MessagesSquare,
  },
  {
    id: "timeline",
    title: "Time Machine",
    text: "Travel back to a selected time and see the decision that was approved then—not the latest version by default.",
    icon: Clock3,
  },
  {
    id: "graph",
    title: "Knowledge Graph",
    text: "See how records, meetings and people relate. Follow the evidence behind a connection rather than relying on a suggestion.",
    icon: Network,
  },
] as const;
type Showcase = (typeof showcase)[number]["id"];

function ProductShowcase() {
  const [tab, setTab] = useState<Showcase>("conversation");
  const [revision, setRevision] = useState(1);
  const [source, setSource] = useState<"approval" | "review" | null>(null);
  return (
    <div className="showcase-grid">
      <div className="showcase-navigation">
        {showcase.map(({ id, title, text, icon: Icon }) => (
          <button
            type="button"
            key={id}
            className={`showcase-tab${tab === id ? " showcase-tab-active" : ""}`}
            aria-pressed={tab === id}
            onClick={() => {
              setTab(id);
              setSource(null);
            }}
          >
            <Icon size={22} aria-hidden="true" />
            <span>
              <strong>{title}</strong>
              {tab === id && <span className="showcase-tab-description">{text}</span>}
            </span>
          </button>
        ))}
      </div>
      <div className="showcase-window" aria-label={`${tab} illustrative demo`}>
        <div className="showcase-chrome">
          <span className="showcase-chrome-brand">
            <span className="showcase-chrome-dot" /> Continuum /{" "}
            {showcase.find((item) => item.id === tab)?.title}
          </span>
          <span>Example only</span>
        </div>
        {tab === "conversation" && (
          <div className="showcase-conversation">
            <p className="showcase-question">Why did the release date change?</p>
            <div className="showcase-answer">
              <span className="landing-eyebrow">VERIFIED CONTEXT</span>
              <p>
                The approved schedule moved from Monday morning to{" "}
                <strong>Thursday at 14:00</strong> to allow an additional review.
              </p>
              <div className="showcase-citations">
                <button
                  type="button"
                  aria-pressed={source === "approval"}
                  onClick={() => setSource(source === "approval" ? null : "approval")}
                >
                  <FileText size={15} /> Approval record
                </button>
                <button
                  type="button"
                  aria-pressed={source === "review"}
                  onClick={() => setSource(source === "review" ? null : "review")}
                >
                  <FileText size={15} /> Review note
                </button>
              </div>
              {source && (
                <div className="showcase-source" role="status">
                  <strong>
                    Illustrative {source === "approval" ? "approval record" : "review note"}
                  </strong>
                  <p>
                    {source === "approval"
                      ? "Schedule amended to Thursday, 14:00 after the additional review was required."
                      : "The team requested an additional review before release."}
                  </p>
                </div>
              )}
            </div>
            <a className="showcase-compose" href="/app">
              Ask a follow-up in your workspace <MessagesSquare size={18} />
            </a>
          </div>
        )}
        {tab === "timeline" && (
          <div className="showcase-timeline">
            <p className="landing-eyebrow">APPROVED AT SELECTED TIME</p>
            <p className="showcase-value" aria-live="polite">
              {revisions[revision === 0 ? 0 : 1].value}
            </p>
            <p>{revisions[revision === 0 ? 0 : 1].note}</p>
            <input
              aria-label="Illustrative timeline revision"
              type="range"
              min="0"
              max="1"
              step="1"
              value={revision}
              onChange={(event) => setRevision(Number(event.target.value))}
            />
            <div className="showcase-timeline-labels">
              <span>12 May · initial</span>
              <span>15 May · revised</span>
            </div>
            {revisions.map((item, index) => (
              <button
                className={`showcase-revision${revision === index ? " showcase-revision-active" : ""}`}
                key={item.date}
                type="button"
                aria-pressed={revision === index}
                onClick={() => setRevision(index)}
              >
                <span>{item.date}</span>
                <strong>{item.value}</strong>
                <span>{item.label}</span>
              </button>
            ))}
          </div>
        )}
        {tab === "graph" && (
          <div className="showcase-graph">
            <ArchiveDiagram revision={revision} compact />
            <p className="showcase-graph-note">
              Select a point in time to see which records are available.
            </p>
            <div className="showcase-citations">
              {revisions.map((item, index) => (
                <button
                  type="button"
                  key={item.date}
                  aria-pressed={revision === index}
                  onClick={() => setRevision(index)}
                >
                  {item.date}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export function Landing() {
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <div className="landing">
      <a className="landing-skip" href="#main-content">
        Skip to content
      </a>
      <header
        className="landing-header"
        onKeyDown={(event) => {
          if (event.key === "Escape") setMenuOpen(false);
        }}
      >
        <div className="landing-container landing-header-inner">
          <a className="brand-home" href="/" aria-label="Continuum home">
            <Brand />
          </a>
          <nav
            className={`landing-nav${menuOpen ? " landing-nav-open" : ""}`}
            aria-label="Main navigation"
          >
            <a href="#platform" onClick={() => setMenuOpen(false)}>
              Platform
            </a>
            <a href="#how-it-works" onClick={() => setMenuOpen(false)}>
              How it works
            </a>
            <a href="#trust" onClick={() => setMenuOpen(false)}>
              Trust
            </a>
            <a className="landing-mobile-login" href="/login">
              Sign in
            </a>
          </nav>
          <div className="landing-header-actions">
            <a className="landing-text-link" href="/login">
              Sign in
            </a>
            <a className="landing-cta landing-cta-small orbit-glow-btn" href="/operations">
              <span className="orbit-badge-icon">
                <img
                  src="/orbit-mark-light.png"
                  alt=""
                  className="orbit-button-mark"
                  width="22"
                  height="18"
                />
              </span>
              <span>ORBIT Workspace</span>
              <ArrowRight size={14} className="orbit-arrow-icon" />
            </a>
            <button
              className="landing-menu"
              type="button"
              aria-expanded={menuOpen}
              aria-label={menuOpen ? "Close menu" : "Open menu"}
              onClick={() => setMenuOpen((value) => !value)}
            >
              {menuOpen ? <X size={23} /> : <Menu size={23} />}
            </button>
          </div>
        </div>
      </header>
      <main id="main-content">
        <section className="landing-container landing-hero">
          <div className="landing-hero-copy">
            <p className="landing-eyebrow">
              <span /> THE ORGANIZATIONAL MEMORY PLATFORM
            </p>
            <h1>
              Know what changed.
              <br />
              <em>Understand why.</em>
            </h1>
            <p className="landing-lede">
              Keep the context behind every decision. Explore the history, the evidence, and the
              knowledge your organization is allowed to access.
            </p>
            <div className="landing-hero-actions">
              <a className="landing-cta" href="/app">
                Launch Continuum Workspace
              </a>
              <a className="landing-secondary orbit-hero-link" href="/operations">
                <img src="/orbit-mark.png" alt="" width="20" height="16" />
                <span>Open ORBIT Operations</span>
                <ArrowRight size={15} />
              </a>
            </div>
            <p className="landing-hero-note">
              <ShieldCheck size={16} aria-hidden="true" /> Evidence first. Context always.
            </p>
          </div>
          <HeroDemo />
        </section>
        <div className="landing-container landing-proofbar">
          <span>
            <BookOpen size={17} /> Source-backed answers
          </span>
          <span>
            <Clock3 size={17} /> Historical decision context
          </span>
          <span>
            <ShieldCheck size={17} /> Access-aware knowledge
          </span>
        </div>
        <section className="landing-container landing-problem">
          <div>
            <p className="landing-eyebrow">THE MISSING CONTEXT</p>
            <h2>
              Information isn’t scarce.
              <br />
              Context is.
            </h2>
          </div>
          <div>
            <p>
              Important decisions live across records, discussions and meetings. A newer suggestion
              can look like an approved decision. An older record can look current.
            </p>
            <p>
              Continuum brings the evidence together while preserving the distinction between the
              decision, its history and the discussion around it.
            </p>
          </div>
        </section>
        <section id="platform" className="landing-product">
          <div className="landing-container">
            <div className="landing-section-heading">
              <p className="landing-eyebrow">THE WORKSPACE</p>
              <h2>
                Find the answer.
                <br />
                Then follow the evidence.
              </h2>
              <p>Explore the product through a self-contained, fictional example.</p>
            </div>
            <ProductShowcase />
          </div>
        </section>
        <section id="how-it-works" className="landing-container landing-steps">
          <div className="landing-section-heading">
            <p className="landing-eyebrow">HOW IT WORKS</p>
            <h2>From records to context.</h2>
          </div>
          <div className="landing-step-grid">
            {[
              {
                icon: FolderOpen,
                title: "Connect",
                text: "Import the records that form your organizational memory.",
              },
              {
                icon: Network,
                title: "Understand",
                text: "Link related evidence, projects and versions.",
              },
              {
                icon: Clock3,
                title: "Resolve",
                text: "Evaluate authority and historical eligibility.",
              },
              {
                icon: BookOpen,
                title: "Cite",
                text: "Present the answer with supporting source records.",
              },
            ].map(({ icon: Icon, title, text }) => (
              <article key={title}>
                <Icon size={25} aria-hidden="true" />
                <h3>{title}</h3>
                <p>{text}</p>
              </article>
            ))}
          </div>
        </section>
        <section className="landing-container landing-integrations">
          <div>
            <p className="landing-eyebrow">CONNECTED KNOWLEDGE</p>
            <h2>One place for context.</h2>
            <p>
              Start with the verified workbook connector. Search selected Gmail test messages; Slack
              and Jira authorization pilots prepare for further live record retrieval.
            </p>
          </div>
          <div className="landing-integrations-list">
            {[
              { icon: FileText, name: "Excel", status: "Available" },
              { icon: MessagesSquare, name: "Slack", status: "OAuth pilot" },
              { icon: ListChecks, name: "Jira", status: "OAuth pilot" },
              { icon: Mail, name: "Gmail", status: "Search pilot" },
            ].map(({ icon: Icon, name, status }) => (
              <div key={name}>
                <Icon size={22} aria-hidden="true" />
                <strong>{name}</strong>
                <span className={status === "Available" ? "integration-available" : ""}>
                  {status}
                </span>
              </div>
            ))}
          </div>
        </section>
        <section id="trust" className="landing-trust">
          <div className="landing-container landing-trust-inner">
            <div>
              <p className="landing-eyebrow">BUILT FOR TRUST</p>
              <h2>
                Built around
                <br />
                the evidence.
              </h2>
              <p>
                Continuum uses the decision ledger and access policy to establish what can be
                answered. The optional conversational model helps understand a question; it does not
                decide organizational facts.
              </p>
            </div>
            <div className="landing-trust-list">
              <div>
                <ShieldCheck size={25} />
                <span>
                  <strong>Permissions remain in control.</strong>
                  <p>Every evidence request is checked on the server.</p>
                </span>
              </div>
              <div>
                <BookOpen size={25} />
                <span>
                  <strong>Answers have a source.</strong>
                  <p>Open the records that support a decision.</p>
                </span>
              </div>
              <div>
                <Clock3 size={25} />
                <span>
                  <strong>History stays historical.</strong>
                  <p>View decisions and evidence as of the selected time.</p>
                </span>
              </div>
            </div>
          </div>
        </section>
        <section className="landing-container landing-final">
          <p className="landing-eyebrow">MAKE KNOWLEDGE LAST</p>
          <h2>
            The context is
            <br />
            <em>still there.</em>
          </h2>
          <p>Open your workspace and explore the decisions your organization remembers.</p>
          <a className="landing-cta" href="/app">
            Launch workspace
          </a>
        </section>
      </main>
      <footer className="landing-footer">
        <div className="landing-container landing-footer-inner">
          <a className="brand-home" href="/" aria-label="Continuum home">
            <Brand />
          </a>
          <span>Organizational memory · INNOVEDAM 2026</span>
          <a href="/login">Sign in</a>
        </div>
      </footer>
    </div>
  );
}
