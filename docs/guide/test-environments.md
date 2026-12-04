# Test environments and the pass record

A tree that passed on Python 3.11 has not passed on Python 3.13. `rco tests --record` therefore names the git tree and a digest of the environment the tests ran in, and `rco tests --passed` uses only records with this run's digest:

    rco-passed-<tree>[-<parent>[-<parent>]]-env<digest>

The digest is 16 hex digits over every component below. `rco tests --record --format json` lists each component with the sha of what it read, so a skip can be audited. A record from another environment, a record with no env part (rco 0.1.x), and every record when this run's environment is not detected give `full`: the usual selection runs, nothing is skipped or narrowed.

## What feeds the digest

Every run: `os`, `arch` and `libc` (Python's `platform` module; musl and non-Linux report no glibc), `os_version` (the macOS and Windows versions, and `ID` and `VERSION_ID` from `/etc/os-release`, so a runner image upgrade that changes the distro release under the same `runs-on` label changes the digest; the kernel from `platform.release()` is not included, because GitHub's pull_request and merge_group jobs often land on different kernel builds of the same image), `container`, `env:RCO_TESTS_LEG`, the matrix leg, and `env:TZ`, `env:LC_ALL` and `env:LANG`: the time zone and the locale change what date, collation and text-encoding tests see in every language. The workflow `rco init --ci-tests` writes sets `RCO_TESTS_LEG` to the whole matrix as JSON, so every matrix key (a feature flag, a tox or nox env, a build tag set) separates legs even when rco cannot see what it changes.

`container` is the image the run is in, read on every run:

- `RCO_CONTAINER_IMAGE`, when set and not empty, names it. It must carry an image digest (`IMAGE@sha256:...` or `sha256:...`): a tag alone (`python:3.12`) can name a rebuilt image with the same text, so a tag-only value is not detected and the tests run. The workflow `rco init --ci-tests` writes has the line, commented out next to a commented `container:`; a container job uncomments both with the same pinned image.
- Otherwise rco checks whether it is in a container: `/.dockerenv`, `/run/.containerenv`, the `container` variable (systemd-nspawn, podman), a container runtime in PID 1's cgroup (docker, kubepods, libpod, crio, containerd, lxc), or `/etc/hostname`, `/etc/hosts` or `/etc/resolv.conf` mounted from a runtime's directory. Inside one, podman's `/run/.containerenv` gives `imageid` (or an `image` with a digest). With none of these, the run is not in a container and the value is `none`, which is a value: the run stays detected and can skip.
- In a container whose image rco cannot name (Docker writes an empty `/.dockerenv`, Kubernetes sets no image variable), `container` is not detected: the record says `envnone` and every test runs. Set `RCO_CONTAINER_IMAGE`, or replace the defaults with `[tests.env] components` without `container` and add the variable you keep the image in as `env:NAME`.

Then, for each language with a source file or a manifest in the tree (not only test files: Rust keeps unit tests inline, Django in `tests.py`; files under `fixtures`, `fixture`, `testdata`, `test_data`, `__fixtures__`, `__snapshots__`, `vendor`, `third_party` and `node_modules` do not count), its runtime probes and its resolved dependencies. A `cmd:` probe runs without a shell in the working tree top and hashes stdout and stderr (without Go's `go: downloading` lines, and with the working tree's absolute path read as `<top>`, so two checkouts of one tree agree). An `env:` variable that is set but empty counts as unset. A lock file at the tree root (the root manifest's own lock, or a workspace's one lock) is already keyed by the tree; a lock in a fixture or in one sub-package is not the project's lock and does not count; Gradle and NuGet keep a lock beside each project (a directory with a build file or project file; for Gradle also a `src/main` or `src/test` source set), so for them the tree keys the dependencies only when every project has its own lock: the root's lock, or one project's, does not stand in for another's. Without a lock that keys them, the language's resolved set is read (Maven, `dotnet restore`, SwiftPM) or its installed set is probed, and a language with neither is not detected.

| Language | Runtime and implementation | Lock in the tree | No lock in the tree |
|---|---|---|---|
| `c` | `cc --version`, `c++ --version` (the compilers on `PATH`: GCC or Clang, and their version), `env:CC`, `env:CXX`, `env:CFLAGS`, `env:CXXFLAGS`, `env:CPPFLAGS`, `env:LDFLAGS` (the compiler and its flags), `env:CPATH`, `env:C_INCLUDE_PATH`, `env:CPLUS_INCLUDE_PATH`, `env:LIBRARY_PATH`, `env:LD_LIBRARY_PATH`, `env:PKG_CONFIG_PATH` (where headers and libraries are found), `env:CMAKE_BUILD_TYPE`, `env:CMAKE_GENERATOR`, `env:CMAKE_TOOLCHAIN_FILE`, `env:CMAKE_PREFIX_PATH`, `env:PKG_CONFIG_LIBDIR`, `env:DEVELOPER_DIR`, `env:SDKROOT` (the Xcode and SDK a macOS build picks), `probe:c` (the `gcc`, `clang` and `pkg-config` versions, each `absent` when not installed; every system library `pkg-config --list-all` names, with its `--modversion`; on macOS the Xcode and SDK versions: `xcodebuild -version`, `xcrun --show-sdk-version`) | `conan.lock`, `vcpkg-lock.json` | not detected: runs. A library with no `.pc` file (a `-lssl` found by path, a `find_package` module) has no listing rco can read, and a header-only or vendored project has none to read; a build directory's `CMakeCache.txt` is outside the tree |
| `cobol` | `cobc --version` (the GnuCOBOL compiler on `PATH`, and its version), `env:COB_COPY_DIR`, `env:COBCPY` (where copybooks are found), `env:COB_LIBRARY_PATH`, `env:COB_PRE_LOAD` (the modules a run loads), `env:COB_CFLAGS`, `env:COB_LDFLAGS`, `env:COB_LIBS`, `env:COB_CONFIG_DIR` (the compile and link settings) | - | - |
| `csharp` | `dotnet --version` (the SDK, after `global.json`), `dotnet --list-runtimes` (the runtimes a test host rolls forward onto), `env:DOTNET_ROLL_FORWARD`, `env:DOTNET_ROLL_FORWARD_TO_PRERELEASE` (which runtime runs the tests), `env:DOTNET_ENVIRONMENT`, `env:ASPNETCORE_ENVIRONMENT` (the host environment, so `appsettings.{Environment}.json`), `env:DOTNET_SYSTEM_GLOBALIZATION_INVARIANT`, `env:DOTNET_SYSTEM_GLOBALIZATION_PREDEFINED_CULTURES_ONLY` (culture data: casing, sorting, formatting), `probe:csharp` (the `dotnet --version` and `dotnet --list-sdks` of the install `DOTNET_ROOT` names, which need not be the `dotnet` on `PATH`, so a `global.json` SDK installed only there is read; not detected when that `dotnet` cannot run), `env:Configuration`, `env:Platform`, `env:TargetFramework`, `env:RuntimeIdentifier` (the properties MSBuild reads from the environment) | `packages.lock.json` in every project's directory | `dotnet restore`, then `dotnet list package --include-transitive --format json` (SDK 7.0.200 or later) for the one root solution, else each project; a restore or list that fails is not detected: runs |
| `css` | nothing: its tests run under another language | - | - |
| `graphql` | nothing: graphql-codegen is a JavaScript package the JS lock already keys | - | - |
| `go` | `go version`, `go env GOOS GOARCH GOAMD64 GOARM64 GOARM GO386 CGO_ENABLED CGO_CFLAGS CGO_CPPFLAGS CGO_CXXFLAGS CGO_FFLAGS CGO_LDFLAGS GOFLAGS GOEXPERIMENT GOFIPS140 CC CXX` (build tags through `GOFLAGS`; `go env -w` settings too), `env:GODEBUG`, `env:GOWORK` | `go.sum` | `go list -m all` (a `go.sum` that `go mod download` wrote but git does not keep lets it list the set); with no `go.sum` entry for a required module it fails, and `go list -deps -test ./...` lists the modules the packages and their tests use: `go test` builds then only when none of them is a module without an entry, and when it fails too `go test` cannot build either, so not detected: runs. A module replaced by a local directory outside the tree (`replace x => ../x`) has its files read by path, size and modification time |
| `java` | `java -version` (the vendor shows GraalVM, Temurin), `probe:java` (`$JAVA_HOME/bin/java -version`, the JDK Gradle and Maven start; the `java -version` of the JDK an `org.gradle.java.home` in the tree's or the Gradle user home's `gradle.properties` names, not detected when it cannot run; the Gradle user home's `gradle.properties` and `init.d` scripts), `env:GRADLE_OPTS`, `env:ORG_GRADLE_PROJECT_*` (every Gradle project property variable), `env:MAVEN_OPTS`, `env:MAVEN_ARGS` | `gradle.lockfile` in every Gradle project's directory | Maven (`pom.xml` at the root): `mvn --version` and `mvn dependency:list` (or `./mvnw`), so a version range that moves reruns; a SNAPSHOT from outside the build, no `mvn`, or Gradle without locks is not detected: runs |
| `js` | `env:NODE_OPTIONS`, `env:NODE_ENV`, `env:NODE_PATH`, `probe:js` (`node --version`, and the `bun` or `deno` version when the tree has `bun.lock`, `bun.lockb`, `bunfig.toml`, `deno.json`, `deno.jsonc` or `deno.lock`; `absent` when that tool is not on `PATH`; with no `node` on `PATH` a tree whose Bun or Deno is on `PATH` reads `node` as `absent` and stays detected, and otherwise it is not detected: runs) | `package-lock.json`, `npm-shrinkwrap.json`, `pnpm-lock.yaml`, `yarn.lock`, `bun.lock`, `bun.lockb`, `deno.lock` | every `package.json` under each `node_modules` (the root's and each workspace package's), read from disk; Yarn Plug'n'Play's `.pnp.cjs` (or `.pnp.data.json`) by content; a package linked from outside the tree (`npm link`, `pnpm link`, a `file:` install) by its files' path, size and modification time |
| `kotlin` | `java -version`, `probe:java`, `env:GRADLE_OPTS`, `env:ORG_GRADLE_PROJECT_*`, `env:MAVEN_OPTS`, `env:MAVEN_ARGS` (the same as `java`; a tree with both reads them once) | `gradle.lockfile` in every Gradle project's directory | as `java`: Maven's `mvn dependency:list`; Gradle without locks is not detected: runs |
| `php` | `php -v`, `php -m` (loaded extensions), every effective ini setting (`php -r "var_export(ini_get_all(null, false));"`: php.ini, `PHPRC`, each file in the scan directory), `env:PHP_INI_SCAN_DIR`, `env:PHPRC`, `env:XDEBUG_MODE`, `env:XDEBUG_CONFIG` | `composer.lock` | `composer show --no-interaction` |
| `proto` | `probe:proto` (`protoc --version` and `buf --version`, or `absent` when the tool is not on PATH; the well-known types beside `protoc`), `env:PROTOC`, `env:PROTOC_INCLUDE` | none: the compilers are keyed by the probe | - |
| `pyi` | nothing: mypy is a Python package the Python probe already keys | - | - |
| `python` | `probe:python` (below), `env:PYTHONHASHSEED`, `env:PYTHONOPTIMIZE`, `env:PYTHONPATH`, `env:PYTEST_ADDOPTS` | none needed: the probe lists the installed set | the same probe |
| `ruby` | `ruby -v`, `env:RUBYOPT`, `env:RUBYLIB`, `env:GEM_HOME`, `env:GEM_PATH`, `env:BUNDLE_WITHOUT`, `env:BUNDLE_WITH`, `env:BUNDLE_PATH`, `env:BUNDLE_GEMFILE`, `env:BUNDLE_*` (every other Bundler setting given as a variable, by name and value), `probe:ruby` (the text of Bundler's `.bundle/config` in the tree and in your home, which `bundle config set --local` writes and git rarely keeps) | `Gemfile.lock` | `gem list`, and `bundle list` when the tree has a `Gemfile` or `gems.rb` (the gems in `vendor/bundle` or `BUNDLE_PATH`) with the files (path, size, modification time) of each gem Bundler loads from a directory outside the tree, a `path:` gem or a `bundle config local.NAME` checkout; not detected when `bundle list` fails |
| `rust` | `rustc -vV` (version, host triple, LLVM); the flags cargo hands rustc and rustdoc: `env:RUSTFLAGS`, `env:CARGO_ENCODED_RUSTFLAGS`, `env:CARGO_BUILD_RUSTFLAGS`, `env:RUSTDOCFLAGS`, `env:CARGO_ENCODED_RUSTDOCFLAGS`, `env:CARGO_BUILD_RUSTDOCFLAGS`; the target and compiler: `env:CARGO_BUILD_TARGET`, `env:CARGO_BUILD_RUSTC`, `env:CARGO_BUILD_RUSTC_WRAPPER`, `env:CARGO_BUILD_RUSTC_WORKSPACE_WRAPPER`, `env:RUSTC`, `env:RUSTC_WRAPPER`, `env:RUSTC_WORKSPACE_WRAPPER`, `env:RUSTC_BOOTSTRAP`, `env:RUSTUP_TOOLCHAIN`; per-target settings, profiles and unstable flags: `env:CARGO_TARGET_*_*`, `env:CARGO_PROFILE_*`, `env:CARGO_UNSTABLE_*`; `probe:rust`: cargo's config files outside the tree (`.cargo/config.toml` and `.cargo/config` in the top and every directory above it, and in `$CARGO_HOME`, by place and bytes, not by absolute path; with one present, a flag variable set but empty is told apart from unset, since cargo then ignores `build.rustflags`) | `Cargo.lock` | `cargo metadata --format-version 1 --quiet`: the resolved set, from a `Cargo.lock` git does not keep or, with none, the one it writes as `cargo test` would; when it fails (offline with an empty registry cache), not detected: runs |
| `sfc` | nothing of its own: Vue, Svelte and Astro components are never test files; the JS/TS test files that import them run under the `js` row, so `node --version` and the JS/TS locks key them | - | - |
| `sh` | nothing: rco has no test file pattern for shell, so shell scripts run under another language's tests (add `cmd:bash --version` when they matter) | - | - |
| `sql` | nothing: `rco verify --schema` reads SQL; its tests run under another language | - | - |
| `stubs` | nothing: the generated-stub helper (`rco.lang.stubs`), not a language; the proto and pyi rows cover the digest | - | - |
| `swift` | `swift --version` (the Swift and Xcode toolchain), `probe:swift` (on macOS `xcodebuild -version` and `xcrun --show-sdk-version`, each `absent` when missing: the Xcode and its SDK), `env:DEVELOPER_DIR`, `env:SDKROOT` | `Package.resolved` | `swift package resolve`, then the pins of the `Package.resolved` it writes (revision, version or branch); a package without `Package.swift` at the root (an Xcode project, CocoaPods) is not detected: runs |
| `docker` | `probe:docker`: in a container, or when the tests run in containers, every base image the tree's Dockerfiles and Compose files name, by digest, and when the tests run in containers the engine and Compose versions (see [Docker base images](#docker-base-images)); otherwise a fixed value | - | - |
| `terraform` | `terraform version -json` (the CLI version and platform; OpenTofu alone has no `terraform` on `PATH`: not detected, runs), `env:TF_CLI_ARGS`, `env:TF_CLI_ARGS_*` (flags every command or one command gets), `env:TF_VAR_*` (input variables), `env:TF_WORKSPACE`, `env:TF_CLI_CONFIG_FILE`, `probe:terraform`: the modules from outside the tree (see [Terraform modules](#terraform-modules)) | `.terraform.lock.hcl` in every module a test file runs against (the root when no test file is in the tree) | not detected: runs (the providers a range picks are not in the tree) |

`probe:python` runs one script in every interpreter the tests may run in: `python` on `PATH` (`python3` when there is no `python`), and each in-tree virtual environment (`.venv`, `venv`, `.tox/*`, `.nox/*`; where uv, tox and nox put them). For each it hashes:

- the implementation, `sys.version` and `sys.flags`;
- the installed distributions the project can import, as `name==version`: the closure of the requirements the tree declares (`pyproject.toml` `[project]` name, dependencies, optional dependencies, `[dependency-groups]`, Poetry dependencies and groups; `setup.cfg`; `requirements*.txt` and `requirements/*.txt` with their `-r` includes; `Pipfile`), editable installs from the tree, pytest and every pytest plugin. Installing a package outside that closure does not change the digest. A tree that declares none of these keys, in an interpreter outside the tree, the closure of the distributions its own files import (`import` and `from` lines in `.py`, `.pyi`, `.pyx`, and doctest `>>>` lines in `.rst`, `.md` and `.txt`), with each editable install, each distribution that registers a plugin entry point, and pytest; an import no distribution provides is listed as in the tree, the standard library, a file by content, or missing, so installing it later reruns. Installing a package nothing imports does not change the digest. That tree lists every installed distribution when a file loads a module by a name in a string (`importlib.import_module`, `__import__`, `pytest_plugins`, `entry_points()`, or `-p NAME` and `required_plugins` in the pytest configuration), and in an in-tree virtual environment, which holds only what was installed for the project. A `pyproject.toml` the interpreter cannot parse (no `tomllib` before 3.11) lists every installed distribution;
- every `.pth` file and `sitecustomize` / `usercustomize` module, by content;
- the files of each editable install and each `PYTHONPATH` directory outside the working tree (a sibling package installed with `pip install -e ../lib`, or a legacy `.pth` path entry), by path, size and modification time.

The probes run the program first on `PATH`, which in the generated workflow is the matrix leg's runtime. A probe that is missing, exits nonzero or times out (120 s) makes the environment not detected: the record says `envnone`, and no record skips a run there.

## Language matrix

`tests/ci/test_env_matrix.py` checks the inventory above for every shipped language (a registry spec or a `src/rco/lang` package), one case per language and component. Each change case records a green tree, changes one component, and asserts that the record key changes (the digest, or the tree for a lock file kept in git) and that `rco tests --passed` does not skip. `same_env_skips` asserts that an unchanged environment does skip. The probes, the platform and the environment variables are faked, so each case moves exactly one thing. `test_x_reply_python_311_pass_does_not_skip_on_313` is the named regression for the question on the RCO post.

| Language | `same_env_skips` | `runtime` | `implementation` | `runtime_var` | `os` | `arch` | `libc` | `os_version` | `container` | `lock_in_tree` | `installed_set` | `matrix_leg` | `env_var` | `undetectable` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `c` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes (not detected: runs) | yes | yes | yes |
| `cobol` | yes | yes | n/a (one implementation probed) | yes | yes | yes | yes | yes | yes | n/a (no lock) | n/a (no lock) | yes | yes | yes |
| `csharp` | yes | yes | n/a (one implementation probed) | yes | yes | yes | yes | yes | yes | yes | yes (`dotnet list package`) | yes | yes | yes |
| `css` | yes | n/a (no runtime of its own) | n/a | n/a (no default variable) | yes | yes | yes | yes | yes | n/a (no lock) | n/a (no dependencies) | yes | yes | yes (a configured probe that fails) |
| `go` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes |
| `graphql` | yes | n/a (no runtime of its own) | n/a | n/a (no default variable) | yes | yes | yes | yes | yes | n/a (no lock) | n/a (no dependencies) | yes | yes | yes (a configured probe that fails) |
| `java` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes (Maven `dependency:list`) | yes | yes | yes |
| `js` | yes | yes | n/a (Node probed; the Bun and Deno versions come from `probe:js`) | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes |
| `kotlin` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes (Maven `dependency:list`) | yes | yes | yes |
| `php` | yes | yes | n/a (one implementation probed) | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes |
| `proto` | yes | n/a (compiler cases in tests/lang/proto/test_env.py) | n/a | n/a (see test_env.py) | yes | yes | yes | yes | yes | n/a (no lock) | n/a (no dependencies) | yes | yes | yes (a configured probe that fails) |
| `pyi` | yes | n/a (no runtime of its own) | n/a | n/a (no default variable) | yes | yes | yes | yes | yes | n/a (no lock) | n/a (no dependencies) | yes | yes | yes (a configured probe that fails) |
| `python` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes |
| `ruby` | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes |
| `rust` | yes | yes | n/a (one implementation probed) | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes | yes |
| `sfc` | yes | n/a (no runtime of its own: its tests are JS/TS files) | n/a | n/a (no default variable) | yes | yes | yes | yes | yes | n/a (no lock) | n/a (no dependencies) | yes | yes | yes (a configured probe that fails) |
| `sh` | yes | n/a (no shell test pattern) | n/a | n/a (no default variable) | yes | yes | yes | yes | yes | n/a (no lock) | n/a (no dependencies) | yes | yes | yes (a configured probe that fails) |
| `sql` | yes | n/a (no runtime of its own) | n/a | n/a (no default variable) | yes | yes | yes | yes | yes | n/a (no lock) | n/a (no dependencies) | yes | yes | yes (a configured probe that fails) |
| `swift` | yes | yes | n/a (one implementation probed) | yes | yes | yes | yes | yes | yes | yes | yes (`swift package resolve` pins) | yes | yes | yes |
| `terraform` | yes | yes | n/a (one implementation probed) | yes | yes | yes | yes | yes | yes | yes | yes (not detected: runs) | yes | yes | yes |
| `docker` | yes | n/a (base image cases below) | n/a | n/a (no default variable) | yes | yes | yes | yes | yes | n/a (no lock) | n/a (no dependencies) | yes | yes | yes (a configured probe that fails) |

`n/a` means the component does not exist for that language with the defaults; `test_docs_matrix_matches` fails when this table and the test disagree. `runtime_var` sets each `env:` variable in the language's defaults, one at a time, and asserts that each changes the digest. `installed_set` for a language with no installed-set probe asserts that the environment is not detected (`envnone`) and the tests run; for Java, Kotlin, C# and Swift it commits the build manifest (`pom.xml`, a `.csproj`, `Package.swift`) and moves the resolved set the build tool reports. Named cases next to the matrix cover a lock in every Gradle and NuGet project, JAVA_HOME's JDK, `ORG_GRADLE_PROJECT_*` and the Gradle user home, Maven SNAPSHOTs, `dotnet list` problems and Swift pins.

How Validator reruns it:

    python -m pytest tests/ci/test_env_matrix.py -q

Mutation check: drop one component from one language's `TestEnv` in `src/rco/registry.py` (a runtime probe, its lock files, its installed probe), or one entry of `COMMON` in `src/rco/ci/env.py`. At least one matrix case must fail for each such mutant. The matrix cases are built from the registry's own list, so a dropped component also drops its case; what catches the drop is the default inventory written out in the test file (`INVENTORY`, `INVENTORY_COMMON`, `INVENTORY_LOCKS`, `INVENTORY_INSTALLED`), plus one test per runtime command (`php -m`, `dotnet --list-runtimes`, `go env`, ...) and one for each installed-set command (`go list -m all`, `composer show`, `cargo metadata`) that changes that output alone and asserts the digest moves. A component added to the registry needs no change there; one removed from it fails.

## What is not detected

These change test results but are not in the default digest. Add them in `rco.toml` when they matter, or let the matrix leg carry them:

- Another runtime than the default probe: a JDK that Gradle's toolchains resolve or download on their own (`java { toolchain { languageVersion = ... } }`; the JDK a `org.gradle.java.home` names is read, card 1442). A tree with Bun or Deno files (`bun.lock`, `deno.json`) also has that tool's version read; a runner with no `node` stays detected when that tool is on `PATH` (card 1440), and a Bun-only tree with none of those files is not detected (`node --version` fails): add `bunfig.toml`, or replace the defaults with `[tests.env] components`.
- A Gradle build without locks (add `dependencyLocking` and commit every project's `gradle.lockfile`), Maven plugin versions the POM does not pin beyond what `mvn --version` implies, and locks that a build configures for some configurations only.
- MSBuild reads every environment variable as a property. `Configuration`, `Platform`, `TargetFramework` and `RuntimeIdentifier` are in the defaults; add any other your build reads (`env:VersionSuffix`).
- JavaScript: the installed set is what is in `node_modules` (name and version of each package). A package linked from a sibling directory outside the tree (`npm link`, `pnpm link`) is read by its files' path, size and modification time, and Yarn Plug'n'Play by its `.pnp.cjs` (card 1440); a linked package's own `node_modules` is not read, and a Plug'n'Play cache entry is keyed by the version and checksum the map names. Other variables that change test output (`BABEL_ENV`, `TZ`, `FORCE_COLOR`, `npm_config_*`, `JEST_*`) are `env:NAME` additions.
- Ruby: a gem Bundler loads from a path or a git checkout outside the tree is read by its files' path, size and modification time (card 1442) only when the tree has no `Gemfile.lock`; with one, the tree keys the resolved set and a path gem's edits are not seen. A gem directory with more than 50,000 files is not detected: runs.
- PHP: `-d` options on the command line that runs the tests (`php -d zend.assertions=1 vendor/bin/phpunit`) are not visible; give them as an `env:NAME` or in the matrix leg. `XDEBUG_MODE` set in a `phpunit.xml` `<php><env>` element is read from the file, which the tree keys.
- Native and system libraries that a build links without a `pkg-config` file: `cmd:openssl version`. For C and C++ tests the compilers on `PATH` (`cc`, `c++`, `gcc`, `clang`), the libraries `pkg-config` lists and the flag and search-path variables are in the defaults; a compiler a build file picks by path (`CMAKE_C_COMPILER=/opt/gcc-14/bin/gcc` in a cache outside the tree) is not.
- Cargo features, `cargo +TOOLCHAIN` and `cargo --config`, Go build tags and `go test -race`, Python extras and test-only environment variables given on a command line rather than through a matrix key: `env:NAME` for each. For Go (card 1439), set the flags through `GOFLAGS` (`GOFLAGS=-race`, `GOFLAGS=-tags=integration`), which the `go env` probe reads, or keep the `go test` command in a workflow or `Makefile`: those are in the tree, and changing them runs every test.
- A lock file the install writes and git does not keep: `file:PATH`.
- Services the tests talk to (a database or browser version): `cmd:` or `env:` for the version you pin.

## Untested

These items are in the default digest (or the probe that feeds it) but have no
test that runs the real tool. This box and the Ubuntu CI runners do not have
them. A faked command is not a substitute. Each line is the reason:

- The Xcode SDK (`xcodebuild -version`, `xcrun --show-sdk-version`) for Swift
  and C: this box and the Ubuntu runners are not macOS, so `probe:swift` and
  the Xcode part of `probe:c` only have a test for the off-macOS value
  (`not macOS`).
- A .NET SDK via `DOTNET_ROOT` (`probe:csharp`: that install's
  `dotnet --version` and `dotnet --list-sdks`): no `dotnet` on this box or the
  Ubuntu runners. The `DOTNET_ROOT` unset value is tested. The MSBuild
  properties `Configuration`, `Platform`, `TargetFramework` and
  `RuntimeIdentifier` are pinned by name in the default inventory; their
  effect on a live C# digest is untested for the same reason.
- `clang` when it is installed: no `clang` on this box or, typically, the
  Ubuntu runners. The probe's `absent` value is tested.
- A Ruby gem Bundler loads from a path or a git checkout outside the tree
  (the files of that directory, when the tree has no `Gemfile.lock`): no
  Bundler (`bundle`) on this box. `env:BUNDLE_*` is tested with a real `ruby`.

The JDK an `org.gradle.java.home` names, `gcc`, `pkg-config` and its library
list, and `env:BUNDLE_*` have tests that run the real tools this box has.

The `gcc` and `pkg-config` test skips itself when either cannot be run. On the
Windows CI job `pkg-config` is a name on `PATH` that the process cannot execute,
so the real `gcc` and `pkg-config` probe is untested on Windows. The JDK test
runs there with the real JDK.


## rco.toml

`rco init` writes the defaults for the languages in the repo, commented out:

```toml
[tests.env]
add = ["cmd:gcc --version", "env:MY_FLAG"]   # added to the defaults
# components = ["os", "arch", ...]           # or the whole list, replacing them
```

A component is `os`, `arch`, `libc`, `os_version`, `container`, `cmd:ARGV`, `env:NAME` (unset is its own value; empty counts as unset; a NAME with `*` is a pattern such as `env:CARGO_PROFILE_*` or `env:ORG_GRADLE_PROJECT_*`, and every set variable it matches is hashed with its value), `file:PATH` (under the working tree top; missing is not detected), `lock:LANG` or `probe:LANG` (a language's own probe function). Anything else is a usage error (exit 2).

## Matrix

The generated `.github/workflows/rco-tests.yml` runs a matrix of `os` and `python-version` (one leg, `ubuntu-latest` and `3.12`, until you add more). Each leg records its own tree and digest after its tests pass, and each leg reads back only records with its own digest, so a 3.11 pass never skips 3.13. A check that requires the job by name now requires `tests (ubuntu-latest, 3.12)`, one name per leg.

## Docker base images

`probe:docker` reads the base images when a Dockerfile or Compose file is in the tree:

- Outside a container (`container` is `none`) its value is fixed, so a repo whose Dockerfile only builds a deploy image keeps skipping on a plain runner. When the tests run in containers (the CI config, the top-level Makefile or a test file names `docker`, `podman`, `buildah`, `kaniko` or `testcontainers`, the same rule as `rco tests`), the images are read on a plain runner too: a job that runs `docker compose run tests` is in no container itself, but its tests are.
- In a container, every image ref is read: each `FROM` that is not an earlier stage or `scratch` (global `ARG` defaults filled in), and each Compose service `image` with no `build`. Files under the fixture and vendored directories above do not count.
- A ref with `@sha256:` is pinned and needs no tool. A ref with a tag (or none) is resolved to its digest by `crane digest`, then `skopeo inspect`, then `docker buildx imagetools inspect`, the first that answers; a base image bump under the same tag then changes the digest, and the tests run.
- A ref no tool resolves, or one with a variable no `ARG` default fills, makes the environment not detected: the tests run. Pin the image (`FROM python:3.12@sha256:...`) or put `crane` on the job's `PATH`.

- When the tests run in containers, the engine version (`docker version --format {{.Server.Version}}`) and, with a Compose file in the tree, the Compose version (`docker compose version --short`) are read too (card 1430). No `docker` on `PATH` (a podman-only runner) is not detected: the tests run.
- Compose `x-` blocks shared with anchors and merge keys (`<<: *common`, `build: *build`) count as if written in each service.

The `docker_*` tests in `tests/ci/test_env_matrix.py` cover a tag bump, no resolver, the resolver order, a pinned ref with a Compose service image, a run outside a container, an unfilled variable, the tests run in Compose from a plain runner (an image, engine or Compose version change) and no engine.

## Terraform modules

`probe:terraform` keys the modules a configuration loads from outside the tree:

- A local source (`./`, `../`) is in the tree. A registry module with an exact `version` (`5.1.0`, `= 5.1.0`) and a git source pinned to a full commit (`?ref=` and 40 hex digits) are their own identity. With only these, the value is fixed.
- Any other remote source (a version range or none, a branch or tag, an archive or bucket URL) is keyed by `.terraform/modules/modules.json`, which `terraform init` writes in the directory it ran in: each module a test file runs against, else the tree root. With no modules.json there, it is not detected: the tests run.
- Files under the fixture and vendored directories above do not count.

`tests/lang/terraform/test_env.py` covers the pin rules, a range keyed by modules.json, a missing modules.json, and a fixture module.
