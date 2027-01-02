"""sql write detection: statement shapes, comments, literals and protected columns."""
from __future__ import annotations

from rco.conform.sql_writes import blank_comments, split_stores, sql_writes


def _lines(text: str, stores: tuple[str, ...]) -> list[int]:
    return [text.count("\n", 0, off) + 1 for off in sql_writes(text, stores)]


def test_write_shapes():
    text = "\n".join([
        "INSERT INTO jobs (id) VALUES (1);",
        "INSERT jobs VALUES (2);",
        "REPLACE LOW_PRIORITY INTO jobs VALUES (3);",
        "UPDATE LOW_PRIORITY jobs SET state = 'x';",
        "UPDATE other o JOIN jobs j ON j.id = o.id SET j.state = 'x';",
        "DELETE j FROM other o JOIN jobs j ON j.id = o.id;",
        "DELETE FROM jobs USING jobs WHERE id = 1;",
        "SELECT * FROM jobs;",
        "UPDATE other SET jobs = 1;",
    ])
    assert _lines(text, ("jobs",)) == [1, 2, 3, 4, 5, 6, 7]


def test_comments_and_literals_do_not_count():
    text = "-- UPDATE jobs SET a = 1\n# DELETE FROM jobs\n/* INSERT INTO jobs */\nSELECT 'UPDATE jobs SET a = 1; DELETE FROM jobs';\n"
    assert sql_writes(text, ("jobs",)) == []
    assert "UPDATE" not in blank_comments("-- UPDATE jobs\n")
    kept = blank_comments("SELECT '-- not a comment' FROM t -- tail\n")
    assert "'-- not a comment'" in kept and "tail" not in kept


def test_protected_columns_narrow_updates_only():
    stores = ("jobs.state", "jobs.owner")
    assert split_stores(stores) == {"jobs": frozenset({"state", "owner"})}
    assert sql_writes("UPDATE jobs SET note = 'x';", stores) == []
    assert sql_writes("UPDATE jobs SET owner = 1;", stores) != []
    assert sql_writes("DELETE FROM jobs;", stores) != []
    assert split_stores(("jobs.state", "jobs")) == {"jobs": None}
