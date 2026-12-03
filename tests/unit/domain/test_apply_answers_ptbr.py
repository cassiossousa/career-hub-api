"""pt-BR apply-answer resolution tests (Sólides wizards are Portuguese)."""

from __future__ import annotations

from collections.abc import Sequence

from job_tracker_api.domain.apply_answers import AnswerContext, resolve_answers
from job_tracker_api.domain.apply_forms import ApplyFormField, ProposedAnswer
from job_tracker_api.domain.portfolio_content import (
    PortfolioBasics,
    PortfolioLink,
    PortfolioLinkKind,
)
from job_tracker_api.domain.profile_facts import (
    FactCategory,
    FactSensitivity,
    ProfileFact,
)
from tests.support.fakes.builders import NOW


def _fact(key: str, value: str = "fact-value") -> ProfileFact:
    return ProfileFact(
        id=1,
        key=key,
        category=FactCategory.WORK_AUTHORIZATION,
        value=value,
        sensitivity=FactSensitivity.NORMAL,
        created_at=NOW,
        updated_at=NOW,
    )


def _basics() -> PortfolioBasics:
    return PortfolioBasics(
        full_name="Ada Lovelace",
        location="London",
        links=(
            PortfolioLink(kind=PortfolioLinkKind.LINKEDIN, url="https://linkedin.com/in/ada"),
            PortfolioLink(kind=PortfolioLinkKind.EMAIL, url="mailto:ada@example.com"),
        ),
    )


def _resolve(
    fields: Sequence[ApplyFormField],
    *,
    facts: Sequence[ProfileFact],
    basics: PortfolioBasics,
    **flags: bool,
) -> dict[str, ProposedAnswer]:
    return resolve_answers(
        fields,
        context=AnswerContext(
            facts=facts,
            basics=basics,
            has_resume=flags["has_resume"],
            has_cover_letter=flags["has_cover_letter"],
        ),
    )


class TestPtBrResolveAnswers:
    def test_ptbr_name_fields_from_basics(self) -> None:
        fields = (
            ApplyFormField(key="nome", label="Nome completo"),
            ApplyFormField(key="sobrenome", label="Sobrenome"),
            ApplyFormField(key="primeiro", label="Primeiro nome"),
        )
        answers = _resolve(
            fields, facts=[], basics=_basics(), has_resume=True, has_cover_letter=False
        )
        assert answers["nome"].value == "Ada Lovelace"
        assert answers["sobrenome"].value == "Lovelace"
        assert answers["primeiro"].value == "Ada"

    def test_ptbr_contact_and_logistics_slots(self) -> None:
        fields = (
            ApplyFormField(key="tel", label="Telefone"),
            ApplyFormField(key="cel", label="Celular"),
            ApplyFormField(key="cid", label="Cidade"),
            ApplyFormField(key="loc", label="Localização"),
        )
        answers = _resolve(
            fields,
            facts=[_fact("phone", "+55 11 90000-0000")],
            basics=_basics(),
            has_resume=True,
            has_cover_letter=False,
        )
        assert answers["tel"].value == "+55 11 90000-0000"
        assert answers["cel"].value == "+55 11 90000-0000"
        assert answers["cid"].value == "London"
        assert answers["loc"].value == "London"

    def test_ptbr_canonical_questions_map_to_slots(self) -> None:
        fields = (
            ApplyFormField(key="auth", label="Você possui autorização para trabalhar no Brasil?"),
            ApplyFormField(key="vis", label="Precisa de patrocínio de visto?"),
            ApplyFormField(key="sal", label="Pretensão salarial"),
            ApplyFormField(key="ini", label="Data de início / disponibilidade"),
            ApplyFormField(key="def", label="Você possui alguma deficiência?"),
            ApplyFormField(key="pro", label="Pronome"),
        )
        answers = _resolve(
            fields,
            facts=[
                _fact("work_authorization", "Sim"),
                _fact("sponsorship", "Não"),
                _fact("salary_expectation", "R$ 15.000"),
                _fact("start_date", "Imediata"),
                _fact("disability_status", "Não"),
                _fact("pronouns", "elu/delu"),
            ],
            basics=_basics(),
            has_resume=True,
            has_cover_letter=False,
        )
        assert answers["auth"].value == "Sim"
        assert answers["vis"].value == "Não"
        assert answers["sal"].value == "R$ 15.000"
        assert answers["ini"].value == "Imediata"
        assert answers["def"].value == "Não"
        assert answers["pro"].value == "elu/delu"

    def test_ptbr_sensitive_and_demographic_slots(self) -> None:
        fields = (
            ApplyFormField(key="cpf", label="CPF"),
            ApplyFormField(key="nasc", label="Data de nascimento"),
            ApplyFormField(key="sx", label="Sexo"),
            ApplyFormField(key="ori", label="Orientação sexual"),
            ApplyFormField(key="rc", label="Raça/cor"),
        )
        answers = _resolve(
            fields,
            facts=[
                _fact("cpf_number", "123.456.789-09"),
                _fact("birth_date", "15/05/1990"),
                _fact("sex_at_birth", "Prefiro não informar"),
                _fact("sexual_orientation", "Prefiro não informar"),
                _fact("ethnicity", "Parda"),
            ],
            basics=_basics(),
            has_resume=True,
            has_cover_letter=False,
        )
        assert answers["cpf"].value == "123.456.789-09"
        assert answers["nasc"].value == "15/05/1990"
        assert answers["sx"].value == "Prefiro não informar"
        assert answers["ori"].value == "Prefiro não informar"
        assert answers["rc"].value == "Parda"

    def test_ptbr_outras_informacoes_slots(self) -> None:
        # Field names mirror the real Sólides "Outras" step (other.*).
        fields = (
            ApplyFormField(key="other.rg", label="RG"),
            ApplyFormField(key="other.province", label="Estado"),
            ApplyFormField(key="other.zipCode", label="CEP"),
            ApplyFormField(key="other.district", label="Bairro"),
            ApplyFormField(key="other.street", label="Rua"),
            ApplyFormField(key="other.number", label="Número"),
            ApplyFormField(key="other.complement", label="Complemento"),
            ApplyFormField(key="other.maritalStatus", label="Estado Civil"),
            ApplyFormField(key="cnh", label="Você possui CNH?"),
            ApplyFormField(key="ind", label="Você foi indicado(a) para esta vaga?"),
            ApplyFormField(key="sec", label="Email secundário"),
        )
        answers = _resolve(
            fields,
            facts=[
                _fact("rg_number", "123456789"),
                _fact("address_state", "SP"),
                _fact("postal_code", "04052-010"),
                _fact("address_neighborhood", "Centro"),
                _fact("address_street", "Rua A"),
                _fact("address_number", "100"),
                _fact("address_complement", "Apto 1"),
                _fact("marital_status", "Solteiro(a)"),
                _fact("cnh_number", "Não"),
                _fact("referral", "Não"),
                _fact("secondary_email", "b@example.com"),
            ],
            basics=_basics(),
            has_resume=True,
            has_cover_letter=False,
        )
        assert answers["other.rg"].value == "123456789"
        assert answers["other.province"].value == "SP"
        assert answers["other.zipCode"].value == "04052-010"
        assert answers["other.district"].value == "Centro"
        assert answers["other.street"].value == "Rua A"
        assert answers["other.number"].value == "100"
        assert answers["other.complement"].value == "Apto 1"
        assert answers["other.maritalStatus"].value == "Solteiro(a)"
        assert answers["cnh"].value == "Não"
        assert answers["ind"].value == "Não"
        assert answers["sec"].value == "b@example.com"

    def test_rg_and_cnh_category_guards(self) -> None:
        fields = (
            ApplyFormField(key="cargo", label="Cargo"),
            ApplyFormField(key="cat", label="Qual a categoria da sua CNH?"),
        )
        answers = _resolve(
            fields,
            facts=[_fact("rg_number", "1"), _fact("cnh_number", "Não")],
            basics=_basics(),
            has_resume=True,
            has_cover_letter=False,
        )
        assert answers == {}

    def test_ptbr_company_user_file_names_not_full_name(self) -> None:
        fields = (
            ApplyFormField(key="empresa", label="Nome da empresa"),
            ApplyFormField(key="usuario", label="Nome de usuário"),
            ApplyFormField(key="arquivo", label="Nome do arquivo"),
        )
        answers = _resolve(
            fields, facts=[], basics=_basics(), has_resume=True, has_cover_letter=False
        )
        assert answers == {}
