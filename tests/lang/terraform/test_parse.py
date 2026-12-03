"""HCL masks and blocks (rco.lang.terraform.parse)."""
from rco.lang.terraform.parse import attrs, blocks, mask, unquote

TEXT = '''# lead
resource "aws_s3_bucket" "logs" {
  bucket = "${var.prefix}-{logs}" // not a brace
  tags   = { Name = "x" }
  policy = <<-EOT
    { "open": "{" }
  EOT
  /* } */
}

variable "one" { type = string }
'''


def test_comments_strings_and_heredocs_do_not_move_the_depth():
    s = mask(TEXT)
    got = blocks(s)
    assert [(b.type, b.labels) for b in got] == [("resource", ("aws_s3_bucket", "logs")), ("variable", ("one",))]
    a = attrs(s, got[0])
    assert set(a) == {"bucket", "tags", "policy"} and a["tags"] == '{ Name = "x" }'
    assert attrs(s, got[1]) == {"type": "string"}  # a one-line block
    assert s.comments[0] == (0, 6)


def test_nested_template_strings_and_unclosed_input_never_raise():
    s = mask('locals {\n  a = "${join(",", ["}", "{"])}"\n  b = 2\n}\n')
    (b,) = blocks(s)
    assert set(attrs(s, b)) == {"a", "b"}
    for bad in ('resource "x" "y" {\n  a = "open\n', "locals {\n  a = <<EOF\nno end\n", "/* open", "}}}"):
        blocks(mask(bad))


def test_unquote_keeps_expressions():
    assert unquote('"./modules/vpc"') == "./modules/vpc"
    assert unquote('"${path.module}/x"') == '"${path.module}/x"'
    assert unquote("var.x") == "var.x"
