"""touch query parsing and lookup: path:Class::method, Ruby Class#method, SQL, COBOL, Terraform kinds."""
from __future__ import annotations

from pathlib import Path

from rco.ci import touch
from rco.ci.touch.symbols import _split_query
from rco.core import fixture


def _repo(tmp_path: Path, name: str, files: dict[str, str]) -> Path:
    repo, _ = fixture.make_repo(tmp_path / name, files)
    return repo


def _hits(repo: Path, q: str) -> list[tuple[str, str]]:
    res = touch.touch(repo, [q])
    return [(m.defn.file, m.defn.symbol) for m in res.matched]


def test_split_query_separates_path_before_member_separator():
    assert _split_query("src/foo.rs:MyStruct::my_method") == ("src/foo.rs", "MyStruct.my_method")
    assert _split_query("src/Foo.php:MyClass::bar") == ("src/Foo.php", "MyClass.bar")
    assert _split_query("MyStruct::my_method") == ("MyStruct", "my_method")
    assert _split_query("pkg/dup_a.py:shared_name") == ("pkg/dup_a.py", "shared_name")
    assert _split_query("Widget#spin") == (None, "Widget.spin")
    assert _split_query("a.rb:Widget#spin") == ("a.rb", "Widget.spin")
    assert _split_query(r"C:\src\foo.rs:MyStruct::my_method") == (r"C:\src\foo.rs", "MyStruct.my_method")
    assert _split_query("C:/src/foo.py:leaf") == ("C:/src/foo.py", "leaf")


def test_touch_path_qualified_double_colon_member(tmp_path: Path):
    rs = _repo(tmp_path, "rs", {
        "Cargo.toml": '[package]\nname = "shop"\nversion = "0.1.0"\n',
        "src/foo.rs": ("pub struct MyStruct;\n"
                       "impl MyStruct {\n    pub fn my_method(&self) -> bool { true }\n}\n"),
        "src/other.rs": ("pub struct MyStruct;\n"
                         "impl MyStruct {\n    pub fn my_method(&self) -> bool { false }\n}\n"),
    })
    assert _hits(rs, "src/foo.rs:MyStruct::my_method") == [("src/foo.rs", "MyStruct.my_method")]
    res = touch.touch(rs, ["MyStruct::my_method"])
    assert len(res.ambiguous) == 1 and len(res.ambiguous[0].candidates) == 2

    php = _repo(tmp_path, "php", {
        "src/Foo.php": "<?php\nclass MyClass { public function bar() { return 1; } }\n",
        "src/baz.php": "<?php\nclass MyClass { public function bar() { return 2; } }\n",
    })
    assert _hits(php, "src/Foo.php:MyClass::bar") == [("src/Foo.php", "MyClass.bar")]
    assert _hits(php, "MyClass::bar") == []
    assert len(touch.touch(php, ["MyClass::bar"]).ambiguous) == 1


def test_touch_ruby_hash_instance_method(tmp_path: Path):
    rb = _repo(tmp_path, "rb", {
        "lib/widget.rb": "class Widget\n  def spin\n    1\n  end\nend\n",
        "lib/other.rb": "class Widget\n  def spin\n    2\n  end\nend\n",
    })
    assert _hits(rb, "Widget#spin") == []
    assert len(touch.touch(rb, ["Widget#spin"]).ambiguous) == 1
    assert _hits(rb, "lib/widget.rb:Widget#spin") == [("lib/widget.rb", "Widget.spin")]
    assert _hits(rb, "Widget.spin") != [] or len(touch.touch(rb, ["Widget.spin"]).ambiguous) == 1


def test_touch_sql_schema_objects(tmp_path: Path):
    db = _repo(tmp_path, "sql", {
        "db/schema.sql": (
            "CREATE TABLE users (id INT, email TEXT);\n"
            "CREATE VIEW active_users AS SELECT id FROM users;\n"
            "CREATE PROCEDURE purge_users() BEGIN DELETE FROM users; END;\n"
        ),
        "app.py": "def users():\n    return 1\n",
    })
    assert _hits(db, "db/schema.sql:active_users") == [("db/schema.sql", "active_users")]
    assert _hits(db, "purge_users") == [("db/schema.sql", "purge_users")]
    assert _hits(db, "users.id") == [("db/schema.sql", "users.id")]
    res = touch.touch(db, ["users"])
    assert sorted(c.file for c in res.ambiguous[0].candidates) == ["app.py", "db/schema.sql"]


def test_touch_sql_read_once(tmp_path: Path, monkeypatch):
    from rco.core.reader import GitSource

    db = _repo(tmp_path, "sqlro", {"db/schema.sql": "CREATE TABLE users (id INT);\n"})
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    reads: list[str] = []
    orig = GitSource.read

    def counting(self, blobs):
        reads.extend(blobs)
        return orig(self, blobs)

    monkeypatch.setattr(GitSource, "read", counting)
    assert _hits(db, "users") == [("db/schema.sql", "users")]
    assert len(reads) == len(set(reads)), reads
    reads.clear()
    assert _hits(db, "users") == [("db/schema.sql", "users")]
    assert reads == []


def test_touch_cobol_bare_paragraph_and_item(tmp_path: Path):
    cob = _repo(tmp_path, "cob", {
        "PAY.cbl": (
            "       IDENTIFICATION DIVISION.\n"
            "       PROGRAM-ID. PAY.\n"
            "       DATA DIVISION.\n"
            "       WORKING-STORAGE SECTION.\n"
            "       01  WS-TOTAL PIC 9(4).\n"
            "       PROCEDURE DIVISION.\n"
            "       CALC-TOTAL.\n"
            "           DISPLAY WS-TOTAL.\n"
        ),
    })
    assert _hits(cob, "CALC-TOTAL") == [("PAY.cbl", "PAY.CALC-TOTAL")]
    assert _hits(cob, "PAY.cbl:CALC-TOTAL") == [("PAY.cbl", "PAY.CALC-TOTAL")]
    assert _hits(cob, "WS-TOTAL") == [("PAY.cbl", "PAY.WS-TOTAL")]
    assert _hits(cob, "PAY.CALC-TOTAL") == [("PAY.cbl", "PAY.CALC-TOTAL")]


def test_touch_terraform_variable_and_output_same_name(tmp_path: Path):
    tf = _repo(tmp_path, "tf", {
        "main.tf": (
            'variable "region" {\n  type = string\n}\n'
            'output "region" {\n  value = var.region\n}\n'
            'resource "aws_s3_bucket" "logs" {}\n'
        ),
    })
    bare = touch.touch(tf, ["region"])
    assert len(bare.ambiguous) == 1 and len(bare.ambiguous[0].candidates) == 2
    assert _hits(tf, "variable.region") == [("main.tf", "variable.region")]
    assert _hits(tf, "var.region") == [("main.tf", "var.region")]
    assert _hits(tf, "output.region") == [("main.tf", "output.region")]
    assert _hits(tf, "main.tf:output.region") == [("main.tf", "output.region")]
    assert _hits(tf, "aws_s3_bucket.logs") == [("main.tf", "aws_s3_bucket.logs")]
