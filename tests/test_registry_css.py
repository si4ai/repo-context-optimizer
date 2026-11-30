"""CSS spec: registration, no build manifest, no tests, no calls (rco.registry), card 1369."""
from rco.ci.affected import NO_BUILD_FILES, is_code, is_test
from rco.extract import EXTRACTORS
from rco.registry import lang_of, pick


def test_css_is_registered_and_claims_css_files():
    assert "css" in [e.name for e in EXTRACTORS]
    assert lang_of("web/viewer.css") == "css" and is_code("web/viewer.css")
    assert lang_of("web/viewer.scss") == "" and lang_of("web/viewer.less") == ""


def test_css_has_no_build_manifest_no_test_files_and_calls_nothing():
    css = pick("css")
    assert "css" in NO_BUILD_FILES and not is_test("tests/fixtures/a.css")
    assert css.calls("color: rgb(0 0 0); width: calc(1px + 2px)") == set()
    assert css.decls == () and css.manifests == ()


def test_pack_for_a_stylesheet_outlines_its_imports_with_no_derived_prose(tmp_path):
    from rco.core import fixture
    from rco.core.pack import pack, pack_markdown
    files = {"web/viewer.css": "@import url(pdf_viewer.css);\n#toolbar { height: 32px; }\n",
             "web/pdf_viewer.css": (":root {\n  --page-margin: 1px auto -8px;\n}\n"
                                    ".pdfViewer .page {\n  direction: ltr;\n}\n" + "/* pad */\n" * 400)}
    repo, sha = fixture.make_repo(tmp_path / "r", files)
    md = pack_markdown(pack(repo, sha, ["web/viewer.css"]), "web/viewer.css").split("\n## Own files")[0]
    assert "module web/pdf_viewer.css (css)" in md
    assert "  .pdfViewer .page\n" in md and "  --page-margin = 1px auto -8px" in md
    assert "#toolbar" not in md  # the --for file is not outlined
