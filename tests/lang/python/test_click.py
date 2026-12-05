"""Click and Typer commands and flags (rco.lang.python.click)."""
from rco.core.model import Kind, SourceFile
from rco.lang.python.click import ClickExtractor

EX = ClickExtractor()

CLICK = '''\
import click

@click.group()
def shop():
    """The shop."""

@shop.command()
@click.option("-p", "--port", type=int)
@click.option("--verbose", is_flag=True)
@click.argument("src")
def serve(port, verbose, src):
    """Serve the shop."""

@click.command()
@click.option("--prod")
def build():
    pass
'''

TYPER = '''\
import typer
app = typer.Typer(name="tool")

@app.command()
def init(yes: bool = typer.Option(False, "--yes", "-y"), name: str = typer.Argument(...)):
    """Scaffold."""
'''


def test_click_group_and_command_and_flags():
    by = {n.name: n for n in EX.extract(SourceFile("cli.py", "0", CLICK.encode()))}
    assert set(by) == {"shop", "shop serve", "build"}
    assert by["shop"].kind is Kind.COMMAND and by["shop"].doc == "The shop."
    assert by["shop serve"].doc == "Serve the shop."
    flags = [(f.name, f.sig, dict(f.attrs)) for f in by["shop serve"].children]
    assert flags == [("--port", "type=int", {"short": "-p"}),
                     ("--verbose", "action=store_true", {}),
                     ("src", "", {})]
    assert [(f.name, f.sig) for f in by["build"].children] == [("--prod", "")]


def test_typer_command_option_and_argument():
    [n] = EX.extract(SourceFile("cli.py", "0", TYPER.encode()))
    assert n.name == "tool init" and n.doc == "Scaffold."
    assert [(f.name, dict(f.attrs)) for f in n.children] == [("--yes", {"short": "-y"}), ("name", {})]


def test_a_file_without_click_or_typer_is_empty():
    assert EX.extract(SourceFile("a.py", "0", b"def f():\n    return 1\n")) == []
    assert EX.claims("a.py") and not EX.claims("a.pyi")
