"""Cross-process CLI output is byte-identical across PYTHONHASHSEED values."""
import os
import subprocess
import sys
from pathlib import Path

from rco.core import fixture

FILES = {
    "pkg/__init__.py": '"""Pkg."""\n',
    "pkg/a.py": "def alpha(x: int) -> int:\n    return beta(x)\n",
    "pkg/b.py": "def beta(x: int) -> int:\n    return x + 1\n",
    "web/app.js": "export function run() { return 1; }\n",
    "README.md": "# demo\n",
}


def _cli(repo: Path, seed: str, *args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    env["PYTHONHASHSEED"] = seed
    env["RCO_CONCEPTS_CLASSIFIER_MODE"] = "off"
    env["RCO_SUSPECTS_CLASSIFIER_MODE"] = "off"
    return subprocess.run([sys.executable, "-m", "rco", *args, "--repo", str(repo)],
                          capture_output=True, env=env, cwd=repo)


def test_cli_output_is_identical_across_hash_seeds(tmp_path):
    repo, _sha = fixture.make_repo(tmp_path / "r", FILES)
    commands = [
        ("map",),
        ("map", "--for", "pkg/a.py"),
        ("map", "--for", "pkg/a.py", "--format", "json"),
        ("map", "--search", "alpha"),
        ("map", "--get", "beta"),
        ("tree",),
        ("forest",),
    ]
    for args in commands:
        outs = []
        for seed in ("0", "1", "42", "random"):
            p = _cli(repo, seed, *args)
            assert p.returncode == 0, (args, seed, p.stderr)
            outs.append(p.stdout)
        assert len(set(outs)) == 1, args
