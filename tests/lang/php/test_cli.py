"""PHP command and flag extractor: Symfony Console and Laravel Artisan."""
from rco.core.model import SourceFile
from rco.lang.php.cli import PhpCliExtractor


def read(text, path="x.php"):
    return PhpCliExtractor().extract(SourceFile(path, "b", text.encode()))


def shape(nodes):
    return [(n.name, n.doc, [(c.name, dict(c.attrs), c.doc) for c in n.children]) for n in nodes]


def names(nodes):
    return [n.name for n in nodes]


SRC = '''<?php
#[AsCommand(name: 'app:serve', description: 'serve the shop.')]
class ServeCommand extends Command {
    protected function configure(): void {
        $this
            ->addOption('port', 'p', InputOption::VALUE_REQUIRED, 'port to bind.')
            ->addOption('yes', null, InputOption::VALUE_NONE, 'skip')
            ->addArgument('src', InputArgument::REQUIRED, 'source dir.');
    }
}
class OldCommand extends Command {
    protected static $defaultName = 'app:old';
    protected function configure() { $this->setDescription('old one.')->addArgument('x'); }
}
class MailCommand extends Command {
    protected $signature = 'mail:send {user : the user} {--q|queue : queue it} {--tries=3} {id?}';
    protected $description = 'send mail.';
}
class Plain { function setName($x) {} }
'''


def test_symfony_and_artisan_commands_with_their_options_and_arguments():
    assert shape(read(SRC)) == [
        ("app:serve", "serve the shop.", [("--port", {"short": "-p"}, "port to bind."),
                                          ("--yes", {}, "skip"), ("src", {}, "source dir.")]),
        ("app:old", "old one.", [("x", {}, "")]),
        ("mail:send", "send mail.", [("user", {}, "the user"), ("--queue", {"short": "-q"}, "queue it"),
                                     ("--tries", {}, ""), ("id", {}, "")]),
    ]


def test_a_class_that_names_no_command_gives_nothing():
    assert read("<?php class Plain { function setName($x) {} }") == []


def test_a_double_quoted_signature_and_a_long_backslash_run_are_read_in_linear_time():
    got = read('<?php class FlushCommand extends Command { protected $signature = "mail:flush {--all}"; }')
    assert shape(got) == [("mail:flush", "", [("--all", {}, "")])]
    assert read("<?php class A { $signature = '" + "\\a" * 20000 + "x") == []
