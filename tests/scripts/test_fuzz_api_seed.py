"""Tests for scripts/fuzz_api_seed.py fixture seeding."""

from __future__ import annotations

from scripts.fuzz_api_seed import seed_fuzz_target


class _FakeClient:
    """Scripted FuzzClient stand-in: pops one canned response per request."""

    def __init__(self, responses: list[dict[str, object] | None]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[str, str, dict[str, object] | None]] = []

    def request(
        self, method: str, path: str, payload: dict[str, object] | None = None
    ) -> dict[str, object] | None:
        self.calls.append((method, path, payload))
        return self._responses.pop(0) if self._responses else None


def test_seed_skips_dependents_when_job_fails() -> None:
    client = _FakeClient([None])
    seed_fuzz_target(client)
    assert client.calls == [("POST", "/api/jobs", client.calls[0][2])]
    assert client.calls[0][2] is not None
    assert "Fuzz Seed Job" in str(client.calls[0][2])


def test_seed_skips_dependents_when_job_has_no_id() -> None:
    client = _FakeClient([{"unexpected": True}])
    seed_fuzz_target(client)
    assert len(client.calls) == 1


def test_seed_stops_when_application_fails() -> None:
    client = _FakeClient(
        [
            {"id": 1},
            None,  # portfolio PUT
            None,  # applications POST
        ]
    )
    seed_fuzz_target(client)
    paths = [call[1] for call in client.calls]
    assert paths == [
        "/api/jobs",
        "/api/portfolio",
        "/api/applications",
    ]


def test_seed_full_graph() -> None:
    client = _FakeClient(
        [
            {"id": 1},  # job
            {},  # portfolio PUT
            {"id": 2},  # application
            {"id": 3},  # contact
            {},  # attach contact
            {},  # touchpoint
            {},  # apply
            {},  # fact
        ]
    )
    seed_fuzz_target(client)
    methods_paths = [(call[0], call[1]) for call in client.calls]
    assert methods_paths == [
        ("POST", "/api/jobs"),
        ("PUT", "/api/portfolio"),
        ("POST", "/api/applications"),
        ("POST", "/api/contacts"),
        ("POST", "/api/applications/2/contacts/3"),
        ("POST", "/api/touchpoints"),
        ("POST", "/api/applications/2/apply"),
        ("PUT", "/api/facts/fuzz_seed_fact"),
    ]


def test_seed_continues_when_contact_missing() -> None:
    client = _FakeClient(
        [
            {"id": 1},
            {},
            {"id": 2},
            None,  # contact creation fails
            {},  # apply
            {},  # fact
        ]
    )
    seed_fuzz_target(client)
    paths = [call[1] for call in client.calls]
    assert "/api/touchpoints" not in paths
    assert paths[-2:] == ["/api/applications/2/apply", "/api/facts/fuzz_seed_fact"]
