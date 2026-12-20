"""PHP code contract (rco.lang.php.extract), card 1365."""
from rco import cli
from rco.core import fixture, imports
from rco.measure import metrics
from rco.lang.engine import scan
from rco.lang.php.extract import PhpExtractor
from rco.measure.meter import changed_names, interface_changed, read_set
from rco.core.model import SourceFile
from rco.core.output import Exit
from rco.core.render import _lines

SAMPLE = '''\
<?php

declare(strict_types=1);

namespace App\\Models;

use Illuminate\\Support\\Collection;
use function Illuminate\\Support\\collect;

/**
 * A user.
 */
#[Attr(1)]
abstract class User extends Model implements Jsonable, \\Countable
{
    use HasFactory, Notifiable { Notifiable::boot as protected bootNotifiable; }

    public const ROLE = 'admin', OTHER = 2;
    private const HIDDEN = 1;
    public static ?int $count = 0;
    protected array $items = [], $more;
    private $secret;
    var $legacy;

    public function __construct(private readonly string $name, protected int $age = 3)
    {
        $this->x = "a {$b["k"]} {";
    }

    /** Get items. */
    public function items(?array $filter = null): Collection|array
    {
        return collect($this->items);
    }

    abstract protected function make(int ...$ids): static;
    private function hidden(): void {}
    function implicit(): void {}
    public static function &ref(): array { static $a = []; return $a; }
}

interface Jsonable { public function toJson(int $options = 0): string; const V = 1; }
trait Notifiable { public function notify(): void {} }
enum Status: string implements HasLabel {
    case Active = 'active';
    case Off = 'off';
    public function label(): string { return ucfirst($this->value); }
}

if (! function_exists('abort')) {
    function abort($code, string $message = ''): never { throw new X; }
}
function helper(int $a): int { return $a; }
const TOP = 5;
$x = new class extends Foo { public function anon() {} };
'''


def _rendered(text, path="a/T.php"):
    out: list[str] = []
    for n in PhpExtractor().extract(SourceFile(path, "0", text.encode())):
        _lines(n, 0, out)
    return [ln.strip() for ln in out]


LIB_V1 = "<?php\nnamespace P;\nclass A {\n    public function calc(int $a): int { return $a; }\n}\n"

LIB_SIG = LIB_V1.replace("calc(int $a)", "calc(int $a, int $b)")

LIB_BODY = LIB_V1.replace("return $a;", "return $a + 0;")

USE = "<?php\nnamespace Q;\nuse P\\A;\nclass B { function g() { return (new A)->calc(1); } }\n"


def test_scanner_reads_only_php_and_masks_comments_strings_and_heredocs():
    s = scan('<html>{ <?php\n# c {\n#[Attr(1)]\n$s = "a {$b["}"]} {"; $t = \'x { \\\' }\'; $h = <<<EOT\n { ${x}\n'
             'EOT;\nfunction f() {} // {\n?> <b>{</b> <?= $x ?>\n', "php")
    assert s.code.count("{") == 1 and s.code.count("}") == 1
    assert "#[Attr(1)]" in s.code and "<html>" not in s.code and "<b>" not in s.code


def test_signatures_follow_the_public_contract():
    out = _rendered(SAMPLE)
    text = "\n".join(out)
    assert out[0].startswith("module a/T.php")
    assert "class User extends Model implements Jsonable, \\Countable" in out
    assert "ROLE = 'admin'" in out and "OTHER = 2" in out
    assert "count: ?int" in out and "items: array" in out and "more: array" in out and "legacy" in out
    assert "__construct(private readonly string $name, protected int $age = 3)" in out
    assert "items(?array $filter = null): Collection|array" in out
    assert "make(int ...$ids): static" in out and "implicit(): void" in out and "ref(): array" in out
    assert "interface Jsonable" in out and "toJson(int $options = 0): string" in out and "V = 1" in out
    assert "trait Notifiable" in out and "enum Status : string implements HasLabel" in out
    assert "Active" in out and "Off" in out and "label(): string" in out
    assert "abort($code, string $message = \'\'): never" in out  # inside a function_exists guard
    assert "helper(int $a): int" in out and "TOP = 5" in out
    for hidden in ("HIDDEN", "secret", "hidden", "anon"):
        assert hidden not in text, hidden


def test_namespace_is_recorded():
    n = PhpExtractor().extract(SourceFile("a/T.php", "0", b"<?php\nnamespace A\\B;\nclass K {}\n"))[0]
    assert dict(n.attrs)["namespace"] == "A\\B"


def test_extracting_is_deterministic_and_never_raises_on_odd_input():
    assert _rendered(SAMPLE) == _rendered(SAMPLE)
    for odd in ("", "<?php", "<?php class", "<?php function f(", "<?php $s = \"x", "<?php /* open",
                "<?php enum E { case", "<?php namespace", "just text, no php tag", "<?php if (", "<?php #["):
        _rendered(odd)


def test_a_signature_change_is_a_contract_change_and_a_body_change_is_not():
    p = "s/p/A.php"
    assert interface_changed(p, LIB_V1.encode(), LIB_SIG.encode())
    assert not interface_changed(p, LIB_V1.encode(), LIB_BODY.encode())
    assert "calc" in changed_names(p, LIB_V1.encode(), LIB_SIG.encode())


def test_read_set_adds_php_importers_only_when_the_signature_changed():
    files = {"s/p/A.php": LIB_SIG.encode(), "s/q/B.php": USE.encode()}
    graph = imports.file_graph(sorted(files), files)
    _c, _i, importers = read_set(["s/p/A.php"], graph, ["s/p/A.php"])
    assert importers == ["s/q/B.php"]
    _c, _i, importers = read_set(["s/p/A.php"], graph, [])
    assert importers == []


def test_measure_counts_a_signature_change_on_a_php_signature_change(tmp_path):
    repo, _base = fixture.make_repo(tmp_path / "r", {"s/p/A.php": LIB_V1, "s/q/B.php": USE,
                                                     "s/q/Other.php": "<?php\nnamespace Q;\nclass Other {}\n"})
    fixture.commit(repo, {"s/p/A.php": LIB_SIG})
    head = fixture.git(repo, "rev-parse", "HEAD").strip()
    parent = fixture.git(repo, "rev-parse", "HEAD^").strip()
    pack = tmp_path / "map.json"
    assert cli.main(["map", head, "--repo", str(repo), "--format", "json", "--for", "s/p/A.php",
                     "--out", str(pack)]) == Exit.OK
    name, count = metrics.counter()
    doc = metrics.write_metrics(repo, parent, head, 1, pack.read_text(), count, name)
    assert doc["without_rco"]["importer_files"] == 1
    assert doc["without_rco"]["tokens"] > 0


def test_a_line_comment_ends_at_the_php_closer_so_the_next_block_is_read():
    """In PHP, `//` and `#` comments end at `?>` as well as at the newline (D1)."""
    for comment in ("// c", "# c"):
        text = f"<?php\n{comment} ?> html\n<?php\nfunction a1() {{}}\n"
        n = PhpExtractor().extract(SourceFile("a.php", "x", text.encode()))[0]
        assert [c.name for c in n.children] == ["a1"], comment
        s = scan(text, "php")
        assert "function a1()" in s.code and "html" not in s.code
    text = "<?php\n// c ?>\nhtml function c_html() {}\n<?php\nfunction c1() {}\n"
    n = PhpExtractor().extract(SourceFile("c.php", "x", text.encode()))[0]
    assert [c.name for c in n.children] == ["c1"]


def test_top_level_functions_are_functions_and_members_are_methods():
    """Card 1458: a top-level `function` is kind function, a class member stays method."""
    from rco.core.model import Tree, walk
    nodes = PhpExtractor().extract(SourceFile("a/T.php", "0", SAMPLE.encode()))
    kinds = {key.split(":", 2)[2]: n.kind.value for key, n in walk(Tree("m", "", (), tuple(nodes)))}
    assert kinds["helper"] == "function" and kinds["abort"] == "function"
    assert kinds["User.items"] == "method" and kinds["Jsonable.toJson"] == "method"


def test_arrow_and_static_calls_are_diff_callers(tmp_path):
    """Card 1458: `$b->calc(1)`, `$b?->calc(1)` and `A::calc(1)` are callers; `.` is string concat."""
    from rco.core import diff
    use = ("<?php\nnamespace Q;\nuse P\\A;\nclass B {\n    function g($a) { return $a->calc(1); }\n"
           "    function h($a) { return $a?->calc(2); }\n    function s() { return A::calc(3); }\n"
           "    function c($x) { return $x . calc; }\n}\n")
    repo, a = fixture.make_repo(tmp_path / "r", {"composer.json": "{}", "s/p/A.php": LIB_V1, "s/q/B.php": use})
    b = fixture.commit(repo, {"s/p/A.php": LIB_SIG})
    by = {c.key: c.callers for c in diff.diff(repo, a, b).changes}
    assert by["method:s/p/A.php:A.calc"] == ("s/q/B.php:5", "s/q/B.php:6", "s/q/B.php:7")
