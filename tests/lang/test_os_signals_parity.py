"""OS markers for more languages (rco.lang.os_signals): a system named by a class-level marker narrows the
file; a marker on a method only makes it OS-sensitive."""
from rco.lang.os_signals import scan, scan_spawn

WIN, LIN, MAC = "windows", "linux", "macos"


def _only(lang: str, text: str) -> list[set[str]]:
    return [set(s) for s, _why in scan(lang, text)[1]]


def test_csharp_names_its_own_markers():
    assert scan("csharp", "if (OperatingSystem.IsWindows()) { }\n")[0]
    assert scan("csharp", "var ok = RuntimeInformation.IsOSPlatform(OSPlatform.Linux);\n")[0]
    assert scan("csharp", 'Process.Start("tool");\n') == ([], [])  # a plain spawn: the weak tier
    assert scan_spawn("csharp", 'Process.Start("tool");\n')
    assert scan("csharp", "class T { [SkipOnPlatform(TestPlatforms.Windows, \"why\")] void M() {} }\n")[0]
    assert scan("csharp", "var x = 1;\n") == ([], [])


def test_csharp_class_level_attributes_limit_the_file():
    assert _only("csharp", "[PlatformSpecific(TestPlatforms.Windows)]\npublic class T {}\n") == [{WIN}]
    assert _only("csharp", "[PlatformSpecific(TestPlatforms.AnyUnix)]\n[Collection(\"x\")]\npublic sealed class T {}\n") == [{LIN, MAC}]
    assert _only("csharp", '[SkipOnPlatform(TestPlatforms.OSX, "why")]\ninternal class T {}\n') == [{LIN, WIN}]
    assert _only("csharp", '[SupportedOSPlatform("linux")]\npublic class T {}\n') == [{LIN}]


def test_a_csharp_method_level_attribute_does_not_limit_the_file():
    text = "public class T {\n  [PlatformSpecific(TestPlatforms.Windows)]\n  public void M() {}\n}\n"
    assert _only("csharp", text) == []
    assert scan("csharp", text)[0]


def test_jvm_enabled_and_disabled_on_os_on_a_class():
    assert _only("java", "@EnabledOnOs(OS.WINDOWS)\npublic class A {}\n") == [{WIN}]
    assert _only("java", "@EnabledOnOs({OS.LINUX, OS.MAC})\nclass A {}\n") == [{LIN, MAC}]
    assert _only("kotlin", '@DisabledOnOs(OS.WINDOWS)\n@Tag("x")\nclass A\n') == [{LIN, MAC}]


def test_a_jvm_method_level_or_unknown_system_limits_nothing():
    method = "class A {\n  @EnabledOnOs(OS.LINUX)\n  void t() {}\n}\n"
    assert _only("java", method) == [] and scan("java", method)[0]
    assert _only("java", "@EnabledOnOs(OS.AIX)\nclass A {}\n") == []
    assert _only("java", "@EnabledOnOs({OS.LINUX, OS.OTHER})\nclass A {}\n") == []


def test_js_suite_guards_on_process_platform():
    assert _only("js", "describe.runIf(process.platform === 'win32')('x', () => {});\n") == [{WIN}]
    assert _only("js", 'describe.skipIf(process.platform === "win32")("x", () => {});\n') == [{LIN, MAC}]
    assert _only("js", "describe.skipIf(process.platform !== 'linux')('x', () => {});\n") == [{LIN}]
    assert _only("js", "describe.runIf(process.platform !== 'darwin')('x', () => {});\n") == [{LIN, WIN}]
    assert scan("js", "x = 1;\n") == ([], [])


def test_a_js_test_level_or_indented_guard_limits_nothing():
    assert _only("js", "it.skipIf(process.platform === 'win32')('x', () => {});\n") == [{LIN, MAC}]
    assert _only("js", "it.skipIf(process.platform === 'win32')('x', () => {});\nit('y', () => {});\n") == []
    assert _only("js", "  describe.skipIf(process.platform === 'win32')('x', () => {});\n") == []
    assert scan("js", "it.skipIf(process.platform === 'win32')('x', () => {});\n")[0]


def test_ruby_top_level_guards():
    assert _only("ruby", "skip 'no windows' if Gem.win_platform?\n") == [{LIN, MAC}]
    assert _only("ruby", "return unless Gem.win_platform?\n") == [{WIN}]
    assert _only("ruby", "return unless RUBY_PLATFORM =~ /darwin/\n") == [{MAC}]
    assert _only("ruby", "exit if RUBY_PLATFORM =~ /mswin|mingw/\n") == [{LIN, MAC}]
    assert _only("ruby", "RSpec.describe Foo, skip: Gem.win_platform? do\nend\n") == [{LIN, MAC}]
    assert scan("ruby", "x = RUBY_PLATFORM\n")[0]


def test_a_ruby_guard_inside_a_method_or_a_mixed_pattern_limits_nothing():
    assert _only("ruby", "  it 'x' do\n    skip 'no' if Gem.win_platform?\n  end\n") == []
    assert _only("ruby", "return unless RUBY_PLATFORM =~ /darwin|linux/\n") == []


def test_php_class_level_requirements_and_a_setup_skip():
    assert _only("php", "<?php\n#[RequiresOperatingSystemFamily('Linux')]\nfinal class T {}\n") == [{LIN}]
    assert _only("php", "<?php\n/**\n * @requires OS Darwin\n */\nclass T {}\n") == [{MAC}]
    setup = ("<?php\nclass T { protected function setUp(): void {\n"
             "  if (PHP_OS_FAMILY === 'Windows') { $this->markTestSkipped('no'); } } }\n")
    assert _only("php", setup) == [{LIN, MAC}]
    assert _only("php", setup.replace("===", "!==")) == [{WIN}]


def test_a_php_method_level_requirement_limits_nothing():
    text = "<?php\nclass T {\n  /** @requires OS Linux */\n  public function testA() {}\n}\n"
    assert _only("php", text) == [{LIN}] and scan("php", text)[0]
    mixed = "<?php\nclass T {\n  /** @requires OS Linux */\n  public function testA() {}\n  public function testB() {}\n}\n"
    assert _only("php", mixed) == []
    assert _only("php", "<?php\nclass T { function testA() { if (PHP_OS_FAMILY === 'Windows') { return; } } }\n") == []


def test_shell_top_level_guards():
    assert _only("sh", '#!/bin/sh\n[ "$(uname)" != "Linux" ] && exit 0\n') == [{LIN}]
    assert _only("sh", '[[ "$(uname -s)" == Darwin ]] || exit 0\n') == [{MAC}]
    assert _only("sh", '[[ "$OSTYPE" == darwin* ]] && exit 0\n') == [{LIN, WIN}]
    assert _only("sh", 'if [ "$(uname -s)" = Darwin ]; then exit 0; fi\n') == [{LIN, WIN}]
    assert _only("sh", "if (-not $IsWindows) { exit }\n") == [{WIN}]
    assert _only("sh", "if ($IsLinux) { return }\n") == [{MAC, WIN}]
    assert scan("sh", "echo $IsWindows\n")[0]


def test_a_shell_guard_that_is_indented_or_does_not_stop_limits_nothing():
    assert _only("sh", '  [ "$(uname)" != Linux ] && exit 0\n') == []
    assert _only("sh", '[ "$(uname)" != Linux ] && echo hi\n') == []
    assert _only("sh", 'case "$(uname)" in Linux) ;; *) exit 0;; esac\n') == []


def test_the_same_text_gives_the_same_signals():
    text = "@EnabledOnOs(OS.WINDOWS)\nclass A {}\n"
    assert scan("java", text) == scan("java", text)
