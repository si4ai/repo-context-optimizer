"""The callers of a changed symbol are found in every registry language, not only Python and the first few
(rco.core.refs): a file that imports the definer and calls the symbol is listed with its line."""
import pytest

from rco.core import diff, fixture

CASES = {
    "java": ({"src/a/Util.java": "package a;\npublic class Util {\n  public static int twice(int x) { return x * 2; }\n}\n",
              "src/b/Use.java": "package b;\nimport a.Util;\nclass Use { int f() { return Util.twice(2); } }\n"},
             {"src/a/Util.java": "package a;\npublic class Util {\n  public static long twice(long x) { return x * 2; }\n}\n"},
             "src/b/Use.java:3"),
    "kotlin": ({"src/a/Util.kt": "package a\nfun twice(x: Int): Int = x * 2\n",
                "src/b/Use.kt": "package b\nimport a.twice\nfun f() = twice(2)\n"},
               {"src/a/Util.kt": "package a\nfun twice(x: Long): Long = x * 2\n"}, "src/b/Use.kt:3"),
    "csharp": ({"src/Util.cs": "namespace A { public static class Util { public static int Twice(int x) { return x * 2; } } }\n",
                "src/Use.cs": "using A;\nnamespace B { class Use { int F() { return Util.Twice(2); } } }\n"},
               {"src/Util.cs": "namespace A { public static class Util { public static long Twice(long x) { return x * 2; } } }\n"},
               "src/Use.cs:2"),
    "php": ({"src/Util.php": "<?php\nnamespace A;\nfunction twice(int $x): int { return $x * 2; }\n",
             "src/use.php": "<?php\nuse function A\\twice;\n$y = twice(2);\n"},
            {"src/Util.php": "<?php\nnamespace A;\nfunction twice(float $x): float { return $x * 2; }\n"}, "src/use.php:3"),
    "ruby": ({"lib/util.rb": "def twice(x)\n  x * 2\nend\n", "lib/use.rb": "require_relative 'util'\ny = twice(2)\n"},
             {"lib/util.rb": "def twice(x, y = 1)\n  x * 2\nend\n"}, "lib/use.rb:2"),
    "swift": ({"Package.swift": "// swift-tools-version:5.5\nimport PackageDescription\n"
                                'let package = Package(name: "App", targets: [.target(name: "App")])\n',
               "Sources/App/Util.swift": "public func twice(_ x: Int) -> Int { return x * 2 }\n",
               "Sources/App/Use.swift": "func f() -> Int { return twice(2) }\n"},
              {"Sources/App/Util.swift": "public func twice(_ x: Double) -> Double { return x * 2 }\n"},
              "Sources/App/Use.swift:1"),
    "c": ({"src/util.h": "int twice(int x);\n", "src/util.c": '#include "util.h"\nint twice(int x) { return x * 2; }\n',
           "src/use.c": '#include "util.h"\nint f(void) { return twice(2); }\n'},
          {"src/util.h": "long twice(long x);\n"}, "src/use.c:2"),
}


@pytest.mark.parametrize("lang", sorted(CASES))
def test_a_changed_symbol_lists_its_caller_in_another_file(tmp_path, lang):
    files, change, caller = CASES[lang]
    repo, a = fixture.make_repo(tmp_path / "r", files)
    b = fixture.commit(repo, change)
    callers = [c for ch in diff.diff(repo, a, b).changes for c in ch.callers]
    assert caller in callers
