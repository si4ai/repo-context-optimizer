"""External imports of one C file (rco.lang.c.edges, card 1623)."""
from rco.core.edges import file_externals, repo_facts


def _ext(files, path):
    srcs = {p: v.encode() for p, v in files.items()}
    return file_externals(path, srcs[path], repo_facts(frozenset(srcs), srcs))


def test_c_externals_are_the_angle_headers_no_repo_file_answers_to():
    files = {"include/mylib.h": "int f(void);\n",
             "src/main.c": ('#include <stdio.h>\n#include <sys/socket.h>\n#include <boost/asio/ip/tcp.hpp>\n'
                            '#include "mylib.h"\n#include "missing.h"\n#include <mylib.h>\n// #include <hidden.h>\n')}
    assert _ext(files, "src/main.c") == ("boost/asio", "stdio.h", "sys/socket.h")
