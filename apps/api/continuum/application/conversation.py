"""Grounded conversational routing; model output never becomes an organizational fact."""

from dataclasses import dataclass
from typing import Literal, Protocol

from continuum.application.resolution import ContextResolver, DecisionAnswer, DecisionQuery
from continuum.domain.query import TOPIC_ALIASES, contains_phrase, normalize, parse_as_of
from continuum.domain.resolution import ResolutionStatus

Focus = Literal["current", "previous", "reason"]
Mode = Literal["verified", "local_model", "gemini_model", "fallback"]


class IntentModel(Protocol):
    def topic(self, question: str) -> str | None: ...


@dataclass(frozen=True)
class ConversationContext:
    project_id: str
    topic: str
    as_of: str
    snapshot_id: str


@dataclass(frozen=True)
class ConversationAnswer:
    answer: DecisionAnswer
    reply: str
    mode: Mode
    context: ConversationContext | None


PARAPHRASES = {
    "release window": (
        "when are we shipping",
        "when do we ship",
        "when is the launch",
        "shipping date",
    ),
    "retention period": ("how long do we keep data", "how long is data kept"),
    "retry limit": ("how many attempts", "how often can we retry"),
    "review requirement": ("how many people need to review",),
    "support coverage": ("when is support available",),
    "approval owner": ("who signs off",),
}


def followup(question: str) -> Focus | None:
    text = normalize(question)
    if text in {
        "why",
        "why did it change",
        "what caused the change",
        "why was it changed",
        "what was the reason",
    }:
        return "reason"
    if text in {
        "what was the original plan",
        "what was it before",
        "what was the previous decision",
        "what was the old value",
        "what was the original value",
    }:
        return "previous"
    if text in {"what is it now", "what is the current decision", "what is the current value"}:
        return "current"
    return None


def reply_for(answer: DecisionAnswer, focus: Focus) -> str:
    if (
        answer.status not in {ResolutionStatus.ANSWERED, ResolutionStatus.PARTIAL}
        or answer.value is None
    ):
        return answer.message
    if focus == "previous":
        return (
            f"The previous approved value was {answer.previous_value}. "
            f"The approved value at your selected time is {answer.value}."
            if answer.previous_value
            else "No earlier approved value is established by the accessible evidence at this time."
        )
    if focus == "reason":
        return (
            f"The recorded reason was: {answer.business_reason}."
            if answer.business_reason
            else "The accessible evidence does not establish a reason for the decision."
        )
    text = f"The approved {answer.topic} is {answer.value}."
    if answer.previous_value:
        text += f" Previously, it was {answer.previous_value}."
    if answer.business_reason:
        text += f" The recorded reason was: {answer.business_reason}."
    return text


class ConversationService:
    def __init__(
        self,
        resolver: ContextResolver,
        model: IntentModel | None = None,
        gemini: IntentModel | None = None,
    ):
        self.resolver = resolver
        self.model = model
        self.gemini = gemini

    def ask(
        self,
        question: DecisionQuery,
        role: str,
        previous: ConversationContext | None = None,
        allow_cloud_model: bool = False,
    ) -> ConversationAnswer:
        focus = followup(question.question)
        continued = False
        if (
            focus
            and previous
            and previous.topic in TOPIC_ALIASES
            and parse_as_of(previous.as_of).seconds == parse_as_of(question.as_of).seconds
            and (question.project_id is None or question.project_id == previous.project_id)
        ):
            question = DecisionQuery(
                question.question, question.as_of, previous.project_id, previous.topic
            )
            continued = True
        answer = self.resolver.resolve(question, role)
        mode: Mode = "verified"
        # Only a scoped, permitted project with no recognized topic may reach the model.
        if (
            answer.status == ResolutionStatus.INSUFFICIENT
            and answer.project_id
            and answer.topic is None
            and focus is None
        ):
            matches = [
                topic
                for topic, phrases in PARAPHRASES.items()
                if any(contains_phrase(question.question, phrase) for phrase in phrases)
            ]
            selected = matches[0] if len(matches) == 1 else None
            if not matches and allow_cloud_model and self.gemini:
                selected = self.gemini.topic(question.question)
                mode = "gemini_model" if selected in TOPIC_ALIASES else "fallback"
            elif not selected and not matches and self.model:
                selected = self.model.topic(question.question)
                mode = "local_model" if selected in TOPIC_ALIASES else "fallback"
            if selected in TOPIC_ALIASES:
                answer = self.resolver.resolve(
                    DecisionQuery(question.question, question.as_of, answer.project_id, selected),
                    role,
                )
        if (
            continued
            and answer.snapshot_id
            and previous
            and answer.snapshot_id != previous.snapshot_id
        ):
            answer = DecisionAnswer(
                ResolutionStatus.CLARIFY,
                "The evidence snapshot changed. Ask about the decision again.",
                answer.as_of,
            )
        context = None
        if (
            answer.status in {ResolutionStatus.ANSWERED, ResolutionStatus.PARTIAL}
            and answer.project_id
            and answer.topic
            and answer.snapshot_id
        ):
            context = ConversationContext(
                answer.project_id, answer.topic, answer.as_of, answer.snapshot_id
            )
        return ConversationAnswer(answer, reply_for(answer, focus or "current"), mode, context)
