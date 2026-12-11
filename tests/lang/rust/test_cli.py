"""clap commands and flags (rco.lang.rust.cli)."""
from rco.core.model import Kind, SourceFile
from rco.lang.rust.cli import RustCliExtractor

EX = RustCliExtractor()

DERIVE = """\
use clap::{Parser, Subcommand, Args};

/// The shop.
#[derive(Parser)]
#[command(name = "shop")]
struct Cli {
    /// skip prompts
    #[arg(short, long, global = true)]
    yes: bool,

    #[command(subcommand)]
    cmd: Commands,
}

#[derive(Subcommand)]
enum Commands {
    /// Serve the shop.
    Serve {
        #[arg(short, long)]
        port: u16,
        src: String,
    },
    Build(BuildArgs),
}

#[derive(Args)]
struct BuildArgs {
    #[arg(long)]
    prod: bool,
}
"""

BUILDER = """\
use clap::{Arg, Command};

fn build() -> Command {
    Command::new("tool")
        .about("The tool.")
        .arg(Arg::new("verbose").long("verbose"))
        .subcommand(Command::new("init").about("Scaffold."))
}
"""


def test_parser_struct_and_subcommand_enum():
    by = {n.name: n for n in EX.extract(SourceFile("cli.rs", "0", DERIVE.encode()))}
    assert set(by) == {"shop", "shop serve", "shop build"}
    assert by["shop"].kind is Kind.COMMAND and by["shop"].doc == "The shop."
    assert [(f.name, dict(f.attrs), f.doc) for f in by["shop"].children] == [
        ("--yes", {"short": "-y"}, "skip prompts")]
    assert by["shop serve"].doc == "Serve the shop."
    assert [(f.name, dict(f.attrs)) for f in by["shop serve"].children] == [
        ("--port", {"short": "-p"}), ("src", {})]
    assert [(f.name, dict(f.attrs)) for f in by["shop build"].children] == [("--prod", {})]


def test_command_new_and_arg_new():
    by = {n.name: n for n in EX.extract(SourceFile("cli.rs", "0", BUILDER.encode()))}
    assert set(by) == {"tool", "tool init"}
    assert by["tool"].doc == "The tool."
    assert [f.name for f in by["tool"].children] == ["--verbose"]
    assert by["tool init"].doc == "Scaffold."


def test_a_file_without_clap_is_empty():
    assert EX.extract(SourceFile("lib.rs", "0", b"pub fn add(a: i32) -> i32 { a }\n")) == []
    assert EX.claims("lib.rs") and not EX.claims("lib.py")


TRAIT = """\
/// --max-columns-preview
#[derive(Debug)]
struct MaxColumnsPreview;

impl Flag for MaxColumnsPreview {
    fn is_switch(&self) -> bool {
        true
    }
    fn name_long(&self) -> &'static str {
        "max-columns-preview"
    }
    fn name_negated(&self) -> Option<&'static str> {
        Some("no-max-columns-preview")
    }
}

impl Flag for Help {
    fn name_long(&self) -> &'static str {
        "help"
    }
}

trait Flag {
    fn name_long(&self) -> &'static str;
}
"""


def test_trait_declared_flags_are_flag_contracts():
    """Card 1544: a Rust CLI that declares flags through its own trait (ripgrep's
    `impl Flag for` with `name_long`) yields flag contracts, with the negated spelling."""
    got = {n.name: n for n in EX.extract(SourceFile("crates/core/flags/defs.rs", "0", TRAIT.encode()))}
    assert set(got) == {"--max-columns-preview", "--help"}
    mcp = got["--max-columns-preview"]
    assert mcp.kind is Kind.FLAG
    assert dict(mcp.attrs) == {"decl": "name_long", "negated": "--no-max-columns-preview"}
    assert (mcp.line_begin, mcp.line_end) == (5, 15)
    assert dict(got["--help"].attrs) == {"decl": "name_long"}
