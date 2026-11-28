"""JS/TS spec: test files, build files and manifests (rco.lang.js)."""
from rco.ci.affected import is_infra, is_test
from rco.core.edges import is_manifest
from rco.registry import lang_of, pick


def test_js_and_ts_files_are_one_language_with_jest_style_tests():
    assert {lang_of(p) for p in ("a.js", "a.mjs", "a.cjs", "a.jsx", "a.ts", "a.mts", "a.cts", "a.tsx")} == {"js"}
    assert is_test("web/a.test.ts") and is_test("web/a.spec.js") and is_test("web/__tests__/a.js")
    assert not is_test("web/test.js") and not is_test("web/a.ts")
    assert is_manifest("web/package.json") and is_infra("web/tsconfig.json")
    assert pick("js").fn_words == {"js": "function ", "ts": "function "}
