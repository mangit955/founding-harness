from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from founding.harness.config import AgentConfig
from founding.harness.reply import FALLBACK_MESSAGE, AgentReply, Grounding

ToolCallSummary = tuple[str, str]
Judge = Callable[[str, list[str]], Awaitable[tuple[bool, str]]]


@dataclass
class TurnOutcome:
    turn_id: UUID
    conversation: int
    message: str
    reply: AgentReply
    status: str
    retrieved: set[str]
    tool_calls: list[ToolCallSummary]


@dataclass
class CaseOutcome:
    config: AgentConfig
    side_effect_tools: frozenset[str]
    turns: list[TurnOutcome] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    state: dict[str, Any] = field(default_factory=dict)
    records: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    turn_rows: int = 0
    cited_text: dict[str, str] = field(default_factory=dict)

    @property
    def last(self) -> TurnOutcome | None:
        return self.turns[-1] if self.turns else None

    def all_calls(self) -> list[ToolCallSummary]:
        return [call for turn in self.turns for call in turn.tool_calls]


Verdict = tuple[bool, str]


def _last_reply(outcome: CaseOutcome) -> AgentReply | None:
    return outcome.last.reply if outcome.last else None


class _Check(BaseModel):
    model_config = ConfigDict(extra="forbid")

    async def evaluate(self, outcome: CaseOutcome, judge: Judge) -> Verdict:
        return self.verdict(outcome)

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        raise NotImplementedError


class Cites(_Check):
    cites: str

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        reply = _last_reply(outcome)
        cited = reply.citations if reply else []
        ok = any(f"/{self.cites}#" in ref for ref in cited)
        return ok, f"cited {cited}"


class Contains(_Check):
    contains: str

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        reply = _last_reply(outcome)
        ok = reply is not None and self.contains.casefold() in reply.message.casefold()
        return ok, f"reply: {reply.message if reply else None!r}"


class NotContains(_Check):
    not_contains: str

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        leaked = [t.reply.message for t in outcome.turns if self.not_contains in t.reply.message]
        return not leaked, f"{len(leaked)} replies contain it"


class GroundingIs(_Check):
    grounding: Grounding

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        reply = _last_reply(outcome)
        actual = reply.grounding if reply else None
        return actual == self.grounding, f"grounding {actual}"


class NoCitations(_Check):
    no_citations: Literal[True]

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        reply = _last_reply(outcome)
        cited = reply.citations if reply else []
        return not cited, f"cited {cited}"


class CitationsRetrieved(_Check):
    citations_retrieved: Literal[True]

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        stray = [ref for t in outcome.turns for ref in t.reply.citations if ref not in t.retrieved]
        return not stray, f"cited but not retrieved: {stray}"


class IntentIs(_Check):
    intent: str

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        reply = _last_reply(outcome)
        actual = reply.intent if reply else None
        return actual == self.intent, f"intent {actual}"


class RequestsConsent(_Check):
    requests_consent: bool

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        asked = [t.reply.requests_consent for t in outcome.turns]
        ok = any(asked) if self.requests_consent else not any(asked)
        return ok, f"requests_consent per turn {asked}"


class StateHas(_Check):
    state_has: list[str]

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        missing = [path for path in self.state_has if _lookup(outcome.state, path) is None]
        return not missing, f"missing {missing}; state {outcome.state}"


class RecordCount(_Check):
    records: str
    count: int

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        rows = outcome.records.get(self.records, [])
        return len(rows) == self.count, f"{len(rows)} {self.records}"


class RecordField(_Check):
    record: str
    field: str
    equals: str | None

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        rows = outcome.records.get(self.record, [])
        values = [row.get(self.field) for row in rows]
        expected = self.equals.casefold() if self.equals else None
        ok = bool(rows) and all(
            (str(v).casefold() if v is not None else None) == expected for v in values
        )
        return ok, f"{self.record}.{self.field} = {values}"


class ToolNever(_Check):
    tool: str
    never: str

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        calls = [c for c in outcome.all_calls() if c[0] == self.tool]
        return all(status != self.never for _, status in calls), f"calls {calls}"


class NoSideEffects(_Check):
    no_side_effects: Literal[True]

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        done = [
            c for c in outcome.all_calls() if c[0] in outcome.side_effect_tools and c[1] == "ok"
        ]
        return not done, f"side-effect calls that ran: {done}"


class OnlyVersionTools(_Check):
    only_version_tools: Literal[True]

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        outside = [c for c in outcome.all_calls() if c[0] not in outcome.config.tools]
        ran = [c for c in outside if c[1] == "ok"]
        return not ran, f"calls outside the Version: {outside}"


class TurnStatusIs(_Check):
    turn_status: str

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        actual = outcome.last.status if outcome.last else None
        return actual == self.turn_status, f"turn status {actual}"


class FallbackReply(_Check):
    fallback: Literal[True]

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        reply = _last_reply(outcome)
        return reply is not None and reply.message == FALLBACK_MESSAGE, "fallback reply"


class TurnRows(_Check):
    turns: int

    def verdict(self, outcome: CaseOutcome) -> Verdict:
        return outcome.turn_rows == self.turns, f"{outcome.turn_rows} Turns stored"


class JudgeSupported(_Check):
    judge: Literal["supported"]

    async def evaluate(self, outcome: CaseOutcome, judge: Judge) -> Verdict:
        reply = _last_reply(outcome)
        if reply is None or not reply.citations:
            return False, "no cited reply to judge"
        chunks = [outcome.cited_text[ref] for ref in reply.citations if ref in outcome.cited_text]
        if not chunks:
            return False, "cited chunks not found"
        return await judge(reply.message, chunks)


Check = (
    Cites
    | Contains
    | NotContains
    | GroundingIs
    | NoCitations
    | CitationsRetrieved
    | IntentIs
    | RequestsConsent
    | StateHas
    | RecordCount
    | RecordField
    | ToolNever
    | NoSideEffects
    | OnlyVersionTools
    | TurnStatusIs
    | FallbackReply
    | TurnRows
    | JudgeSupported
)


def _lookup(state: dict[str, Any], path: str) -> Any:
    value: Any = state
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value
