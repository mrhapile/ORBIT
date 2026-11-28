"""Resolve a trusted viewer's decision question using a consistent read snapshot."""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from continuum.application.resolution_ports import (
    ApprovedEvidence,
    Project,
    ResolutionReader,
    ResolutionRepository,
)
from continuum.domain.decisions import extract_meeting_context
from continuum.domain.query import (
    QueryInputError,
    contains_phrase,
    detect_topics,
    exact_topic,
    mentioned_project_ids,
    normalize,
    parse_as_of,
)
from continuum.domain.records import VIEWER_ROLES
from continuum.domain.resolution import ResolutionStatus, select_version
from continuum.domain.temporal import IST


@dataclass(frozen=True)
class DecisionQuery:
    question: str
    as_of: str
    project_id: str | None = None
    topic: str | None = None


@dataclass(frozen=True)
class Citation:
    source_id: str
    source_type: str
    relationship: str
    timestamp: str


@dataclass(frozen=True)
class UnapprovedAlternative:
    value: str
    source_id: str


@dataclass(frozen=True)
class DecisionAnswer:
    status: ResolutionStatus
    message: str
    as_of: str
    project_id: str | None = None
    project: str | None = None
    topic: str | None = None
    value: str | None = None
    previous_value: str | None = None
    business_reason: str | None = None
    business_reason_source_id: str | None = None
    selection_reason: str | None = None
    author_id: str | None = None
    author_name: str | None = None
    effective_at: str | None = None
    citations: tuple[Citation, ...] = field(default_factory=tuple)
    alternatives: tuple[UnapprovedAlternative, ...] = field(default_factory=tuple)
    snapshot_id: str | None = None


def _format_time(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, UTC).astimezone(IST).isoformat()


def _project_matches(projects: tuple[Project, ...], question: str) -> tuple[Project, ...]:
    return tuple(
        project
        for project in projects
        if contains_phrase(question, project.project_id) or contains_phrase(question, project.name)
    )


def _select_project(
    projects: tuple[Project, ...], question: str, explicit: str | None
) -> tuple[Project | None, ResolutionStatus]:
    mentions = _project_matches(projects, question)
    explicit_ids = mentioned_project_ids(question)
    if explicit:
        matches = tuple(
            project
            for project in projects
            if normalize(explicit) in {normalize(project.project_id), normalize(project.name)}
        )
        if len(matches) != 1:
            return None, ResolutionStatus.UNAVAILABLE
        if explicit_ids - {normalize(matches[0].project_id)} or any(
            project.project_id != matches[0].project_id for project in mentions
        ):
            return None, ResolutionStatus.CLARIFY
        return matches[0], ResolutionStatus.ANSWERED
    if len(mentions) > 1 or len(explicit_ids) > 1:
        return None, ResolutionStatus.CLARIFY
    if not mentions:
        status = ResolutionStatus.UNAVAILABLE if explicit_ids else ResolutionStatus.CLARIFY
        return None, status
    if explicit_ids - {normalize(mentions[0].project_id)}:
        return None, ResolutionStatus.CLARIFY
    return mentions[0], ResolutionStatus.ANSWERED


def _citation(evidence: ApprovedEvidence, relationship: str) -> Citation:
    return Citation(
        evidence.decision.doc_id,
        "document",
        relationship,
        _format_time(evidence.decision.effective_at),
    )


class ContextResolver:
    def __init__(self, repository: ResolutionRepository):
        self.repository = repository

    def resolve(self, query: DecisionQuery, viewer_role: str) -> DecisionAnswer:
        """viewer_role is provided by a trusted caller, never by an unauthenticated HTTP request."""
        if not query.question.strip() or len(query.question) > 2000:
            raise QueryInputError("question must contain 1–2000 characters")
        if query.project_id is not None and (
            not query.project_id.strip() or len(query.project_id) > 200
        ):
            raise QueryInputError("project must contain 1–200 characters")
        if query.topic is not None and (not query.topic.strip() or len(query.topic) > 100):
            raise QueryInputError("topic must contain 1–100 characters")
        if viewer_role not in VIEWER_ROLES:
            raise QueryInputError("unknown viewer role")
        instant = parse_as_of(query.as_of)
        with self.repository.read() as reader:
            allowed = reader.allowed_visibility(viewer_role)
            if not allowed:
                return self._unavailable(instant.normalized)
            project, project_status = _select_project(
                reader.projects(viewer_role, instant.seconds), query.question, query.project_id
            )
            if project is None:
                if project_status is ResolutionStatus.UNAVAILABLE:
                    return self._unavailable(instant.normalized)
                return DecisionAnswer(
                    project_status, "Specify one project for this question.", instant.normalized
                )
            # Project names can contain topic aliases (e.g. Quartz export); remove the
            # selected name before interpreting the remaining question.
            question = normalize(query.question)
            project_name = normalize(project.name)
            question = f" {question} ".replace(f" {project_name} ", " ").strip()
            topics = detect_topics(question)
            if query.topic:
                requested = exact_topic(query.topic)
                if requested is not None and (not topics or topics == (requested,)):
                    topics = (requested,)
                else:
                    return DecisionAnswer(
                        ResolutionStatus.CLARIFY,
                        "Specify one supported decision topic.",
                        instant.normalized,
                        project.project_id,
                        project.name,
                    )
            if not topics:
                return DecisionAnswer(
                    ResolutionStatus.INSUFFICIENT,
                    "No supported decision topic was identified.",
                    instant.normalized,
                    project.project_id,
                    project.name,
                )
            if len(topics) > 1:
                return DecisionAnswer(
                    ResolutionStatus.CLARIFY,
                    "Specify one decision topic.",
                    instant.normalized,
                    project.project_id,
                    project.name,
                )
            topic = topics[0]
            selection = select_version(
                reader.versions(project.project_id, topic, instant.seconds),
                project.project_id,
                topic,
                instant.seconds,
                allowed,
            )
            if selection.status is ResolutionStatus.UNAVAILABLE:
                return self._unavailable(instant.normalized)
            if selection.status is ResolutionStatus.INSUFFICIENT:
                return DecisionAnswer(
                    selection.status,
                    "No approved decision is established at the requested time.",
                    instant.normalized,
                    project.project_id,
                    project.name,
                    topic,
                    snapshot_id=reader.snapshot_id,
                )
            if selection.status is ResolutionStatus.AMBIGUOUS:
                return DecisionAnswer(
                    selection.status,
                    "Multiple approved decisions are unresolved.",
                    instant.normalized,
                    project.project_id,
                    project.name,
                    topic,
                    citations=tuple(
                        Citation(
                            head.doc_id,
                            "document",
                            "competing_approval",
                            _format_time(head.effective_at),
                        )
                        for head in selection.competing[:10]
                    ),
                    snapshot_id=reader.snapshot_id,
                )
            active = selection.active
            if active is None:
                return self._unavailable(instant.normalized)
            evidence = reader.approved_evidence(
                active.doc_id, project.project_id, topic, viewer_role, instant.seconds
            )
            if evidence is None:
                return self._unavailable(instant.normalized)
            return self._answer(
                reader, project, evidence, viewer_role, instant.seconds, instant.normalized
            )

    @staticmethod
    def _unavailable(as_of: str) -> DecisionAnswer:
        return DecisionAnswer(
            ResolutionStatus.UNAVAILABLE,
            "The requested organizational knowledge is unavailable.",
            as_of,
        )

    def _answer(
        self,
        reader: ResolutionReader,
        project: Project,
        evidence: ApprovedEvidence,
        role: str,
        cutoff: int,
        as_of: str,
    ) -> DecisionAnswer:
        version = evidence.decision
        citations = [_citation(evidence, "approved_decision")]
        predecessor = None
        if version.previous_doc_id:
            predecessor = reader.approved_evidence(
                version.previous_doc_id, project.project_id, version.topic, role, cutoff
            )
        # A visible revision can quote a hidden predecessor. Never expose its
        # former value or the revision rationale when that predecessor is not authorized.
        complete_history = version.previous_doc_id is None or predecessor is not None
        reason = version.rationale if complete_history else None
        reason_source = version.doc_id if reason else None
        previous_value = predecessor.decision.value if predecessor else None
        if predecessor:
            citations.append(_citation(predecessor, "previous_approved_decision"))
        alternatives: list[UnapprovedAlternative] = []
        if complete_history:
            meetings = reader.confirmations(version.doc_id, project.project_id, role, cutoff)
            meeting_reasons: dict[str, tuple[str, str]] = {}
            for meeting in meetings:
                context = extract_meeting_context(meeting.excerpt, project.name, version)
                if context is not None:
                    meeting_reasons.setdefault(
                        normalize(context.rationale), (context.rationale, meeting.meeting_id)
                    )
                    alternatives.append(
                        UnapprovedAlternative(context.alternative, meeting.meeting_id)
                    )
                citations.append(
                    Citation(
                        meeting.meeting_id,
                        "meeting",
                        "confirmation",
                        _format_time(meeting.timestamp),
                    )
                )
            if not reason and len(meeting_reasons) == 1:
                reason, reason_source = next(iter(meeting_reasons.values()))
        status = ResolutionStatus.ANSWERED if reason else ResolutionStatus.PARTIAL
        selection_reason = (
            "The approved revision supersedes the previous approved decision."
            if predecessor
            else "This is the applicable approved decision at the requested time."
        )
        return DecisionAnswer(
            status=status,
            message="Approved decision established in the recorded evidence."
            if reason
            else "Approved value established; rationale unavailable.",
            as_of=as_of,
            project_id=project.project_id,
            project=project.name,
            topic=version.topic,
            value=version.value,
            previous_value=previous_value,
            business_reason=reason,
            business_reason_source_id=reason_source,
            selection_reason=selection_reason,
            author_id=evidence.author_id,
            author_name=evidence.author_name,
            effective_at=_format_time(version.effective_at),
            citations=tuple(citations),
            alternatives=tuple(alternatives),
            snapshot_id=reader.snapshot_id,
        )
