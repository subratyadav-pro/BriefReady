"""Authenticate client-held analysis snapshots without server-side storage."""

import hashlib
import hmac
import json
import secrets

from ..config.settings import Settings
from ..schemas.analysis import Analysis

_PROCESS_KEY = secrets.token_bytes(32)


class SnapshotIntegrityError(ValueError):
    pass


class SnapshotSigner:
    def __init__(self, settings: Settings) -> None:
        secret = settings.snapshot_signing_key
        self._key = secret.get_secret_value().encode("utf-8") if secret else _PROCESS_KEY

    def _signature(self, analysis: Analysis) -> str:
        payload = json.dumps(
            analysis.model_dump(mode="json", exclude={"snapshot_token"}),
            sort_keys=True, separators=(",", ":"), ensure_ascii=True,
        ).encode("ascii")
        return hmac.new(self._key, b"briefready-snapshot-v1\x00" + payload, hashlib.sha256).hexdigest()

    def sign(self, analysis: Analysis) -> Analysis:
        return analysis.model_copy(update={"snapshot_token": self._signature(analysis)})

    def verify(self, analysis: Analysis) -> None:
        if not analysis.snapshot_token or not hmac.compare_digest(
            self._signature(analysis), analysis.snapshot_token
        ):
            raise SnapshotIntegrityError("The previous analysis snapshot could not be authenticated.")
