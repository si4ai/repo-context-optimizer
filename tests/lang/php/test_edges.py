"""PHP import edges (rco.lang.php.edges), card 1365."""
import json

from rco.core import imports
from rco.core.edges import file_edges, repo_facts

COMPOSER = json.dumps({"autoload": {"psr-4": {"App\\": "app/", "Lib\\Sub\\": ["a/", "b/"]}},
                       "autoload-dev": {"psr-4": {"Tests\\": "tests/"}}})


def _edges(files: dict[str, str]):
    srcs = {p: t.encode() for p, t in files.items()}
    facts = repo_facts(frozenset(files), srcs)
    return {p: file_edges(p, srcs[p], facts) for p in files if p.endswith(".php")}, facts


def test_use_maps_through_the_longest_psr4_prefix_and_group_and_alias_uses():
    g, facts = _edges({
        "composer.json": COMPOSER,
        "app/Models/User.php": "<?php\nnamespace App\\Models;\nuse App\\Support\\{Str, Arr as A};\n"
                               "use Lib\\Sub\\Thing;\nclass User { function f() { return Str::x() . A::y(); } }\n",
        "app/Support/Str.php": "<?php\nnamespace App\\Support;\nclass Str {}\n",
        "app/Support/Arr.php": "<?php\nnamespace App\\Support;\nclass Arr {}\n",
        "app/Support/Unused.php": "<?php\nnamespace App\\Support;\nclass Unused {}\n",
        "b/Thing.php": "<?php\nnamespace Lib\\Sub;\nclass Thing {}\n",
    })
    assert g["app/Models/User.php"] == ("app/Support/Arr.php", "app/Support/Str.php", "b/Thing.php")
    assert ("App\\", "app") in facts.php_psr4 and ("Tests\\", "tests") in facts.php_psr4


def test_a_subpackage_composer_json_is_relative_to_its_own_folder():
    g, facts = _edges({
        "src/Illuminate/Bus/composer.json": json.dumps({"autoload": {"psr-4": {"Illuminate\\Bus\\": ""}}}),
        "src/Illuminate/Bus/Batch.php": "<?php\nnamespace Illuminate\\Bus;\nclass Batch {}\n",
        "src/Illuminate/Queue/Job.php": "<?php\nnamespace Illuminate\\Queue;\nuse Illuminate\\Bus\\Batch;\nclass Job {}\n",
    })
    assert ("Illuminate\\Bus\\", "src/Illuminate/Bus") in facts.php_psr4
    assert g["src/Illuminate/Queue/Job.php"] == ("src/Illuminate/Bus/Batch.php",)


def test_same_namespace_and_fully_qualified_names_need_no_use_and_comments_do_not_count():
    g, _ = _edges({
        "composer.json": COMPOSER,
        "app/Models/Local.php": "<?php\nnamespace App\\Models;\nclass Local {}\n",
        "app/Models/Far.php": "<?php\nnamespace App\\Far;\nclass Far {}\n",
        "app/Models/Main.php": "<?php\nnamespace App\\Models;\nclass Main { Local $l; \\App\\Far\\Far $f; }\n",
        "app/Models/Quiet.php": "<?php\nnamespace App\\Models;\n// Local\n/* \\App\\Far\\Far */\nclass Quiet { }\n",
    })
    assert g["app/Models/Main.php"] == ("app/Models/Local.php", "app/Far/Far.php") or \
        g["app/Models/Main.php"] == ("app/Models/Far.php", "app/Models/Local.php")
    assert g["app/Models/Quiet.php"] == ()


def test_a_class_no_prefix_finds_is_found_by_its_declaration_and_require_paths_are_literal():
    g, _ = _edges({
        "db/Legacy.php": "<?php\nnamespace Old;\nclass Legacy {}\n",
        "app/Use.php": "<?php\nnamespace Mine;\nuse Old\\Legacy;\nrequire __DIR__ . '/boot.php';\n"
                       "include $dynamic;\nclass Use1 {}\n",
        "app/boot.php": "<?php\n",
    })
    assert g["app/Use.php"] == ("app/boot.php", "db/Legacy.php")


def test_file_graph_includes_php_and_ignores_it_when_absent():
    files = {"composer.json": COMPOSER.encode(), "app/A.php": b"<?php\nnamespace App;\nclass A {}\n",
             "app/B.php": b"<?php\nnamespace App\\Sub;\nuse App\\A;\nclass B {}\n"}
    assert imports.file_graph(sorted(files), files)["app/B.php"] == ("app/A.php",)


def test_use_function_finds_a_function_at_any_indent_in_a_braced_namespace():
    """A function_exists guard at indent 8 is still a `use function` target (D2, W1)."""
    g, _ = _edges({
        "composer.json": COMPOSER,
        "app/Lib.php": "<?php\nnamespace App {\n    if (!function_exists('deep')) {\n"
                       "        function deep() {}\n    }\n    class C { function meth() {} }\n}\n",
        "app/U.php": "<?php\nnamespace App;\nuse function App\\deep;\nclass U { function f() { deep(); } }\n",
    })
    assert g["app/U.php"] == ("app/Lib.php",)
    g2, _ = _edges({
        "composer.json": COMPOSER,
        "app/Lib.php": "<?php\nnamespace App;\nclass C { function meth() {} }\n",
        "app/U.php": "<?php\nnamespace App;\nuse function App\\meth;\nclass U {}\n",
    })
    assert g2["app/U.php"] == ()


def test_the_longest_psr4_prefix_wins_when_two_prefixes_match():
    """Two prefixes can map the same name; the longer one wins (W1)."""
    g, facts = _edges({
        "composer.json": json.dumps({"autoload": {"psr-4": {"App\\": "src/", "App\\Svc\\": "lib/svc/"}}}),
        "src/Svc/Foo.php": "<?php\nnamespace App\\Svc;\nclass Foo {}\n",
        "lib/svc/Foo.php": "<?php\nnamespace App\\Svc;\nclass Foo {}\n",
        "app/Use.php": "<?php\nnamespace App;\nuse App\\Svc\\Foo;\nclass Use1 {}\n",
    })
    assert ("App\\Svc\\", "lib/svc") in facts.php_psr4
    assert g["app/Use.php"] == ("lib/svc/Foo.php",)
