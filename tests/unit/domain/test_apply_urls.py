"""Unit tests for provider-aware apply-URL resolution."""

from __future__ import annotations

import pytest

from job_tracker_api.domain.apply_forms import ApplyProvider
from job_tracker_api.domain.apply_urls import apply_url_for


class TestApplyUrlFor:
    @pytest.mark.parametrize(
        ("job_url", "expected"),
        [
            (
                "https://acme.vagas.solides.com.br/vaga/952113",
                "https://perfil.vagas.solides.com.br/curriculo?vacancyId=952113",
            ),
            (
                "https://grupox.vagas.solides.com.br/vaga/123?utm_source=x",
                "https://perfil.vagas.solides.com.br/curriculo?vacancyId=123",
            ),
        ],
    )
    def test_solides_vaga_maps_to_curriculo_wizard(self, job_url: str, expected: str) -> None:
        assert apply_url_for(ApplyProvider.SOLIDES, job_url) == expected

    @pytest.mark.parametrize(
        "job_url",
        [
            "https://acme.vagas.solides.com.br/",
            "https://acme.vagas.solides.com.br/vaga/",
            "https://acme.vagas.solides.com.br/vaga/not-a-number",
            "https://acme.vagas.solides.com.br/outra-secao/952113",
            "https://perfil.vagas.solides.com.br/curriculo?vacancyId=952113",
        ],
    )
    def test_solides_unrecognized_shapes_fall_back(self, job_url: str) -> None:
        assert apply_url_for(ApplyProvider.SOLIDES, job_url) == job_url

    @pytest.mark.parametrize(
        ("job_url", "expected"),
        [
            (
                "https://jobs.lever.co/acme/44bb4814-7712-4d02-868a-733a5f82e3db",
                "https://jobs.lever.co/acme/44bb4814-7712-4d02-868a-733a5f82e3db/apply",
            ),
            (
                "https://jobs.lever.co/acme/44bb4814-7712-4d02-868a-733a5f82e3db/apply",
                "https://jobs.lever.co/acme/44bb4814-7712-4d02-868a-733a5f82e3db/apply",
            ),
            (
                "https://jobs.eu.lever.co/acme/abc123",
                "https://jobs.eu.lever.co/acme/abc123/apply",
            ),
        ],
    )
    def test_lever_posting_maps_to_apply(self, job_url: str, expected: str) -> None:
        assert apply_url_for(ApplyProvider.LEVER, job_url) == expected

    @pytest.mark.parametrize(
        "job_url",
        [
            "https://jobs.lever.co/acme",
            "https://example.com/acme/123",
        ],
    )
    def test_lever_unrecognized_shapes_fall_back(self, job_url: str) -> None:
        assert apply_url_for(ApplyProvider.LEVER, job_url) == job_url

    def test_other_providers_return_job_url(self) -> None:
        url = "https://boards.greenhouse.io/acme/jobs/42"
        assert apply_url_for(ApplyProvider.GREENHOUSE, url) == url
        assert apply_url_for(ApplyProvider.UNKNOWN, url) == url
