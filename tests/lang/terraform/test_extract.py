"""Terraform Trees (rco.lang.terraform.extract)."""
from rco.core.model import Kind, SourceFile
from rco.lang.terraform.extract import TerraformExtractor

X = TerraformExtractor()


def _kids(path: str, text: str) -> dict[str, object]:
    (mod,) = X.extract(SourceFile(path, "b", text.encode()))
    assert mod.kind is Kind.SRCMODULE and dict(mod.attrs)["lang"] == "terraform"
    return {n.name: n for n in mod.children}


CONFIG = '''# Network module.
terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.0" }
  }
}

# The CIDR block.
variable "cidr" {
  type    = string
  default = "192.0.2.0/24"
}

variable "name" {
  type      = string
  sensitive = true
}

output "id" {
  value = aws_vpc.this.id
}

module "subnets" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "5.1.0"
  cidr    = var.cidr
  count   = 1
}

resource "aws_vpc" "this" {
  cidr_block = var.cidr
  for_each   = toset([])
}

data "aws_region" "now" {}

locals {
  tags = { Name = var.name }
}

provider "aws" {
  alias = "east"
}

moved {
  from = aws_vpc.old
  to   = aws_vpc.this
}
'''


def test_configuration_contract():
    k = _kids("main.tf", CONFIG)
    assert k["cidr"].kind is Kind.FIELD and k["cidr"].sig == "string" and k["cidr"].doc == "The CIDR block."
    assert dict(k["cidr"].attrs)["default"] == '"192.0.2.0/24"'
    assert dict(k["name"].attrs) == {"kind": "variable", "required": "1", "sensitive": "true"}
    assert k["id"].kind is Kind.EXPORT and k["id"].sig == "aws_vpc.this.id"
    m = k["module.subnets"]
    assert m.kind is Kind.CLASS and dict(m.attrs) == {"kind": "module", "source": "terraform-aws-modules/vpc/aws",
                                                      "version": "5.1.0"}
    assert [c.name for c in m.children] == ["cidr"]  # count is a meta-argument, not an input
    assert dict(k["aws_vpc.this"].attrs) == {"for_each": "toset([])", "kind": "resource"}
    assert dict(k["data.aws_region.now"].attrs) == {"kind": "data"}
    assert k["local.tags"].kind is Kind.CONSTANT
    assert dict(k["required_version"].attrs)["value"] == ">= 1.6"
    assert k["provider.aws"].kind is Kind.CONSTANT
    assert "provider aws east" in k and "moved" in k


def test_a_variable_that_loses_its_default_changes_the_tree():
    before = _kids("v.tf", 'variable "x" {\n  default = 1\n}\n')["x"]
    after = _kids("v.tf", 'variable "x" {\n  type = number\n}\n')["x"]
    assert dict(before.attrs).get("required") is None and dict(after.attrs)["required"] == "1"
    assert after.sig == "number"


def test_test_file_contract():
    k = _kids("tests/a.tftest.hcl", '''variables {
  n = 1
}

mock_provider "aws" {}

# Plans the example.
run "basic" {
  command = plan
  module {
    source = "./examples/basic"
  }
}

run "apply_it" {}
''')
    assert k["basic"].kind is Kind.FUNCTION and k["basic"].sig == "plan" and k["basic"].doc == "Plans the example."
    assert dict(k["basic"].attrs)["module"] == "./examples/basic"
    assert k["apply_it"].sig == "apply"
    assert "variables" in k and "mock_provider aws" in k


def test_tfvars_and_an_empty_file():
    k = _kids("prod.tfvars", 'region = "eu-west-1"\ntags = {\n  a = 1\n}\n')
    assert dict(k["region"].attrs)["value"] == '"eu-west-1"' and set(k) == {"region", "tags"}
    assert _kids("empty.tf", "") == {}
