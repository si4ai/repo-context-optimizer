"""Swift: the code contract, import edges and test rules.

Edges: modules and SwiftPM. Package.swift is read as text (no Swift is
run): each `.target`, `.testTarget`, `.executableTarget`, `.macro` and
`.plugin` maps its name to its `path:` (default Sources/<Target>, Tests/<Target>
for a test target), and a file belongs to the target whose directory holds
it. A file with no target (an Xcode project with no Package.swift) belongs
to its top-level folder, best effort. Files of one module need no import,
so a file gets an edge to each file of its own module that declares a
top-level name it uses (not `private` or `fileprivate`). `import M` adds
the files of module M that declare a public name the file uses;
`@testable import M` also counts internal names.
"""
from __future__ import annotations

from rco.lang.spec import Language
from rco.lang.swift.edges import _swift, index
from rco.lang.swift.extract import SWIFT_EXT, SwiftExtractor


def is_test(parts: list[str]) -> bool:  # SwiftPM Tests/, a *Tests target folder, and *Tests names
    name, dirs = parts[-1], parts[:-1]
    return (name.removesuffix(".swift").endswith(("Test", "Tests", "Spec"))
            or any(d in ("Tests", "tests", "Test", "test") or d.endswith("Tests") for d in dirs))


LANGUAGE = Language(
    name="swift", exts=SWIFT_EXT, extractor=SwiftExtractor(), index=index, edges=_swift,
    manifests=("Package.swift",), is_test=is_test,
    build_files=("Package.swift", "Package.resolved", "Package@swift-*.swift", "Podfile",
                 "Podfile.lock", "*.podspec", "project.pbxproj"),
    decls=(r"^[ \t]*(?:[\w@()]+[ \t]+)*func[ \t]+{n}\s*[(<]",
           r"^[ \t]*(?:[\w@()]+[ \t]+)*(?:class|struct|enum|protocol|actor|typealias|var|let)[ \t]+{n}\b"),
    fn_words={"swift": ""},
)
