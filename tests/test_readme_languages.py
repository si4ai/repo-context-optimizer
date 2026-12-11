"""The docs name every supported language: the Code contracts list and the support matrix."""
from pathlib import Path

from rco.registry import LANGUAGES

DOCS = Path(__file__).resolve().parents[1] / "docs"
CONCEPTS = DOCS / "design" / "concepts.md"
MATRIX = DOCS / "support-matrix.md"
LANG_IDS = {lang.name for lang in LANGUAGES}  # Docker is picked by file name, not a suffix
NAME = {"c": "C and C++", "cobol": "COBOL", "docker": "Docker", "graphql": "GraphQL", "js": "JavaScript", "proto": "Protocol Buffers", "pyi": "Stub files", "go": "Go", "rust": "Rust", "java": "Java", "kotlin": "Kotlin",
        "csharp": "C#", "css": "CSS", "php": "PHP", "python": "Python", "ruby": "Ruby", "sh": "shell",
        "sfc": "Vue, Svelte and Astro", "sql": "SQL", "swift": "Swift", "terraform": "Terraform"}


def _code_contracts() -> str:
    return next(ln for ln in CONCEPTS.read_text().splitlines() if ln.startswith("- **Code contracts:**"))


def test_every_language_has_a_readme_name():
    assert LANG_IDS <= set(NAME), "a new language needs its README name here"


def test_every_supported_language_is_in_the_code_contracts_list():
    line = _code_contracts()
    for lang in sorted(LANG_IDS):
        assert NAME[lang] in line, f"{NAME[lang]} is missing from the Code contracts list in docs/design/concepts.md"


def test_each_class_language_says_what_public_means():
    line = _code_contracts().split("(or the language's equivalent:", 1)[1]
    for lang in ("java", "csharp", "kotlin", "php", "rust", "go", "swift"):
        assert NAME[lang] in line, f"{NAME[lang]} has no public rule in the Code contracts list"


def test_every_supported_language_is_in_the_support_matrix():
    rows = [ln for ln in MATRIX.read_text().split("## Languages", 1)[1].split("\n## ", 1)[0].splitlines()
            if ln.startswith("| ")]
    first = " ".join(r.split("|")[1] for r in rows)
    for lang in sorted(LANG_IDS):
        assert NAME[lang] in first, f"{NAME[lang]} has no row in docs/support-matrix.md"


def test_dropped_language_rule_uses_the_taxonomy_fields():
    """The dropped-language rule lives in the support matrix (the README section that repeated
    it was removed, card 1554)."""
    row = next(ln for ln in MATRIX.read_text(encoding="utf-8").splitlines()
               if ln.startswith("None. A dropped language is a deliberate decision"))
    taxonomy = (DOCS / "baseline" / "concepts.md").read_text(encoding="utf-8")
    for field in ("dropped_reason", "evidence", "dropped_on", "revisit_when"):
        assert field in taxonomy and field in row, field
