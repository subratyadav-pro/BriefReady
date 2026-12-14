import asyncio
import json
import logging
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from ..config.settings import Settings
from ..schemas.analysis import Clarification, Source, SourceKind
from ..schemas.extraction import ExtractionResult
from ..services.llm_provider import (
    InvalidProviderOutput,
    LLMProvider,
    ProviderTimeout,
    create_provider,
)
from .conflict_reconciliation import UNVERIFIED_CONFLICT_WARNING, reconcile_conflict_evidence
from .evidence_validator import EvidenceValidationError, index_sources, validate_evidence

PROMPT_FILE = Path(__file__).resolve().parents[1] / "prompts" / "extraction.txt"
logger = logging.getLogger("uvicorn.error.briefready.extraction")
REPAIR_INSTRUCTION = (
    "\nThe previous response was invalid. Extract again from the original source records. "
    "Use the exact schema, include only quotations copied verbatim from their declared source, "
    "and cite both sides of every potential conflict."
)


async def extract_requirements(
    sources: Sequence[Source], *, settings: Settings, provider: LLMProvider | None = None,
    clarifications: Sequence[Clarification] = (),
) -> ExtractionResult:
    """Extract provisional candidates within one deadline shared by both attempts."""
    source_texts = {source.source_id: source.text for source in sources}
    if len(source_texts) != len(sources) or sum(
        source.kind == SourceKind.ORIGINAL for source in sources
    ) != 1:
        raise ValueError("Extraction requires one original source and unique source IDs.")

    if provider is None:
        provider = create_provider(settings)
    instructions = PROMPT_FILE.read_text(encoding="utf-8")
    payload = {"sources": [source.model_dump(mode="json") for source in sources]}
    if clarifications:
        payload["clarification_links"] = [
            {"source_id": item.source_id, "requirement_id": item.requirement_id}
            for item in clarifications
        ]
    source_data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    schema = ExtractionResult.model_json_schema()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + settings.llm_timeout_seconds

    try:
        async with asyncio.timeout_at(deadline):
            for attempt in range(settings.llm_max_attempts):
                remaining = deadline - loop.time()
                if remaining <= 0:
                    raise ProviderTimeout("The extraction deadline expired.")
                try:
                    raw = await provider.complete(
                        instructions=instructions + (REPAIR_INSTRUCTION if attempt else ""),
                        source_data=source_data,
                        schema=schema,
                        timeout_seconds=remaining,
                    )
                    result = parse_candidates(raw, source_texts, sources=sources, clarifications=clarifications)
                    if loop.time() >= deadline:
                        raise ProviderTimeout("The extraction deadline expired.")
                    return result
                except InvalidProviderOutput as exc:
                    if exc.stage in {"output_limit", "references"} or attempt + 1 == settings.llm_max_attempts:
                        raise
    except TimeoutError:
        raise ProviderTimeout("The extraction deadline expired.") from None


def parse_candidates(
    raw: str, source_texts: dict[str, str], *, sources: Sequence[Source] = (),
    clarifications: Sequence[Clarification] = (),
) -> ExtractionResult:
    try:
        result = ExtractionResult.model_validate_json(raw)
    except ValidationError:
        raise InvalidProviderOutput("The extraction response did not match its schema.", stage="schema") from None

    if offsets := getattr(raw, "spans", None):
        for candidate, spans in zip(result.candidates, offsets, strict=True):
            for quote, span in zip(candidate.evidence, spans, strict=True):
                quote._span = span

    source_index = index_sources(sources) if sources else {
        identifier: Source(source_id=identifier, kind=SourceKind.ORIGINAL, text=text)
        for identifier, text in source_texts.items()
    }
    source_id = next(iter(source_index), None)
    logger.info("Extraction parsed source_id=%s candidates=%d", source_id, len(result.candidates))
    try:
        verified = [validate_evidence(candidate.evidence, source_index) for candidate in result.candidates]
        if any(not spans for spans in verified):
            raise EvidenceValidationError("A candidate has no supporting citation.")
    except EvidenceValidationError:
        logger.info("Extraction rejected source_id=%s stage=evidence", source_id)
        raise InvalidProviderOutput("A candidate was missing a verbatim quote from its declared source.", stage="evidence") from None

    links = {answer.source_id: answer.requirement_id for answer in clarifications}
    reconciled = reconcile_conflict_evidence(result.candidates, verified, source_index, links)
    logger.info("Extraction grounded source_id=%s verified=%d retained=%d conflicts_removed=%d",
                source_id, len(verified), len(reconciled), len(verified) - len(reconciled))
    output = ExtractionResult(candidates=reconciled)
    output._coverage_limited = getattr(raw, "coverage_limited", False)
    output._incomplete = len(reconciled) < len(result.candidates) or any(
        candidate.ambiguity == UNVERIFIED_CONFLICT_WARNING for candidate in reconciled
    )
    return output
