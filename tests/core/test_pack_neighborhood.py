"""Card 1342: with --for the Forest is the owners plus their one-hop modules."""
from rco.core import fixture
from rco.core.pack import pack

N = 400


def _repo(tmp_path):
    files = {
        "focus/__init__.py": "",
        "focus/f.py": "from m001.a import a001\nfrom m002.a import a002\n\n\n"
                      "def f() -> int:\n    return a001() + a002()\n",
    }
    for i in range(N):
        files[f"m{i:03d}/__init__.py"] = ""
        files[f"m{i:03d}/a.py"] = "".join(
            f"def a{i:03d}{'' if j == 0 else f'_{j}'}() -> int:\n    return {i}\n\n" for j in range(8))
    files["m003/use.py"] = "from focus.f import f\n\n\ndef g() -> int:\n    return f()\n"
    return fixture.make_repo(tmp_path / "big", files)


def test_for_keeps_imports_and_only_the_neighborhood_forest(tmp_path):
    repo, sha = _repo(tmp_path)
    p = pack(repo, sha, ["focus/f.py"], fit_to_imports=False)
    assert {e.id for e in p.forest} == {"focus", "m001", "m002", "m003"}
    assert {n.path for t in p.trees for n in t.nodes} == {"m001/a.py", "m002/a.py"}
    assert p.used > 0
    # the default (fit_to_imports) keeps the same neighborhood
    assert {e.id for e in pack(repo, sha, ["focus/f.py"]).forest} <= {"focus", "m001", "m002", "m003"}


def test_without_for_keeps_the_full_forest(tmp_path):
    repo, sha = _repo(tmp_path)
    p = pack(repo, sha, None)
    assert {f"m{i:03d}" for i in range(N)} <= {e.id for e in p.forest}
