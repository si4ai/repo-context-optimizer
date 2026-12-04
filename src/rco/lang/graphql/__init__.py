"""GraphQL: `.graphql`, `.gql` and `.graphqls` files (extract.py, edges.py). The LANGUAGE spec is in rco.registry.

A minimal contract index, not full GraphQL Trees: each top-level
definition is one node by name, `type`, `input`, `interface`, `enum`,
`union`, `scalar` and `directive` as a CLASS (kind attr), `extend type X`
as a CLASS named `extend X`, each operation (`query`, `mutation`,
`subscription`) and `fragment` as a FUNCTION (kind attr). Fields are not
extracted. A file the scanner cannot read still shows by path.

Edges: `#import "./x.graphql"` (graphql-import and graphql-tag/loader)
resolves against the file's own directory. The link from a schema or an
operation to the client graphql-codegen writes from it, and on to the code
that imports that client, is in rco.lang.stubs (the codegen config is read
here: `generated`).

Tests: a `.graphql` file is a contract (rco.registry `contract`): a change
that no file of another language reaches selects every test.
"""
