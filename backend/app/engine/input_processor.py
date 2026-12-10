from uuid import uuid4

from ..schemas.analysis import Source, SourceKind


def prepare_original(text: str) -> Source:
    """Validate the request and keep its text intact for evidence offsets."""
    return Source(source_id=str(uuid4()), kind=SourceKind.ORIGINAL, text=text)


def prepare_clarification(text: str) -> Source:
    """Keep an answer as its own source, independent of the original request."""
    return Source(source_id=str(uuid4()), kind=SourceKind.CLARIFICATION, text=text)
