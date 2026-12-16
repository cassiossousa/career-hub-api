"""Edge-case tests for the Lever form parser (``leverparse``/``leveremit``).

Malformed markup and defensive branches: empty labels, nameless/skipped/
duplicate controls, selects without fields, self-closing tags, and broken
``baseTemplate`` JSON — all driven through ``lever.inspect``.
"""

from __future__ import annotations

import contextlib
import html
import json
from collections.abc import Iterator

import httpx

from job_tracker_api.domain.apply_forms import (
    APPLY_MAX_FIELDS,
    ApplyFormFieldKind,
)
from job_tracker_api.infrastructure.ats import lever
from job_tracker_api.infrastructure.ingestion_http import PoliteHttpClient

LEVER_URL = "https://jobs.lever.co/acme/44bb4814-7712-4d02-868a-733a5f82e3db"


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


# Malformed/edge markup exercising the parser's defensive branches: empty
# labels, nameless and skipped controls, duplicate controls per field,
# selects without names, self-closing tags, and broken baseTemplate JSON.
EDGE_HTML = """
<html><body><form>
<div class="section page-centered application-form"><h4>Submit your application</h4>
<ul>
<li class="application-question"><label>
<div class="application-label"></div>
<div class="application-field">
<input type="hidden" name="hidden_q">
<input type="text">
<input type="text" name="first">
<input type="text" name="second">
<textarea name="notes"></textarea>
</div>
</label></li>
<li class="application-question"><label>
<div class="application-label">Pick one</div>
<div class="application-field">
<select><option></option><option value="a">A</option></select>
</div>
</label></li>
<li class="application-question"><label>
<div class="application-label">Loose</div>
<input type="text" name="loose">
</label></li>
<li class="application-question"><label>
<div class="application-label">Orphan</div>
<div class="application-field">
<input type="text" name="orphan">
</div>
</label></li>
<li class="application-question"><label>
<div class="application-label">Direct</div>
<select name="direct_select"><option value="x">X</option></select>
</label></li>
</ul></div>
<input type="hidden"
  name="cards[00000000-0000-0000-0000-000000000000][baseTemplate]" value="not-json{">
<input type="hidden"
  name="cards[00000000-0000-0000-0000-000000000001][baseTemplate]"
  value="&quot;just-a-string&quot;">
<input type="hidden"
  name="cards[00000000-0000-0000-0000-000000000002][baseTemplate]" value="{}">
<input type="hidden" name="cards[11111111-1111-1111-1111-111111111111][baseTemplate]"
  value="{&quot;id&quot;:&quot;11111111-1111-1111-1111-111111111111&quot;,&quot;text&quot;:&quot;Extras&quot;,&quot;fields&quot;:[{&quot;type&quot;:&quot;text&quot;,&quot;text&quot;:&quot;Nickname&quot;}]}"/>
<input type="hidden" value="x">
<br/>
</form></body></html>
"""

CARD_TEXT_UUID = "11111111-1111-1111-1111-111111111111"
BIG_CARD_UUID = "22222222-2222-2222-2222-222222222222"


class TestParserEdges:
    def test_defensive_branches(self) -> None:
        with _client_ctx([httpx.Response(200, text=EDGE_HTML)]) as (client, _calls):
            inspection = lever.inspect(client, LEVER_URL)

        by_key = {f.key: f for f in inspection.fields}
        # Only the labeled question with a reachable field emits.
        assert by_key["orphan"].label == "Orphan"
        assert "loose" not in by_key
        assert "first" not in by_key
        assert "notes" not in by_key
        # The nameless select never becomes a control.
        assert not any(f.kind is ApplyFormFieldKind.SELECT for f in inspection.fields)
        # A card field without options yields an empty option tuple.
        card = by_key[f"cards[{CARD_TEXT_UUID}][field0]"]
        assert card.kind is ApplyFormFieldKind.TEXT
        assert card.options == ()
        # Broken baseTemplate payloads produce no card fields.
        assert not any("00000000-0000" in key for key in by_key)

    def test_card_field_cap(self) -> None:
        payload = {
            "id": BIG_CARD_UUID,
            "text": "Big",
            "fields": ["not-a-dict"] + [{"type": "text", "text": f"Q{i}"} for i in range(205)],
        }
        value = html.escape(json.dumps(payload), quote=True)
        doc = (
            '<html><body><input type="hidden" name="cards['
            f'{BIG_CARD_UUID}][baseTemplate]" value="{value}"></body></html>'
        )
        with _client_ctx([httpx.Response(200, text=doc)]) as (client, _calls):
            inspection = lever.inspect(client, LEVER_URL)
        assert len(inspection.fields) == APPLY_MAX_FIELDS
