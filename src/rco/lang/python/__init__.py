"""Python: the code contract (ast), routes and CLI frameworks, import edges and test rules.

Edges: `import` and `from ... import`, relative ones too, resolved by dotted
module name to an in-repo file (rco.lang.python.edges). Names resolve the
same way in references and the call graph (`dotted`). Tests follow pytest's
default python_files. Entry points are [project.scripts] in pyproject.toml
and a package's __main__.py.
"""
from __future__ import annotations

from rco.lang.python.cli import CliExtractor
from rco.lang.python.edges import _dotted_index, _package_of, byte_edges, index
from rco.lang.python.entries import PYPROJECT, entry_points
from rco.lang.python.extract import PythonExtractor, module_name
from rco.lang.python.routes import RoutesExtractor
from rco.lang.spec import Language


def is_test(parts: list[str]) -> bool:
    name = parts[-1]  # pytest's default python_files
    return name.startswith("test_") or name.endswith("_test.py")


LANGUAGE = Language(
    name="python", exts=(".py",), extractor=PythonExtractor(), index=index, byte_edges=byte_edges,
    extractors=(CliExtractor(), RoutesExtractor()), is_test=is_test,
    build_files=("pyproject.toml", "setup.cfg", "setup.py", "tox.ini", "pytest.ini", "noxfile.py",
                 ".coveragerc", "sitecustomize.py", "Pipfile", "Pipfile.lock", "poetry.lock",
                 "uv.lock", "requirements*.txt", "requirements*.in", "constraints*.txt",
                 "constraints*.in"),
    entry_points=entry_points, side_files=(PYPROJECT,),
    dotted=True, module_name=module_name, module_index=_dotted_index, package_of=_package_of,
)
