"""Terraform spec (rco.registry): files by suffix and test name, the lock as a build file, its `rco tests` rule."""
import pytest

from rco.ci.affected import BUILD_FILES, is_code, is_infra, is_test, selection
from rco.extract import EXTRACTORS
from rco.registry import lang_of, pick


@pytest.mark.parametrize("path", ["main.tf", "modules/vpc/variables.tf", "env/prod.tfvars", "main.tofu"])
def test_terraform_configuration_and_variable_files(path):
    assert lang_of(path) == "terraform" and is_code(path) and not is_test(path)


@pytest.mark.parametrize("path", ["tests/basic.tftest.hcl", "main.tftest.hcl", "tests/x.tofutest.hcl"])
def test_terraform_test_files_are_tests(path):
    assert lang_of(path) == "terraform" and is_test(path)


def test_other_hcl_is_not_terraform():
    for path in (".tflint.hcl", "packer/build.pkr.hcl", "main.tf.json", "nomad/job.hcl"):
        assert lang_of(path) != "terraform", path


def test_the_lock_and_version_files_are_build_files():
    assert "terraform" in [e.name for e in EXTRACTORS]
    assert ".terraform.lock.hcl" in BUILD_FILES["terraform"]
    for p in (".terraform.lock.hcl", "modules/vpc/.terraform.lock.hcl", ".terraform-version"):
        assert is_infra(p), p


HEAD = ["main.tf", "tests/a.tftest.hcl", "test/vpc_test.go"]
GRAPH = [{"tests/a.tftest.hcl": ("main.tf",)}]
PLAIN = [{"tests/a.tftest.hcl": b'run "a" {}\n', "main.tf": b'output "x" { value = 1 }\n'}]


def test_a_terraform_change_selects_the_test_files_that_reach_it():
    s = selection(["main.tf"], HEAD, GRAPH, sources=PLAIN, ci=b"run: terraform test\n")
    assert not s.run_all and s.tests == ("tests/a.tftest.hcl",)


def test_terratest_in_a_test_file_makes_a_terraform_change_run_every_test():
    src = [dict(PLAIN[0], **{"test/vpc_test.go": b'import "github.com/gruntwork-io/terratest/modules/terraform"\n'
                                                  b'o := &terraform.Options{TerraformDir: "../"}\n'})]
    s = selection(["main.tf"], HEAD, GRAPH, sources=src)
    assert s.run_all and s.reasons == ("main.tf: test/vpc_test.go uses terratest, "
                                       "so a test may run its module by directory",)


@pytest.mark.parametrize("ci", [b"run: go test ./test  # terratest\n", b"bundle exec kitchen-terraform\n",
                                b"run: pytest  # tftest drives terraform\n"])
def test_ci_that_drives_terraform_from_another_language_runs_every_test(ci):
    assert selection(["main.tf"], HEAD, GRAPH, sources=PLAIN, ci=ci).run_all


def test_a_docker_change_keeps_its_own_reason():
    assert pick("docker").ci_infra_why == "the tests may run in the image it builds"
    assert pick("terraform").calls("anything(1)") == set()
