"""Lever ATS adapter tests via MockTransport (no sockets)."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator

import httpx
import pytest

from job_tracker_api.domain.apply_forms import (
    ApplyFormFieldKind,
)
from job_tracker_api.domain.apply_runs import AtsFetchError, AtsUnsupportedError
from job_tracker_api.infrastructure.ats import lever
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient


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


LEVER_URL = "https://jobs.lever.co/acme/44bb4814-7712-4d02-868a-733a5f82e3db"
LEVER_APPLY_URL = f"{LEVER_URL}/apply"

# Structurally faithful to the real jobs.lever.co apply page: standard
# questions are .application-question blocks, custom cards ship schema in
# hidden baseTemplate JSON, EEO is a .eeo-section select group.
LEVER_HTML = """
<html><body><form>
<div class="section page-centered application-form"><h4>Submit your application</h4>
<ul>
<li class="application-question resume"><label>
<div class="application-label">Resume/CV </div>
<div class="application-field"><input type="file" name="resume"></div>
</label></li>
<li class="application-question"><label>
<div class="application-label">Full name<span class="required">✱</span></div>
<div class="application-field"><input type="text" name="name" required></div>
</label></li>
<li class="application-question"><label>
<div class="application-label">Email<span class="required">✱</span></div>
<div class="application-field"><input name="email" type="email" required></div>
</label></li>
<li class="application-question"><label>
<div class="application-label">Phone </div>
<div class="application-field"><input type="text" name="phone"></div>
</label></li>
<li class="application-question"><label>
<div class="application-label">Current location </div>
<div class="application-field"><input type="text" name="location">
<input type="hidden" name="selectedLocation"></div>
</label></li>
<li class="application-question"><label>
<div class="application-label">Current company </div>
<div class="application-field"><input type="text" name="org"></div>
</label></li>
</ul></div>
<div class="section page-centered application-form"><h4>Links</h4>
<ul><li class="application-question"><label>
<div class="application-label">LinkedIn URL</div>
<div class="application-field"><input type="text" name="urls[LinkedIn]"></div>
</label></li></ul></div>
<div class="section page-centered application-form" data-qa="additional-cards">
<h4 data-qa="card-name">Education</h4>
<input type="hidden"
  value="{&quot;id&quot;:&quot;3ff42316-79ec-4d7c-853e-572347e3a28b&quot;,
    &quot;text&quot;:&quot;Education&quot;,&quot;fields&quot;:[
    {&quot;type&quot;:&quot;dropdown&quot;,
     &quot;text&quot;:&quot;What is your highest level of education?&quot;,
     &quot;options&quot;:[{&quot;text&quot;:&quot;Bachelor\u2019s degree&quot;},
       {&quot;text&quot;:&quot;Master\u2019s degree&quot;}]},
    {&quot;type&quot;:&quot;multiple-select&quot;,
     &quot;text&quot;:&quot;Select areas of expertise&quot;,&quot;required&quot;:true,
     &quot;options&quot;:[{&quot;text&quot;:&quot;HVAC&quot;},
       {&quot;text&quot;:&quot;VRF&quot;}]}]}"
  name="cards[3ff42316-79ec-4d7c-853e-572347e3a28b][baseTemplate]">
<ul><li class="application-question custom-question"><div>
<div class="application-label full-width dropdown">
<div class="text">What is your highest level of education?</div>
</div>
<div class="application-field full-width">
<div class="application-dropdown">
<select name="cards[3ff42316-79ec-4d7c-853e-572347e3a28b][field0]">
<option value="">Select...</option>
<option value="Bachelor\u2019s degree">Bachelor\u2019s degree</option>
<option value="Master\u2019s degree">Master\u2019s degree</option>
</select></div></div></div></li></ul></div>
<div class="section eeo-section page-centered application-form">
<h4>U.S. Equal Employment Opportunity information</h4>
<div class="application-question"><label>
<div class="application-label">Gender</div>
<div class="application-field"><div class="application-dropdown">
<select name="eeo[gender]"><option value="">Select ...</option>
<option value="Male">Male</option><option value="Female">Female</option>
</select></div></div></label></div>
</div>
<div class="section page-centered application-form" data-qa="consent-section">
<ul><li class="application-question"><div class="application-field full-width">
<ul><li><label><input type="hidden" name="consent[marketing]" value="0">
<input type="checkbox" name="consent[marketing]" value="1">
<p class="application-answer-alternative">Yes, contact me</p>
</label></li></ul></div></li></ul></div>
<button id="btn-submit" type="button">Submit application</button>
</form></body></html>
"""


class TestLever:
    def test_apply_page_url_variants(self) -> None:
        assert lever.apply_page_url(LEVER_URL) == LEVER_APPLY_URL
        assert lever.apply_page_url(LEVER_APPLY_URL) == LEVER_APPLY_URL
        with pytest.raises(AtsUnsupportedError):
            lever.apply_page_url("https://example.com/job/1")
        with pytest.raises(AtsUnsupportedError):
            lever.apply_page_url("https://jobs.lever.co/acme")

    def test_inspect_maps_standard_and_card_fields(self) -> None:
        with _client_ctx([httpx.Response(200, text=LEVER_HTML)]) as (client, calls):
            inspection = lever.inspect(client, LEVER_URL)

        # Fetched the /apply page, not the posting.
        assert str(calls[-1].url) == LEVER_APPLY_URL

        by_key = {f.key: f for f in inspection.fields}
        assert by_key["resume"].kind is ApplyFormFieldKind.FILE
        assert by_key["name"].required is True
        assert by_key["name"].label == "Full name"
        assert by_key["email"].kind is ApplyFormFieldKind.TEXT
        # Hidden sibling inputs are not fields.
        assert "selectedLocation" not in by_key
        assert by_key["urls[LinkedIn]"].section == "Links"

        card_select = by_key["cards[3ff42316-79ec-4d7c-853e-572347e3a28b][field0]"]
        assert card_select.kind is ApplyFormFieldKind.SELECT
        assert card_select.section == "Education"
        assert card_select.options == ("Bachelor\u2019s degree", "Master\u2019s degree")

        card_multi = by_key["cards[3ff42316-79ec-4d7c-853e-572347e3a28b][field1]"]
        assert card_multi.kind is ApplyFormFieldKind.MULTISELECT
        assert card_multi.required is True
        assert card_multi.options == ("HVAC", "VRF")

        eeo = by_key["eeo[gender]"]
        assert eeo.kind is ApplyFormFieldKind.SELECT
        assert eeo.options == ("Male", "Female")
        assert eeo.section == "Equal opportunity"

        # Consent blocks have no .application-label -> not a field.
        assert not any(key.startswith("consent") for key in by_key)

    def test_fetch_error_wraps(self) -> None:
        with (
            _client_ctx([httpx.Response(500)]) as (client, _calls),
            pytest.raises(AtsFetchError, match="lever inspect failed"),
        ):
            lever.inspect(client, LEVER_URL)

    def test_empty_form_returns_no_fields(self) -> None:
        with _client_ctx([httpx.Response(200, text="<html><body></body></html>")]) as (
            client,
            _calls,
        ):
            inspection = lever.inspect(client, LEVER_URL)
        assert inspection.fields == ()
