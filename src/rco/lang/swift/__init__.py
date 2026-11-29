"""Swift: extract.py and edges.py (card 1367). The LANGUAGE spec is in rco.registry (see rco.lang).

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
