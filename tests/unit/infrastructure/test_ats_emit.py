"""Pop-propagation tests for the Lever emitter (merged into ``leverparse``).

Section tracking (form-title reset, ``eeo-section`` override, card-name
headings), label cleaning, and option propagation — driven through
``lever.inspect``.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator

import httpx

from job_tracker_api.domain.apply_forms import ApplyFormField
from job_tracker_api.infrastructure.ats import lever
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient

LEVER_URL = "https://jobs.lever.co/acme/44bb4814-7712-4d02-868a-733a5f82e3db"

EMIT_HTML = """
<html><body><form>
<div class="section page-centered application-form"><h4>Submit your application</h4>
<ul><li class="application-question"><label>
<div class="application-label">Full name<span class="required">\u2731</span></div>
<div class="application-field"><input type="text" name="name" required></div>
</label></li></ul></div>
<div class="section page-centered application-form" data-qa="additional-cards">
<h4 data-qa="card-name">Education</h4>
<ul><li class="application-question"><label>
<div class="application-label">Degree</div>
<div class="application-field"><div class="application-dropdown">
<select name="degree"><option value="">Select ...</option>
<option value="bs">Bachelor</option><option value="ms">Master</option>
</select></div></div></label></li></ul></div>
<div class="section eeo-section page-centered application-form">
<h4>Voluntary self-identification</h4>
<ul><li class="application-question"><label>
<div class="application-label">Gender</div>
<div class="application-field"><div class="application-dropdown">
<select name="eeo[gender]"><option value="">Select ...</option>
<option value="Male">Male</option></select></div></div></label></li></ul></div>
</form></body></html>
"""


@contextlib.contextmanager
def _client_ctx(
    responses: list[httpx.Response],
) -> Iterator[tuple[PoliteHttpClient, list[httpx.Request]]]:
    calls: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return responses.pop(0)

    client = PoliteHttpClient(
        min_interval_seconds=0,
        sleep=lambda _s: None,
        transport=httpx.MockTransport(handle),
    )
    try:
        yield client, calls
    finally:
        client.close()


def _fields() -> dict[str, ApplyFormField]:
    with _client_ctx([httpx.Response(200, text=EMIT_HTML)]) as (client, _calls):
        return {f.key: f for f in lever.inspect(client, LEVER_URL).fields}


class TestSectionPropagation:
    def test_form_title_resets_section(self) -> None:
        # "Submit your application" is chrome, not a section header.
        assert _fields()["name"].section is None

    def test_card_name_heading_does_not_set_section(self) -> None:
        # card-name h4s are card chrome; card sections come from baseTemplate.
        assert _fields()["degree"].section is None

    def test_eeo_section_class_wins_over_heading(self) -> None:
        # h4 says "Voluntary self-identification" but eeo-section wins.
        assert _fields()["eeo[gender]"].section == "Equal opportunity"


class TestFieldCleaning:
    def test_required_star_stripped_from_label(self) -> None:
        assert _fields()["name"].label == "Full name"

    def test_placeholder_option_excluded(self) -> None:
        assert _fields()["degree"].options == ("Bachelor", "Master")
