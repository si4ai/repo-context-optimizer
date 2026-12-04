"""probe:python (rco.lang.python.envprobe, card 1422): the script runs in a real
interpreter here; the distributions are dist-info directories on PYTHONPATH."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from rco.lang.python import envprobe


def dist(site: Path, name: str, version: str, requires=(), editable: Path | None = None,
         plugin: bool = False, modules: tuple[str, ...] = ()) -> None:
    info = site / f"{name}-{version}.dist-info"
    info.mkdir(parents=True, exist_ok=True)
    meta = [f"Metadata-Version: 2.1", f"Name: {name}", f"Version: {version}"]
    meta += [f"Requires-Dist: {r}" for r in requires]
    (info / "METADATA").write_text("\n".join(meta) + "\n")
    if editable is not None:
        (info / "direct_url.json").write_text(json.dumps(
            {"url": editable.resolve().as_uri(), "dir_info": {"editable": True}}))
    if modules:
        (info / "top_level.txt").write_text("".join(m + "\n" for m in modules))
    if plugin:
        (info / "entry_points.txt").write_text(f"[pytest11]\n{name} = {name}\n")


@pytest.fixture
def world(tmp_path):
    top, venv = tmp_path / "repo", tmp_path / "venv"
    top.mkdir()
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    site = Path(subprocess.run([str(py), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
                               capture_output=True, text=True, check=True).stdout.strip())
    PY[top] = py
    return top, site


PY: dict[Path, Path] = {}


def run(top: Path, site: Path, extra_path: str = "") -> bytes:
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    if extra_path:
        env["PYTHONPATH"] = extra_path
    p = subprocess.run([str(PY[top]), "-c", envprobe.SCRIPT], cwd=top, env=env,
                       capture_output=True, check=True)
    return p.stdout


def test_an_unrelated_install_does_not_change_the_probe(world):
    top, site = world
    (top / "pyproject.toml").write_text('[project]\nname = "app"\ndependencies = ["requests>=2"]\n')
    dist(site, "requests", "2.32.0", ["urllib3<3"])
    dist(site, "urllib3", "2.2.0")
    before = run(top, site)
    dist(site, "rich", "13.0.0")  # pip install rich: nothing in the tree imports it
    assert run(top, site) == before
    (site / "urllib3-2.2.0.dist-info").rename(site / "urllib3-2.3.0.dist-info")
    meta = site / "urllib3-2.3.0.dist-info" / "METADATA"
    meta.write_text(meta.read_text().replace("2.2.0", "2.3.0"))
    assert run(top, site) != before  # a transitive dependency moved


@pytest.mark.parametrize("manifest", [
    ("requirements.txt", "-r requirements/base.txt\n", "requirements/base.txt", "requests\n"),
    ("setup.cfg", "[options]\ninstall_requires =\n    requests\n", None, None),
    ("pyproject.toml", '[dependency-groups]\ntest = ["requests"]\n', None, None),
])
def test_each_manifest_declares_roots(world, manifest):
    top, site = world
    name, text, inc, inc_text = manifest
    (top / name).write_text(text)
    if inc:
        (top / inc).parent.mkdir(parents=True, exist_ok=True)
        (top / inc).write_text(inc_text)
    dist(site, "requests", "2.32.0")
    out = run(top, site).decode().replace("\r\n", "\n")  # the script prints in text mode: CRLF on Windows
    assert "\nclosure\n" in out and "requests==2.32.0" in out
    dist(site, "rich", "13.0.0")
    assert "rich==" not in run(top, site).decode()


def test_no_manifest_keys_the_distributions_the_tree_imports(world):
    """P9 (card 1438): with no manifest, an unrelated install does not rerun; a
    distribution the tree imports, and one the tree imports that appears later, do."""
    top, site = world
    (top / "tests").mkdir()
    (top / "tests" / "test_a.py").write_text("import attr.validators\nfrom yaml import safe_load\n")
    (top / "README.md").write_text(">>> import rich\n")
    dist(site, "attrs", "24.0.0", modules=("attr",))
    dist(site, "rich", "13.0.0", modules=("rich",))
    before = run(top, site)
    assert b"no manifest: closure of the tree's imports" in before
    assert b"attrs==24.0.0" in before and b"rich==13.0.0" in before
    assert b"import yaml missing" in before
    dist(site, "six", "1.17.0", modules=("six",))  # pip install six: nothing imports it
    assert run(top, site) == before
    dist(site, "pyyaml", "6.0", modules=("yaml",))  # an import that was missing now resolves
    assert run(top, site) != before


def test_no_manifest_bumping_an_imported_distribution_changes_the_probe(world):
    top, site = world
    (top / "test_a.py").write_text("import attr\n")
    dist(site, "attrs", "24.0.0", modules=("attr",))
    before = run(top, site)
    (site / "attrs-24.0.0.dist-info").rename(site / "attrs-24.1.0.dist-info")
    meta = site / "attrs-24.1.0.dist-info" / "METADATA"
    meta.write_text(meta.read_text().replace("24.0.0", "24.1.0"))
    assert run(top, site) != before


@pytest.mark.parametrize("name,text", [
    ("test_a.py", "import importlib\nimportlib.import_module('x')\n"),
    ("conftest.py", "pytest_plugins = ['x']\n"),
    ("pytest.ini", "[pytest]\naddopts = -p x\n"),
])
def test_no_manifest_and_a_module_loaded_by_name_lists_every_distribution(world, name, text):
    top, site = world
    (top / name).write_text(text)
    dist(site, "rich", "13.0.0", modules=("rich",))
    before = run(top, site)
    assert b"every distribution: a module loaded by name" in before and b"rich==13.0.0" in before
    dist(site, "six", "1.17.0", modules=("six",))
    assert run(top, site) != before


def test_no_manifest_keeps_plugins_and_editables(world, tmp_path):
    top, site = world
    (tmp_path / "sib").mkdir()
    dist(site, "sib", "1.0.0", editable=tmp_path / "sib")
    dist(site, "flake8-x", "1.0.0")
    info = site / "flake8-x-1.0.0.dist-info"
    (info / "entry_points.txt").write_text("[flake8.extension]\nX = x\n")
    out = run(top, site)
    assert b"sib==1.0.0" in out and b"flake8-x==1.0.0" in out


def test_no_manifest_in_tree_venv_lists_every_distribution(tmp_path):
    """An in-tree venv (.venv, .tox/*) is the project's own: all it holds counts."""
    top = tmp_path / "repo"
    venv = top / ".venv"
    top.mkdir()
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
    out = subprocess.run([str(py), "-c", envprobe.SCRIPT], cwd=top, env=env,
                         capture_output=True, check=True).stdout
    assert b"every distribution" in out and b"closure" not in out


def test_pytest_plugins_are_roots(world):
    top, site = world
    (top / "requirements.txt").write_text("requests\n")
    dist(site, "pytest-randomly", "3.0.0", plugin=True)
    assert b"pytest-randomly==3.0.0" in run(top, site)


def test_a_pth_file_is_hashed(world):
    top, site = world
    (site / "extra.pth").write_text("import os\n")
    before = run(top, site)
    assert b"extra.pth " in before
    (site / "extra.pth").write_text("import sys\n")
    assert run(top, site) != before


def test_a_legacy_pth_path_outside_the_tree_is_hashed(world, tmp_path):
    top, site = world
    lib = tmp_path / "devlib"
    lib.mkdir()
    (lib / "dev.py").write_text("X = 1\n")
    (site / "devlib.pth").write_text(str(lib) + "\n")
    before = run(top, site)
    (lib / "dev.py").write_text("X = 4444\n")
    assert run(top, site) != before


def test_an_editable_sibling_edited_in_place_changes_the_probe(world, tmp_path):
    top, site = world
    sib = tmp_path / "sib"
    (sib / "sib").mkdir(parents=True)
    (sib / "sib" / "__init__.py").write_text("X = 1\n")
    (top / "requirements.txt").write_text("sib\n")
    dist(site, "sib", "0.1.0", editable=sib)
    before = run(top, site)
    (sib / "sib" / "__init__.py").write_text("X = 22\n")
    assert run(top, site) != before


def test_an_editable_install_of_the_tree_is_keyed_by_the_tree(world):
    top, site = world
    (top / "app.py").write_text("X = 1\n")
    dist(site, "app", "0.1.0", editable=top)
    before = run(top, site)
    assert b"app==0.1.0" in before
    (top / "app.py").write_text("X = 2\n")
    assert run(top, site) == before


def test_a_pythonpath_directory_outside_the_tree_is_hashed(world, tmp_path):
    top, site = world
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "helper.py").write_text("X = 1\n")
    before = run(top, site, str(lib))
    (lib / "helper.py").write_text("X = 333\n")
    assert run(top, site, str(lib)) != before


def test_sitecustomize_is_hashed(world, tmp_path):
    """The one Python imports at startup: the first on sys.path (PYTHONPATH here)."""
    top, site = world
    pre = tmp_path / "pre"
    pre.mkdir()
    (pre / "sitecustomize.py").write_text("A = 1\n")
    before = run(top, site, str(pre)).decode()
    line = next(x for x in before.splitlines() if x.startswith("sitecustomize "))
    assert str(pre / "sitecustomize.py") in line
    (pre / "sitecustomize.py").write_text("A = 2\n")
    assert line not in run(top, site, str(pre)).decode()


class Runner:
    def __init__(self, ok: dict[str, bytes]):
        self.ok, self.calls = ok, []

    def __call__(self, argv):
        self.calls.append(argv[0])
        assert argv[1] == "-c" and argv[2] == envprobe.SCRIPT
        return self.ok.get(Path(argv[0]).as_posix().split("/repo/")[-1])


def test_python3_when_there_is_no_python(tmp_path):
    top = tmp_path / "repo"
    top.mkdir()
    out = envprobe.probe(top, Runner({"python3": b"cpython 3.12"}))
    assert out is not None and b"python3" in out
    assert envprobe.probe(top, Runner({})) is None


@pytest.mark.parametrize("venv", [".venv", "venv", ".tox/py312", ".nox/tests"])
def test_the_in_tree_venv_is_probed(tmp_path, venv):
    top = tmp_path / "repo"
    (top / venv / "bin").mkdir(parents=True)
    (top / venv / "bin" / "python").write_text("")
    r = Runner({"python": b"cpython 3.12", f"{venv}/bin/python": b"cpython 3.11\nx==1"})
    before = envprobe.probe(top, r)
    assert before is not None and str(top / venv / "bin" / "python") in r.calls
    r.ok[f"{venv}/bin/python"] = b"cpython 3.11\nx==2"
    assert envprobe.probe(top, r) != before
    del r.ok[f"{venv}/bin/python"]
    assert envprobe.probe(top, r) is None  # a venv that cannot run: not detected


def test_two_venvs_with_the_same_packages_and_hooks_probe_the_same(tmp_path):
    """The harness P3 case: a .pth path names the venv; it reads relative to it."""
    top = tmp_path / "repo"
    top.mkdir()
    outs = []
    for name in ("one", "two"):
        venv = tmp_path / name
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True)
        py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        site = Path(subprocess.run([str(py), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
                                   capture_output=True, text=True, check=True).stdout.strip())
        (site / "hook.pth").write_text("import os\n")
        dist(site, "attrs", "24.0.0")
        PY[top] = py
        outs.append(run(top, site))
    assert outs[0] == outs[1] and b"<prefix>" in outs[0]
