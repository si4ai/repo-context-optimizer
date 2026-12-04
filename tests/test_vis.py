"""Protected (and similar) members carry attrs.vis (card pending)."""
from rco.core.model import Kind, SourceFile
from rco.lang.csharp.extract import CSharpExtractor
from rco.lang.java.extract import JavaExtractor
from rco.lang.js.extract import JsExtractor
from rco.lang.kotlin.extract import KotlinExtractor
from rco.lang.php.extract import PhpExtractor
from rco.lang.ruby.extract import RubyExtractor
from rco.lang.rust.extract import RustExtractor
from rco.lang.swift.extract import SwiftExtractor


def _child(ex, path, src, name):
    def walk(n):
        yield n
        for c in n.children:
            yield from walk(c)
    for n in ex.extract(SourceFile(path, "0", src.encode())):
        for c in walk(n):
            if c.name == name:
                return c
    raise AssertionError(name)


def test_a_protected_member_has_vis_protected():
    java = _child(JavaExtractor(), "a/S.java", "public class S { protected String tag; public int n; }\n", "tag")
    assert java.kind is Kind.FIELD and dict(java.attrs)["vis"] == "protected"
    cs = _child(CSharpExtractor(), "S.cs", "public class S { protected string Tag { get; set; } }\n", "Tag")
    assert dict(cs.attrs)["vis"] == "protected"
    kt = _child(KotlinExtractor(), "S.kt", "class S { protected val tag: String = \"\" }\n", "tag")
    assert dict(kt.attrs)["vis"] == "protected"
    php = _child(PhpExtractor(), "S.php", "<?php class S { protected string $tag = ''; }\n", "tag")
    assert dict(php.attrs)["vis"] == "protected"
    js = _child(JsExtractor(), "s.ts", "export class S { protected tag: string = \"\"; n: number = 1; }\n", "tag")
    assert js.kind is Kind.FIELD and dict(js.attrs)["vis"] == "protected"
    rb = _child(RubyExtractor(), "s.rb", "class S\n  def n; end\n  protected\n  def tag; end\nend\n", "tag")
    assert rb.kind is Kind.METHOD and dict(rb.attrs)["vis"] == "protected"


def test_rust_pub_crate_and_swift_package_have_vis():
    rs = _child(RustExtractor(), "s.rs", "pub struct S {\n    pub n: i32,\n    pub(crate) tag: i32,\n}\n", "tag")
    assert dict(rs.attrs)["vis"] == "pub(crate)"
    sw = _child(SwiftExtractor(), "S.swift", "public struct S {\n    public var n: Int\n    package var tag: Int\n}\n", "tag")
    assert dict(sw.attrs)["vis"] == "package"
