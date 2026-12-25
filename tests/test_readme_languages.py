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

_TECH_ROW_TO_LANGS = {
    "python (and `.pyi`)": ("python", "pyi"),
    "javascript and typescript": ("js",),
    "go": ("go",),
    "rust": ("rust",),
    "java": ("java",),
    "kotlin": ("kotlin",),
    "c#": ("csharp",),
    "swift": ("swift",),
    "php": ("php",),
    "ruby": ("ruby",),
    "c and c++": ("c",),
    "shell, powershell": ("sh",),
    "vue, svelte and astro": ("sfc",),
    "css": ("css",),
    "sql": ("sql",),
    "docker": ("docker",),
    "protocol buffers": ("proto",),
    "graphql": ("graphql",),
    "terraform and opentofu": ("terraform",),
    "cobol": ("cobol",),
}


def test_docs_languages_technique_matrix_matches_registry():
    """keep the technique parity matrix in docs/languages.md synced with live registry hooks."""
    from rco.lang import os_signals
    from rco.registry import LANGUAGES

    by_name = {s.name: s for s in LANGUAGES}
    section = (DOCS / "languages.md").read_text(encoding="utf-8").lower().split("## technique parity by language", 1)[1]
    table = [ln for ln in section.split("\n### ", 1)[0].splitlines() if ln.startswith("| ")]
    header = [c.strip() for c in table[0].strip("|").split("|")]
    col_idx = {name: i for i, name in enumerate(header)}
    seen_langs: set[str] = set()
    for row in table[1:]:
        cells = [c.strip() for c in row.strip("|").split("|")]
        label = cells[0]
        key = label.lower()
        assert key in _TECH_ROW_TO_LANGS, f"unmapped docs/languages.md row: {label}"
        langs = _TECH_ROW_TO_LANGS[key]
        seen_langs.update(langs)
        specs = [by_name[n] for n in langs]

        has_ext = any(s.extractor is not None for s in specs)
        has_edges = any(s.edges is not None or s.byte_edges is not None for s in specs)
        has_imports = any(s.externals is not None or s.byte_externals is not None for s in specs)
        has_calls = any(s.calls is not None for s in specs)
        has_cli = any("cli" in type(e).__name__.lower() or "click" in type(e).__name__.lower()
                      for s in specs for e in s.extractors)
        has_http = any("http" in type(e).__name__.lower() or "route" in type(e).__name__.lower()
                       for s in specs for e in s.extractors)
        has_os = any(n in os_signals.BY_LANG for n in langs)

        def _claimed(col: str) -> bool:
            return cells[col_idx[col]] in ("yes", "partial", "via js")

        assert _claimed("extraction") == has_ext, f"{label}: extraction cell={cells[col_idx['extraction']]} vs registry={has_ext}"
        assert _claimed("static edges") == has_edges, f"{label}: static edges cell={cells[col_idx['static edges']]} vs registry={has_edges}"
        assert _claimed("external imports") == has_imports, f"{label}: external imports cell={cells[col_idx['external imports']]} vs registry={has_imports}"
        assert _claimed("touch callers") == has_calls, f"{label}: touch callers cell={cells[col_idx['touch callers']]} vs registry={has_calls}"
        assert _claimed("commands and flags") == has_cli, f"{label}: commands and flags cell={cells[col_idx['commands and flags']]} vs registry={has_cli}"
        assert _claimed("routes") == has_http, f"{label}: routes cell={cells[col_idx['routes']]} vs registry={has_http}"
        assert _claimed("os markers") == has_os, f"{label}: os markers cell={cells[col_idx['os markers']]} vs os_signals={has_os}"

    assert seen_langs == set(by_name), f"registry languages missing from docs/languages.md matrix: {set(by_name) - seen_langs}"
