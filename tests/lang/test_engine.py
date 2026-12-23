"""The shared scanner (rco.lang.engine): never raises, deterministic."""
import random

import pytest

from rco.lang.go.extract import GoExtractor
from rco.lang.js.extract import JsExtractor
from rco.lang.rust.extract import RustExtractor
from rco.lang.sh.extract import ShellExtractor
from rco.core.model import SourceFile


@pytest.mark.parametrize("ex,path", [(JsExtractor(), "x.ts"), (JsExtractor(), "x.js"),
                                     (GoExtractor(), "x.go"), (RustExtractor(), "x.rs"),
                                     (ShellExtractor(), "x.sh"), (ShellExtractor(), "x.ps1")])
def test_scanner_never_raises_and_is_deterministic(ex, path):
    rng = random.Random(1234)
    alphabet = "{}()[]<>;:,.=/*'\"`#\\\n abcfnpu_$r!?"
    for _ in range(200):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 120)))
        a = ex.extract(SourceFile(path, "0", text.encode()))
        b = ex.extract(SourceFile(path, "0", text.encode()))
        assert a == b and len(a) == 1


def test_xml_doc_comments_read_as_text_only_when_asked():
    from rco.lang.engine import comment_line, xml_doc_text
    block = "/// <summary>\n/// adds &lt;a&gt; and <c>b</c>.\n/// </summary>\n/// <returns>the sum.</returns>"
    assert comment_line(block) == "<summary>"
    assert comment_line(block, xml=True) == "adds <a> and b."
    assert comment_line("/// <param name=\"x\">The x.</param>", xml=True) == "The x."
    assert comment_line("/// <inheritdoc/>", xml=True) == ""
    assert xml_doc_text("<summary>One</summary><remarks>Two</remarks>") == "One"


def test_doc_before_can_leave_out_a_trailing_comment():
    from rco.lang.engine import doc_before, scan
    text = "int a; // after a\nint b;\n"
    s = scan(text, "go")
    at = text.index("int b")
    assert doc_before(s, at) == "after a" and doc_before(s, at, own_line=True) == ""
