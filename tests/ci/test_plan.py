"""rco merge-check --order (MP): simple merge planning from Tree and Forest data, no LLM."""
import json
import subprocess

import pytest

from rco import cli
from rco.ci import plan
from rco.core import fixture, gitread
from rco.core.output import Exit, UsageError

BASE = {
    "pyproject.toml": '[project]\nname = "x"\n',
    "core/__init__.py": "",
    "core/io.py": "def load(path: str) -> str:\n    return path\n\n\nLIMIT = 3\n",
    "app/__init__.py": "",
    "app/main.py": "from core.io import load\n\n\ndef main() -> str:\n    return load('a')\n",
    "app/extra.py": "from core import io\n\n\ndef side() -> int:\n    return 1\n",
    "tools/__init__.py": "",
    "tools/fmt.py": "def fmt(s: str) -> str:\n    return s\n",
    "tests/test_io.py": "from core.io import load\n\n\ndef test_load():\n    assert load('x') == 'x'\n",
    "tests/test_main.py": "from app.main import main\n\n\ndef test_main():\n    assert main() == 'a'\n",
    "tests/test_fmt.py": "from tools.fmt import fmt\n\n\ndef test_fmt():\n    assert fmt('') == ''\n",
}


def _setup(tmp_path):
    """sig changes load(); uses adds a call to load(); dep edits a module importing core;
    lone touches tools only."""
    repo, base = fixture.make_repo(tmp_path / "r", BASE)
    fixture.git(repo, "switch", "-q", "-c", "sig")
    fixture.commit(repo, {"core/io.py": BASE["core/io.py"].replace("path: str", "path: str, mode: str = 'r'")})
    fixture.git(repo, "switch", "-q", "-c", "uses", base)
    fixture.commit(repo, {"app/main.py": BASE["app/main.py"] + "\n\ndef again() -> str:\n    return load('b')\n"})
    fixture.git(repo, "switch", "-q", "-c", "dep", base)
    fixture.commit(repo, {"app/extra.py": BASE["app/extra.py"].replace("return 1", "return 2")})
    fixture.git(repo, "switch", "-q", "-c", "lone", base)
    fixture.commit(repo, {"tools/fmt.py": BASE["tools/fmt.py"].replace("return s", "return s.strip()")})
    fixture.git(repo, "switch", "-q", "main")
    return repo, base


def _pair(p, first, then):
    return next(x for x in p.pairs if x.first == first and x.then == then)


def test_plan_finds_uses_module_deps_tests_and_order(tmp_path):
    repo, base = _setup(tmp_path)
    p = plan.plan(repo, ["sig", "uses", "dep", "lone"])
    assert p.base == base
    sig = next(s for s in p.sides if s.branch == "sig")
    assert sig.modules == ("core",) and [c.op for c in sig.changes] == ["changed"]
    u = _pair(p, "sig", "uses")
    assert u.uses == (("load", "app/main.py:5"), ("load", "app/main.py:9")) and u.module_deps == () and u.overlap == ()
    assert u.tests == ("tests/test_main.py",)
    d = _pair(p, "sig", "dep")
    assert d.uses == () and d.module_deps == (("app", "core"),)
    assert _pair(p, "uses", "sig").clean        # sig does not use what uses changed
    assert _pair(p, "uses", "dep").clean        # same module, but no Tree change in uses
    for other in ("sig", "uses", "dep"):
        assert _pair(p, other, "lone").clean and _pair(p, "lone", other).clean
        assert _pair(p, other, "lone").tests == ()
    assert p.order == (("lone", "sig"), ("dep", "uses"))
    assert p.exit_code() is Exit.FINDINGS
    md = p.to_markdown()
    assert "## Cannot prove" in md and "`load` at `app/main.py:9`" in md


def test_plan_clean_pair_and_overlap(tmp_path):
    repo, _ = _setup(tmp_path)
    clean = plan.plan(repo, ["lone", "uses"])
    assert all(x.clean for x in clean.pairs) and clean.exit_code() is Exit.OK
    assert clean.order == (("lone", "uses"),)
    fixture.git(repo, "switch", "-q", "-c", "both", "uses")
    fixture.commit(repo, {"core/io.py": BASE["core/io.py"] + "\n\nOTHER = 1\n"})
    p = plan.plan(repo, ["sig", "both"])
    assert _pair(p, "sig", "both").overlap == ("core/io.py",)


def test_plan_cycle_shares_a_layer(tmp_path):
    repo, base = _setup(tmp_path)
    fixture.git(repo, "switch", "-q", "-c", "back", "uses")
    fixture.commit(repo, {"core/io.py": BASE["core/io.py"].replace("LIMIT = 3", "LIMIT: int = 3")
                          + "\n\nfrom app.main import again\n"})
    fixture.git(repo, "switch", "-q", "-c", "fwd", "sig")
    fixture.commit(repo, {"app/main.py": BASE["app/main.py"].replace("def main() -> str", "def main(x: int = 0) -> str")
                          + "\n\nfrom core.io import LIMIT\n"})
    p = plan.plan(repo, ["back", "fwd"], base=base)
    assert len(p.order) == 1 and p.notes and "cycle" in p.notes[0]


def test_plan_is_deterministic_and_cli(tmp_path, capsysbinary):
    repo, _ = _setup(tmp_path)
    a = json.dumps(plan.plan(repo, ["sig", "uses", "dep"]).to_obj(), sort_keys=True)
    b = json.dumps(plan.plan(repo, ["sig", "uses", "dep"]).to_obj(), sort_keys=True)
    assert a == b
    rc = cli.main(["merge-check", "--order", "sig", "uses", "--repo", str(repo), "--format", "json"])
    obj = json.loads(capsysbinary.readouterr().out)
    assert rc == Exit.FINDINGS and obj["schema"] == "rco.merge-check.order/1" and obj["limits"]
    with pytest.raises(UsageError):
        plan.plan(repo, ["sig"])
    with pytest.raises(UsageError):
        plan.plan(repo, ["sig", "sig"])


def test_plan_ignores_added_only_contracts_and_lists_unseen_files(tmp_path):
    repo, base = _setup(tmp_path)
    fixture.git(repo, "switch", "-q", "-c", "grow", base)
    fixture.commit(repo, {"core/io.py": BASE["core/io.py"] + "\n\ndef save(path: str) -> None:\n    pass\n",
                          "core/schema.json": "{}\n"})
    p = plan.plan(repo, ["grow", "dep", "uses"])
    grow = next(s for s in p.sides if s.branch == "grow")
    assert grow.modules == ("core",) and grow.breaking == () and grow.unseen == ("core/schema.json",)
    assert _pair(p, "grow", "dep").clean and _pair(p, "grow", "uses").clean
    assert "`core/schema.json`" in p.to_markdown()

def test_plan_added_only_symbol_is_not_a_use(tmp_path):
    """A symbol A only added is not a use, even if B also adds and calls it (M11)."""
    repo, base = _setup(tmp_path)
    fixture.git(repo, "switch", "-q", "-c", "grow", base)
    fixture.commit(repo, {
        "core/io.py": BASE["core/io.py"].replace(
            "path: str", "path: str, mode: str = 'r'"
        ) + "\n\ndef save(path: str) -> None:\n    pass\n",
    })
    fixture.git(repo, "switch", "-q", "-c", "also", base)
    fixture.commit(repo, {
        "core/io.py": BASE["core/io.py"] + "\n\ndef save(path: str) -> None:\n    pass\n",
        "app/main.py": BASE["app/main.py"] + "\n\nfrom core.io import save\n\n\ndef persist() -> None:\n    save('a')\n",
    })
    p = plan.plan(repo, ["grow", "also"])
    pair = _pair(p, "grow", "also")
    assert pair.overlap == ("core/io.py",)
    assert {q for q, _ in pair.uses} == {"load"}
    assert not any(q == "save" for q, _ in pair.uses)


def test_plan_stacked_branch_orders_after_its_base(tmp_path):
    """A branch that has all of another's commits is stacked and merges after it (M12)."""
    repo, _ = _setup(tmp_path)
    fixture.git(repo, "switch", "-q", "-c", "stacked", "lone")
    fixture.commit(repo, {"tools/fmt.py": BASE["tools/fmt.py"] + "\n\nEXTRA = 1\n"})
    p = plan.plan(repo, ["lone", "stacked"])
    pair = _pair(p, "lone", "stacked")
    assert pair.contains and pair.depends
    assert not _pair(p, "stacked", "lone").contains
    assert p.order == (("lone",), ("stacked",))

def test_plan_compares_each_pair_against_its_own_merge_base(tmp_path):
    """An older branch must not inflate overlap between two recent ones."""
    repo, old = fixture.make_repo(tmp_path / "r", {
        "shared.py": "X = 1\n",
        "a.py": "A = 1\n",
        "b.py": "B = 1\n",
    })
    # main moves on; many files change after `old`
    fixture.commit(repo, {"shared.py": "X = 2\n", "extra.py": "E = 1\n", "more.py": "M = 1\n"})
    main = fixture.git(repo, "rev-parse", "HEAD")
    fixture.git(repo, "switch", "-q", "-c", "ancient", old)
    fixture.commit(repo, {"a.py": "A = 9\n"})
    fixture.git(repo, "switch", "-q", "-c", "left", main)
    fixture.commit(repo, {"shared.py": "X = 3\n", "left.py": "L = 1\n"})
    fixture.git(repo, "switch", "-q", "-c", "right", main)
    fixture.commit(repo, {"shared.py": "X = 4\n", "right.py": "R = 1\n"})
    p = plan.plan(repo, ["ancient", "left", "right"])
    pair = _pair(p, "left", "right")
    assert pair.overlap == ("shared.py",)
    assert pair.base == main
    # the common base of all three is `old`; that must not be this pair's base
    assert pair.base != p.base
    assert p.base == old



def test_plan_takes_each_branch_from_its_merge_base_with_onto(tmp_path):
    """Card 1406: target commits between two cut points must not leak into a
    branch's changes and make a false cycle; git merge-tree agrees per pair."""
    repo, old = fixture.make_repo(tmp_path / "r", {
        "core/__init__.py": "",
        "core/io.py": "def load(path: str) -> str:\n    return path\n",
        "app/__init__.py": "",
        "app/main.py": "from core.io import load\n\n\ndef main() -> str:\n    return load('a')\n",
        "tools/__init__.py": "",
        "tools/fmt.py": "def fmt(s: str) -> str:\n    return s\n",
        "docs/a.md": "a\n",
    })
    # the target moves on after `old`: it changes a contract app uses
    fixture.commit(repo, {"core/io.py": "def load(path: str, mode: str = 'r') -> str:\n    return path\n"})
    mid = fixture.git(repo, "rev-parse", "HEAD")
    fixture.git(repo, "switch", "-q", "-c", "early", old)
    fixture.commit(repo, {"app/main.py": "from core.io import load\n\n\ndef main() -> str:\n    return load('b')\n"})
    fixture.git(repo, "switch", "-q", "-c", "late", mid)
    fixture.commit(repo, {"docs/a.md": "b\n"})
    fixture.git(repo, "switch", "-q", "-c", "later", mid)
    fixture.commit(repo, {"tools/fmt.py": "def fmt(s: str) -> str:\n    return s.strip()\n"})
    fixture.git(repo, "switch", "-q", "main")
    names = ["early", "late", "later"]
    p = plan.plan(repo, names, onto="main")
    late = next(s for s in p.sides if s.branch == "late")
    assert late.changed == ("docs/a.md",) and late.changes == ()
    assert p.notes == () and p.exit_code() is Exit.OK
    assert all(x.clean for x in p.pairs)
    assert p.order == (tuple(names),)
    for a in names:
        for b in names:
            if a < b:
                fixture.git(repo, "merge-tree", "--write-tree", a, b)  # raises on a conflict
    # a real text conflict is the pair verdict, and every pair agrees with git merge-tree
    fixture.git(repo, "switch", "-q", "-c", "clash", mid)
    fixture.commit(repo, {"tools/fmt.py": "def fmt(s: str) -> str:\n    return s.upper()\n"})
    fixture.git(repo, "switch", "-q", "-c", "apart", mid)
    fixture.commit(repo, {"core/io.py": "def load(path: str, mode: str = 'r') -> str:\n"
                                        "    return path\n\n\nEXTRA = 1\n"})
    fixture.git(repo, "switch", "-q", "main")
    p = plan.plan(repo, ["early", "later", "clash", "apart"], onto="main")
    c = _pair(p, "later", "clash")
    assert c.conflicts == ("tools/fmt.py",) and not c.clean and p.exit_code() is Exit.FINDINGS
    for x in p.pairs:
        git_ok = subprocess.run(["git", "-C", str(repo), "merge-tree", "--write-tree",
                                 x.first, x.then], capture_output=True).returncode == 0
        assert git_ok == (x.conflicts == ()), (x.first, x.then)
    assert "text conflicts (git merge-tree):" in p.to_markdown()


DOCKER_BASE = {
    "app/__init__.py": "",
    "app/main.py": "def main() -> str:\n    return 'a'\n",
    "tests/test_main.py": "from app.main import main\n\n\ndef test_main():\n    assert main() == 'a'\n",
    "Dockerfile": "FROM python:3.12-slim\nCOPY app /app\n",
    "tests/fixtures/Dockerfile": "FROM scratch\n",
}
CI_DOCKER = ".github/workflows/ci.yml"


def _docker_plan(tmp_path, files):
    """A branch that edits the Dockerfile and the fixture Dockerfile, planned against the repo at BASE."""
    repo, base = fixture.make_repo(tmp_path / "r", {**DOCKER_BASE, **files})
    fixture.git(repo, "switch", "-q", "-c", "img")
    fixture.commit(repo, {"Dockerfile": "FROM python:3.13-slim\nCOPY app /app\n",
                          "tests/fixtures/Dockerfile": "FROM busybox\n"})
    fixture.git(repo, "switch", "-q", "-c", "other", base)
    fixture.commit(repo, {"app/main.py": DOCKER_BASE["app/main.py"].replace("'a'", "'b'")})
    fixture.git(repo, "switch", "-q", "main")
    p = plan.plan(repo, ["img", "other"])
    return next(s for s in p.sides if s.branch == "img")


def test_plan_reads_the_ci_text_so_a_dockerfile_change_is_infra_when_ci_names_docker(tmp_path):
    """The plan path applies rco tests' ci_infra rule: the CI config names docker, so the
    Dockerfile change is a file whose readers are unknown. Dropping the CI text from
    plan's select call leaves unseen empty (card 1436)."""
    side = _docker_plan(tmp_path, {CI_DOCKER: "jobs:\n  t:\n    steps:\n      - run: docker build . && pytest\n"})
    assert side.unseen == ("Dockerfile",)  # the fixture Dockerfile stays test data


def test_plan_deploy_only_dockerfile_is_not_infra(tmp_path):
    side = _docker_plan(tmp_path, {CI_DOCKER: "jobs:\n  t:\n    steps:\n      - run: pytest -q\n"})
    assert side.unseen == ()


def test_plan_reads_the_head_tests_so_a_test_that_uses_containers_counts(tmp_path):
    side = _docker_plan(tmp_path, {
        CI_DOCKER: "jobs:\n  t:\n    steps:\n      - run: pytest -q\n",
        "tests/test_main.py": DOCKER_BASE["tests/test_main.py"] + "\nimport testcontainers\n"})
    assert side.unseen == ("Dockerfile",)


def test_order_merges_the_most_conflicted_branch_last_and_names_the_rebase(tmp_path):
    """Card 1541 (transformers S6-tf shape): a conflicts with b and d; c is clean. In one step
    the order is c, b, d, a, so only a needs a rebase, and the report says so."""
    def u(a: int, b: int) -> str:
        return f"A = {a}\n" + "".join(f"P{i} = 0\n" for i in range(6)) + f"B = {b}\n"
    repo, base = fixture.make_repo(tmp_path / "r", {"u.py": u(1, 1), "v.py": "X = 1\n"})
    for name, files in (("pr-a", {"u.py": u(2, 2)}), ("pr-b", {"u.py": u(3, 1)}),
                        ("pr-c", {"v.py": "X = 2\n"}), ("pr-d", {"u.py": u(1, 4)})):
        fixture.git(repo, "switch", "-q", "-c", name, base)
        fixture.commit(repo, files)
    fixture.git(repo, "switch", "-q", "main")
    p = plan.plan(repo, ["pr-a", "pr-b", "pr-c", "pr-d"], onto="main")
    assert p.order == (("pr-c", "pr-b", "pr-d", "pr-a"),)
    assert p.rebase == ("pr-a",) and p.to_obj()["needs_rebase"] == ["pr-a"]
    assert "need a rebase after the branches before them merge: `pr-a`" in p.to_markdown()


def test_plan_reads_each_blob_and_tree_once(tmp_path, monkeypatch):
    """Nothing is read twice in a run: every blob goes to git cat-file once and every
    commit's tree is listed once, however many branches and pairs ask for it."""
    repo, _ = _setup(tmp_path)
    blobs, trees = [], []
    real_blobs, real_tree = gitread._read_blobs, gitread._ls_tree

    def read_blobs(r, want):
        blobs.extend(want)
        return real_blobs(r, want)

    def ls_tree(r, sha):
        trees.append(sha)
        return real_tree(r, sha)

    monkeypatch.setattr(gitread, "_read_blobs", read_blobs)
    monkeypatch.setattr(gitread, "_ls_tree", ls_tree)
    plan.plan(repo, ["sig", "uses", "dep", "lone"])
    assert blobs and trees
    assert len(blobs) == len(set(blobs)), "a blob was read twice"
    assert len(trees) == len(set(trees)), "a tree was listed twice"


def test_order_report_cuts_each_long_list_unless_detail(tmp_path, capsysbinary):
    """Card 1565: a many-test pair kept merge-check --order unreadable (387 KB on a 4-branch plan)."""
    import dataclasses
    repo, _ = _setup(tmp_path)
    p = plan.plan(repo, ["sig", "uses", "dep", "lone"])
    many = tuple(f"tests/test_{i:03d}.py" for i in range(25))
    pairs = tuple(dataclasses.replace(q, tests=many) if (q.first, q.then) == ("sig", "uses") else q
                  for q in p.pairs)
    full = dataclasses.replace(p, pairs=pairs)
    short = dataclasses.replace(full, detail=False)
    md = short.to_markdown()
    assert md.index("## Merge order") < md.index("## Summary") < md.index("## sig ")
    assert "`tests/test_009.py`" in md and "`tests/test_010.py`" not in md
    assert "- ... and 15 more (--detail lists all)" in md and "pass --detail for all" in md
    assert "`tests/test_024.py`" in full.to_markdown() and "pass --detail" not in full.to_markdown()
    assert short.order == full.order and short.exit_code() == full.exit_code()
    obj = short.to_obj()
    cut = next(q for q in obj["pairs"] if (q["first"], q["then"]) == ("sig", "uses"))
    assert len(cut["tests"]) == 10 and cut["cut_from"] == {"tests": 25}
    assert all("cut_from" not in q for q in full.to_obj()["pairs"])
    assert "conflicts" in cut and cut["uses"]
    rc = cli.main(["merge-check", "--order", "sig", "uses", "--repo", str(repo), "--detail",
                   "--format", "json"])
    assert rc == Exit.FINDINGS and json.loads(capsysbinary.readouterr().out)["schema"]
