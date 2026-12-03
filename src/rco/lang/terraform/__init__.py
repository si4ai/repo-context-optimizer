"""Terraform and OpenTofu (parse.py, extract.py, edges.py, env.py). The LANGUAGE spec is in rco.registry.

Files: configuration `.tf` and `.tofu`, variable files `.tfvars`, and test
files `*.tftest.hcl` and `*.tofutest.hcl` (picked by name). `.tf.json`
files are not parsed: they show by path.

A Terraform module is a directory, so edges follow what one file uses:
`var.X`, `local.X`, `module.X`, `data.T.N` and `T.N` link to the file of the
same directory that declares it; a `module` block with a local source
(`./`, `../`) links every configuration file of that directory;
`${path.module}/FILE` links FILE. A test file links every configuration
file of the module it runs against (its own directory, or the one above a
`tests/` directory), the `terraform.tfvars` and `*.auto.tfvars` there and in
its own directory, and the module a `run` block loads.

Tests: a change selects the test files that reach it, through module calls
too. A test outside HCL that drives Terraform (Terratest, kitchen-terraform,
Python `tftest`) names a directory, not a file, so when the CI config or a
test file names one of them a change selects every test (rco.registry
`ci_infra`).

Environment: env.py (`cmd:terraform version -json`, the lock per tested
module, `probe:terraform` for remote modules).
"""
