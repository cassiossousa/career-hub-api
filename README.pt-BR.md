---
title: career-hub-api
repo: https://github.com/cassiossousa/career-hub-api
featured: true
category: backend
technologies:
  - Python
  - FastAPI
  - SQLAlchemy
  - PostgreSQL
  - Alembic
  - Docker
  - pytest
summary:
  - "API privada de job tracker: backend FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL"
  - "Vagas, pipeline de candidaturas, currículos e cover letters personalizados, catálogo de skills, pipeline de ingestão"
  - "Match scoring determinístico e benchmarks salariais; endpoints públicos do portfólio"
highlights:
  - Arquitetura em camadas com enforcement via import-linter e gates de AST
  - Migrations Alembic com runner de advisory lock e checagens de readiness
  - Gate de cobertura de branch de 90% com suítes unit, contract e integration
  - Feed público de projetos do GitHub que alimenta o site do portfólio
---

[English](README.md) | [Português (pt-BR)](README.pt-BR.md)

# career-hub-api

API privada de acompanhamento de candidaturas. FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL, implantada como container único (Render) ou via Docker Compose localmente.

## Arquitetura

```
src/job_tracker_api/
  api/            Camada HTTP: rotas, schemas, dependência de auth, envelope de erro, middleware
  domain/         Regras de negócio puras — apenas stdlib, sem imports de framework/DB
  services/       Orquestração — depende de domain + protocolos de repositório
  infrastructure/ Settings, engine/sessão SQLAlchemy, models, repositories
alembic/          Migrations de schema (único lugar onde DDL existe)
scripts/          verify_all, audit_deep, backup/restore, checks de arquitetura
tests/            unit / contract / integration (Testcontainers PostgreSQL)
.agents/context/         Contexto de agente + architecture decision records
```

As regras de camada são enforced por contratos do `import-linter` (`pyproject.toml`), um check de AST próprio (`scripts/check_architecture.py`) e mypy estrito. Veja `AGENTS.md` para a constituição completa de engenharia e `.agents/context/` para a justificativa de cada grande decisão.

## Endpoints

| Método | Path                     | Auth     | Notas                                        |
|--------|--------------------------|----------|----------------------------------------------|
| GET    | `/api/health`            | público  | liveness probe                               |
| GET    | `/api/readyz`            | público  | readiness profundo (503 se o DB cair)        |
| GET    | `/api/jobs`              | Bearer   | lista/filtra/ordena/pagina vagas             |
| POST   | `/api/jobs`              | Bearer   | cria uma vaga (201)                          |
| GET    | `/api/jobs/stats`        | Bearer   | contagens agregadas para o dashboard         |
| GET    | `/api/jobs/{id}`         | Bearer   | busca uma vaga                               |
| PATCH  | `/api/jobs/{id}`         | Bearer   | atualização parcial (incl. `tags`)           |
| GET    | `/api/filter-presets`    | Bearer   | lista presets de filtro salvos (paginado)    |
| POST   | `/api/filter-presets`    | Bearer   | salva um preset de filtro nomeado (201)      |
| GET    | `/api/filter-presets/{id}` | Bearer | busca um preset                           |
| PATCH  | `/api/filter-presets/{id}` | Bearer | atualiza nome/escopo/payload              |
| DELETE | `/api/filter-presets/{id}` | Bearer | deleta um preset (204)                    |
| GET    | `/api/applications`      | Bearer   | lista candidaturas (filtros `status`, `jobId`, `tag`, `followUp`) |
| POST   | `/api/applications`      | Bearer   | registra uma candidatura (201, uma por vaga) |
| GET    | `/api/applications/{id}` | Bearer   | busca uma candidatura                       |
| PATCH  | `/api/applications/{id}` | Bearer   | atualiza status/notas/followUpAt/tags        |
| GET    | `/api/applications/{id}/events` | Bearer | log de auditoria da timeline (mais recente primeiro) |
| GET    | `/api/applications/{id}/interviews` | Bearer | rodadas de entrevista agendadas  |
| POST   | `/api/applications/{id}/interviews` | Bearer | agenda uma rodada de entrevista (201) |
| GET    | `/api/interviews/{id}`         | Bearer   | busca uma entrevista                    |
| PATCH  | `/api/interviews/{id}`         | Bearer   | reagenda/atualiza resultado              |
| DELETE | `/api/interviews/{id}`         | Bearer   | deleta uma entrevista (204)             |
| GET    | `/api/calendar.ics`            | Bearer   | feed iCalendar: entrevistas + follow-ups |
| GET    | `/api/contacts`                | Bearer   | lista o diretório de contatos (paginado)  |
| POST   | `/api/contacts`                | Bearer   | cria um contato (201)                     |
| GET    | `/api/contacts/{id}`           | Bearer   | busca um contato                          |
| PATCH  | `/api/contacts/{id}`           | Bearer   | atualização parcial                       |
| DELETE | `/api/contacts/{id}`           | Bearer   | deleta um contato (204)                   |
| GET    | `/api/applications/{id}/contacts` | Bearer | contatos vinculados a uma candidatura  |
| POST   | `/api/applications/{id}/contacts/{contactId}` | Bearer | vincula um contato (`?primary=true`) (201) |
| DELETE | `/api/applications/{id}/contacts/{contactId}` | Bearer | desvincula um contato (204)           |
| GET    | `/api/applications/{id}/offers` | Bearer   | propostas registradas para uma candidatura |
| POST   | `/api/applications/{id}/offers` | Bearer   | registra uma proposta (201)             |
| GET    | `/api/offers`               | Bearer   | todas as propostas (filtro `status`)    |
| GET    | `/api/offers/{id}`          | Bearer   | busca uma proposta                     |
| PATCH  | `/api/offers/{id}`          | Bearer   | atualiza status/compensação            |
| DELETE | `/api/offers/{id}`          | Bearer   | deleta uma proposta (204)              |
| GET    | `/api/applications/{id}/cover-letter` | Bearer | cover letter (404 se não houver) |
| PUT    | `/api/applications/{id}/cover-letter` | Bearer | cria/atualiza cover letter (texto puro) |
| DELETE | `/api/applications/{id}/cover-letter` | Bearer | deleta cover letter (204)        |
| GET    | `/api/applications/{id}/resume` | Bearer | documento de currículo sob medida (JSON) |
| PUT    | `/api/applications/{id}/resume` | Bearer | cria/atualiza currículo; trava após envio |
| GET    | `/api/resumes`           | Bearer   | lista documentos de currículo                |
| POST   | `/api/resumes`           | Bearer   | cria currículo para uma candidatura (201)    |
| GET    | `/api/resumes/{id}`      | Bearer   | busca um documento de currículo              |
| PUT    | `/api/resumes/{id}`      | Bearer   | substitui o documento; trava após envio      |
| GET    | `/api/portfolio`         | Bearer   | documentos de portfólio por locale + filtros |
| PUT    | `/api/portfolio`         | Bearer   | cria/atualiza o documento de um locale (`{locale, ...}`) |
| GET    | `/api/skills`            | Bearer   | lista o catálogo de skills técnicas (filtro `group`) |
| POST   | `/api/skills`            | Bearer   | cataloga uma skill -> grupo (201)             |
| GET    | `/api/skills/{id}`       | Bearer   | busca uma skill                               |
| PATCH  | `/api/skills/{id}`       | Bearer   | atualiza nome/grupo                           |
| DELETE | `/api/skills/{id}`       | Bearer   | deleta uma skill (204)                        |
| GET    | `/api/applications/{id}/resume/skills` | Bearer | skills agrupadas derivadas + evidências |
| GET    | `/api/export/applications` | Bearer | exporta o pipeline como CSV/JSON (`format`, filtros de candidatura, limite de 10k) |
| GET    | `/api/jobs/{id}/match`   | Bearer   | match score em runtime vs currículo/portfólio |
| GET    | `/api/applications/{id}/match` | Bearer | match score da vaga dessa candidatura |
| POST   | `/api/match`             | Bearer   | match score inline `{job, resume}`           |
| POST   | `/api/ingestion/runs`    | Bearer   | dispara runs de scraping (`source` opcional = todas as ingeríveis) |
| GET    | `/api/ingestion/runs`    | Bearer   | lista runs de ingestão, mais recentes primeiro |
| GET    | `/api/ingestion/runs/{id}` | Bearer | busca um run de ingestão                  |
| POST   | `/api/ingestion/reevaluate` | Bearer | recomputa `filterResult` vs filtros do portfólio |

Match scores são sempre computados em tempo de requisição por um matcher determinístico
(`keyword`, `tfidf` ou `hybrid` — padrão `hybrid`) contra o currículo sob medida da
candidatura quando presente, senão os documentos do portfólio — e NUNCA são
armazenados (ADR 0015). Os endpoints GET de match aceitam os query params `algorithm`,
`locale` e (para vagas) `applicationId`; as respostas incluem o score mais um breakdown
completo (`components`, `matchedTerms`, `missingTerms`, `requirements[]`).

Todos os endpoints `/api/*`, exceto health/readyz, exigem `Authorization: Bearer $API_KEY` (comparação em tempo constante). Erros usam o envelope `{"error": {"code", "message", "details"}}`. JSON de request/response é camelCase; datetimes serializam como UTC `Z`.

A ingestão faz scraping de job boards para `jobs` através de um `IngestionService` compartilhado: `POST /api/ingestion/runs` dispara uma fonte ou todas as fontes ingeríveis sob demanda; `python -m job_tracker_api.ingestion_worker [--interval SEGUNDOS]` roda o mesmo serviço em schedule (compose profile `ingestion`; o agendamento em produção é um cron do GitHub Actions em `.github/workflows/ingestion.yml` que chama `POST /api/ingestion/runs` a cada 6h). Todo run é auditado em `ingestion_runs`; dedup/upsert casa por `url` ou `(source, externalId)`; vagas ingeridas recebem `filterResult` calculado contra os filtros do portfólio. Apenas feeds públicos determinísticos estão implementados de verdade (RemoteOK + WeWorkRemotely sob `remote`); fontes sem feed estável registram runs `failed` honestos (ADR 0024).

O Radar armazena e ranqueia oportunidades — nunca envia candidaturas por você. O dedup de vagas é enforced em `url` ou `(source, externalId)`; uma vaga pode ter no máximo uma candidatura. Cada candidatura pode carregar um documento de currículo sob medida (JSON estruturado em um único `locale` — summary, basics, experience, education, skills, projects, certifications, languages); ele fica editável enquanto a candidatura está `saved` e congela com um timestamp `submittedAt` quando você a move adiante, para você sempre poder conferir exatamente o que enviou. O portfólio guarda um documento por locale mais `filters` compartilhados de match de vagas; `PUT /api/portfolio` recebe `{locale, ...content, filters?}` e faz merge apenas daquele locale. Importe um documento de portfólio com `uv run python scripts/import_portfolio.py portfolio.json` (veja as env vars `API_URL`/`API_KEY`).

## Desenvolvimento local

Pré-requisitos: Python 3.12, [uv](https://docs.astral.sh/uv/), Docker (para testes de integração e a auditoria completa).

```bash
uv sync --locked          # cria .venv a partir do uv.lock
cp .env.example .env      # defina API_KEY e DATABASE_URL
uv run uvicorn job_tracker_api.main:app --reload
```

Com Docker Compose (api + postgres):

```bash
docker compose up --build
```

Migrations rodam explicitamente — nunca no startup da app:

```bash
uv run alembic upgrade head
```

## Gates de verificação

```bash
uv run python scripts/verify_all.py        # gate de 18 passos: lint, tipos, arch, dead code, deptry, semgrep (via uvx), black,
                                           # migration lint, single-migration gate, testes+coverage, security scans, snapshot openapi
uv run python scripts/audit_deep.py        # smoke do compose + round-trip da API + deploy config + drift do alembic + drill de restore
uv run python scripts/check_migration_roundtrip.py  # só CI: upgrade -> downgrade base -> replay -> drift check (precisa de Docker)
uv run python scripts/fuzz_api.py          # fuzzing limitado com schemathesis (precisa de Docker)
uv run python scripts/check_mutation_diff.py  # mutmut nos arquivos alterados (WSL/Linux/CI)

Ferramentas manuais de resiliência (runbook: docs/runbooks/incident-response.md):
  uv run python scripts/chaos_db.py          # corta a rede api<->db, verifica fail-fast + recuperação
  uv run python scripts/pgbench_smoke.py     # smoke de saturação com pgbench (db descartável)

Smoke de carga (noturno no CI, manual localmente):
  docker compose --env-file .env.example up -d --build
  uv run locust -f tests/load/locustfile.py --host http://127.0.0.1:8000     --users 20 --spawn-rate 5 --run-time 90s --headless     --env LOCUST_API_KEY=$API_KEY
```

O CI (`.github/workflows/ci.yml`) roda tudo isso em todo push/PR, mais zizmor nos próprios workflows. Pre-commit roda ruff; pre-push roda `verify_all.py`.

## Configuração

Todas as settings vêm de env vars via `pydantic-settings` (`src/job_tracker_api/infrastructure/config.py`) — veja `.env.example`. `API_KEY` é obrigatória em produção; `ENVIRONMENT=production` habilita HSTS e desabilita os docs.

## Operações

- **Backup:** `uv run python scripts/backup_prod_db.py` (pg_dump, via env)
- **Restore:** `uv run python scripts/restore_prod_db.py`
- **Migrations no deploy:** o `preDeployCommand` do Render roda `alembic upgrade head` antes da nova versão passar a servir tráfego.
