"""Transient-failure retry policy for idempotent infrastructure reads.

Writes are deliberately NOT retried: a retry after a commit could double-apply
a mutation. Only read paths opt in via ``@retry_read``. Adopter evidence:
.agents/context/0009-toolkit-evidence-matrix.md (tenacity row).
"""

from __future__ import annotations

from sqlalchemy.exc import OperationalError
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

retry_read = retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential_jitter(multiplier=0.2, max=2.0),
    retry=retry_if_exception_type(OperationalError),
    reraise=True,
)
