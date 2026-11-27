"""ATS adapters: detect provider forms and submit applications.

Only providers with a documented public application API get real
adapters; everything else raises ``AtsUnsupportedError`` so runs park at
``needs_human`` instead of guessing endpoints. See ADR 0030.
"""

from __future__ import annotations

from collections.abc import Mapping

from job_tracker_api.domain.apply_forms import (
    ApplyProvider,
    AtsFile,
    AtsInspection,
    AtsSubmitResult,
)
from job_tracker_api.domain.apply_runs import AtsUnsupportedError
from job_tracker_api.infrastructure.ats import greenhouse, workable
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient


class HttpAtsGateway:
    """Routes inspect/submit calls to the provider's adapter."""

    def __init__(self, client: PoliteHttpClient) -> None:
        self._client = client

    def inspect(self, provider: ApplyProvider, url: str) -> AtsInspection:
        if provider is ApplyProvider.GREENHOUSE:
            return greenhouse.inspect(self._client, url)
        if provider is ApplyProvider.WORKABLE:
            return workable.inspect(self._client, url)
        raise AtsUnsupportedError(f"{provider.value} application inspection is not supported yet")

    def submit(
        self,
        provider: ApplyProvider,
        url: str,
        *,
        answers: Mapping[str, str],
        files: Mapping[str, AtsFile],
    ) -> AtsSubmitResult:
        if provider is ApplyProvider.GREENHOUSE:
            return greenhouse.submit(self._client, url, answers=answers, files=files)
        raise AtsUnsupportedError(f"{provider.value} application submission is not supported yet")
