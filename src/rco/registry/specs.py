from __future__ import annotations

from rco.lang.c.edges import MANIFEST_SUFFIXES as C_MANIFEST_SUFFIXES
from rco.lang.c.edges import MANIFESTS as C_MANIFESTS
from rco.lang.c.edges import TEST_PATTERNS as C_TEST_PATTERNS
from rco.lang.c.testfns import TEST_FNS as C_TEST_FNS
from rco.lang.c.edges import _c as c_edges
from rco.lang.c.edges import _c_externals as c_externals
from rco.lang.c.edges import index as c_index
from rco.lang.c.cli import CCliExtractor
from rco.lang.c.extract import C_EXT, CExtractor
from rco.lang.csharp.edges import _cs as csharp_edges
from rco.lang.csharp.edges import _cs_externals as csharp_externals
from rco.lang.csharp.edges import index as csharp_index
from rco.lang.csharp.cli import CSharpCliExtractor
from rco.lang.csharp.http import CSharpHttpExtractor
from rco.lang.csharp.extract import CSharpExtractor
from rco.lang.csharp.testfns import TEST_FNS as CSHARP_TEST_FNS
from rco.lang.cobol.edges import TEST_PATTERNS as COBOL_TEST_PATTERNS
from rco.lang.cobol.edges import _cobol as cobol_edges
from rco.lang.cobol.edges import calls as cobol_calls
from rco.lang.cobol.edges import index as cobol_index
from rco.lang.cobol.extract import COBOL_EXT, CobolExtractor
from rco.lang.docker.edges import calls as docker_calls
from rco.lang.docker.edges import edges as docker_edges
from rco.lang.docker.edges import externals as docker_externals
from rco.lang.docker.edges import index as docker_index
from rco.lang.docker.env import probe as docker_probe
from rco.lang.docker.extract import DockerExtractor
from rco.lang.docker.parse import NAMES as DOCKER_NAMES
from rco.lang.css.edges import _css as css_edges
from rco.lang.css.edges import _css_externals as css_externals
from rco.lang.css.edges import calls as css_calls
from rco.lang.css.edges import index as css_index
from rco.lang.css.extract import CSS_EXT, CssExtractor
from rco.lang.go.edges import _go as go_edges
from rco.lang.go.edges import _go_externals as go_externals
from rco.lang.graphql.edges import CODEGEN_NAMES
from rco.lang.graphql.edges import _graphql as graphql_edges
from rco.lang.graphql.edges import _graphql_externals as graphql_externals
from rco.lang.graphql.edges import index as graphql_index
from rco.lang.graphql.extract import GRAPHQL_EXT, GraphqlExtractor
from rco.lang.go.edges import index as go_index
from rco.lang.go.cli import GoCliExtractor
from rco.lang.go.http import GoHttpExtractor
from rco.lang.go.extract import GO_EXT, GoExtractor
from rco.lang.go import env as go_env
from rco.lang.java.edges import _java as java_edges
from rco.lang.java.edges import _java_externals as java_externals
from rco.lang.java.edges import index as java_index
from rco.lang.java.cli import JavaCliExtractor, KotlinCliExtractor
from rco.lang.java.http import JavaHttpExtractor, KotlinHttpExtractor
from rco.lang.java.extract import JavaExtractor
from rco.lang.js.edges import _js as js_edges
from rco.lang.js.edges import _js_externals as js_externals
from rco.lang.js.edges import index as js_index
from rco.lang.js import envprobe as js_env
from rco.lang.js.cli import JsCliExtractor
from rco.lang.js.http import JsHttpExtractor
from rco.lang.js.extract import JS_EXT, JsExtractor
from rco.lang.kotlin.edges import _kt as kotlin_edges
from rco.lang.kotlin.edges import _kt_externals as kotlin_externals
from rco.lang.kotlin.edges import index as kotlin_index
from rco.lang.kotlin.extract import KotlinExtractor
from rco.lang.java.testfns import TEST_FNS as JAVA_TEST_FNS
from rco.lang.kotlin.testfns import TEST_FNS as KOTLIN_TEST_FNS
from rco.lang.php.edges import _php as php_edges
from rco.lang.php.edges import _php_externals as php_externals
from rco.lang.php.edges import index as php_index
from rco.lang.php.cli import PhpCliExtractor
from rco.lang.php.http import PhpHttpExtractor
from rco.lang.php.extract import PhpExtractor
from rco.lang.php.testfns import TEST_FNS as PHP_TEST_FNS
from rco.lang.proto.edges import _proto as proto_edges
from rco.lang.proto.edges import _proto_externals as proto_externals
from rco.lang.proto.edges import index as proto_index
from rco.lang.proto.env import probe as proto_probe
from rco.lang.proto.extract import PROTO_EXT, ProtoExtractor
from rco.lang.python.click import ClickExtractor
from rco.lang.python.cli import CliExtractor
from rco.lang.python.edges import _dotted_index, _package_of, byte_edges as python_byte_edges
from rco.lang.python.edges import index as python_index
from rco.lang.python.edges import file_externals as python_externals
from rco.lang.python.entries import PYPROJECT, entry_points as python_entry_points
from rco.lang.python.extract import PythonExtractor
from rco.core.module_name import module_name
from rco.lang.python.routes import RoutesExtractor
from rco.lang.ruby.edges import MANIFEST_SUFFIXES as RUBY_MANIFEST_SUFFIXES
from rco.lang.ruby.edges import MANIFESTS as RUBY_MANIFESTS
from rco.lang.ruby.edges import _ruby as ruby_edges
from rco.lang.ruby.edges import _rb_externals as ruby_externals
from rco.lang.ruby.edges import calls as ruby_calls
from rco.lang.ruby.edges import index as ruby_index
from rco.lang.ruby import envprobe as ruby_env
from rco.lang.ruby.cli import RubyCliExtractor
from rco.lang.ruby.http import RubyHttpExtractor
from rco.lang.ruby.extract import RUBY_EXT, RubyExtractor
from rco.lang.ruby.testfns import TEST_FNS as RUBY_TEST_FNS
from rco.lang.rust.edges import _rs as rust_edges
from rco.lang.rust.edges import _rs_externals as rust_externals
from rco.lang.rust.edges import index as rust_index
from rco.lang.rust.env import cargo_config
from rco.lang.rust.cli import RustCliExtractor
from rco.lang.rust.http import RustHttpExtractor
from rco.lang.rust.extract import RUST_EXT, RustExtractor
from rco.lang.sfc.blocks import SFC_EXT
from rco.lang.sfc.select import changed as sfc_changed, script_text as sfc_script_text
from rco.lang.sfc.edges import _sfc as sfc_edges
from rco.lang.sfc.edges import _sfc_externals as sfc_externals
from rco.lang.sfc.edges import index as sfc_index
from rco.lang.sfc.cli import SfcCliExtractor
from rco.lang.sfc.extract import SfcExtractor
from rco.lang.sfc.http import SfcHttpExtractor
from rco.lang.sh.testfns import TEST_FNS as SH_TEST_FNS
from rco.lang.sh.edges import TEST_PATTERNS as SH_TEST_PATTERNS
from rco.lang.sh.edges import calls as sh_calls
from rco.lang.sh.edges import edges as sh_edges
from rco.lang.sh.edges import index as sh_index
from rco.lang.sh.cli import ShellCliExtractor
from rco.lang.sh.edges import _sh_externals as sh_externals
from rco.lang.sh.extract import SH_EXT, ShellExtractor
from rco.lang.spec import Language, TestEnv, TestPatterns
from rco.lang.sql.edges import TEST_PATTERNS as SQL_TEST_PATTERNS
from rco.lang.sql.edges import _sql as sql_edges
from rco.lang.sql.edges import index as sql_index
from rco.lang.sql.extract import SqlExtractor
from rco.lang.stubs.edges import index as stubs_index
from rco.lang.pyi.extract import PYI_EXT, PyiExtractor
from rco.lang.swift.edges import _swift as swift_edges
from rco.lang.swift.edges import _swift_externals as swift_externals
from rco.lang.swift.edges import index as swift_index
from rco.lang.swift.cli import SwiftCliExtractor
from rco.lang.swift.http import SwiftHttpExtractor
from rco.lang.swift.extract import SWIFT_EXT, SwiftExtractor
from rco.lang.swift.testfns import TEST_FNS as SWIFT_TEST_FNS
from rco.lang.swift import testenv as swift_testenv
from rco.lang.terraform import env as terraform_env
from rco.lang.terraform.edges import calls as terraform_calls
from rco.lang.terraform.edges import edges as terraform_edges
from rco.lang.terraform.edges import externals as terraform_externals
from rco.lang.terraform.edges import index as terraform_index
from rco.lang.terraform.extract import TerraformExtractor

from .test_envs import DOC_STYLES, _no_calls, PY_ENV, JVM_ENV, CSHARP_ENV, GO_RUNTIME, RUST_RUNTIME, COBOL_ENV, JS_DECLS, C_ENV

# Per-language overrides on the Language defaults (rco.lang.spec). Extractors
# and edge rules stay in the language folder; this table holds the rest.
_SPECS: tuple[Language, ...] = (
    Language(
        # headers give the Tree; includes and same-stem files give the edges (rco.lang.c)
        name="c", exts=C_EXT, extractor=CExtractor(), extractors=(CCliExtractor(),), index=c_index, edges=c_edges, externals=c_externals,
        doc_comments=DOC_STYLES["c"],
        test_env=C_ENV, manifests=C_MANIFESTS, manifest_suffixes=C_MANIFEST_SUFFIXES,
        test_fns=C_TEST_FNS,
        is_test=TestPatterns(C_TEST_PATTERNS),
        build_files=("CMakeLists.txt", "*.cmake", "CMakePresets.json", "meson.build", "meson_options.txt",
                     "meson.options", "configure.ac", "Makefile.am", "Makefile.in", "GNUmakefile", "makefile", "*.mk",
                     "conanfile.txt", "conan.lock", "vcpkg.json", "vcpkg-lock.json"),
        decls=(r"^[ \t]*(?:(?!return\b|else\b|case\b|goto\b|new\b|delete\b|throw\b)[^\s(){};=]+[ \t*&]+)+"
               r"[*&]*{n}\s*\(",),
        fn_words={"c": "", "cpp": ""},
        # tests that run the built program from a script: no include reaches them
        ci_infra=r"\b(?:runtest|tclsh|bats|pytest|prove)\b",
    ),
    Language(
        # programs, paragraphs and data items give the Tree; COPY, CALL and CICS LINK/XCTL the edges
        name="cobol", exts=COBOL_EXT, extractor=CobolExtractor(), index=cobol_index, edges=cobol_edges,
        test_env=COBOL_ENV, is_test=TestPatterns(COBOL_TEST_PATTERNS), calls=cobol_calls,
        # tests driven by a script or a COBOL test framework read no COPY or CALL of the code they run
        ci_infra=r"\b(?:cobolcheck|cobol-check|zunit|runtest|bats|pytest|prove)\b",
    ),
    Language(
        name="csharp", exts=(".cs",), extractor=CSharpExtractor(), index=csharp_index,
        doc_comments=DOC_STYLES["csharp"], extractors=(CSharpCliExtractor(), CSharpHttpExtractor()),
        test_env=CSHARP_ENV,
        edges=csharp_edges, externals=csharp_externals, manifest_suffixes=(".csproj",),
        test_fns=CSHARP_TEST_FNS,
        is_test=TestPatterns(("stemsuffix:Test", "stemsuffix:Tests", "stemsuffix:TestCase",
                              "stemsuffix:Fixture", "dirci:test", "dirci:tests",
                              "dirsuffix:.Tests", "dirsuffix:.Test", "dirsuffix:.UnitTests")),
        build_files=("*.csproj", "*.sln", "*.slnx", "*.props", "*.targets", "global.json",
                     "nuget.config", "NuGet.Config"),
        decls=(r"^[ \t]*(?:(?!return\b|new\b|else\b|throw\b|case\b|yield\b|await\b)[^\s(){};=]+[ \t]+)+"
               r"{n}\s*[(<]",),
        fn_words={"csharp": ""},
    ),
    Language(
        name="css", exts=CSS_EXT, extractor=CssExtractor(), index=css_index, edges=css_edges, externals=css_externals,
        calls=css_calls,
    ),
    Language(
        # picked by file name; a change selects every test when CI uses containers (rco.lang.docker)
        name="docker", exts=(), names=DOCKER_NAMES, extractor=DockerExtractor(), index=docker_index,
        edges=docker_edges, externals=docker_externals, calls=docker_calls,
        test_env=TestEnv(("probe:docker",), probe=docker_probe),
        ci_infra=r"(?i)\b(?:docker|podman|buildah|kaniko|testcontainers)\b",
    ),
    Language(
        name="go", exts=GO_EXT, extractor=GoExtractor(), extractors=(GoCliExtractor(), GoHttpExtractor()),
        doc_comments=DOC_STYLES["go"],
        index=go_index, edges=go_edges, externals=go_externals,
        test_env=TestEnv(GO_RUNTIME, ("go.sum",), installed_probe=go_env.installed),
        manifests=("go.mod", "go.work"), is_test=TestPatterns(("name:*_test.go",)),
        build_files=("go.mod", "go.sum", "go.work"),
        decls=(r"^func\s*(?:\([^)]*\)\s*)?{n}\s*[\[(]",),
        fn_words={"go": "func "}, package_scope=True,
    ),
    Language(
        # a contract: graphql-codegen clients and their callers link it (rco.lang.stubs)
        name="graphql", exts=GRAPHQL_EXT, extractor=GraphqlExtractor(), index=graphql_index, edges=graphql_edges, externals=graphql_externals,
        manifests=CODEGEN_NAMES, build_files=CODEGEN_NAMES, calls=_no_calls, contract=True,
    ),
    Language(
        name="java", exts=(".java",), extractor=JavaExtractor(), index=java_index, edges=java_edges, externals=java_externals,
        doc_comments=DOC_STYLES["java"],
        extractors=(JavaCliExtractor(), JavaHttpExtractor()),
        test_env=JVM_ENV,
        test_fns=JAVA_TEST_FNS,
        is_test=TestPatterns(("stemsuffix:Test", "stemsuffix:Tests", "stemsuffix:IT",
                              "stemsuffix:TestCase", "stemprefix:Test", "dir:test", "dir:tests")),
        build_files=("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle",
                     "settings.gradle.kts", "gradle.properties", "libs.versions.toml", "*.gradle",
                     "*.gradle.kts"),
        # modifiers and a return type are space-free tokens: no backtracking on blanked comments
        decls=(r"^[ \t]*(?:(?!return\b|new\b|else\b|throw\b|case\b|yield\b)[^\s(){};=]+[ \t]+)+{n}\s*\(",),
        fn_words={"java": ""},
    ),
    Language(
        name="js", exts=JS_EXT, extractor=JsExtractor(), index=js_index, edges=js_edges, externals=js_externals,
        doc_comments=DOC_STYLES["js"],
        extractors=(JsCliExtractor(), JsHttpExtractor()),
        test_env=TestEnv(("probe:js", "env:NODE_OPTIONS", "env:NODE_ENV", "env:NODE_PATH"),
                         ("package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock",
                          "bun.lock", "bun.lockb", "deno.lock"),
                         probe=js_env.runtime, installed_probe=js_env.installed),
        manifests=("package.json", "tsconfig.json", "jsconfig.json", "tsconfig.base.json", "tsconfig.app.json",
                   "tsconfig.paths.json"),
        root_manifests=("package.json",),
        is_test=TestPatterns(("dir:__tests__", "dotpart:-2:test", "dotpart:-2:spec")),
        build_files=("package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "tsconfig.json",
                     "jsconfig.json", "tsconfig.base.json", "tsconfig.app.json", "tsconfig.paths.json"),
        decls=JS_DECLS,
        fn_words={"js": "function ", "ts": "function "},
    ),
    Language(
        name="kotlin", exts=(".kt",), extractor=KotlinExtractor(), index=kotlin_index,
        doc_comments=DOC_STYLES["kotlin"],
        extractors=(KotlinCliExtractor(), KotlinHttpExtractor()),
        test_env=JVM_ENV,
        edges=kotlin_edges, externals=kotlin_externals,
        test_fns=KOTLIN_TEST_FNS,
        is_test=TestPatterns(("stemsuffix:Test", "stemsuffix:Tests", "stemsuffix:IT",
                              "stemsuffix:TestCase", "stemsuffix:Spec", "dir:test", "dir:tests",
                              "dirsuffix+:Test")),
        build_files=("build.gradle.kts", "build.gradle", "settings.gradle.kts", "settings.gradle",
                     "gradle.properties", "libs.versions.toml", "pom.xml", "*.gradle.kts"),
        decls=(r"^[ \t]*(?:[\w@:]+[ \t]+)*fun[ \t]+(?:<[^>\n]*>[ \t]*)?(?:[\w<>?, ]+\.)?{n}\s*[(<]",
               r"^[ \t]*(?:[\w@:]+[ \t]+)*(?:class|interface|object|typealias|val|var)[ \t]+{n}\b"),
        fn_words={"kotlin": ""},
    ),
    Language(
        name="php", exts=(".php",), extractor=PhpExtractor(), index=php_index, edges=php_edges, externals=php_externals,
        doc_comments=DOC_STYLES["php"], extractors=(PhpCliExtractor(), PhpHttpExtractor()),
        test_env=TestEnv(("cmd:php -v", "cmd:php -m",
                          'cmd:php -r "var_export(ini_get_all(null, false));"',
                          "env:PHP_INI_SCAN_DIR", "env:PHPRC", "env:XDEBUG_MODE", "env:XDEBUG_CONFIG"),
                         ("composer.lock",), ("cmd:composer show --no-interaction",)),
        manifests=("composer.json",),
        test_fns=PHP_TEST_FNS,
        is_test=TestPatterns(("stemsuffix:Test", "stemsuffix:Tests", "stemsuffix:TestCase",
                              "dir:tests", "dir:test")),
        build_files=("composer.json", "composer.lock", "phpunit.xml", "phpunit.xml.dist", "phpunit.dist.xml"),
        decls=(r"^[ \t]*(?:[a-z]+[ \t]+)*function[ \t]+&?[ \t]*{n}[ \t]*\(",
               r"^[ \t]*(?:[a-z]+[ \t]+)*(?:class|interface|trait|enum)[ \t]+{n}\b"),
        fn_words={"php": ""}, member_sep=r"(?:\??->|::)",  # `.` is string concat in PHP
    ),
    Language(
        # a contract: protoc stubs and the code that imports them link it (rco.lang.stubs)
        name="proto", exts=PROTO_EXT, extractor=ProtoExtractor(), index=proto_index, edges=proto_edges, externals=proto_externals,
        test_env=TestEnv(("probe:proto", "env:PROTOC", "env:PROTOC_INCLUDE"), probe=proto_probe),
        build_files=("buf.yaml", "buf.gen.yaml", "buf.work.yaml", "buf.lock"),
        calls=_no_calls, contract=True,
    ),
    Language(
        # Python stub files: read by type checkers in place of x.py (rco.lang.stubs)
        name="pyi", exts=PYI_EXT, extractor=PyiExtractor(), index=stubs_index, byte_edges=python_byte_edges,
        byte_externals=python_externals,
        calls=_no_calls,
    ),
    Language(
        name="python", exts=(".py",), extractor=PythonExtractor(), index=python_index,
        test_env=PY_ENV,
        byte_edges=python_byte_edges, byte_externals=python_externals, extractors=(CliExtractor(), ClickExtractor(), RoutesExtractor()),
        is_test=TestPatterns(("name:test_*.py", "name:*_test.py")),
        build_files=("pyproject.toml", "setup.cfg", "setup.py", "tox.ini", "pytest.ini", "noxfile.py",
                     ".coveragerc", "sitecustomize.py", "Pipfile", "Pipfile.lock", "poetry.lock",
                     "uv.lock", "requirements*.txt", "requirements*.in", "constraints*.txt",
                     "constraints*.in"),
        entry_points=python_entry_points, side_files=(PYPROJECT,),
        dotted=True, module_name=module_name, module_index=_dotted_index, package_of=_package_of,
    ),
    Language(
        name="ruby", exts=RUBY_EXT, extractor=RubyExtractor(), index=ruby_index, edges=ruby_edges, externals=ruby_externals,
        doc_comments=DOC_STYLES["ruby"], extractors=(RubyCliExtractor(), RubyHttpExtractor()),
        test_env=TestEnv(("cmd:ruby -v", "probe:ruby", "env:RUBYOPT", "env:RUBYLIB", "env:GEM_HOME", "env:GEM_PATH",
                          "env:BUNDLE_WITHOUT", "env:BUNDLE_WITH", "env:BUNDLE_PATH", "env:BUNDLE_GEMFILE",
                          "env:BUNDLE_*"),
                         ("Gemfile.lock",), probe=ruby_env.runtime, installed_probe=ruby_env.installed),
        manifests=RUBY_MANIFESTS, manifest_suffixes=RUBY_MANIFEST_SUFFIXES,
        # rspec *_spec.rb, minitest *_test.rb / test_*.rb, spec/ and test/
        test_fns=RUBY_TEST_FNS,
        is_test=TestPatterns(("stemsuffix:_spec", "stemsuffix:_test", "stemprefix:test_", "dir:spec",
                              "dir:test")),
        build_files=("Gemfile", "Gemfile.lock", "*.gemspec", "Rakefile", ".rspec"),
        decls=(r"^[ \t]*def[ \t]+(?:self\.)?{n}(?![\w?!=])",
               r"^[ \t]*(?:class|module)[ \t]+(?:\w+::)*{n}\b"),
        calls=ruby_calls, fn_words={"ruby": "def "}, member_sep=r"(?:\.|::)",
    ),
    Language(
        name="rust", exts=RUST_EXT, extractor=RustExtractor(), index=rust_index, edges=rust_edges, externals=rust_externals,
        doc_comments=DOC_STYLES["rust"],
        extractors=(RustCliExtractor(), RustHttpExtractor()),
        test_env=TestEnv(RUST_RUNTIME, ("Cargo.lock",), ("cmd:cargo metadata --format-version 1 --quiet",),
                         probe=cargo_config),
        manifests=("Cargo.toml",), root_manifests=("Cargo.toml",),
        is_test=TestPatterns(("parent:tests", "parent:test")),
        build_files=("Cargo.toml", "Cargo.lock"),
        decls=(r"\bfn\s+{n}\b",), fn_words={"rust": "fn "}, member_sep=r"(?:\.|::)",
    ),
    Language(
        name="sh", bare_globs=True, exts=SH_EXT, extractor=ShellExtractor(), extractors=(ShellCliExtractor(),), index=sh_index, edges=sh_edges, externals=sh_externals,
        doc_comments=DOC_STYLES["sh"],
        decls=(r"^[ \t]*function\s+{n}\b", r"^[ \t]*{n}\s*\(\s*\)"), calls=sh_calls,
        fn_words={"sh": "function ", "powershell": "function "}, paren_decl=True,
        nocase_exts=(".ps1", ".psm1"), is_test=TestPatterns(SH_TEST_PATTERNS),
        test_fns=SH_TEST_FNS,
    ),
    Language(
        # Vue, Svelte and Astro components: the JS/TS rules on their script part (rco.lang.sfc).
        # Never a test file; their tests run under the JS/TS row's environment.
        name="sfc", exts=SFC_EXT, extractor=SfcExtractor(), extractors=(SfcCliExtractor(), SfcHttpExtractor()), index=sfc_index, edges=sfc_edges, externals=sfc_externals,
        build_files=("svelte.config.*", "astro.config.*", "vue.config.*"),
        decls=JS_DECLS,
        script_change=sfc_changed,
        script_text=sfc_script_text,
        fn_words={"vue": "function ", "svelte": "function ", "astro": "function "},
    ),
    Language(
        # schema objects and client includes link SQL files; tests are pgTAP and tests/**/*.sql
        name="sql", exts=(".sql",), extractor=SqlExtractor(), index=sql_index, edges=sql_edges, calls=_no_calls,
        is_test=TestPatterns(SQL_TEST_PATTERNS),
    ),
    Language(
        name="swift", exts=SWIFT_EXT, extractor=SwiftExtractor(), index=swift_index, edges=swift_edges, externals=swift_externals,
        doc_comments=DOC_STYLES["swift"], extractors=(SwiftCliExtractor(), SwiftHttpExtractor()),
        test_env=TestEnv(("cmd:swift --version", "probe:swift", "env:DEVELOPER_DIR", "env:SDKROOT"),
                         ("Package.resolved",), probe=swift_testenv.probe,
                         installed_probe=swift_testenv.resolved),
        manifests=("Package.swift",),
        # SwiftPM Tests/, a *Tests target folder, and *Tests names
        test_fns=SWIFT_TEST_FNS,
        is_test=TestPatterns(("stemsuffix:Test", "stemsuffix:Tests", "stemsuffix:Spec", "dir:Tests",
                              "dir:tests", "dir:Test", "dir:test", "dirsuffix:Tests")),
        build_files=("Package.swift", "Package.resolved", "Package@swift-*.swift", "Podfile",
                     "Podfile.lock", "*.podspec", "project.pbxproj"),
        decls=(r"^[ \t]*(?:[\w@()]+[ \t]+)*func[ \t]+{n}\s*[(<]",
               r"^[ \t]*(?:[\w@()]+[ \t]+)*(?:class|struct|enum|protocol|actor|typealias|var|let)[ \t]+{n}\b"),
        fn_words={"swift": ""},
    ),
    Language(
        # a module is a directory; a test outside HCL (Terratest, tftest) names one (rco.lang.terraform)
        name="terraform", exts=(".tf", ".tofu", ".tfvars"), names=("*.tftest.hcl", "*.tofutest.hcl"),
        extractor=TerraformExtractor(), index=terraform_index, edges=terraform_edges, externals=terraform_externals, calls=terraform_calls,
        test_env=TestEnv(("cmd:terraform version -json", "probe:terraform", "env:TF_CLI_ARGS",
                          "env:TF_CLI_ARGS_*", "env:TF_VAR_*", "env:TF_WORKSPACE", "env:TF_CLI_CONFIG_FILE"),
                         (".terraform.lock.hcl",), probe=terraform_env.probe, projects=terraform_env.projects),
        is_test=TestPatterns(("name:*.tftest.hcl", "name:*.tofutest.hcl")),
        build_files=(".terraform.lock.hcl", ".terraform-version", ".opentofu-version"),
        ci_infra=r"(?i)\b(?:terratest|kitchen-terraform|tftest)\b|TerraformDir",
        ci_infra_why="a test may run its module by directory",
    ),
)
