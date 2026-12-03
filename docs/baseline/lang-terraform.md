# Terraform replay (0.2.1)

Method: the same per-commit measure as the [Docker replay](lang-docker.md):
`rco replay`'s `rco.measure.replay._one` at rco `8730f35`, with this
branch's `src/rco/lang/terraform` (parse, extract, edges) and its registry
entry grafted on, tiktoken `o200k_base`, budget 12000, at most 200 code
files per commit. Without rco is the changed files, plus one import hop,
plus the importers of a changed public signature; with rco is the pack plus
the changed files. A skipped pack is a tie. Only Terraform files count as
code (the "Terraform only" view): `.tf`, `.tofu`, `.tfvars` and
`*.tftest.hcl`, their edges and their importers. `8730f35` with no graft
counts none of these commits.

| repo | head (pinned) | commits replayed | better / worse / tie | median without | median with | saving (median of arms) | per commit, median | per commit, median (no ties) | total |
|---|---|---|---|---|---|---|---|---|---|
| terraform-aws-modules/terraform-aws-eks | `25c846a384bc66d16cc801d2f851431deb38de5d` | 142 non-merge commits touching `*.tf` since 2024-01-01 (1 more changed no Terraform file) | 137 / 0 / 5 | 35766 | 14024.5 | 60.8% | 47.7% | 48.7% (n=137, from 3.2% to 91.8%) | 49.4% |
| aws-ia/terraform-aws-vpc | `afe3b07d98fc9b1d22564eb6218fb5ef94c890a5` | 280 non-merge commits touching `*.tf` since 2020-01-01 (10 more excluded) | 205 / 11 / 64 | 6716 | 2884 | 57.1% | 29.4% | 48.2% (n=216, from -19.0% to 91.4%) | 52.1% |

How to read it:

- "Without" is large because a test file or an example links every
  configuration file of the module it runs against: one hop from a root
  file reaches the whole root module. The largest commits read 93049 to
  107282 tokens without rco on terraform-aws-eks.
- The 11 losses on terraform-aws-vpc are small files whose pack header and
  outline cost more than the files they replace (the largest loss is 79
  tokens).

## Test selection

`rco tests PARENT SHA` for every non-merge commit of aws-ia/terraform-aws-vpc
(`afe3b07`) that touches `*.tf`, `*.tfvars` or `*.tftest.hcl`, rco at
`c082ebd` (before) and this branch (after):

| commits | before: run every test | after: run every test | after: select some | after: select none |
|---|---|---|---|---|
| 293 | 293 | 173 | 26 | 94 |
| 36 with `*.tftest.hcl` files at the commit | 36 | 10 | 26 (204 of 212 test files) | 0 |

- Before, a Terraform file was not code, so every change ran every test,
  and `*.tftest.hcl` files were not tests at all.
- After, 172 of the 173 runs of every test are the repo's Terratest era
  (Go tests under `test/` naming a module directory), which the
  `ci_infra` rule keeps safe; the rest are files no code names
  (`.tflint.hcl`, `.terraform-docs.yaml`, `.pre-commit-config.yaml`).
- The 94 commits that select none have no Terraform test at the commit.
- Misses were not measured on this repo: its tests need an AWS account.
  `tests/lang/terraform/test_edges_select.py` checks zero misses against
  `terraform test` 1.9.8 on a fixture: 9 mutations, 13 failing test
  files, 0 missed, 34 of 45 test runs selected; before, all 9 mutations
  ran every test.

Evidence: `eks-tfonly.json`, `vpc-tfonly.json`, `vpc-sel-before.json`,
`vpc-sel-after.json`, with `drive.py`, `sel.py` and `stats.py`, in the
measuring box's `c1429-notes/bench` folder.
