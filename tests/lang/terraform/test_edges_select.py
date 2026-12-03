"""Terraform test selection on tests/fixtures/terraform_select: zero misses against the full suite.

TRUTH is what `terraform test` (1.9.8) showed: each mutation was applied to
the fixture, `terraform test` ran in the root module and in modules/fmt,
and every test file that failed must be selected.

The fixture keeps its test files as `*.tftest-hcl` and the repo built here
names them `*.tftest.hcl`: rco counts any `*.tftest.hcl` as a test file, so
one inside tests/fixtures would hand it to this repo's own selection.
"""
from pathlib import Path

from rco.ci.affected import affected
from rco.core import fixture

HERE = Path(__file__).resolve().parents[2] / "fixtures" / "terraform_select"
# file -> (text replaced, replacement, test files `terraform test` failed with that change)
TRUTH = {
    'modules/math/double.tf': ('var.x * 2', 'var.x * 3',
                              ('tests/shown.tftest.hcl',)),
    'modules/math/inc.tf': ('var.x + 1', 'var.x + 2',
                           ('tests/inc.tftest.hcl',)),
    'modules/math/variables.tf': ('type = number', 'type = number\n  validation {\n    condition     = var.x > 100\n    error_message = "big"\n  }',
                                 ('tests/inc.tftest.hcl', 'tests/label.tftest.hcl', 'tests/shown.tftest.hcl')),
    'modules/fmt/main.tf': ('"<${var.v}>"', '"[${var.v}]"',
                           ('tests/shown.tftest.hcl', 'modules/fmt/tests/fmt.tftest.hcl')),
    'label.tf': ('"L"', '"M"',
                ('tests/label.tftest.hcl',)),
    'variables.tf': ('default = 3', 'default = 4',
                    ('tests/inc.tftest.hcl', 'tests/shown.tftest.hcl')),
    'outputs.tf': ('module.math.inc', 'module.math.double',
                  ('tests/inc.tftest.hcl',)),
    'main.tf': ('v      = module.math.double', 'v      = module.math.inc',
               ('tests/shown.tftest.hcl',)),
    'testing/setup/main.tf': ('"s"', '"t"',
                             ('tests/setup.tftest.hcl',)),
}


def _files() -> dict[str, bytes]:
    out = {}
    for p in sorted(HERE.rglob("*")):
        if p.is_file():
            rel = p.relative_to(HERE).as_posix()
            out[rel.replace(".tftest-hcl", ".tftest.hcl")] = p.read_bytes()
    return out


def test_terraform_selection_has_zero_misses(tmp_path):
    files = _files()
    repo, base = fixture.make_repo(tmp_path / "terraform_select", files)
    misses = []
    for path, (old, new, failed) in TRUTH.items():
        text = files[path].decode()
        assert old in text, path
        head = fixture.commit(repo, {path: text.replace(old, new, 1)}, message=path)
        got = affected(repo, base, head)
        assert not got.run_all, (path, got.reasons)
        misses += [(path, f) for f in sorted(set(failed) - set(got.tests))]
        fixture.git(repo, "reset", "-q", "--hard", base)
    assert misses == []


def test_a_module_only_a_run_block_loads_selects_that_test_alone(tmp_path):
    files = _files()
    repo, base = fixture.make_repo(tmp_path / "terraform_select", files)
    path = "testing/setup/main.tf"
    head = fixture.commit(repo, {path: files[path].decode().replace('"s"', '"t"')}, message=path)
    assert affected(repo, base, head).tests == ("tests/setup.tftest.hcl",)
    fixture.git(repo, "reset", "-q", "--hard", base)
    path = "modules/fmt/main.tf"
    head = fixture.commit(repo, {path: files[path].decode().replace("<", "[")}, message=path)
    # the root tests plan the root module, which calls fmt: all of them, and fmt's own test
    assert set(affected(repo, base, head).tests) == {"modules/fmt/tests/fmt.tftest.hcl", "tests/inc.tftest.hcl",
                                                    "tests/label.tftest.hcl", "tests/setup.tftest.hcl",
                                                    "tests/shown.tftest.hcl"}
