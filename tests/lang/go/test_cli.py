"""Go cobra commands and flags (rco.lang.go.cli), card 1459."""
from rco.core.model import Kind, SourceFile
from rco.lang.go.cli import GoCliExtractor

ROOT = '''package cmd

import "github.com/spf13/cobra"

var rootCmd = &cobra.Command{
	Use:   "shop",
	Short: "Run the shop.", // a { in a comment
}

var serveCmd = &cobra.Command{Use: "serve [dir]", Short: "Serve {braces} in a string."}

func newSyncCmd() *cobra.Command {
	cmd := &cobra.Command{Use: "sync"}
	cmd.Flags().BoolP("dry-run", "n", false, "print only")
	return cmd
}

func init() {
	rootCmd.PersistentFlags().StringVar(&cfg, "config", "", "config file")
	serveCmd.Flags().IntVarP(&port, "port", "p", 8080, "port")
	serveCmd.Flags().Duration("timeout", 0, "how long")
	rootCmd.AddCommand(serveCmd, newSyncCmd())
}
'''


def _cmds(text, path="go/cmd/root.go"):
    nodes = GoCliExtractor().extract(SourceFile(path, "0", text.encode()))
    assert all(n.kind is Kind.COMMAND and n.path == path for n in nodes)
    return {n.name: n for n in nodes}


def test_commands_are_named_by_their_full_path_with_short_as_doc():
    c = _cmds(ROOT)
    assert sorted(c) == ["shop", "shop serve", "shop sync"]
    assert c["shop"].doc == "Run the shop." and c["shop serve"].doc == "Serve {braces} in a string."
    assert not any(dict(n.attrs).get("dynamic") for n in c.values())


def test_flags_have_a_type_a_shorthand_and_persistence():
    c = _cmds(ROOT)
    flags = {f.name: (f.sig, dict(f.attrs)) for f in c["shop serve"].children}
    assert flags == {"--port": ("type=int", {"short": "-p"}), "--timeout": ("type=duration", {})}
    assert [(f.name, dict(f.attrs)) for f in c["shop"].children] == [("--config", {"persistent": "1"})]
    assert [(f.name, f.sig) for f in c["shop sync"].children] == [("--dry-run", "type=bool")]


def test_a_parent_from_another_file_is_dynamic():
    text = 'package cmd\nvar versionCmd = &cobra.Command{Use: "version"}\nfunc init() { rootCmd.AddCommand(versionCmd) }\n'
    c = _cmds(text, "go/cmd/version.go")
    assert list(c) == ["{rootCmd} version"] and dict(c["{rootCmd} version"].attrs) == {"dynamic": "1"}


def test_test_files_and_files_without_cobra_give_nothing():
    assert not GoCliExtractor().claims("go/cmd/root_test.go")
    assert _cmds("package x\nfunc main() {}\n") == {}


def test_extracting_is_deterministic_and_never_raises_on_odd_input():
    assert list(_cmds(ROOT)) == list(_cmds(ROOT))
    for odd in ("cobra.Command{", "x := &cobra.Command{Use: ", "a.AddCommand(", "a.Flags().Bool(",
                "func f() *cobra.Command {", 'cobra.Command{Use: "a"}.AddCommand(cobra.Command{})'):
        GoCliExtractor().extract(SourceFile("a.go", "0", ("package a\n" + odd).encode()))
