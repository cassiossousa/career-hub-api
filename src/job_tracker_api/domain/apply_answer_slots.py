"""Field-text normalization and canonical-slot resolution for apply answers.

Maps extracted ATS form fields to canonical slots (``first_name``,
``work_authorization``, …) and resolves each slot against profile facts or
resume basics. Consumed by ``apply_answers``; see
``.agents/context/0029-apply-runs.md``.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from job_tracker_api.domain.apply_forms import ApplyFormField
from job_tracker_api.domain.profile_facts import ProfileFact

_NORMALIZE_RE = re.compile(r"[^a-z0-9]+")
# Combining diacritical marks (U+0300-U+036F): NFD splits "ç" into "c" + mark,
# so stripping marks transliterates instead of dropping the letter — this is
# what makes pt-BR labels like "localização" match "localizacao" patterns.
_MARKS_RE = re.compile(r"[\u0300-\u036f]")

# Ordered (normalized pattern -> canonical slot). First substring match wins;
# the broad "name"/"nome" patterns are last and guarded against
# company/user/file contexts. pt-BR patterns mirror the extension's
# SLOT_PATTERNS (Sólides wizards are Portuguese) — keep both in sync.
_FIELD_SLOTS: tuple[tuple[str, str], ...] = (
    ("primeironome", "first_name"),
    ("firstname", "first_name"),
    ("givenname", "first_name"),
    ("sobrenome", "last_name"),
    ("ultimonome", "last_name"),
    ("lastname", "last_name"),
    ("familyname", "last_name"),
    ("surname", "last_name"),
    # 'pronome' contains 'nome' — it must precede the full_name patterns.
    ("pronome", "pronouns"),
    ("pronouns", "pronouns"),
    ("nomecompleto", "full_name"),
    ("fullname", "full_name"),
    ("nome", "full_name"),
    # "Email secundário" must resolve its own slot BEFORE the generic email
    # pattern claims it — otherwise the primary address lands in the wrong box.
    ("emailsecundario", "secondary_email"),
    ("secondaryemail", "secondary_email"),
    ("email", "email"),
    ("telefone", "phone"),
    ("celular", "phone"),
    ("phone", "phone"),
    ("mobile", "phone"),
    ("telephone", "phone"),
    ("cpf", "cpf"),
    ("localizacao", "location"),
    ("location", "location"),
    ("city", "location"),
    ("cidade", "location"),
    ("linkedin", "linkedin"),
    ("github", "github"),
    ("website", "website"),
    ("portfolio", "website"),
    ("site", "website"),
    ("workauthorization", "work_authorization"),
    ("authorizedtowork", "work_authorization"),
    ("eligibletowork", "work_authorization"),
    ("autorizacao", "work_authorization"),
    ("elegivel", "work_authorization"),
    ("sponsorship", "sponsorship"),
    ("visa", "sponsorship"),
    ("visto", "sponsorship"),
    ("salaryexpectation", "salary_expectation"),
    ("salary", "salary_expectation"),
    ("compensation", "salary_expectation"),
    ("salario", "salary_expectation"),
    ("salarial", "salary_expectation"),
    ("remuneracao", "salary_expectation"),
    ("relocation", "relocation"),
    ("willingtorelocate", "relocation"),
    ("mudanca", "relocation"),
    ("realocar", "relocation"),
    ("startdate", "start_date"),
    ("availability", "start_date"),
    ("datainicio", "start_date"),
    ("disponibilidade", "start_date"),
    # "Data de nascimento" normalizes to 'datadenascimento' (extra 'de').
    ("datadenascimento", "birth_date"),
    ("datanascimento", "birth_date"),
    ("birthdate", "birth_date"),
    ("datenascimento", "birth_date"),
    ("gender", "gender"),
    ("genero", "gender"),
    ("ethnicity", "ethnicity"),
    ("race", "ethnicity"),
    ("etnia", "ethnicity"),
    ("raca", "ethnicity"),
    # Sólides asks "raça/cor" — normalizes to 'raacacor' (double-a).
    ("raacacor", "ethnicity"),
    ("veteran", "veteran_status"),
    ("veterano", "veteran_status"),
    ("disability", "disability_status"),
    ("deficiencia", "disability_status"),
    # 'orientacaosexual' contains 'sex' — orientation must precede sex. The
    # slot is 'sex_at_birth' (not 'sex'): fact-key matching is substring-based
    # and 'sexual_orientation' facts would always out-compete a bare 'sex' key.
    ("orientacao", "sexual_orientation"),
    ("orientation", "sexual_orientation"),
    ("sex", "sex_at_birth"),
    # Sólides "Outras" step — sensitive application facts (never portfolio).
    # Bare "rg" is intentionally absent: it is a substring of "cargo".
    ("cnh", "cnh"),
    ("estadocivil", "marital_status"),
    ("maritalstatus", "marital_status"),
    # Bare "estado"/"province" is the UF field — "estadocivil" above wins
    # first for "Estado Civil".
    ("estado", "address_state"),
    ("province", "address_state"),
    # Bare "rg" is a substring of "cargo"/"charge" — _match_slot guards those.
    ("rg", "rg"),
    ("cep", "postal_code"),
    ("zipcode", "postal_code"),
    ("postalcode", "postal_code"),
    ("bairro", "address_neighborhood"),
    ("district", "address_neighborhood"),
    ("neighborhood", "address_neighborhood"),
    ("rua", "address_street"),
    ("street", "address_street"),
    ("numero", "address_number"),
    ("number", "address_number"),
    ("addressnumber", "address_number"),
    ("complemento", "address_complement"),
    ("complement", "address_complement"),
    ("addresscomplement", "address_complement"),
    ("indicado", "referral"),
    ("indicacao", "referral"),
    ("referral", "referral"),
    ("name", "full_name"),
)

# Every canonical slot the resolver can produce, in first-match order.
# The fill-plan endpoint exposes these as a flat ``slot -> value`` map so
# consumers that discover form fields at runtime (browser extension,
# copy-paste sheet) can match labels without the backend's field list.
CANONICAL_SLOTS: tuple[str, ...] = tuple(dict.fromkeys(slot for _pattern, slot in _FIELD_SLOTS))


def _norm(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.lower())
    return _NORMALIZE_RE.sub("", _MARKS_RE.sub("", decomposed))


def _field_text(field: ApplyFormField) -> str:
    parts = [field.key, field.label]
    if field.section:
        parts.append(field.section)
    return _norm(" ".join(parts))


def _match_slot(text: str) -> str | None:
    for pattern, slot in _FIELD_SLOTS:
        if pattern in text:
            if slot == "full_name" and (
                "company" in text
                or "user" in text
                or "file" in text
                or "empresa" in text
                or "usuario" in text
                or "arquivo" in text
                or "habilidade" in text
                or "skill" in text
                or "produto" in text
                or "product" in text
                or "curso" in text
                or "course" in text
                or "projeto" in text
                or "project" in text
                or "cargo" in text
                or "position" in text
                or "funcao" in text
                or "role" in text
                or "escola" in text
                or "school" in text
                or "instituicao" in text
                or "institution" in text
                or "idioma" in text
                or "language" in text
                or "moeda" in text
                or "currency" in text
                or "banco" in text
                or "bank" in text
                or "categoria" in text
                or "category" in text
                or "tag" in text
            ):
                continue
            # "RG" is a substring of "cargo"/"charge"/"encargo" — never
            # let those fields receive the document number.
            if slot == "rg" and ("cargo" in text or "charge" in text or "encargo" in text):
                continue
            # "Qual a categoria da sua CNH?" asks for the license category
            # (A-E), not the yes/no — leave it for the human.
            if slot == "cnh" and "categoria" in text:
                continue
            return slot
    return None


def _find_fact(facts: Sequence[ProfileFact], slot: str) -> ProfileFact | None:
    """Match a canonical slot to a fact key (exact or affix match)."""
    slot_norm = _norm(slot)
    best: ProfileFact | None = None
    for fact in facts:
        key = _norm(fact.key)
        if len(key) < 4:
            continue
        matches = (
            key == slot_norm
            or key.startswith(slot_norm)
            or key.endswith(slot_norm)
            or slot_norm in key
        )
        if matches and (best is None or len(key) > len(_norm(best.key))):
            best = fact
    return best


def _fact_for_text(text: str, facts: Sequence[ProfileFact]) -> ProfileFact | None:
    """Substring pass: a fact key appearing verbatim in the field text."""
    best: ProfileFact | None = None
    for fact in facts:
        key = _norm(fact.key)
        if len(key) >= 4 and key in text and (best is None or len(key) > len(_norm(best.key))):
            best = fact
    return best
