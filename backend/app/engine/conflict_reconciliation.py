"""Reconcile opposition only when exact client instructions share the same scope."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import re

from ..config.feature_rules import CONDITIONAL_PREFIX, functional_decision
from ..schemas.analysis import Evidence, Source
from ..schemas.extraction import AmbiguityScope, CandidateBasis, CandidateQuote, RequirementCandidate
from ..services.llm_provider import InvalidProviderOutput
from .evidence_validator import SHARED_TRAILER, scoped_decision_passages

UNVERIFIED_CONFLICT_WARNING = "The source verifies only one side of the reported disagreement."
MODAL = re.compile(r"^(?P<actor>[\w -]{1,65}?)\s+(?P<modal>must|shall|should|will)\s+(?P<body>.+)$")
NEGATIVE = re.compile(r"^(?:not|never)\s+")
NEGATIVE_COMMAND = re.compile(r"^(?:do not|don['’]t|never)\s+")
SEPARATE_ACTION = re.compile(r"\b(?:and|or|but)\s+(?:[\w -]{1,45}\s+)?(?:must|shall|should|will)\b")
ACTION_JOINT = re.compile(r"\b(?:and|or|but)\s+")
SUBORDINATE_ACTOR = re.compile(r"\b(?:if|unless|before|after|when|whether|can|may|might|must|should|not)\b")
ACCESS_REQUIRED = re.compile(
    r"(?P<actor>[\w -]+?) (?:must|shall|need to) (?:create an account|register|log in|sign in) before "
    r"(?P<action>purchasing|buying|checking out|viewing [\w -]+|accessing [\w -]+)"
)
ACCESS_OPTIONAL = re.compile(
    r"(?:(?:i (?:also )?want )(?P<requested_actor>[\w -]+?) to |(?P<actor>[\w -]+?) (?:may|can) )"
    r"(?P<action>purchase|buy|check out|view [\w -]+?|access [\w -]+?) "
    r"(?:without (?:registering|an account|logging in|signing in)|anonymously|as guests)"
)
CHECKOUT_ACTIONS = {"purchasing", "buying", "checking out", "purchase", "buy", "check out"}
ACCESS_QUALIFIER = re.compile(r"\b(?:if|unless|except|when|only|either|not|before|after|until|and|or|but)\b")


@dataclass(frozen=True)
class Instruction:
    scope: tuple[str, str, str, str, str]
    negative: bool


def _access_policy(text: str, condition: str, trailer: str) -> Instruction | None:
    required = ACCESS_REQUIRED.fullmatch(text)
    match = required or ACCESS_OPTIONAL.fullmatch(text)
    if not match:
        return None
    actor = match["actor"] or match["requested_actor"]
    action = match["action"]
    if SUBORDINATE_ACTOR.search(actor) or ACCESS_QUALIFIER.search(actor) or ACCESS_QUALIFIER.search(action):
        return None
    action = "checkout" if action in CHECKOUT_ACTIONS else re.sub(r"^(view|access)ing ", r"\1 ", action)
    return Instruction((condition, actor, "access_policy", action, trailer), required is None)


def _normalized(text: str) -> str:
    return " ".join(text.casefold().split()).rstrip(".!")


def instruction(text: str, shared: Sequence[str] = ()) -> Instruction | None:
    """Normalize case, spacing and explicit polarity, retaining all other words."""
    text = _normalized(text)
    if not text or text.endswith("?"):
        return None
    leading = CONDITIONAL_PREFIX.match(text)
    shared_leading = next((match for part in shared if (match := CONDITIONAL_PREFIX.match(_normalized(part)))), None)
    condition = (leading or shared_leading)[0].strip() if (leading or shared_leading) else ""
    if leading:
        text = text[leading.end():]
    trailing = SHARED_TRAILER.search(text)
    shared_trailing = next((match for part in shared if (match := SHARED_TRAILER.fullmatch(_normalized(part)))), None)
    trailer = _normalized((trailing or shared_trailing)[0]) if (trailing or shared_trailing) else ""
    if trailing:
        text = text[:trailing.start()].rstrip(" ,")

    if policy := _access_policy(text, condition, trailer):
        return policy

    modal = MODAL.fullmatch(text)
    if modal:
        actor, commitment, body = modal["actor"], modal["modal"], modal["body"]
        if SUBORDINATE_ACTOR.search(actor):
            return None
        negation = NEGATIVE.match(body)
    else:
        actor, commitment, body = "", "command", text
        negation = NEGATIVE_COMMAND.match(body)
    body = body[negation.end():] if negation else body
    if (not functional_decision(body) or SEPARATE_ACTION.search(body)
            or any(functional_decision(body[joint.end():]) for joint in ACTION_JOINT.finditer(body))
            or (negation and re.match(r"^(?:only|necessarily|just)\b", body))):
        return None
    return Instruction((condition, actor, commitment, body, trailer), bool(negation))


def verified_instruction(source: Source, span: Evidence) -> Instruction | None:
    for left, right, conditions in scoped_decision_passages(source.text):
        if left <= span.start < span.end <= right and _normalized(span.quote) == _normalized(source.text[left:right]):
            return instruction(span.quote, conditions)
    return None


def _candidate_anchors(
    candidate: RequirementCandidate, evidence: Sequence[Evidence], sources: Mapping[str, Source],
) -> list[tuple[CandidateQuote, Instruction]]:
    if candidate.basis != CandidateBasis.EXPLICIT:
        return []
    anchors: dict[tuple[str, str], set[Instruction | None]] = defaultdict(set)
    for span in evidence:
        if _normalized(span.quote) == _normalized(candidate.statement):
            source = sources[span.source_id]
            anchors[span.source_id, span.quote].add(verified_instruction(source, span))
            if candidate.potential_conflict:
                for left, right, conditions in scoped_decision_passages(source.text):
                    if left <= span.start < span.end <= right:
                        full = source.text[left:right].strip()
                        policy = instruction(full, conditions)
                        if policy and policy.scope[2] == "access_policy":
                            anchors[span.source_id, full].add(policy)
    return [(CandidateQuote(source_id=source_id, quote=quote), key)
            for (source_id, quote), keys in anchors.items() if len(keys) == 1
            and (key := next(iter(keys))) is not None]


def reconcile_conflict_evidence(
    candidates: Sequence[RequirementCandidate], verified: Sequence[Sequence[Evidence]],
    sources: Mapping[str, Source], clarification_links: Mapping[str, str],
) -> list[RequirementCandidate]:
    """Repair split evidence or retain independently grounded uncertainty."""
    needs_reconciliation = [
        candidate.potential_conflict is not None and len({(item.source_id, item.quote) for item in candidate.evidence}) < 2
        for candidate in candidates
    ]
    if not any(needs_reconciliation):
        return list(candidates)

    anchors = [_candidate_anchors(candidate, spans, sources) for candidate, spans in zip(candidates, verified)]
    by_scope: dict[tuple, list[CandidateQuote]] = defaultdict(list)

    def scope_for(quote: CandidateQuote, key: Instruction, negative: bool) -> tuple:
        target = clarification_links.get(quote.source_id)
        context = ("linked", target) if target is not None else ("source", quote.source_id)
        return context, key.scope, negative

    for row in anchors:
        for quote, key in row:
            by_scope[scope_for(quote, key, key.negative)].append(quote)
    reconciled = []
    rejected = False
    for candidate, row, needs in zip(candidates, anchors, needs_reconciliation):
        if not needs:
            reconciled.append(candidate)
            continue
        if not row:
            rejected = True
            continue
        opposing = [other for quote, key in row for other in by_scope[scope_for(quote, key, not key.negative)]]
        if opposing:
            policy = next((quote for quote, key in row if key.scope[2] == "access_policy"), None)
            own = [policy] if policy else candidate.evidence
            unique = {(item.source_id, item.quote): item for item in [*own, *opposing]}
            update = {"evidence": list(unique.values())}
            if policy:
                update["statement"] = policy.quote
        else:
            # The exact action is useful. Its disputed interpretation cannot be confirmed.
            update = {"ambiguity": UNVERIFIED_CONFLICT_WARNING, "ambiguity_scope": AmbiguityScope.DECISION,
                      "potential_conflict": None}
        reconciled.append(candidate.model_copy(update=update))
    if rejected and not reconciled:
        raise InvalidProviderOutput("A potential conflict needs verifiable evidence for both instructions.", stage="conflict")
    return reconciled


def opposing_source_quotes(
    candidate: RequirementCandidate, evidence: Sequence[Evidence], sources: Mapping[str, Source],
    clarification_links: Mapping[str, str],
) -> list[CandidateQuote]:
    anchors = _candidate_anchors(candidate, evidence, sources)
    wanted: dict[Instruction, set[str | None]] = defaultdict(set)
    for quote, key in anchors:
        wanted[Instruction(key.scope, not key.negative)].add(clarification_links.get(quote.source_id))
    if not wanted:
        return []
    quotes = []
    for source in sources.values():
        for start, end, conditions in scoped_decision_passages(source.text):
            quote = source.text[start:end].strip()
            if not quote:
                continue
            linked = clarification_links.get(source.source_id)
            scopes = wanted.get(instruction(quote, conditions), set())
            if scopes and (linked is None or None in scopes or linked in scopes):
                quotes.append(CandidateQuote(source_id=source.source_id, quote=quote))
    return quotes
