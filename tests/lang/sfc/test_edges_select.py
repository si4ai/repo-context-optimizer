"""Vue, Svelte and Astro test selection on tests/fixtures/sfc_select: zero misses against the full suite.

TRUTH is what vitest 5.1.2 showed with Vue 3.5.47 (@vitejs/plugin-vue
6.1.1), Svelte 5.60.0 (@sveltejs/vite-plugin-svelte 7.3.3) and Astro 7.4.14
(its container API): each mutation was applied to the fixture, the whole
suite was run, and every failing test file must be selected. Lonely.vue is
imported by nothing, so a change to it selects no test and does not run all.

The fixture keeps its tests in checks/ as `*.check.ts` and the repo built
here puts them at tests/ as `*.test.ts`: a `.test.ts` inside tests/fixtures
would be a test of this repo's own selection.
"""
from pathlib import Path

from rco.ci.affected import affected
from rco.core import fixture

HERE = Path(__file__).resolve().parents[2] / "fixtures" / "sfc_select"
# file -> (text replaced, replacement, test files vitest failed with that change)
TRUTH = {"src/math.ts": ("a + b", "a + b + 1", ("tests/math.test.ts", "tests/vue.test.ts")),
         "src/Counter.vue": ("<b>{{ total }}</b>", "<i>{{ total }}</i>", ("tests/vue.test.ts",)),
         "src/Panel.vue": ("{{ title }}:", "{{ title }} -", ("tests/vue.test.ts",)),
         "src/Lonely.vue": ("nobody", "no one", ()),
         "src/label.ts": ('"n="', '"n:"', ("tests/svelte.test.ts",)),
         "src/Badge.svelte": ("<span>", "<em>", ("tests/svelte.test.ts",)),
         "src/Card.svelte": ("{title} <Badge", "{title}: <Badge", ("tests/svelte.test.ts",)),
         "src/greet.ts": ('"Hello "', '"Hi "', ("tests/astro.test.ts",)),
         "src/Hello.astro": ("<p>", "<div>", ("tests/astro.test.ts",)),
         "src/Page.astro": ('name="world"', 'name="you"', ("tests/astro.test.ts",))}


def _files() -> dict[str, bytes]:
    out = {}
    for p in sorted(HERE.rglob("*")):
        if p.is_file():
            rel = p.relative_to(HERE).as_posix()
            if rel.startswith("checks/"):
                rel = "tests/" + rel.removeprefix("checks/").replace(".check.ts", ".test.ts")
            out[rel] = p.read_bytes()
    return out


def test_sfc_selection_has_zero_misses(tmp_path):
    files = _files()
    repo, base = fixture.make_repo(tmp_path / "sfc_select", files)
    misses = []
    for path, (old, new, failed) in TRUTH.items():
        text = files[path].decode()
        assert old in text, path
        head = fixture.commit(repo, {path: text.replace(old, new)}, message=path)
        got = affected(repo, base, head)
        assert not got.run_all, (path, got.reasons)
        misses += [(path, f) for f in sorted(set(failed) - set(got.tests))]
        fixture.git(repo, "reset", "-q", "--hard", base)
    assert misses == []


def test_an_unimported_component_selects_nothing(tmp_path):
    files = _files()
    repo, base = fixture.make_repo(tmp_path / "sfc_select", files)
    head = fixture.commit(repo, {"src/Lonely.vue": files["src/Lonely.vue"].decode().replace("nobody", "no one")},
                          message="lonely")
    got = affected(repo, base, head)
    assert not got.run_all and got.tests == ()
