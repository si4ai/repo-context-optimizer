"""JS/TS commander and yargs commands and flags (rco.lang.js.cli)."""
from rco.core.model import Kind, SourceFile
from rco.lang.js.cli import JsCliExtractor

EX = JsCliExtractor()

SRC = '''\
import { Command } from "commander";
const program = new Command();
program.name("shop");
program
  .command("serve")
  .description("Serve the shop")
  .option("-p, --port <n>", "port")
  .option("--verbose");
program.command("build <src>").option("--prod");
'''


def test_commander_commands_and_flags():
    nodes = EX.extract(SourceFile("cli.ts", "0", SRC.encode()))
    by = {n.name: n for n in nodes}
    assert set(by) == {"shop serve", "shop build"}
    assert by["shop serve"].kind is Kind.COMMAND and by["shop serve"].doc == "Serve the shop"
    flags = [(f.name, f.sig, dict(f.attrs)) for f in by["shop serve"].children]
    assert flags == [("--port", "type=value", {"short": "-p"}), ("--verbose", "", {})]
    assert [(f.name, f.sig) for f in by["shop build"].children] == [("--prod", "")]


def test_yargs_command_string_and_option_name():
    src = 'yargs.command("init", "scaffold").option("yes");\n'
    [n] = EX.extract(SourceFile("cli.js", "0", src.encode()))
    assert n.name == "init" and n.doc == "scaffold"
    assert [(f.kind, f.name) for f in n.children] == [(Kind.FLAG, "--yes")]


def test_a_test_file_is_skipped():
    assert EX.extract(SourceFile("cli.test.ts", "0", SRC.encode())) == []
    assert not EX.claims("src/cli.spec.ts") and EX.claims("src/cli.ts")
