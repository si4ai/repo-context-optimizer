"""External imports of one PHP file (rco.lang.php.edges, card 1623)."""
from rco.core.edges import file_externals, repo_facts


def _ext(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_externals(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_php_externals_are_the_vendor_heads_no_psr4_prefix_or_declaration_answers_to():
    files = {"composer.json": '{"autoload": {"psr-4": {"App\\\\": "src/"}}}',
             "src/Util.php": "<?php\nnamespace App;\nclass Util {}\n",
             "src/Run.php": ("<?php\nnamespace App;\nuse App\\Util;\nuse Illuminate\\Support\\Facades\\DB;\n"
                             "use Firebase\\JWT\\JWT;\nuse PDO;\nuse function Symfony\\Component\\String\\u;\n"
                             "use GuzzleHttp\\{Client, Psr7\\Request};\nclass Run {}\n")}
    assert _ext(files, "src/Run.php") == ("Firebase\\JWT", "GuzzleHttp", "GuzzleHttp\\Psr7", "Illuminate\\Support",
                                          "PDO", "Symfony\\Component")
