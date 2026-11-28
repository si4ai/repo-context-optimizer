"""Phase 2 step 2: import edges resolve to in-repo modules only."""
from rco.core.imports import module_edges
from rco.core.model import Module


def test_module_edges_excludes_self_and_external():
    mods = (Module("src/app", ("src/app/__init__.py", "src/app/cli.py")),
            Module("src/app/core", ("src/app/core/__init__.py", "src/app/core/engine.py")),
            Module("src/app/util", ("src/app/util/__init__.py", "src/app/util/helpers.py")))
    src = {"src/app/__init__.py": b"", "src/app/cli.py": b"from app import core\nimport os\n",
           "src/app/core/__init__.py": b"", "src/app/core/engine.py": b"from ..util import helpers\n",
           "src/app/util/__init__.py": b"", "src/app/util/helpers.py": b"from . import helpers\n"}
    assert module_edges(mods, src) == {"src/app": ("src/app/core",),
                                       "src/app/core": ("src/app/util",), "src/app/util": ()}
