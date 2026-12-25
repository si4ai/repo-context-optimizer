"""SQL as a registry language: membership, edges, test selection, and touch without a second index."""
from pathlib import Path

from rco.ci.affected import affected, is_test
from rco.core import fixture
from rco.core.edges import file_edges, repo_facts
from rco.extract import EXTRACTORS
from rco.registry import LANGUAGES, lang_of, pick


def _edges(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_edges(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_sql_is_a_registry_language_with_one_extractor():
    names = [lang.name for lang in LANGUAGES]
    assert "sql" in names
    assert lang_of("db/schema.sql") == "sql"
    assert [e.name for e in EXTRACTORS].count("sql") == 1
    spec = pick("sql")
    assert spec.edges is not None
    assert is_test("tests/users_test.sql")
    assert is_test("test_orders.sql")
    assert is_test("tests/schema.sql")
    assert not is_test("db/schema.sql")


def test_sql_edges_follow_includes_views_foreign_keys_and_migrations():
    files = {
        "db/schema.sql": (
            "CREATE TABLE users (id INT PRIMARY KEY);\n"
            "CREATE TABLE orders (id INT PRIMARY KEY, user_id INT REFERENCES users(id));\n"
        ),
        "db/views.sql": "CREATE VIEW user_orders AS SELECT * FROM users JOIN orders ON orders.user_id = users.id;\n",
        "db/load.sql": "\\i schema.sql\nSELECT * FROM users;\n",
        "migrations/002_add.sql": "ALTER TABLE users ADD COLUMN email TEXT;\n",
        "tests/users_test.sql": "SELECT plan(1);\nSELECT has_table('users');\n",
        "tests/test_orders.sql": "SELECT * FROM orders;\n",
    }
    assert "db/schema.sql" in _edges(files, "db/views.sql")
    assert "db/schema.sql" in _edges(files, "db/load.sql")
    assert "db/schema.sql" in _edges(files, "migrations/002_add.sql")
    assert "db/schema.sql" in _edges(files, "tests/users_test.sql")
    assert "db/schema.sql" in _edges(files, "tests/test_orders.sql")


def test_sql_schema_change_selects_sql_tests(tmp_path: Path):
    files = {
        "db/schema.sql": "CREATE TABLE users (id INT PRIMARY KEY, name TEXT);\n",
        "tests/users_test.sql": "SELECT has_table('users');\n",
        "tests/test_users.sql": "SELECT * FROM users;\n",
        "db/other.sql": "CREATE TABLE logs (id INT);\n",
    }
    repo, base = fixture.make_repo(tmp_path / "sqlsel", files)
    head = fixture.commit(repo, {"db/schema.sql": "CREATE TABLE users (id INT PRIMARY KEY, name TEXT, age INT);\n"})
    got = affected(repo, base, head)
    assert not got.run_all, got.reasons
    assert "tests/users_test.sql" in got.tests
    assert "tests/test_users.sql" in got.tests


def test_touch_sql_uses_the_registry_index_once(tmp_path: Path, monkeypatch):
    from rco.ci import touch
    from rco.core.reader import GitSource

    repo, _ = fixture.make_repo(tmp_path / "sqltouch", {"db/schema.sql": "CREATE TABLE users (id INT);\n"})
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    reads: list[str] = []
    orig = GitSource.read

    def counting(self, blobs):
        reads.extend(blobs)
        return orig(self, blobs)

    monkeypatch.setattr(GitSource, "read", counting)
    res = touch.touch(repo, ["users"])
    assert [(m.defn.file, m.defn.symbol) for m in res.matched] == [("db/schema.sql", "users")]
    assert len(reads) == len(set(reads)), reads
    reads.clear()
    touch.touch(repo, ["users"])
    assert reads == []
