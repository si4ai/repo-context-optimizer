"""The per-language interfaces and the Language spec (rco.lang.spec)."""
import dataclasses

import pytest

from rco.lang.spec import Language, default_calls, never
from rco.registry import LANGUAGES


def test_default_calls_reads_c_like_calls_and_turbofish():
    assert default_calls("a(1); b::<T>(2); c . d; e (3)") == {"a", "b", "e"}
    assert not never(["tests", "x.sh"])


def test_a_spec_is_frozen_and_every_language_fills_the_required_algorithms():
    lang = LANGUAGES[0]
    with pytest.raises(dataclasses.FrozenInstanceError):
        lang.name = "x"  # type: ignore[misc]
    for lang in LANGUAGES:
        # a language is picked by suffix (exts) or by file name (names: Docker)
        assert isinstance(lang, Language) and (lang.exts or lang.names) and all(e.startswith(".") for e in lang.exts)
        assert callable(lang.index) and callable(lang.is_test)
        assert (lang.edges is None) != (lang.byte_edges is None), lang.name
        if lang.dotted:  # names resolve by module path, not by declaration words
            assert lang.module_name and lang.module_index and lang.package_of, lang.name
            continue
        if not lang.decls:  # declares no functions (CSS): no call graph, no function word
            assert lang.calls("a(b)") == set() and not lang.fn_words, lang.name
            continue
        assert all("{n}" in d for d in lang.decls)
        assert lang.fn_words, lang.name


def test_exactly_one_language_is_dotted():
    assert [lang.name for lang in LANGUAGES if lang.dotted] == ["python"]


from rco.ci.affected import BUILD_FILES, NO_BUILD_FILES, is_code, is_infra, is_test
from rco.core.edges import is_manifest
from rco.extract import EXTRACTORS
from rco.lang.spec import TestPatterns, matches_test
from rco.registry import lang_of, pick


def test_is_test_patterns_match_each_language_rule():
    cases = {
        "go": (["svc/store_test.go"], ["svc/store.go"]),
        "rust": (["crates/core/tests/api.rs"], ["crates/core/tests/data/x.rs", "src/lib.rs"]),
        "js": (["web/a.test.ts", "web/a.spec.js", "web/__tests__/a.js"], ["web/test.js", "web/a.ts"]),
        "python": (["tests/test_a.py", "a_test.py", "pkg/test_b.py"],
                   ["tests/helper.py", "conftest.py", "testing.py", "test_a.pyc"]),
        "java": (["m/src/test/java/p/AThing.java", "p/AThingTest.java", "p/ATests.java", "p/AIT.java",
                  "guava-tests/test/p/A.java"],
                 ["m/src/main/java/p/A.java"]),
        "kotlin": (["m/src/test/kotlin/a/Thing.kt", "a/ThingTest.kt", "a/ThingTests.kt",
                    "m/src/jvmTest/kotlin/a/B.kt"],
                   ["m/src/main/kotlin/a/Thing.kt"]),
        "csharp": (["Src/Json.Tests/A.cs", "Src/X/ThingTests.cs", "Src/X/ThingTest.cs", "tests/a/B.cs"],
                   ["Src/Json/Thing.cs"]),
        "php": (["tests/Support/StrTest.php", "src/ThingTest.php", "tests/Foundation/Fixtures/x.php"],
                ["src/Illuminate/Support/Str.php"]),
        "sh": ([], ["tests/run.sh"]),
    }
    for name, (yes, no) in cases.items():
        lang = pick(name)
        assert lang.is_test is never or isinstance(lang.is_test, TestPatterns), name
        for path in yes:
            assert is_test(path), (name, path)
        for path in no:
            assert not is_test(path), (name, path)


def test_matches_test_reads_each_pattern_kind():
    assert matches_test(["a", "b_test.go"], ("name:*_test.go",))
    assert not matches_test(["a", "b.go"], ("name:*_test.go",))
    assert matches_test(["x", "FooTest.java"], ("stemsuffix:Test",))
    assert matches_test(["TestFoo.java"], ("stemprefix:Test",))
    assert matches_test(["src", "test", "A.java"], ("dir:test",))
    assert matches_test(["Src", "Tests", "A.cs"], ("dirci:tests",))
    assert matches_test(["m", "jvmTest", "a.kt"], ("dirsuffix+:Test",))
    assert not matches_test(["m", "Test", "a.kt"], ("dirsuffix+:Test",))
    assert matches_test(["crate", "tests", "api.rs"], ("parent:tests",))
    assert not matches_test(["crate", "tests", "data", "x.rs"], ("parent:tests",))
    assert matches_test(["a.test.ts"], ("dotpart:-2:test",))
    assert not matches_test(["test.js"], ("dotpart:-2:test",))
    assert not matches_test(["a.py"], ())
    assert not never(["tests", "x.sh"])


def test_registry_specs_keep_the_language_quirks():
    assert {lang_of(p) for p in ("a.js", "a.mjs", "a.cjs", "a.jsx", "a.ts", "a.mts", "a.cts", "a.tsx")} == {"js"}
    assert {lang_of(p) for p in ("a.sh", "a.bash", "a.ps1")} == {"sh"}
    assert lang_of("src/main/java/a/B.java") == "java"
    assert lang_of("src/Json/JsonConvert.cs") == "csharp"
    assert lang_of("src/main/kotlin/a/B.kt") == "kotlin"
    assert lang_of("src/Illuminate/Support/Str.php") == "php"
    assert pick("go").package_scope and pick("go").member_sep == r"\."
    assert pick("rust").member_sep == r"(?:\.|::)" and not pick("rust").package_scope
    assert pick("js").fn_words == {"js": "function ", "ts": "function "}
    py = pick("python")
    assert py.dotted and py.byte_edges is not None and py.edges is None
    assert py.module_name("src/pkg/a.py") == "pkg.a"
    assert [e.name for e in (py.extractor, *py.extractors)] == ["python", "cli", "click", "routes"]
    assert BUILD_FILES["python"] == py.build_files
    assert py.side_files == ("pyproject.toml",)
    assert "sh" in NO_BUILD_FILES
    sh = pick("sh")
    assert sh.calls("  helper arg; other\n") >= {"helper", "other"}
    assert sh.paren_decl and sh.fn_words["powershell"] == "function "
    assert is_manifest("go.mod") and is_infra("go.sum")
    assert is_manifest("web/package.json") and is_infra("web/tsconfig.json")
    assert is_manifest("Cargo.toml") and is_infra("Cargo.lock")
    names = BUILD_FILES["php"]
    for n in ("composer.lock", "phpunit.xml.dist"):
        assert n in names and is_infra(n) and is_infra(f"pkg/{n}"), n
    assert {e.name for e in EXTRACTORS} >= {"java", "csharp", "kotlin", "php"}
    for path in ("tests/test_a.py", "a_test.py"):
        assert is_test(path) and is_code(path)
