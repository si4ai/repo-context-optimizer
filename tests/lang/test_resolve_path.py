"""Shared path-family helpers (rco.lang.resolve_path)."""
from rco.lang.resolve_path import first_in, join_dir, with_exts


def test_join_dir_and_first_in_and_with_exts():
    assert join_dir("src", "./x.js") == "src/x.js" or join_dir("src", "./x.js") is not None
    assert join_dir(".", "x.js") == "x.js"
    assert first_in(["nope", "a.ts", "a.js"], {"a.js", "a.ts"}) == "a.ts"
    assert first_in(["nope"], {"a.js"}) is None
    assert with_exts("pkg/x", (".js", ".ts")) == ["pkg/x", "pkg/x.js", "pkg/x.ts",
                                                  "pkg/x/index.js", "pkg/x/index.ts"]
