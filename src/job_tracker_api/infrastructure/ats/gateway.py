"""ATS adapters: detect provider forms for review.

Only providers with a documented public application API get real
adapters; everything else raises ``AtsUnsupportedError`` so runs park at
``needs_human`` instead of guessing endpoints. There is intentionally no
submit path — applications are always submitted by the human on the
employer's site. See ADR 0030 and ADR 0032.
"""

from __future__ import annotations

from job_tracker_api.domain.apply_forms import (
    ApplyProvider,
    AtsInspection,
)
from job_tracker_api.domain.apply_runs import AtsUnsupportedError
from job_tracker_api.infrastructure.ats import greenhouse, lever, workable
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient


class HttpAtsGateway:
    """Routes inspect calls to the provider's adapter."""

    def __init__(self, client: PoliteHttpClient) -> None:
        self._client = client

    def inspect(self, provider: ApplyProvider, url: str) -> AtsInspection:
        if provider is ApplyProvider.GREENHOUSE:
            return greenhouse.inspect(self._client, url)
        if provider is ApplyProvider.WORKABLE:
            return workable.inspect(self._client, url)
        if provider is ApplyProvider.LEVER:
            return lever.inspect(self._client, url)
        raise AtsUnsupportedError(f"{provider.value} application inspection is not supported yet")
