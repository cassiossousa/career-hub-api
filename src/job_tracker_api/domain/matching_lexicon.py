"""Static lexicon for match scoring: skill aliases.

Curated, deterministic table consumed by ``matching_text`` tokenization:
``SKILL_ALIASES`` maps surface variants (``js`` -> ``javascript``). The
stopword list lives in ``matching_stopwords``. No external corpus, no
clock, no randomness.
"""

from __future__ import annotations

from collections.abc import Mapping

SKILL_ALIASES: Mapping[str, str] = {
    # Programming-language / framework abbreviations.
    "js": "javascript",
    "ts": "typescript",
    "py": "python",
    "k8s": "kubernetes",
    "golang": "go",
    "nodejs": "node",
    "reactjs": "react",
    "vuejs": "vue",
    "angularjs": "angular",
    # Seniority synonyms (pt + en abbreviations).
    "jr": "junior",
    "sr": "senior",
    "pleno": "mid",
    "plena": "mid",
    "estagio": "internship",
    "estagiario": "internship",
    "estagiaria": "internship",
    # pt-BR role nouns -> en canonical (job posts are majority pt-BR).
    "desenvolvedor": "developer",
    "desenvolvedora": "developer",
    "desenvolvimento": "development",
    "programador": "programmer",
    "programadora": "programmer",
    "programacao": "programming",
    "engenheiro": "engineer",
    "engenheira": "engineer",
    "engenharia": "engineering",
    "analista": "analyst",
    "cientista": "scientist",
    "dev": "developer",
    # pt-BR skill/domain nouns -> en canonical.
    "dados": "data",
    "nuvem": "cloud",
    "servidor": "server",
    "servidores": "server",
    "aplicacao": "application",
    "plataforma": "platform",
    "tecnologia": "technology",
    "solucao": "solution",
    "sistema": "system",
    "sistemas": "system",
    "processo": "process",
    "negocio": "business",
    "cliente": "client",
    "usuario": "user",
    "usuarios": "user",
    "equipe": "team",
    "projeto": "project",
    "produtos": "product",
    "produto": "product",
    "ferramentas": "tool",
    "ferramenta": "tool",
    "conhecimento": "knowledge",
    "conhecimentos": "knowledge",
    "experiencia": "experience",
    "qualidade": "quality",
    "seguranca": "security",
    "infraestrutura": "infrastructure",
    "lideranca": "leadership",
    "gestao": "management",
    "suporte": "support",
    "atendimento": "support",
    "vendas": "sales",
    "financas": "finance",
    "contabilidade": "accounting",
    "anos": "years",
    "teste": "test",
    "testes": "test",
    "analise": "analysis",
    "analises": "analysis",
    "analis": "analysis",
    # Languages (pt names -> en canonical).
    "ingles": "english",
    "portugues": "portuguese",
    "espanhol": "spanish",
    "frances": "french",
    "alemao": "german",
    "italiano": "italian",
}
