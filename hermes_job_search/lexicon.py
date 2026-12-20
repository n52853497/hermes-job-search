"""Skill vocabulary for gap detection.

The lexicon only answers one question: which known skill terms does a posting
mention that the profile does *not* contain? It is deliberately small, plain and
easy to extend — it is not a classifier and never invents skills.
"""

from __future__ import annotations

# Lower-case terms. Matching is word-boundary based, case-insensitive.
DEFAULT_LEXICON = [
    # languages
    "python", "java", "javascript", "typescript", "go", "golang", "rust", "c++", "c#",
    "ruby", "php", "scala", "kotlin", "swift", "bash", "sql", "nosql", "r", "matlab",
    # data / ml
    "postgresql", "mysql", "sqlite", "mongodb", "redis", "elasticsearch", "kafka",
    "spark", "hadoop", "airflow", "dbt", "etl", "elt", "warehouse", "snowflake",
    "bigquery", "databricks", "pandas", "numpy", "pytorch", "tensorflow", "scikit-learn",
    "machine learning", "deep learning", "llm", "nlp", "mlops", "data science",
    "data engineering", "analytics", "bi", "tableau", "power bi", "looker", "grafana",
    # infrastructure / cloud
    "docker", "kubernetes", "helm", "terraform", "ansible", "aws", "azure", "gcp",
    "linux", "ci/cd", "jenkins", "gitlab", "github actions", "prometheus", "nginx",
    "devops", "sre", "observability", "microservices", "rest", "graphql", "grpc",
    # engineering practice
    "git", "agile", "scrum", "kanban", "tdd", "unit tests", "code review", "api design",
    "system design", "distributed systems", "security", "oauth", "sso", "iam",
    # web / mobile
    "react", "vue", "angular", "next.js", "node.js", "django", "flask", "fastapi",
    "spring", "rails", "flutter", "android", "ios", "html", "css", "tailwind",
    # business / domain
    "product management", "project management", "stakeholder", "requirements",
    "technical writing", "leadership", "mentoring", "consulting", "salesforce",
    "sap", "excel", "controlling", "accounting", "marketing", "seo", "crm",
    # German terms
    "softwareentwicklung", "datenanalyse", "datenbanken", "cloud", "automatisierung",
    "projektleitung", "qualitätssicherung", "schnittstellen", "anforderungen",
]


def gap_terms(text: str, known_terms: list[str], lexicon: list[str] | None = None) -> list[str]:
    """Lexicon terms present in ``text`` that none of ``known_terms`` covers."""
    import re

    lower = (text or "").lower()
    known = [t.lower() for t in known_terms]

    def has(term: str, haystack: str) -> bool:
        pattern = r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])"
        return re.search(pattern, haystack) is not None

    gaps: list[str] = []
    for term in lexicon if lexicon is not None else DEFAULT_LEXICON:
        t = term.lower()
        if has(t, lower) and not any(has(k, t) or has(t, k) for k in known if k):
            gaps.append(t)
    return gaps
