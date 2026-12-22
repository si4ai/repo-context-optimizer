"""Every registered language implements each optional Language hook or says why it does not.

A new field on rco.lang.spec.Language defaults to none, so a language added or left out would
silently not do the technique. This file lists each hook, the languages the hook does not apply
to and why, and the languages that apply but are not done yet (a real gap, named in
docs/languages.md). A language in neither list must implement the hook; a language listed that
implements it, or that the hook does not apply to, fails until its entry is removed.
"""
import pytest

from rco.registry import LANGUAGES

HOOKS = ("test_fns",)

# hook -> language -> why the technique does not apply
NOT_APPLICABLE: dict[str, dict[str, str]] = {
    "test_fns": {
        "css": "no test files",
        "docker": "no test pattern; a change falls back to every test",
        "proto": "no test pattern; a change falls back to every test",
        "graphql": "no test pattern; a change falls back to every test",
        "terraform": "a test file is one *.tftest.hcl run block set, not named functions",
        "cobol": "COBOL test files are whole programs, not named functions",
        "sfc": "Vue, Svelte and Astro test files take the JavaScript rule",
        "pyi": "stub files hold no test bodies",
    },
}

# hook -> language -> where the technique lives today, or the gap
DONE_ELSEWHERE: dict[str, dict[str, str]] = {
    "test_fns": {
        "python": "narrowed with ast in rco.ci.nodes (pytest node IDs)",
        "go": "rco.ci.go_nodes",
        "js": "rco.ci.js_nodes",
        "java": "rco.ci.java_nodes",
        "rust": "rco.ci.rust_nodes",
    },
}

# hook -> language -> a real gap, still open (docs/languages.md, known gaps)
OPEN_GAPS: dict[str, dict[str, str]] = {
    "test_fns": {
        "sh": "a bats file is read as shell, so its @test cases are not functions yet",
    },
}


def _has(lang, hook: str) -> bool:
    return getattr(lang, hook) is not None


@pytest.mark.parametrize("hook", HOOKS)
def test_every_language_implements_the_hook_or_is_listed(hook):
    listed = {*NOT_APPLICABLE[hook], *DONE_ELSEWHERE[hook], *OPEN_GAPS[hook]}
    unlisted = sorted(lang.name for lang in LANGUAGES
                      if not _has(lang, hook) and lang.name not in listed)
    assert not unlisted, f"{hook}: implement it for {unlisted} or list each with a reason"


@pytest.mark.parametrize("hook", HOOKS)
def test_a_listed_language_does_not_implement_the_hook(hook):
    by_name = {lang.name: lang for lang in LANGUAGES}
    for table in (NOT_APPLICABLE, DONE_ELSEWHERE, OPEN_GAPS):
        for name, why in table[hook].items():
            assert name in by_name, f"{hook}: {name} is not a registered language"
            assert why.strip(), f"{hook}: {name} needs a reason"
            assert not _has(by_name[name], hook), f"{hook}: {name} implements it now; drop its entry"


@pytest.mark.parametrize("hook", HOOKS)
def test_a_language_is_listed_once(hook):
    names = [n for table in (NOT_APPLICABLE, DONE_ELSEWHERE, OPEN_GAPS) for n in table[hook]]
    assert len(names) == len(set(names))
