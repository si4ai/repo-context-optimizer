"""Shell spec: no build files, command-word calls and name() declarations (rco.lang.sh)."""
from rco.ci.affected import NO_BUILD_FILES, is_test
from rco.registry import lang_of, pick


def test_shell_reads_command_words_and_has_no_build_manifest():
    assert {lang_of(p) for p in ("a.sh", "a.bash", "a.ps1")} == {"sh"}
    assert "sh" in NO_BUILD_FILES and not is_test("tests/run.sh")
    sh = pick("sh")
    assert sh.calls("  helper arg; other\n") >= {"helper", "other"}
    assert sh.paren_decl and sh.fn_words["powershell"] == "function "
