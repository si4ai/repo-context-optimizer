"""C# command and flag extractor: CommandLineParser verbs and System.CommandLine."""
from rco.core.model import SourceFile
from rco.lang.csharp.cli import CSharpCliExtractor


def read(text, path="x.cs"):
    return CSharpCliExtractor().extract(SourceFile(path, "b", text.encode()))


def shape(nodes):
    return [(n.name, n.doc, [(c.name, dict(c.attrs), c.doc) for c in n.children]) for n in nodes]


def names(nodes):
    return [n.name for n in nodes]


VERBS = '''using CommandLine;
[Verb("serve", HelpText = "serve the shop.")]
class ServeOptions {
    [Option('p', "port", HelpText = "port to bind.")]
    public int Port { get; set; }
    [Option("dry-run")]
    public bool DryRun { get; set; }
    [Value(0, MetaName = "src")]
    public string Src { get; set; }
    [Value(1)]
    public string OtherThing { get; set; }
}
'''

SYSTEM = '''using System.CommandLine;
var port = new Option<int>(new[] { "-p", "--port" }, "port to bind.");
var src = new Argument<string>("src", "source dir.");
var yes = new Option<bool>("--yes");
var serve = new Command("serve", "serve the shop.") { port, src };
var rootCommand = new RootCommand("the shop.");
rootCommand.AddOption(yes);
rootCommand.AddCommand(serve);
'''


def test_a_verb_is_a_command_with_its_options_and_values():
    assert shape(read(VERBS)) == [("serve", "serve the shop.", [
        ("--port", {"short": "-p"}, "port to bind."), ("--dry-run", {}, ""),
        ("src", {}, ""), ("other-thing", {}, "")])]


def test_system_commandline_joins_options_to_the_command_they_are_added_to():
    got = {n.name: n for n in read(SYSTEM)}
    assert set(got) == {"root", "root serve"}
    assert shape([got["root serve"]]) == [("root serve", "serve the shop.", [
        ("--port", {"short": "-p"}, "port to bind."), ("src", {}, "source dir.")])]
    assert [c.name for c in got["root"].children] == ["--yes"]


def test_a_file_with_no_command_gives_nothing():
    assert read("class A { void Verb() {} }") == []
    assert read("using CommandLine;\nclass A {}") == []
