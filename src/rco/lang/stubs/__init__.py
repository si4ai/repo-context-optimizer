"""Generated stubs and stub files: the links from a contract to the code that uses it (card 1428).

A protoc stub (`x_pb2.py`, `x.pb.go`, `x_pb.js`, `x.pb.h`, ...) or a
GraphQL client that graphql-codegen writes is code no one edits: a change
to its contract (the `.proto`, the `.graphql` schema or operation)
changes it at the next build. A Python stub file (`x.pyi`) is read by type
checkers only, in place of `x.py`. Each needs an edge the importing
language's own rule cannot see. rco.core.edges adds them to every file's
own edges (generated.py has the names, edges.py the rule):

- a committed stub links its contract: `Entity_pb2.py`, `Entity_pb2.pyi`,
  `Entity_pb2_grpc.py`, `entity.pb.go`, `entity_grpc.pb.go`, `entity_pb.js`,
  `entity_pb.d.ts`, `entity.pb.h` and the rest of generated.py's table link
  the `.proto` of the same stem; when several share it, the ones whose
  directories end the same way as the stub's win, else every one;
- a file that names a stub the tree does not hold (built at test time)
  links the contract by the generated name: Python `x_pb2` / `x_pb2_grpc`,
  JS/TS/Ruby `x_pb`, `x_grpc_pb`, `x_grpc_web_pb`, `x_connect`, C/C++
  `x.pb.h`, Go an import of the `.proto`'s `go_package`, Java and Kotlin
  an import under its `java_package`, C# a `using` of its
  `csharp_namespace`, Rust `include_proto!("pkg")` or `"/pkg.rs"` for its
  `package`;
- a GraphQL client links its codegen inputs: each output path a
  graphql-codegen config (`codegen.yml`, `codegen.yaml`, `codegen.json`,
  `codegen.ts`, `codegen.js`, `.graphqlrc.*`, `graphql.config.*`) names under
  `generates` (a directory output: every code file under it) links every
  `.graphql` file its `schema` and `documents` paths and globs match
  (rco.lang.graphql);
- a Python file that imports `x` links `x.pyi` beside `x.py`, and an
  import that only a `.pyi` answers (a compiled module's stub) links it;
- a Python file that runs a type checker (`import mypy`, `mypy.api`,
  `pytest_mypy_plugins`, or `"mypy"`, `"pyright"`, `"basedpyright"`,
  `"pytype"`, `"stubtest"` as a string) links every `.pyi` in the tree.

A contract (rco.registry `contract`: `.proto`, `.graphql`) that no file of
another language reaches selects every test when it changes: its stubs are
built somewhere rco cannot see (a Bazel rule, another repo, a language
whose generated names generated.py does not list). Python stub files are
not contracts: a `.pyi` nothing imports or type-checks changes no test run.

Environment: the stubs come from the protoc and buf versions `probe:proto`
keys (rco.lang.proto.env); graphql-codegen and mypy are packages the
JavaScript and Python locks already key, so no component of their own.
"""
