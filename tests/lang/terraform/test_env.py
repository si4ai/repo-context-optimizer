"""probe:terraform and the per-module lock (rco.lang.terraform.env)."""
import json
import subprocess

import pytest

from rco.lang.terraform import env


@pytest.mark.parametrize(("source", "version", "ok"), [
    ("./modules/x", "", True), ("../x", "", True),
    ("terraform-aws-modules/vpc/aws", "5.1.0", True), ("terraform-aws-modules/vpc/aws", "= 5.1.0", True),
    ("terraform-aws-modules/vpc/aws", "~> 5.0", False), ("terraform-aws-modules/vpc/aws", "", False),
    ("git::https://example.com/m.git?ref=" + "a" * 40, "", True),
    ("git::https://example.com/m.git?ref=v1.2.0", "", False), ("github.com/org/m", "", False),
    ("https://example.com/m.zip", "", False),
])
def test_pinned(source, version, ok):
    assert env.pinned(source, version) is ok


def test_projects_are_the_tested_module_directories():
    assert env.projects(["main.tf", "tests/a.tftest.hcl", "modules/n/n.tftest.hcl"]) == {"", "modules/n"}
    assert env.projects(["main.tf"]) == set()


def _repo(tmp_path, files):
    for p, t in files.items():
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_text(t)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    return tmp_path


def test_local_and_pinned_modules_give_a_fixed_value(tmp_path):
    top = _repo(tmp_path, {"main.tf": 'module "a" {\n  source = "./a"\n}\n', "a/main.tf": ""})
    assert env.probe(top, lambda argv: None) == env.LOCAL_ONLY


def test_a_version_range_is_keyed_by_modules_json_else_not_detected(tmp_path):
    top = _repo(tmp_path, {"main.tf": 'module "v" {\n  source  = "org/vpc/aws"\n  version = "~> 5.0"\n}\n'})
    assert env.probe(top, lambda argv: None) is None  # no terraform init: not detected, the tests run
    mj = top / ".terraform" / "modules" / "modules.json"
    mj.parent.mkdir(parents=True)
    mj.write_text(json.dumps({"Modules": [{"Key": "v", "Version": "5.1.0"}]}))
    one = env.probe(top, lambda argv: None)
    mj.write_text(json.dumps({"Modules": [{"Key": "v", "Version": "5.2.0"}]}))
    assert one is not None and env.probe(top, lambda argv: None) not in (None, one)


def test_a_fixture_module_does_not_count(tmp_path):
    top = _repo(tmp_path, {"tests/fixtures/m/main.tf": 'module "v" {\n  source = "org/vpc/aws"\n}\n'})
    assert env.probe(top, lambda argv: None) == env.LOCAL_ONLY
