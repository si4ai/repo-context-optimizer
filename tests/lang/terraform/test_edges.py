"""Terraform edges (rco.lang.terraform.edges): references, module sources, test roots."""
from rco.lang.facts import RepoFacts
from rco.lang.terraform.edges import edges, index, module_under_test

FILES = {
    "main.tf": b'module "net" {\n  source = "./modules/net"\n  cidr = var.cidr\n}\n'
               b'module "remote" {\n  source = "hashicorp/consul/aws"\n}\n'
               b'resource "aws_s3_bucket" "b" {\n  bucket = local.name\n  policy = templatefile("${path.module}/p.json", {})\n}\n',
    "variables.tf": b'variable "cidr" {}\nvariable "unused" {}\n',
    "locals.tf": b'locals {\n  name = "x"\n}\n',
    "outputs.tf": b'output "b" {\n  value = aws_s3_bucket.b.arn\n}\n# var.unused only in a comment\n',
    "p.json": b"{}",
    "modules/net/main.tf": b'variable "cidr" {}\n',
    "modules/net/outputs.tf": b'output "id" { value = 1 }\n',
    "modules/net/sub/deeper.tf": b"",
    "examples/basic/main.tf": b'module "root" {\n  source = "../../"\n}\n',
    "tests/a.tftest.hcl": b'run "ex" {\n  module {\n    source = "./examples/basic"\n  }\n}\n',
    "tests/terraform.tfvars": b"cidr = 1\n",
    "terraform.tfvars": b"cidr = 2\n",
    "prod.tfvars": b"cidr = 3\n",
    "modules/net/net.tftest.hcl": b'run "x" {}\n',
}
F = RepoFacts(frozenset(FILES), **index(frozenset(FILES), FILES))


def _e(path: str) -> set[str]:
    return edges(path, FILES[path].decode(), F) - {path}


def test_references_link_the_declaring_file_of_the_same_module():
    assert _e("main.tf") == {"variables.tf", "locals.tf", "p.json", "modules/net/main.tf", "modules/net/outputs.tf"}
    assert _e("outputs.tf") == {"main.tf"}  # a comment names nothing


def test_a_relative_source_links_the_module_directory_only():
    assert _e("examples/basic/main.tf") == {"main.tf", "variables.tf", "locals.tf", "outputs.tf"}


def test_a_test_file_links_its_module_its_vars_and_the_modules_its_runs_load():
    assert module_under_test("tests/a.tftest.hcl") == "." and module_under_test("modules/net/net.tftest.hcl") == "modules/net"
    assert _e("tests/a.tftest.hcl") == {"main.tf", "variables.tf", "locals.tf", "outputs.tf", "terraform.tfvars",
                                        "tests/terraform.tfvars", "examples/basic/main.tf"}
    assert _e("modules/net/net.tftest.hcl") == {"modules/net/main.tf", "modules/net/outputs.tf"}


def test_tfvars_link_nothing():
    assert _e("prod.tfvars") == set()
