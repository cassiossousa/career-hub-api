#!/usr/bin/env python3
"""Seed a local dev apply-run for the Almost Apply fill loop.

Standard library only. Requires a RUNNING API (``docker compose up``) and its
``API_KEY``. Creates a portfolio doc, non-PII profile facts, one Sólides job +
application, enqueues an apply run, waits for the apply worker, then parks the
run at ``awaiting_fill`` — the state the extension claims.

    API_KEY=... python scripts/seed_dev.py [solides-vacancy-url]

Re-run after starting the worker if the first run times out. PII slots
(cpf, rg, birth_date, demographics) are intentionally not seeded.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

TIMEOUT = 120.0

FACTS = {
    "full_name": ("identity", "Maria Silva"),
    "email": ("contact", "maria.silva@example.com"),
    "phone": ("contact", "+55 71 99999-0000"),
    "location": ("logistics", "Salvador, BA, Brazil"),
    "linkedin": ("links", "https://www.linkedin.com/in/example"),
    "github": ("links", "https://github.com/example"),
    "work_authorization": ("work_authorization", "Yes, authorized to work in Brazil"),
    "sponsorship": ("work_authorization", "No sponsorship required"),
    "relocation": ("logistics", "Yes"),
    "salary_expectation": ("compensation", "R$ 12.000"),
}

PORTFOLIO: dict[str, object] = {
    "locale": "pt-BR",
    "basics": {
        "fullName": "Maria Silva",
        "headline": "Desenvolvedora backend",
        "location": "Salvador, BA",
    },
    "experience": [
        {
            "company": "Empresa Exemplo",
            "role": "Desenvolvedora",
            "start": "2023-01",
            "bullets": [{"text": "APIs em Python e FastAPI"}],
        }
    ],
    "skillGroups": [{"category": "backend", "items": ["Python", "TypeScript"]}],
}


def call(method: str, path: str, payload: dict[str, object] | None = None) -> dict[str, object]:
    base = os.environ.get("API_URL", "http://localhost:8000").rstrip("/")
    key = os.environ.get("API_KEY", "")
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(  # noqa: S310 - dev tool, operator-supplied API_URL
        f"{base}{path}",
        data=data,
        method=method,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
            body = resp.read()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        sys.exit(f"{method} {path} -> {exc.code}: {exc.read().decode(errors='replace')}")
    except urllib.error.URLError as exc:
        sys.exit(f"cannot reach {base} ({exc.reason}); run `docker compose up` first.")


def main() -> int:
    api_key = os.environ.get("API_KEY", "")
    if len(api_key) < 32:
        sys.exit("API_KEY env var (>=32 chars) required — same key the API uses.")
    job_url = (
        sys.argv[1] if len(sys.argv) > 1 else "https://exemplo.vagas.solides.com.br/vaga/123456"
    )

    call("PUT", "/api/portfolio", PORTFOLIO)
    for key, (category, value) in FACTS.items():
        call("PUT", f"/api/facts/{key}", {"category": category, "value": value})

    job = call(
        "POST",
        "/api/jobs",
        {
            "source": "solides",
            "url": job_url,
            "title": "Desenvolvedor(a) Backend",
            "company": "Empresa Exemplo",
            "location": "Salvador, BA",
            "area": "backend",
            "level": "mid",
            "remote": True,
            "description": "Vaga de exemplo para dev local do Almost Apply.",
            "salary_min": 9000,
            "salary_max": 14000,
            "currency": "BRL",
            "salary_period": "monthly",
        },
    )
    app = call("POST", "/api/applications", {"jobId": job["id"]})
    run = call("POST", f"/api/applications/{app['id']}/apply", {})
    run_id = run["id"]
    print(f"run {run_id} queued — waiting for apply worker ...")

    deadline = time.monotonic() + TIMEOUT
    while True:
        status = str(call("GET", f"/api/apply-runs/{run_id}")["status"])
        if status == "ready_for_review":
            break
        if status not in {"queued", "inspecting"}:
            sys.exit(f"run {run_id} ended at {status}; inspect it in the tracker UI.")
        if time.monotonic() > deadline:
            sys.exit(
                f"run {run_id} still {status}. Start the worker: "
                "`docker compose --profile apply up apply-worker` "
                "or `docker compose exec api python -m job_tracker_api.apply_worker`, "
                "then re-run this script."
            )
        time.sleep(3)

    call("PATCH", f"/api/apply-runs/{run_id}", {"action": "fill_with_extension"})
    plan = call("GET", f"/api/apply-runs/{run_id}/fill-plan")
    slots = plan.get("slots") or {}
    slot_count = len(slots) if isinstance(slots, dict) else 0
    print(f"run {run_id} awaiting_fill — extension can claim it")
    print(f"  applyUrl: {plan.get('applyUrl') or plan.get('apply_url')}")
    print(f"  resolved slots: {slot_count}")
    print("\nAlmost Apply: options page -> API base URL + API key, then popup -> Start fill.")
    print("(pass a real Sólides vacancy URL as argv[1] to fill a real form)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
