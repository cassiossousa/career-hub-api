"""Requirement-section heading lexicon (PT-BR + EN).

Shared by ``requirement_extract`` (section classification) and
``matching_extract`` (boilerplate stripping). One canonical list so the
legal/equal-opportunity headings never drift apart.
"""

from __future__ import annotations

# --- Heading lexicon ---------------------------------------------------------

_REQUIRED_HEADINGS = frozenset(
    {
        "requisitos",
        "requisitos e qualificacoes",
        "requisitos e qualificações",
        "qualificacoes",
        "qualificações",
        "requisitos tecnicos",
        "requisitos técnicos",
        "technical requirements",
        "requirements",
        "required qualifications",
        "what youll need",
        "what you will need",
        "what were looking for",
        "what we are looking for",
        "what youre looking for",
        "what you are looking for",
        "o que voce precisa",
        "o que você precisa",
        "o que buscamos",
        "perfil desejado",
        "about you",
        "skills",
        "competencias",
        "competências",
        "conhecimentos tecnicos",
        "conhecimentos técnicos",
        "experiencia necessaria",
        "experiência necessária",
    }
)

_NICE_HEADINGS = frozenset(
    {
        "desejavel",
        "desejável",
        "nice to have",
        "nice-to-have",
        "diferenciais",
        "bonus",
        "a mais",
        "plus",
        "será um diferencial",
        "sera um diferencial",
        "serao diferenciais",
        "preferred",
        "preferred qualifications",
        "desejaveis",
    }
)

# Legal / equal-opportunity boilerplate shared with the match-text
# boilerplate stripper (``matching_extract``) — one canonical list.
_LEGAL_HEADINGS = frozenset(
    {
        "equal opportunity",
        "equal opportunity employer",
        "oportunidade igual",
        "aviso legal",
        "legal",
        "politica de privacidade",
        "privacidade",
    }
)

_EXCLUDED_HEADINGS = _LEGAL_HEADINGS | frozenset(
    {
        "beneficios",
        "benefícios",
        "benefits",
        "benefits and perks",
        "sobre a empresa",
        "about us",
        "about the company",
        "quem somos",
        "como se candidatar",
        "como aplicar",
        "how to apply",
        "responsabilidades",
        "responsibilities",
        "atribuições",
        "atribuicoes",
        "o que voce fara",
        "o que você fará",
        "what youll do",
        "what you will do",
        "day to day",
        "sobre a vaga",
        "about the role",
        "the role",
        "nós",
        "we",
        "our",
        "a empresa",
        "the company",
    }
)
