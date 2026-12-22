"""Swift command and flag extractor: swift-argument-parser."""
from rco.core.model import SourceFile
from rco.lang.swift.cli import SwiftCliExtractor


def read(text, path="x.swift"):
    return SwiftCliExtractor().extract(SourceFile(path, "b", text.encode()))


def shape(nodes):
    return [(n.name, n.doc, [(c.name, dict(c.attrs), c.doc) for c in n.children]) for n in nodes]


def names(nodes):
    return [n.name for n in nodes]


SRC = '''import ArgumentParser
struct Shop: ParsableCommand {
    static let configuration = CommandConfiguration(commandName: "shop", abstract: "the shop.", subcommands: [Serve.self])
    @Flag(name: .shortAndLong, help: "skip prompts") var yes = false
}
struct Serve: AsyncParsableCommand {
    static let configuration = CommandConfiguration(abstract: "serve the shop.")
    @Option(name: [.short, .customLong("port")], help: ArgumentHelp("port to bind.")) var portNumber: Int
    @Option var dryRun: Bool
    @Argument(help: "source dir.") var src: String
    func run() async throws {}
}
'''


def test_commands_subcommands_and_their_properties():
    assert shape(read(SRC)) == [
        ("shop", "the shop.", [("--yes", {"short": "-y"}, "skip prompts")]),
        ("shop serve", "serve the shop.", [("--port", {"short": "-p"}, "port to bind."),
                                           ("--dry-run", {}, ""), ("src", {}, "source dir.")]),
    ]


def test_a_type_with_no_parsable_command_gives_nothing():
    assert read("struct A { @Option var x: Int }") == []
