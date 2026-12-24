"""`rco map --for` is compact Markdown by default, stays scoped to what the
--for files use, and `--format json` still gives the same map as JSON."""
import json

from rco import cli
from rco.core import fixture
from rco.core.output import Exit


def _fns(prefix: str, n: int) -> str:
    return "\n".join(f"def {prefix}{i}(x: int) -> int:\n    return x + {i}\n" for i in range(n))


def _repo(tmp_path):
    files = {
        "app/__init__.py": "",
        "app/user.py": "from lib.big import f0\nfrom lib.util import helper\n\n\n"
                       "def use() -> int:\n    return f0(1) + helper(2)\n",
        "lib/__init__.py": "",
        "lib/big.py": _fns("f", 400),
        "lib/util.py": "def helper(x: int) -> int:\n    return x\n",
        "users/__init__.py": "",
    }
    for i in range(30):  # modules that use lib but that app/user.py never imports
        files[f"users/u{i}.py"] = f"from lib.big import f{i}\n\n\ndef u{i}() -> int:\n    return f{i}(1)\n"
    return fixture.make_repo(tmp_path / "bloat", files)


def _run(capsys, repo, *args):
    assert cli.main(["map", "--repo", str(repo), *args]) == Exit.OK
    return capsys.readouterr().out


def test_for_defaults_to_markdown_and_format_overrides_either_way(tmp_path, capsys):
    repo, _ = _repo(tmp_path)
    md = _run(capsys, repo, "--for", "app/user.py")
    assert md.startswith("# rco map")
    assert md == _run(capsys, repo, "--for", "app/user.py", "--format", "markdown")
    assert md == _run(capsys, repo, "--for", "app/user.py", "--format", "md")
    js = _run(capsys, repo, "--for", "app/user.py", "--format", "json")
    assert json.loads(js)["schema"] == "rco.agentmap/2"
    # the whole-repo map and the lookups are sliced by field: JSON by default
    assert json.loads(_run(capsys, repo))["schema"] == "rco.agentmap/2"
    assert isinstance(json.loads(_run(capsys, repo, "--for", "app/user.py", "--get", "f0")), list)
    assert _run(capsys, repo, "--format", "md").startswith("# rco map")


def test_for_outlines_named_symbols_and_near_modules_in_both_formats(tmp_path, capsys):
    repo, _ = _repo(tmp_path)
    raw = _run(capsys, repo, "--for", "app/user.py", "--format", "json")
    js = json.loads(raw)
    md = _run(capsys, repo, "--for", "app/user.py")
    names = {c["name"] for t in js["trees"] for n in t["nodes"] for c in n.get("children", [])}
    assert {"f0", "helper"} <= names
    assert not {f"f{i}" for i in range(1, 400)} & names
    assert "def f399" not in md and "def f0" in md
    # users/* use lib but are not imported by app/user.py: not in the --for Forest
    assert {e["id"] for e in js["forest"]} <= {"app", "lib"}
    assert "users/u" not in md
    # both formats stay far below the full outline of lib/big.py
    big = (tmp_path / "bloat" / "lib" / "big.py").stat().st_size
    assert len(raw.encode()) < big // 2
    assert len(md.encode()) < len(raw.encode())
