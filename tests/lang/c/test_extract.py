"""C and C++ code contract (rco.lang.c.extract) and its scanner (rco.lang.engine, lang c), card 1368.

Fixtures are cut from fmtlib/fmt at 50ba042c25e6ba793bf3f4b1d64b644a2f97c87b
(MIT license): include/fmt/os.h, shortened where marked; and from redis/redis at
ff28c55fcc15a84016b2e5571713406d09b8fc01: deps/hiredis/sds.h (BSD-3-Clause, the
hiredis license), shortened.
"""
from rco.core.model import Kind, SourceFile
from rco.lang.c.extract import CExtractor
from rco.lang.engine import scan

OS_H = '''\
// Formatting library for C++ - optional OS-specific functionality
#ifndef FMT_OS_H_
#define FMT_OS_H_

#include "format.h"

#ifndef FMT_USE_FCNTL
#  define FMT_USE_FCNTL 1
#endif

#define FMT_RETRY(result, expression) FMT_RETRY_VAL(result, expression, -1)

FMT_BEGIN_NAMESPACE

/**
 * A reference to a null-terminated string.
 */
template <typename Char> class basic_cstring_view {
 private:
  const Char* data_;

 public:
  /// Constructs a string reference object from a C string.
  basic_cstring_view(const Char* s) : data_(s) {}

  /// Returns the pointer to a C string.
  auto c_str() const -> const Char* { return data_; }
};

using cstring_view = basic_cstring_view<char>;

#ifdef _WIN32
FMT_API const std::error_category& system_category() noexcept;

namespace detail {
FMT_API void format_windows_error(buffer<char>& out, int error_code,
                                  const char* message) noexcept;
}
#endif

// A buffered file.
class buffered_file {
 private:
  FILE* file_;

  friend class file;

  inline explicit buffered_file(FILE* f) : file_(f) {}

 public:
  buffered_file(const buffered_file&) = delete;
  void operator=(const buffered_file&) = delete;

  // Constructs a buffered_file object which doesn't represent any file.
  inline buffered_file() noexcept : file_(nullptr) {}

  // Destroys the object closing the file it represents if any.
  FMT_API ~buffered_file() noexcept;

  // Closes the file.
  FMT_API void close();

  inline auto get() const noexcept -> FILE* { return file_; }
};

struct ostream_params {
  int oflag = file::WRONLY | file::CREATE | file::TRUNC;
  size_t buffer_size = BUFSIZ > 32768 ? BUFSIZ : 32768;
};

FMT_INLINE_VARIABLE constexpr auto buffer_size = detail::buffer_size();

template <typename... T>
inline auto output_file(cstring_view path, T... params) -> ostream {
  return {path, detail::ostream_params(params...)};
}

FMT_END_NAMESPACE

#endif  // FMT_OS_H_
'''

SDS_H = '''\
/* SDSLib 2.0 -- A C dynamic strings library */
#ifndef HIREDIS_SDS_H
#define HIREDIS_SDS_H

#define HI_SDS_MAX_PREALLOC (1024*1024)

#include <sys/types.h>

typedef char *hisds;

/* Note: sdshdr5 is never used, we just access the flags byte directly. */
struct __attribute__ ((__packed__)) hisdshdr5 {
    unsigned char flags; /* 3 lsb of type, and 5 msb of string length */
    char buf[];
};

#define HI_SDS_HDR(T,s) ((struct hisdshdr##T *)((s)-(sizeof(struct hisdshdr##T))))

static inline size_t hi_sdslen(const hisds s) {
    unsigned char flags = s[-1];
    switch(flags & HI_SDS_TYPE_MASK) {
        case HI_SDS_TYPE_5:
            return HI_SDS_TYPE_5_LEN(flags);
    }
    return 0;
}

hisds hi_sdsnewlen(const void *init, size_t initlen);
hisds hi_sdscatprintf(hisds s, const char *fmt, ...)
#ifdef __GNUC__
    __attribute__((format(printf, 2, 3)));
#else
    ;
#endif

/* Callback for sdstemplate. */
typedef hisds (*hisdstemplate_callback_t)(const hisds variable, void *arg);

extern const char *HI_SDS_NOINIT;

#ifdef __cplusplus
extern "C" {
#endif
int hi_sdsTest(int argc, char *argv[]);
#ifdef __cplusplus
}
#endif

#endif
'''


def _kids(path, text):
    (mod,) = CExtractor().extract(SourceFile(path, "0" * 40, text.encode()))
    return mod, {(k.kind, k.name): k for k in mod.children}


def test_cpp_header_classes_public_members_and_aliases():
    mod, k = _kids("include/fmt/os.h", OS_H)
    assert dict(mod.attrs)["lang"] == "c"
    view = k[(Kind.CLASS, "basic_cstring_view")]
    assert view.sig == "template <typename Char>"
    assert dict(view.attrs)["kind"] == "class"
    members = {(m.kind, m.name): m for m in view.children}
    assert set(members) == {(Kind.METHOD, "basic_cstring_view"), (Kind.METHOD, "c_str")}
    assert members[(Kind.METHOD, "basic_cstring_view")].sig == "basic_cstring_view(const Char* s)"
    assert members[(Kind.METHOD, "basic_cstring_view")].doc == "Constructs a string reference object from a C string."
    assert members[(Kind.METHOD, "c_str")].sig == "auto c_str() const -> const Char*"
    assert dict(k[(Kind.CLASS, "cstring_view")].attrs)["kind"] == "alias"
    assert view.doc == "A reference to a null-terminated string."


def test_cpp_private_members_detail_namespace_and_friends_are_left_out():
    _, k = _kids("include/fmt/os.h", OS_H)
    assert (Kind.FUNCTION, "format_windows_error") not in k
    assert (Kind.FUNCTION, "system_category") in k
    bf = {(m.kind, m.name): m for m in k[(Kind.CLASS, "buffered_file")].children}
    assert (Kind.FIELD, "file_") not in bf
    assert (Kind.METHOD, "operator=") in bf and bf[(Kind.METHOD, "operator=")].sig == \
        "void operator=(const buffered_file&) = delete"
    assert (Kind.METHOD, "~buffered_file") in bf
    assert bf[(Kind.METHOD, "buffered_file")].sig in ("buffered_file(const buffered_file&) = delete",
                                                     "inline buffered_file() noexcept")
    assert all(m.name != "file" for m in bf.values())


def test_cpp_struct_fields_templates_and_constants():
    _, k = _kids("include/fmt/os.h", OS_H)
    params = {m.name: m for m in k[(Kind.CLASS, "ostream_params")].children}
    assert set(params) == {"oflag", "buffer_size"} and params["oflag"].sig == "int"
    fn = k[(Kind.FUNCTION, "output_file")]
    assert fn.sig == "template <typename... T> inline auto output_file(cstring_view path, T... params) -> ostream"
    assert (Kind.CONSTANT, "buffer_size") in k


def test_macros_with_a_body_show_and_include_guards_do_not():
    _, k = _kids("include/fmt/os.h", OS_H)
    assert dict(k[(Kind.CONSTANT, "FMT_USE_FCNTL")].attrs) == {"macro": "1", "value": "1"}
    assert k[(Kind.FUNCTION, "FMT_RETRY")].sig == "(result, expression)"
    assert (Kind.CONSTANT, "FMT_OS_H_") not in k
    # FMT_BEGIN_NAMESPACE on its own line is a macro, not a declaration
    assert not any(n == "FMT_BEGIN_NAMESPACE" for _, n in k)


def test_c_header_typedefs_structs_inline_functions_prototypes_and_extern():
    _, k = _kids("deps/hiredis/sds.h", SDS_H)
    assert dict(k[(Kind.CLASS, "hisds")].attrs)["kind"] == "typedef"
    hdr = k[(Kind.CLASS, "hisdshdr5")]
    assert dict(hdr.attrs)["kind"] == "struct" and [f.name for f in hdr.children] == ["flags", "buf"]
    assert hdr.doc.startswith("Note: sdshdr5 is never used")
    assert k[(Kind.FUNCTION, "hi_sdslen")].sig == "static inline size_t hi_sdslen(const hisds s)"
    assert k[(Kind.FUNCTION, "hi_sdsnewlen")].sig == "hisds hi_sdsnewlen(const void *init, size_t initlen)"
    assert (Kind.FUNCTION, "hi_sdscatprintf") in k
    cb = k[(Kind.CLASS, "hisdstemplate_callback_t")]
    assert dict(cb.attrs)["kind"] == "typedef" and cb.doc == "Callback for sdstemplate."
    assert (Kind.CONSTANT, "HI_SDS_NOINIT") in k
    assert (Kind.FUNCTION, "hi_sdsTest") in k  # inside extern "C"
    assert (Kind.FUNCTION, "HI_SDS_HDR") in k and (Kind.CONSTANT, "HI_SDS_MAX_PREALLOC") in k
    assert (Kind.CONSTANT, "HIREDIS_SDS_H") not in k


def test_source_files_show_what_they_define():
    mod, k = _kids("src/sds.c", "#include \"sds.h\"\n/* Make f. */\nint f(void) { return 1; }\n")
    assert mod.name == "src/sds.c"
    f = k[(Kind.FUNCTION, "f")]
    assert f.sig == "int f(void)" and f.doc == "Make f." and not f.attrs
    mod, _ = _kids("src/os.cc", "int f() { return 1; }\n")
    assert dict(mod.attrs)["lang"] == "cpp"


CPP_SOURCE = '''\
#include "store.h"
#define LOCAL 1
namespace shop {
namespace {
int hidden() { return 1; }
}
/* A store of items. */
class Store {
public:
  // Make a store.
  Store(int n) : n_(n) {}
  int get(int k) const;
private:
  int n_;
};

// Get one item.
int Store::get(int k) const { return k + n_; }
static int helper(int x) { return x; }
static const int KEY = 3;
int counter = 0;
// Add two numbers.
int add(int a, int b) { return helper(a) + b; }
struct Point { int x; int y; };
}
extern "C" {
void c_api(int x) { }
}
'''


def test_cpp_source_shows_types_functions_and_members_but_not_what_stays_in_the_file():
    mod, k = _kids("src/store.cpp", CPP_SOURCE)
    store = k[(Kind.CLASS, "Store")]
    assert store.doc == "A store of items." and [c.name for c in store.children] == ["Store", "get"]
    assert store.children[0].doc == "Make a store."
    get = k[(Kind.METHOD, "get")]
    assert get.sig == "int Store::get(int k) const" and get.doc == "Get one item."
    add = k[(Kind.FUNCTION, "add")]
    assert add.sig == "int add(int a, int b)" and add.doc == "Add two numbers."
    assert (Kind.FUNCTION, "c_api") in k and (Kind.CONSTANT, "counter") in k
    assert [c.name for c in k[(Kind.CLASS, "Point")].children] == ["x", "y"]
    names = {n for _, n in k}
    assert not names & {"hidden", "helper", "KEY", "LOCAL"}  # anonymous namespace, static, macro



def test_unreadable_header_does_not_raise():
    for text in ("class {", "#define X \\\n", "template <typename T", "}}} int f(;", "struct S { int x"):
        CExtractor().extract(SourceFile("x.h", "0" * 40, text.encode()))


def test_scanner_masks_raw_strings_char_literals_and_backticks():
    s = scan('auto s = R"x(a{b"}c)x"; char q = \'{\'; int t = `{`;\nint f() {}\n', "c")
    assert s.code.count("{") == 2  # the backtick pair is not a string in C, `{` stays code; f's body
    assert "a{b" not in s.code and "'{'" not in s.code
