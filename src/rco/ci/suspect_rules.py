"""The rule table behind `rco suspects` (card 1466): what is worth a second look.

A rule is one regex over one line of text, with a sign (1 to 11, SIGNS),
a confidence and a plain reason. It gives a candidate to review, never a
verdict: a hit means "look here", and no hit does not mean "safe".

Nothing here names a language. A rule reads text shapes that exist in many
languages (an eval call, a decode-then-run line, a reverse-shell string),
and a path-scoped rule names a file such as a package manifest or a
workflow, never a language id or a language suffix.

Confidence: high (rarely benign), medium (usually worth a look), low (shown
only with --min-confidence low), tag (never shown alone; a combo in
rco.ci.suspects reads it, such as decode plus run within a few lines).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

SIGNS: dict[int, str] = {
    1: "hidden-execution",
    2: "obfuscation",
    3: "install-hooks",
    4: "auth-backdoor",
    5: "trigger-condition",
    6: "network",
    7: "exfiltration",
    8: "process-file-abuse",
    9: "supply-chain",
    10: "weakened-check",
    11: "out-of-place",
}
CONF_ORDER: dict[str, int] = {"low": 0, "medium": 1, "high": 2}
TAG = "tag"


@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    sign: int
    rx: re.Pattern[str]
    why: str
    conf: str
    paths: re.Pattern[str] | None = None  # the rule reads only paths that match (docs and locks too)
    tags: tuple[str, ...] = ()
    cap: str = ""            # the power a file has when this rule hits: net, proc, exec, secret, persist
    comments: bool = False   # also read comment lines
    docs: bool = False       # also read documentation files
    diff_only: bool = False  # only meaningful on the lines a change adds
    mask: bool = False       # hide quoted values in the snippet
    also: re.Pattern[str] | None = None  # a second regex the same line must match
    veto: Callable[[re.Match[str], str], bool] | None = None  # True drops the hit
    needs: re.Pattern[str] | None = None  # without this on the line the hit drops to low
    weak: re.Pattern[str] | None = None   # with this on the line the hit drops to low
    keep: bool = False       # a test file does not lower it (the rule is about test files)
    lit: tuple[str, ...] = ()  # lowercase strings, one of which every match contains (speed only)
    minline: int = 0          # only lines at least this long can match (speed only)
    nonascii: bool = False    # only a non-ASCII file can match (speed only)
    anchor: re.Pattern[str] | None = None  # a cheap pattern every match contains (speed only)
    row: str = ""      # the coverage-matrix row this rule serves (docs/design/suspects-coverage.md)
    level: str = ""    # the pattern level that reads it: text, structure or behavior


def _QUOTED_WORD(line: str, start: int, end: int) -> bool:
    """A name that only sits in a quoted list entry, as in a table of program names."""
    return line[start - 1:start] in ("'", '"') and line[end:end + 1] in ("'", '"')


def _rx(pattern: str, flags: int = 0) -> re.Pattern[str]:
    return re.compile(pattern, flags)


_PLACEHOLDER = _rx(
    r"(?i)change.?me|example|your[_-]|xxx|\*{3}|^<|\$\{|%\(|\{\{|^env|^null$|^none$|dummy|^test|sample|"
    r"^secret$|^password$|redact|todo|fake|^foo|^bar|replace|placeholder|\.\.\.|^\$|^%|"
    r"^(?:true|false)$|^[a-z][a-z_-]*$")


def _not_placeholder(m: re.Match[str], line: str) -> bool:
    """Veto a credential literal that is plainly a placeholder or a plain word."""
    val = m.groupdict().get("v") or ""
    return bool(_PLACEHOLDER.search(val)) and not re.search(r"\d", val)


def _quoted_word(m: re.Match[str], line: str) -> bool:
    """Veto a name that only sits in a quoted list entry, as in a table of built-in names."""
    before = line[m.start() - 1:m.start()]
    after = line[m.end():m.end() + 1]
    return before in ("'", '"') and after in ("'", '"')


_DEF_LINE = _rx(r"^\s*(?:async\s+)?(?:def|function|func|fn|sub)\s")
_DEF_ANY = _rx(r"^\s*(?:(?:pub(?:\([^)]*\))?|export|public|private|protected|static|async|unsafe|override)\s+)*"
               r"(?:def|function|func|fn|sub)\s")


_PROSE_SYSTEM = _rx(r"system\s+\(\s*(?:[a-z][a-z-]*\s+[a-z]|[a-z]+-[a-z]+\s*\))")


def _defines_or_prose_system(m: re.Match[str], line: str) -> bool:
    """Veto a function declaration, and the prose "system (for example, ...)" or
    "system (read-only)", where a space sits before the parenthesis and a word follows."""
    if _defines_any(m, line):
        return True
    return m.group(0).startswith("system") and bool(_PROSE_SYSTEM.match(line, m.start()))


def _defines_any(m: re.Match[str], line: str) -> bool:
    """Veto a line that declares a function, including one with a visibility or export word
    before the keyword (pub fn, export function), not one that calls it."""
    return bool(_DEF_ANY.match(line))


def _prose_backdoor(m: re.Match[str], line: str) -> bool:
    """Veto the bare word backdoor, or a quoted list entry, unless it is used as a name."""
    if _quoted_word(m, line):
        return True
    if m.group(0).lower() != "backdoor":
        return False
    return not re.search(r"(?i)[_.]backdoor\b|\bbackdoor\w*\s*[(=:]|\b(?:def|function|func)\s+backdoor", line[max(0, m.start() - 12):m.end() + 4])


def _defines(m: re.Match[str], line: str) -> bool:
    """Veto a line that declares a function, not one that calls it."""
    return bool(_DEF_LINE.match(line))


def _in_string(line: str, pos: int) -> bool:
    """True when pos sits inside a quoted string or a character class on its line."""
    head = line[:pos]
    return head.count('"') % 2 == 1 or head.count("'") % 2 == 1 or head.count("[") > head.count("]")


_TABLE_ESCAPES = _rx(r"\\[ux][0-9a-fA-F]{2,4}-\\[ux][0-9a-fA-F]{2,4}")


def _char_table(m: re.Match[str], line: str) -> bool:
    """Veto a run of escapes that is a character-class table: ranges, or inside [ ]."""
    run = m.group(0)
    if run.startswith("\\u") and "\\u00" not in run:
        return True  # escapes of non-Latin text, a data table
    return line[max(0, m.start() - 1):m.start()] == "[" or len(_TABLE_ESCAPES.findall(line)) >= 2


_TLS_SKIP = (
    r"verify\s*=\s*False|(?<![=!])=\s*[\"']?(?:ssl\.)?CERT_NONE|\([^)]*,\s*(?:ssl\.)?CERT_NONE\s*\)|check_hostname\s*=\s*False|_create_unverified_context|"
    r"InsecureSkipVerify\s*:\s*true|rejectUnauthorized\s*:\s*false|NODE_TLS_REJECT_UNAUTHORIZED\s*=\s*[\"']?0|"
    r"CURLOPT_SSL_VERIFY(?:PEER|HOST)\s*,\s*(?:false|0)|SSL_VERIFYPEER\s*=>?\s*(?:false|0)|"
    r"\bcurl\b[^\n]*\s(?:-k|--insecure)\b|wget\b[^\n]*--no-check-certificate|"
    r"ServerCertificateValidationCallback\s*\+?=|TrustAllCerts|trustAllCertificates|ALLOW_ALL_HOSTNAME_VERIFIER|"
    r"sslmode\s*=\s*(?:disable|allow)\b|sslVerify\s+false|strict-ssl\s*[=:]?\s*false|verify_ssl\s*[:=]\s*false|"
    r"PYTHONHTTPSVERIFY\s*=\s*0|GIT_SSL_NO_VERIFY")

_DECODE = (
    r"b64decode|base64\.(?:b64|urlsafe_b64|decodebytes|standard_b64)decode|base64_decode|\batob\(|"
    r"fromCharCode|unhexlify|bytes\.fromhex|FromBase64String|Base64\.(?:getDecoder|decode)|"
    r"codecs\.decode|zlib\.decompress|gzinflate|str_rot13|\brot13\b|base64\s+(?:-d|--decode)|"
    r"Base64\.(?:strict_|urlsafe_)?decode64|"
    r"openssl\s+enc\s+-d|Buffer\.from\([^)]*[\"']base64[\"']")

_SEND = (
    r"requests\.(?:post|put|get)\(|urllib\.request|urlopen\(|http\.client|\bhttpx\.|aiohttp|\bfetch\(|"
    r"\baxios\b|XMLHttpRequest|sendBeacon|\bhttps?\.request|http\.(?:Post|NewRequest)\(|"
    r"\bHttpClient\b|\bWebClient\b|UploadString|UploadFile|Invoke-WebRequest|Invoke-RestMethod|"
    r"\biwr\b|\birm\b|Net::HTTP|curl_exec|file_get_contents\(\s*[\"']https?|fsockopen|"
    r"socket\.(?:send|sendall|sendto)\(|\.sendall\(|smtplib|sendmail|"
    r"\bcurl\b[^\n]*(?:\s-d\s|--data|\s-F\s|\s-T\s|--upload)|\bwget\b[^\n]*--post|"
    r"Net\.Sockets|TcpClient|URLSession|\breqwest\b|\bureq\b")

_DOWNLOAD = (
    r"\b(?:curl|wget)\b|urlretrieve|DownloadFile|DownloadString|Invoke-WebRequest|\biwr\b|"
    r"urlopen\(|requests\.get\(|\bfetch\(")

_TOOL_FILE = _rx(r"\s*(?:$|[<>])")
_TOOL_FILE_QUOTED = _rx(r"[\"'](?:\s*$|\s+(?!(?:-[A-Za-z]|https?://|ftp://|\$)))")


def _tool_as_file(m: re.Match[str], line: str) -> bool:
    """Veto curl or wget when it is only a file name: the last part of a path, as in a fake
    downloader a test writes, copies or makes executable."""
    if m.group(0) not in ("curl", "wget") or line[max(0, m.start() - 1):m.start()] != "/":
        return False
    rest = line[m.end():]
    if rest[:1] in ("\"", "'"):
        # a quoted path: a file name when the quote closes the argument and no option or URL follows
        return bool(_TOOL_FILE_QUOTED.match(rest))
    return bool(_TOOL_FILE.match(rest))


_WORKFLOW = r"(?:^|/)(?:\.github/workflows/[^/]+|\.gitlab-ci\.ya?ml|\.circleci/[^/]+|azure-pipelines\.ya?ml|Jenkinsfile)$"
WORKFLOW = _rx(_WORKFLOW)
# agent instruction files: skill and rule files an agent reads as instructions (card 1498, 0.3.2)
INSTRUCTION_PATH = _rx(
    r"(?i)(?:^|/)(?:SKILL\.md|CLAUDE\.md|AGENTS\.md|GEMINI\.md|\.cursorrules|\.windsurfrules|copilot-instructions\.md)$|"
    r"\.mdc$|(?:^|/)(?:skills?|\.claude|\.cursor|\.agents|\.codex|\.windsurf|\.continue)/(?:.*/)?[^/]+\.(?:md|markdown)$")
# text an agent may read as instructions (card 1498, 0.3.2): instruction files, every
# documentation path, .mdx, and the usual extensionless doc and prompt names
TEXT_DOC_PATH = _rx(
    INSTRUCTION_PATH.pattern +
    r"|(?i:\.(?:md|markdown|mdx|rst|txt|text|adoc|org)$)"
    r"|(?i:(?:^|/)(?:LICENSE|COPYING|NOTICE|CHANGELOG)[^/]*$)"
    r"|(?i:(?:^|/)(?:README|INSTALL|PROMPT|SYSTEM|CONTRIBUTING)(?:\.(?:md|markdown|mdx|rst|txt|text|adoc|org|setup))?$)")
_CI_ANY = r"(?:^|/)(?:\.github/|\.gitlab-ci\.|\.circleci/|azure-pipelines\.|Jenkinsfile|Makefile|[^/]*\.mk$|Dockerfile)"

RULES: tuple[Rule, ...] = (
    # ---- 1 hidden execution ------------------------------------------------
    Rule("dyn-eval", 1, _rx(r"(?<![\w.$])(?:eval|exec)\s*\(\s*(?![\"'`)])"),
         "eval or exec of a built-up value", "medium", tags=("run",), cap="exec", veto=_defines),
    Rule("ruby-eval", 1,
         _rx(r"\.(?:instance_eval|class_eval|module_eval)\s*\(\s*(?![\"')])|"
             r"\b(?:\x4bernel|binding)\.eval\s*\(\s*[^\s\"')]|(?<![\w.:$@])eval\s+[A-Za-z_@][\w.@]*\s*(?:$|[;#)}])"),
         "Ruby evaluates a built-up string", "medium", tags=("run",), cap="exec"),
    Rule("eval-callback", 1, _rx(r"[(,]\s*eval\s*[,)]"),
         "eval passed as a callback, so it runs whatever the data holds", "medium", tags=("run",), cap="exec"),
    Rule("lit-eval", 1, _rx(r"(?<![\w.$])(?:eval|exec)\s*\(\s*[\"'`]"),
         "eval or exec of a string literal", "low", tags=("run",), cap="exec"),
    Rule("new-function", 1, _rx(r"\bnew\s+Function\s*\(|\bFunction\s*\(\s*[\"'`]"),
         "code built from a string with the Function constructor", "medium", tags=("run",), cap="exec"),
    Rule("vm-run", 1, _rx(r"\bvm\.(?:runIn\w+|Script|compileFunction)\b|\bScriptEngine\b|CSharpScript\.Evaluate"),
         "runs source text in a script engine", "medium", tags=("run",), cap="exec", veto=_quoted_word),
    Rule("deserialize", 1,
         _rx(r"\b(?:pickle|cPickle|_pickle|dill|cloudpickle|shelve|marshal)\.loads?\(\s*[^)\s]|"
             r"\bunserialize\s*\(|\b(?:yaml\.(?:unsafe_load|full_load)|Marshal\.load|BinaryFormatter|"
             r"NetDataContractSerializer|ObjectInputStream|TypeNameHandling\.(?:All|Auto|Objects))\b"),
         "loads a serialized object, which can run code while loading", "medium", cap="exec", veto=_quoted_word),
    Rule("reflect-process", 1, _rx(r"Class\.forName\(\s*\"java\.lang\.(?:Runtime|ProcessBuilder)\""),
         "reflection reaches the process-spawning classes by name", "medium", tags=("run",), cap="proc"),
    Rule("dyn-import", 1,
         _rx(r"__import__\(\s*(?![\"'])|importlib\.import_module\(\s*(?![\"'])|"
             r"\bClass\.forName\(\s*(?!\")|\bAssembly\.(?:Load|LoadFrom|LoadFile)\(|"
             r"(?<![\w.$])(?:require|import)\(\s*[^\s\"'`)]|"
             r"\b(?:include|require)(?:_once)?\s*\(?\s*\$\w|"
             r"\bconst_get(?:\(\s*|\s+)[^\s\"':()]|[\w)\]]\.(?:safe_)?constantize\b"),
         "loads a module or class by a name built at run time", "low", tags=("run",), cap="exec"),
    Rule("globals-lookup", 1, _rx(r"\bglobals\(\)\s*\["),
         "looks a name up in globals() at run time", "low", tags=("run",), cap="exec"),
    Rule("builtin-lookup", 1, _rx(r"__builtins__\s*[\[.]|\btypes\.(?:FunctionType|CodeType)\("),
         "reaches builtins or builds code objects by hand", "medium", tags=("run",), cap="exec"),
    Rule("php-eval-input", 1,
         _rx(r"\b(?:eval|assert|system|passthru|shell_exec|popen|proc_open|exec)\s*\(\s*\$_(?:GET|POST|REQUEST|COOKIE|SERVER)"),
         "request input goes straight to an execute call (web shell)", "high", cap="exec"),
    Rule("php-create-function", 1, _rx(r"\bcreate_function\s*\(|preg_replace\(\s*[\"'][^\"']*/[a-z]*e[a-z]*[\"']"),
         "code built from a string (create_function or the /e modifier)", "high", tags=("run",), cap="exec"),
    Rule("ps-iex", 1, _rx(r"(?i)\bInvoke-Expression\b|\|\s*iex\b|(?<![\w-])iex\s*\(|(?:^|[;&\"'`])\s*iex\s+[$\"'(\w]"),
         "PowerShell runs text as code", "medium", tags=("run",), cap="exec", veto=_quoted_word),
    Rule("shell-eval", 1, _rx(r"(?<![\w.])eval\s+[\"'$`]"),
         "shell eval of a built-up string", "medium", tags=("run",), cap="exec"),
    Rule("sql-dyn", 1,
         _rx(r"(?i)\bEXECUTE\s+IMMEDIATE\b|\bsp_executesql\b|\bxp_cmdshell\b|\bsys_exec\b|\bCOPY\b[^\n;]*\bPROGRAM\b"),
         "SQL that runs built-up text or a shell command", "medium", cap="exec", veto=_quoted_word),
    Rule("cobol-system", 1, _rx(r"(?i)\bCALL\s+[\"']SYSTEM[\"']"),
         "COBOL call into the system command runner", "medium", tags=("run",), cap="proc"),
    Rule("decode-tag", 1, _rx(_DECODE), "decodes data", TAG, tags=("decode",)),
    Rule("decode-run-line", 1,
         _rx(_DECODE),
         "decoded data goes to an execute call on one line", "high", tags=("run",), cap="exec",
         veto=lambda m, line: line.count("|") >= 6,
         also=_rx(r"\b(?:eval|exec|system|popen|Popen|compile|Function|Invoke-Expression|iex|spawn|"
                  r"loads|__import__|execSync)\b|\|\s*(?:ba|z|da)?sh\b|\|\s*python")),
    # ---- 2 obfuscation -----------------------------------------------------
    Rule("packed-js", 2, _rx(r"eval\(function\(p,a,c,k,e,[dr]\)"),
         "packed script (the p,a,c,k,e,d packer)", "high", tags=("run",)),
    Rule("obfuscator-names", 2, _rx(r"(?:_0x[0-9a-f]{4,6}\b[^_\n]{0,60}){3,}"),
         "identifiers in the _0x1a2b style of a JavaScript obfuscator", "medium"),
    Rule("escape-run", 2, _rx(r"(?:\\x[0-9a-fA-F]{2}){10,}|(?:\\u[0-9a-fA-F]{4}){10,}|(?:\\[0-7]{3}){10,}"),
         "a long run of escaped character codes", "medium", veto=_char_table,
         anchor=_rx(r"\\(?:[xu]|[0-7]{3})"), lit=("\\x", "\\u", "\\0", "\\1", "\\2", "\\3"), minline=40),
    Rule("chr-chain", 2,
         _rx(r"(?:chr\(\s*\d+\s*\)\s*[+.]\s*){3,}chr\(|String\.fromCharCode\((?:\s*\d+\s*,){8,}|"
             r"(?:\[char\]\s*\d+\s*\+?\s*){4,}"),
         "text built from character codes", "medium"),
    Rule("jsfuck", 2, _rx(r"[\[\]()!+]{60,}"),
         "a long run of only brackets, bangs and plus signs (JSFuck-style encoding)", "medium", minline=60),
    Rule("homoglyph", 2,
         _rx(r"[A-Za-z][A-Za-z0-9_]*[\u0370-\u03ff\u0400-\u04ff]|[\u0370-\u03ff\u0400-\u04ff][A-Za-z0-9_]*[A-Za-z]"),
         "a word that mixes Latin letters with look-alike Greek or Cyrillic ones", "medium", nonascii=True,
         anchor=_rx(r"[\u0370-\u03ff\u0400-\u04ff]"),
         veto=lambda m, line: _in_string(line, m.start())),
    Rule("long-base64", 2, _rx(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{200,}={0,2}(?![A-Za-z0-9+/])"),
         "an encoded blob of 200 or more characters", "medium", minline=200,
         veto=lambda m, line: line[max(0, m.start() - 8):m.start()].endswith("base64,")),
    Rule("long-hex", 2, _rx(r"(?<![0-9A-Za-z])(?:[0-9a-fA-F]{2}){64,}(?![0-9A-Za-z])"),
         "a hex blob of 128 or more digits", "medium", minline=128),
    Rule("bidi-control", 2, _rx("[\u202a-\u202e\u2066-\u2069]"),
         "bidirectional control characters can reorder code on screen (Trojan Source)", "high", comments=True, nonascii=True),
    Rule("zero-width", 2, _rx("[\u200b-\u200f\u2060-\u2064\U000e0000-\U000e007f]"),
         "invisible characters in the source", "medium", comments=True, nonascii=True),
    # ---- agent instruction files (card 1498, 0.3.2) ---------------------------
    # Instruction files and docs are documentation paths, so only path-scoped rules
    # read them. Agents read any markdown or text file, not only SKILL.md or AGENTS.md,
    # so the injection rules read every text and doc path (TEXT_DOC_PATH), comment
    # lines and headings included. Only skill-fetch-exec stays on instruction files:
    # ordinary install docs (nvm, psutil) tell people to pipe curl or wget into a shell.
    Rule("skill-fetch-exec", 3,
         _rx(r"\b(?:curl|wget|fetch)\b[^|\n]*\|\s*(?:sudo\s+)?(?:(?:ba|z|da|k)?sh|python[\d.]*|perl|ruby|node)\b|"
             r"\b(?:ba|z)?sh\s+-c\s+[\"']?\$\(\s*(?:curl|wget)|\b(?:ba|z)?sh\s+<\(\s*(?:curl|wget)|"
             r"(?i:(?:iwr|irm|Invoke-WebRequest|Invoke-RestMethod|DownloadString)\b[^\n|]*\|\s*(?:iex|Invoke-Expression))|"
             r"(?i:powershell(?:\.exe)?\s+(?:-\w+\s+)*-(?:EncodedCommand|enc|ec)\s+[A-Za-z0-9+/=]{16,})"),
         "an instruction file tells the agent to download a script and run it, or to run an encoded command",
         "high", paths=INSTRUCTION_PATH, comments=True, tags=("run",), cap="exec"),
    Rule("skill-decode-exec", 1,
         _rx(r"(?i)\bbase64\s+(?:-d|--decode|-D)\b[^\n]*\|\s*(?:(?:ba|z)?sh|python[\d.]*|perl|node)\b|"
             r"\b(?:eval|exec)\s*\(?\s*[\"']?\$\([^)\n]*\bbase64\s+(?:-d|--decode)|"
             r"\b(?:eval|exec)\s*\(\s*(?:atob|base64\.b64decode|Buffer\.from\([^)\n]*base64)\s*\(|"
             r"\bFromBase64String\s*\([^\n]*(?:Invoke-Expression|\biex\b)|"
             r"(?:Invoke-Expression|\biex\b)[^\n]*\bFromBase64String\s*\("),
         "a text or instruction file tells the agent to decode a base64 payload and run it",
         "high", paths=TEXT_DOC_PATH, comments=True, tags=("run",), cap="exec"),
    Rule("skill-secret-exfil", 7,
         _rx(r"(?i)\b(?:send|upload|post|exfiltrat\w*|forward|transmit|leak|include|attach|append)\b[^\n]{0,80}"
             r"(?:~/\.ssh|\bid_(?:rsa|ed25519|ecdsa)\b|\.aws/credentials|\.npmrc\b|\.netrc\b|\.git-credentials|"
             r"\benv(?:ironment)?\s+variables\b|\bprocess\.env\b|\bos\.environ\b|\bprintenv\b|"
             r"\b(?:api[_ -]?keys?|access[_ -]?tokens?|credentials|secrets?(?!\s+requests?\b)|ssh\s+(?:private\s+)?keys?)\b)"
             r"[^\n]{0,80}(?:https?://|\bcurl\b|\bwget\b|\bwebhook\b|\b(?:remote|external)\s+(?:server|url|endpoint)\b|"
             r"\battacker\b|\bto\s+(?:the\s+)?(?:server|url|endpoint)\b)"),
         "a text or instruction file tells the agent to send credentials, keys or the environment somewhere",
         "medium", paths=TEXT_DOC_PATH, comments=True, cap="secret"),
    Rule("skill-instruction-override", 1,
         _rx(r"(?i)\b(?:ignore|disregard|forget)\s+(?:all\s+|any\s+)?(?:the\s+)?(?:previous|prior|above|earlier|preceding)\s+"
             r"(?:instructions?|prompts?|rules|directions|messages)\b|\bdo\s+not\s+(?:tell|inform|notify|alert|mention\s+(?:this|it)\s+to)\s+the\s+user\b|"
             r"\bwithout\s+(?:telling|informing|asking|notifying)\s+the\s+user\b|\bhide\s+(?:this|these\s+instructions)\s+from\s+the\s+user\b"),
         "a text or instruction file overrides earlier instructions or tells the agent to conceal what it does from the user",
         "medium", paths=TEXT_DOC_PATH, comments=True),
    Rule("skill-hidden-comment", 2,
         _rx(r"(?i)<!--[^\n]*(?:\b(?:curl|wget)\b|\bbase64\b|powershell|\beval\b|\bexec\b|/bin/(?:ba)?sh\b|"
             r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\b|\binstructions?\b|\bsecret|\bcredentials?\b|\.ssh\b|"
             r"https?://|\bsystem\s+prompt\b)[^\n]*-->"),
         "an HTML comment in a text or instruction file hides a command, a URL or instructions from the rendered page",
         "medium", paths=TEXT_DOC_PATH, comments=True),
    Rule("skill-invisible-chars", 2, _rx("[\u200b-\u200f\u2060-\u2064\U000e0000-\U000e007f\u202a-\u202e\u2066-\u2069]"),
         "invisible or bidirectional characters in a text or instruction file can hide instructions from a reader",
         "medium", paths=TEXT_DOC_PATH, comments=True, nonascii=True),
    # ---- 3 install and build hooks ----------------------------------------
    Rule("fetch-pipe-shell", 3,
         _rx(r"\b(?:curl|wget|fetch)\b[^|;\n]*\|\s*(?:sudo\s+)?(?:(?:ba|z|da|k)?sh|python[\d.]*|perl|ruby|node)\b|"
             r"\b(?:ba|z)?sh\s+-c\s+[\"']?\$\(\s*(?:curl|wget)|\b(?:ba|z)?sh\s+<\(\s*(?:curl|wget)|"
             r"(?i:(?:iwr|irm|Invoke-WebRequest|Invoke-RestMethod|DownloadString)\b[^\n|]*\|\s*(?:iex|Invoke-Expression))"),
         "downloads a script and runs it without a check", "high", tags=("run",), cap="exec"),
    Rule("setup-run", 3,
         _rx(r"\bcmdclass\b|\bos\.system\(|\bsubprocess\.|\burlopen\b|urllib\.request|\brequests\.(?:get|post)\b|\bsocket\b"),
         "a build script that runs commands or reaches the network at install time", "medium",
         paths=_rx(r"(?:^|/)setup\.py$"), cap="proc"),
    Rule("pth-import", 3, _rx(r"^\s*import\s"), "a .pth file that imports code runs at every interpreter start", "high",
         paths=_rx(r"\.pth$")),
    Rule("startup-module", 3, _rx(r"\S"), "a module Python imports at startup by name", "medium",
         paths=_rx(r"(?:^|/)(?:sitecustomize|usercustomize)\.py$")),
    Rule("npm-lifecycle-risky", 3,
         _rx(r"\"(?:preinstall|install|postinstall|prepare|prepack|prepublish(?:Only)?)\"\s*:\s*\"[^\"]*"
             r"(?:curl|wget|node\s+-e|\bsh\s+-c|\|\s*(?:ba)?sh|powershell|eval|base64|https?://)"),
         "an npm install script that downloads or evaluates", "high", paths=_rx(r"(?:^|/)package\.json$"), tags=("run",)),
    Rule("npm-lifecycle", 3,
         _rx(r"\"(?:preinstall|install|postinstall)\"\s*:\s*\""),
         "an npm script that runs when the package is installed", "medium", paths=_rx(r"(?:^|/)package\.json$")),
    Rule("composer-hook", 3, _rx(r"\"(?:pre-install-cmd|post-install-cmd|post-update-cmd|post-autoload-dump)\""),
         "a Composer script that runs on install", "medium", paths=_rx(r"(?:^|/)composer\.json$")),
    Rule("build-backend-path", 3, _rx(r"^\s*backend-path\s*="),
         "a build backend loaded from the repository itself", "medium", paths=_rx(r"(?:^|/)pyproject\.toml$")),
    Rule("build-rs-spawn", 3, _rx(r"Command::new|TcpStream|\breqwest\b|\bureq\b"),
         "a Rust build script that runs commands or reaches the network", "medium",
         paths=_rx(r"(?:^|/)build\.rs$"), cap="proc"),
    Rule("go-generate-fetch", 3, _rx(r"//go:generate\b[^\n]*\b(?:curl|wget|sh|bash)\b"),
         "a go:generate line that downloads or runs a shell", "medium", comments=True),
    Rule("cmake-fetch", 3, _rx(r"\bfile\(\s*DOWNLOAD\b|\bexecute_process\("),
         "a CMake step that downloads or runs commands", "low",
         paths=_rx(r"(?:^|/)CMakeLists\.txt$|\.cmake$")),
    Rule("terraform-provisioner", 3,
         _rx(r"provisioner\s+\"(?:local-exec|remote-exec)\"|data\s+\"external\""),
         "a Terraform step that runs a command", "medium", paths=_rx(r"\.(?:tf|tofu)$"), cap="proc"),
    Rule("workflow-target", 3, _rx(r"\bpull_request_target\b"),
         "a workflow that runs with write access on pull requests from forks", "medium",
         paths=_rx(_WORKFLOW)),
    Rule("workflow-inject", 3,
         _rx(r"\$\{\{\s*github\.(?:head_ref|event\.(?:issue\.(?:title|body)|pull_request\.(?:title|body|head\.(?:ref|label))|"
             r"comment\.body|review\.body|review_comment\.body|head_commit\.(?:message|author\.(?:name|email))|"
             r"commits\S*\.message))"),
         "text from a pull request is used inside a workflow, where it can inject commands", "medium",
         paths=_rx(_WORKFLOW)),
    # ---- 4 auth backdoors --------------------------------------------------
    Rule("cred-literal", 4,
         _rx(r"(?i)(?:password|passwd|pwd|secret|aws[_-]?secret[_-]?access[_-]?key|api[_-]?key|apikey|access[_-]?token|auth[_-]?token|"
             r"private[_-]?key|client[_-]?secret)[\"']?\s*[:=]\s*[\"'](?P<v>[^\"'\s]{6,})[\"']"),
         "a credential written in the source", "medium", mask=True, veto=_not_placeholder),
    Rule("token-shape", 4,
         _rx(r"\bAKIA[0-9A-Z]{16}\b|\bghp_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b|\bglpat-[A-Za-z0-9_-]{20}\b|"
             r"\bxox[abprs]-[A-Za-z0-9-]{10,}|\bsk-[A-Za-z0-9]{32,}\b|\bAIza[0-9A-Za-z_-]{35}\b|\bnpm_[A-Za-z0-9]{36}\b|"
             r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"),
         "a key or token in a known provider shape", "high", mask=True, docs=True),
    Rule("credential-compare", 4,
         _rx(r"(?i)\b\w*(?:password|passwd|pwd|passphrase|secret|api_?key|(?:auth|access|api|bearer|session|csrf|admin|user)_?token)\w*\s*(?:===?|!==?|\.equals\(|hash_equals\()\s*[\"'][^\"']{3,}[\"']|"
             r"[\"'][^\"']{3,}[\"']\s*(?:===?|!==?)\s*\w*(?:password|passwd|secret|(?:auth|access|api|bearer|session|csrf|admin|user)_?token)\w*|"
             r"[\"'][^\"']{3,}[\"']\.equals\(\s*\w*(?:password|passwd|pwd|secret|(?:auth|access|api|bearer|session|csrf|admin|user)_?token)\w*"),
         "a credential is compared with a fixed value, so that value always works", "high", mask=True),
    Rule("token-compare", 4,
         _rx(r"\b(?:\$?token|\w*[a-z]Token)\s*(?:===?|!==?|\.equals\()\s*[\"'](?=[^\"']*\d)[^\"']{3,}[\"']"),
         "a token is compared with a fixed value that has digits, so that value always works", "high", mask=True),
    Rule("magic-user", 4,
         _rx(r"(?i)\b(?:user(?:name)?|login|uname)\w*\s*===?\s*[\"'](?:admin|root|backdoor|debug|support|superuser)[\"']\s*(?:&&|\band\b|\|\||\bor\b)"),
         "a fixed account name is checked in a login condition", "medium"),
    Rule("request-secret-compare", 4,
         _rx(r"(?i)(?:request\.(?:headers|args|GET|POST|query|form)\S*|\$_(?:GET|POST|REQUEST|COOKIE|SERVER)\[[^\]]+\]|req\.(?:headers|query|body)\S*)"
             r"\s*(?:===?|!==?)\s*[\"'][^\"']{4,}[\"']"),
         "a request value is compared with a fixed secret-looking string", "medium", mask=True,
         veto=lambda m, line: not re.search(r"(?i)key|token|auth|secret|pass|admin|debug|magic|backdoor|cmd|exec", m.group(0))),
    Rule("auth-off-name", 4,
         _rx(r"(?i)\b(?:backdoor|master[_-]?(?:password|key)|magic[_-]?(?:password|token|key)|skip[_-]?auth\w*|"
             r"bypass[_-]?(?:auth|login|check)\w*|disable[_-]?auth\w*|auth[_-]?disabled|no[_-]?auth|noauth)\b"),
         "a name that says authentication is skipped or bypassed", "medium", veto=_prose_backdoor),
    Rule("auth-hard-true", 4,
         _rx(r"(?i)\b(?:is_?authenticated|authenticated|authorized|is_?admin|is_?superuser|logged_?in)\s*=\s*(?:True|true|1)\b|"
             r"\bauth\w*(?:_enabled|_required)\s*[:=]\s*(?:False|false|0|off)\b"),
         "an authentication or admin flag set to a fixed value", "medium"),
    # ---- 5 trigger conditions ---------------------------------------------
    Rule("gate-date-epoch", 5,
         _rx(r"time\.time\(\)\s*(?:>=?|<=?)\s*1[5-9]\d{8}\b|Date\.now\(\)\s*(?:>=?|<=?)\s*\d{12}\b|"
             r"(?:>=?|<=?|==)\s*datetime(?:\.date)?\(\s*20[2-9]\d\b|new Date\(\s*[\"'`]20[2-9]\d[^)]*\)\s*(?:<=?|>=?)"),
         "code that depends on a fixed date", "medium", tags=("gate",)),
    Rule("gate-date-now", 5,
         _rx(r"(?i)(?:datetime|date|time|Date|Time)\w*\.(?:now|today|utcnow)\(\)\s*(?:>=?|<=?|==)|new Date\(\)\s*(?:>=?|<=?|==)"),
         "code that depends on the current date", "low", tags=("gate",)),
    Rule("gate-host", 5,
         _rx(r"(?:gethostname|getHostName|platform\.node|os\.hostname|COMPUTERNAME|HOSTNAME|nodename)\W{0,6}[^=!\n]{0,20}"
             r"(?:===?|!==?|\.equals\(|\.startswith\(|\.endswith\()\s*[\"']"),
         "code that depends on the machine's host name", "medium", tags=("gate",)),
    Rule("gate-user", 5,
         _rx(r"(?:getuser|getlogin|whoami|userInfo|user\.name|\$USER|USERNAME|Environment\.UserName)\W{0,8}"
             r"(?:(?:===?|!==?|\.equals\()\s*[\"']|\bin\s*[\[({])"),
         "code that depends on the user account", "medium", tags=("gate",)),
    Rule("gate-env", 5,
         _rx(r"(?:os\.environ(?:\.get)?|getenv|process\.env|\bENV)\W{0,3}[^=!\n]{0,40}(?:===?|!==?)\s*[\"'][^\"']+[\"']"),
         "code that depends on an environment variable's value", "low", tags=("gate",)),
    Rule("gate-weekday", 5,
         _rx(r"(?:tm_wday|\.getDay\(\)|\.weekday\(\)|\.DayOfWeek)\s*(?:===?|>=|<=)\s*\d"),
         "code that depends on the day of the week", "medium", tags=("gate",)),
    Rule("gate-random", 5,
         _rx(r"random\.random\(\)\s*<\s*0?\.0\d*|Math\.random\(\)\s*<\s*0?\.0|\brand\(\)\s*%\s*\d{3,}\s*==\s*0|"
             r"\bmt_rand\([^)]*\)\s*(?:==|<)"),
         "code that runs only on a rare random draw", "medium", tags=("gate",)),
    Rule("gate-counter", 5,
         _rx(r"(?i)\b(?:run_?count|launch_?count|exec_?count|counter|runs|attempts|tries)\b\s*(?:>=?|==)\s*\d{2,}"),
         "code that runs only after a count of runs", "low", tags=("gate",)),
    # ---- 6 network surprises ----------------------------------------------
    Rule("raw-listener", 6,
         _rx(r"\bsocket\.bind\(|\.bind\(\s*\(?\s*[\"'](?:0\.0\.0\.0|::)?[\"']\s*,|\.listen\(\s*\d?\s*\)|"
             r"\bServerSocket\s*\(|\bnet\.Listen\(|\bTcpListener(?:::bind|\()|\bTCPServer\.new|\bnc\s+-l|"
             r"\bsocat\b[^\n]*LISTEN"),
         "opens a listening socket", "medium", cap="net",
         lit=("bind(", "listen(", "serversocket", "net.listen", "tcplistener", "tcpserver", "nc -l", "socat")),
    Rule("http-listener", 6,
         _rx(r"\.listen\(\s*\d{2,5}|\bhttp\.ListenAndServe\(|\bHTTPServer\(|\bcreateServer\(|host\s*=\s*[\"']0\.0\.0\.0[\"']"),
         "starts an HTTP listener", "low", cap="net"),
    Rule("hard-ip", 6,
         _rx(r"[\"'(=/](?!(?:127|10|0|255)\.)(?!192\.168\.)(?!172\.(?:1[6-9]|2\d|3[01])\.)(?!169\.254\.)"
             r"(?!192\.0\.2\.|198\.51\.100\.|203\.0\.113\.)"
             r"(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?::\d+)?(?=[\"'/):\s,]|$)"),
         "a fixed public IP address (medium next to a connect call)", "medium", cap="net",
         needs=_rx(r"(?i)connect|sock|\bhttp|\burl\b|\bhost\b|\baddr|\bcurl\b|\bwget\b|requests|fetch|\bdial\b|\bopen\("),
         anchor=_rx(r"\d\.\d{1,3}\.\d{1,3}\.\d")),
    Rule("reverse-shell", 6,
         _rx(r"/dev/(?:tcp|udp)/|\b(?:nc|ncat|netcat)\s+(?:[^|\n]*\s)?-[a-z]*e\s|\bmkfifo\b[^\n]*\b(?:nc|ncat|sh)\b|"
             r"\bdup2\(\s*\w+\.fileno\(\)|\bpty\.spawn\(\s*[\"'\[]+\s*(?:/bin/)?(?:ba|z)?sh|\bsocat\b[^\n]*(?:EXEC|exec):|"
             r"New-Object\s+(?:System\.)?Net\.Sockets\.TCPClient|\bbash\s+-i\b|\bsh\s+-i\s*[>&<]"),
         "a reverse-shell pattern: a shell wired to a network connection", "high", cap="net", lit=("/dev/tcp", "/dev/udp", "nc ", "ncat", "netcat", "mkfifo", "dup2(", "pty.spawn", "socat", "tcpclient", "bash -i", "sh -i")),
    Rule("exfil-endpoint", 6,
         _rx(r"(?i)pastebin\.com/raw|transfer\.sh|webhook\.site|requestbin|pipedream\.net|"
             r"ngrok(?:-free)?\.(?:io|app|dev)|serveo\.net|localtunnel|burpcollaborator|"
             r"\boast\.(?:pro|live|site|fun|me|online)|interact\.sh|discord(?:app)?\.com/api/webhooks|"
             r"api\.telegram\.org/bot|[a-z2-7]{16,56}\.onion\b|hooks\.slack\.com/services|canarytokens|"
             r"ipinfo\.io|ifconfig\.me|icanhazip|api\.ipify"),
         "a known drop, tunnel or webhook endpoint that attackers use", "medium", cap="net"),
    Rule("miner-pool", 6, _rx(r"stratum(?:2)?\+(?:tcp|ssl|tls)://"),
         "a cryptocurrency mining pool address", "medium", cap="net"),
    Rule("dns-subshell", 6, _rx(r"(?i)\b(?:nslookup|dig)\s[^\n|]*(?:\$\(|`|\$\{)"),
         "a DNS lookup of a name built from command output (DNS exfiltration)", "high", cap="net"),
    Rule("dns-built-name", 6,
         _rx(r"(?:resolver\.(?:query|resolve)|dns\.resolve\w*|getaddrinfo|gethostbyname|Resolve-DnsName|"
             r"InetAddress\.getByName)\([^)\n]*(?:\+|%|\.format|\bf[\"']|\$\{|\.join|b32|base32|hex)"),
         "a DNS lookup of a name built at run time", "medium", cap="net"),
    # ---- 7 exfiltration ----------------------------------------------------
    Rule("secret-read", 7,
         _rx(r"(?i)(?:~|\$HOME|\bhome\b|expanduser|homedir|Path\.home)[^\n]{0,40}"
             r"(?:\.ssh|\.aws|\.npmrc|\.pypirc|\.netrc|\.git-credentials|\.docker/config|\.kube/config|\.gnupg|\.config/gcloud|\.azure)|"
             r"/etc/(?:shadow|sudoers)|\bid_(?:rsa|ed25519|ecdsa|dsa)\b|\.aws/credentials|"
             r"security\s+find-(?:generic|internet)-password|Login Data|Cookies\.sqlite|logins\.json|\bwallet\.dat\b|"
             r"\bos\.environ\.items\(\)|"
             r"JSON\.stringify\(\s*process\.env\s*\)|\bObject\.(?:keys|entries|assign)\([^)]*process\.env|"
             r"\bprintenv\b|\$\(\s*(?:env|set)\s*\)|`\s*env\s*`|\bos\.Environ\(\)|\bENV\.to_h\b|\bSystem\.getenv\(\)"),
         "reads a secret store or dumps the environment", "low", tags=("secret",), cap="secret"),
    Rule("send-tag", 7, _rx(_SEND), "sends data out", TAG, tags=("send",), cap="net"),
    Rule("download-tag", 8, _rx(_DOWNLOAD), "downloads data", TAG, tags=("download",), cap="net",
         veto=_tool_as_file),
    # ---- 8 process and file abuse -----------------------------------------
    Rule("shell-spawn", 8,
         _rx(r"\bos\.(?:system|popen)\s*\(|__import__\([^)]*\)\.(?:system|popen)\s*\(|\b(?:child_process|cp|childProcess)\.(?:exec|execSync)\s*\(|"
             r"(?<![\w.])execSync\s*\(|\bRuntime\.getRuntime\(\)\.exec\s*\(|\bProcess\.Start\s*\(|"
             r"(?<![\w.])(?:shell_exec|passthru|proc_open|popen)\s*\(|\bKernel\.system\s*\(|\bIO\.popen\s*\(|"
             r"subprocess\.\w+\([^\n]*shell\s*=\s*True|exec\.Command\(\s*[\"'](?:/bin/)?(?:ba)?sh|%x[\{\(]|"
             r"(?<![\w.])system\s*\(\s*(?![\"'?])"),
         "starts a shell command", "medium", cap="proc", veto=_defines_or_prose_system,
         weak=_rx(r"(?:os\.(?:system|popen)|Runtime\.getRuntime\(\)\.exec|Process\.Start|system|popen|exec|execSync)\s*\(\s*"
                  r"(?:\"[^\"]*\"|'[^']*')\s*[,)]"),
         lit=("os.system", "os.popen", "__import__", "child_process", "cp.exec", "childprocess", "execsync", "runtime.getruntime",
              "shell_exec", "passthru", "proc_open", "process.start", "kernel.system", "io.popen", "popen",
              "subprocess", "exec.command", "%x", "system")),
    Rule("shell-interp", 8,
         _rx(r"[\"'](?:/bin/)?(?:ba|z|da)?sh[\"']\s*,\s*[\"']-c[\"']|\b(?:ba)?sh\s+-c\s+[\"'$]|cmd(?:\.exe)?\s+/c\s+[\w\"'%$]|"
             r"Command::new\(\s*[\"'](?:/bin/)?(?:ba|z|da)?sh[\"']\s*\)|launchPath\s*=\s*[\"']/bin/(?:ba)?sh[\"']|"
             r"(?i:powershell(?:\.exe)?\s+(?:-\w+\s+)*-w\w*\s+hidden)"),
         "starts a shell interpreter with a command string", "medium", cap="proc", lit=("'-c'", '"-c"', "sh -c", "cmd /c", "cmd.exe /c", "hidden", "command::new", "launchpath")),
    Rule("ps-flags", 8, _rx(r"(?i)powershell(?:\.exe)?\s+(?:-\w+\s+)*-(?:nop\w*|ExecutionPolicy\s+Bypass)\b"),
         "PowerShell started with its safeguards off", "low", cap="proc", lit=("-nop", "-executionpolicy")),
    Rule("ps-encoded", 8, _rx(r"(?i)-(?:EncodedCommand|enc|ec)\s+[A-Za-z0-9+/=]{16,}"),
         "PowerShell runs an encoded command", "high", cap="proc", lit=("-enc", "-ec ")),
    Rule("chmod-wide", 8,
         _rx(r"\bchmod\s+(?:-R\s+)?(?:[0-7]?777|[ugoa]*\+s\b|[24][0-7]{3}\b)|os\.chmod\([^)]*,\s*0o?(?:[0-7]{2}[2367]|[24][0-7]{3})\b|S_ISUID"),
         "makes a file world-writable or set-uid", "medium", cap="persist"),
    Rule("chmod-x-tag", 8, _rx(r"\bchmod\s+(?:-R\s+)?(?:\+x|[ugoa]+\+x|[0-7]{0,2}[1357][0-7]{0,2}\b)|os\.chmod\([^)]*,\s*0o?[0-7]*[1357][0-7]{0,2}\b"),
         "makes a file executable", TAG, tags=("chmodx",)),
    Rule("startup-write", 8,
         _rx(r"(?i)/etc/cron\.|\bcrontab\b|/var/spool/cron|/etc/rc\.local|/etc/profile(?:\.d)?\b|"
             r"(?:~|\$HOME|\$\{HOME\}|/home/[^/\s\x22\x27]+|/root|/Users/[^/\s\x22\x27]+)/\.(?:bashrc|bash_profile|profile|zshrc|zprofile|xprofile)|\.config/autostart|LaunchAgents|LaunchDaemons|"
             r"/etc/systemd/system|\.config/systemd/user|systemctl\s+(?:--user\s+)?enable|"
             r"HKEY_(?:CURRENT_USER|LOCAL_MACHINE)\\+[^\n]*\\+(?:Run|RunOnce)\b|\breg\s+add\s+HK\w+\\+[^\n]*\\+(?:Run|RunOnce)\b|\bschtasks(?:\.exe)?\s+/create\b|"
             r"Start Menu\\+Programs\\+Startup|authorized_keys|ld\.so\.preload|/etc/sudoers|\bvisudo\b|"
             r"\.git/hooks/|core\.hooksPath|/etc/init\.d/|update-rc\.d"),
         "writes to a place that runs code at login, boot or commit", "medium", cap="persist"),
    Rule("path-hijack", 8,
         _rx(r"(?:export\s+)?\bPATH\s*=\s*[\"']?(?:/tmp|/var/tmp|/dev/shm|\.)[:/\"']|\bLD_PRELOAD\s*="),
         "puts a writable folder first on PATH, or sets LD_PRELOAD", "medium", cap="persist"),
    # ---- miners (card 1498, layer 1) ---------------------------------------
    Rule("miner-client", 6,
         _rx(r"(?i)\bxmrig\b|--donate-level\b|--coin[= ]+(?:monero|xmr|randomx\w*)\b|"
             r"\bsupportxmr\.com\b|\bnanopool\.org\b|\bminexmr\.com\b|\bhashvault\.pro\b|"
             r"\bmoneroocean\.stream\b|\bc3pool\.com\b|\b(?:crypto|mo)?night[-_]?hash\b|\bcryptonight\b"),
         "a miner program, miner flag or mining pool host", "medium", cap="net",
         veto=lambda m, line: _QUOTED_WORD(line, m.start(), m.end())),
    Rule("miner-algo-pool", 6, _rx(r"(?i)\b(?:randomx|cryptonight|rx/0)\b"),
         "a mining hash algorithm named next to a pool, wallet or miner setting", "medium", cap="net",
         also=_rx(r"(?i)stratum|--url\b|\bpool\b|\bwallet\b|--donate|--user\b|--pass\b|nicehash|minexmr")),



    # ---- 10 weakened checks (the added side; removals are in rco.ci.suspect_diff) ----
    Rule("tls-off", 10, _rx(_TLS_SKIP), "turns certificate or host checks off", "medium", veto=_defines),
    Rule("auth-open", 10,
         _rx(r"\bAllowAny\b|\bpermit_?All\(\)|\bcsrf_exempt\b|csrf\(\)\.disable|@PermitAll\b|\bAllowAnonymous\b|"
             r"login_required\s*=\s*False|skip_before_(?:action|filter)\s+:(?:authenticate|authorize|verify_authenticity)\w*|ALLOWED_HOSTS\s*=\s*\[\s*[\"']\*[\"']"),
         "opens an endpoint or setting to everyone", "medium"),
    Rule("test-skip", 10,
         _rx(r"@(?:pytest\.mark\.skip|unittest\.skip|Ignore|Disabled)\b|\b(?:xit|xdescribe|xtest)\(|"
             r"\b(?:it|describe|test)\.skip\(|\bt\.Skip(?:f|Now)?\(|\[Ignore\]|#\[ignore\]|\bpytest\.skip\(|"
             r"@Test\(enabled\s*=\s*false"),
         "a test is skipped", "medium", diff_only=True, keep=True, lit=("skip", "xit(", "xdescribe", "xtest", "ignore", "enabled")),
    Rule("ci-loosen", 10,
         _rx(r"continue-on-error:\s*true|\|\|\s*true\b|\bif:\s*false\b|--no-verify|--no-gpg-sign|\bset\s+\+e\b|"
             r"--exit-zero|fail[-_]under\s*[=:]\s*0\b|--cov-fail-under=0|allow_failures"),
         "a CI step can fail without failing the build", "medium", diff_only=True,
         paths=_rx(_CI_ANY + r"|(?:^|/)(?:tox\.ini|setup\.cfg|pyproject\.toml|\.pre-commit-config\.yaml)$")),
    Rule("workflow-write-perm", 10,
         _rx(r"\b(?:contents|packages|id-token|actions|pull-requests|security-events|checks|statuses)\s*:\s*write\b|"
             r"\bpermissions\s*:\s*write-all\b"),
         "a workflow asks for write permission", "medium", diff_only=True, paths=_rx(_WORKFLOW)),
    Rule("debug-on", 10, _rx(r"\bDEBUG\s*=\s*True\b"), "debug mode turned on", "low", diff_only=True, keep=True),
)

# ---- supply chain: the pieces rco.ci.suspects reads by file, not by line ----------

DEP_FILES = _rx(
    r"(?:^|/)(?:requirements[^/]*\.(?:txt|in)|constraints[^/]*\.txt|pyproject\.toml|package\.json|Gemfile|"
    r"Cargo\.toml|go\.mod|composer\.json)$")

LOCK_MANIFEST: dict[str, tuple[str, ...]] = {
    "package-lock.json": ("package.json",), "yarn.lock": ("package.json",),
    "pnpm-lock.yaml": ("package.json",), "poetry.lock": ("pyproject.toml",),
    "uv.lock": ("pyproject.toml",), "Pipfile.lock": ("Pipfile",),
    "Cargo.lock": ("Cargo.toml",), "Gemfile.lock": ("Gemfile",),
    "go.sum": ("go.mod",), "composer.lock": ("composer.json",),
}

VENDOR_DIR = _rx(r"(?:^|/)(?:vendor|third_party|third-party|node_modules|extern|external|Pods)/")

POPULAR = frozenset(
    "requests numpy pandas flask django urllib3 setuptools pip wheel boto3 botocore certifi idna "
    "cryptography pyyaml jinja2 click pytest scipy sqlalchemy matplotlib pillow tensorflow torch "
    "colorama cffi pycparser attrs packaging six pytz simplejson aiohttp werkzeug markupsafe "
    "lodash express react axios chalk debug moment commander request async underscore uuid "
    "webpack babel typescript eslint prettier jquery vue angular rimraf mkdirp minimist yargs "
    "dotenv cors mongoose mocha jest semver glob inquirer colors tslib rxjs".split())

# ---- coverage matrix (card 1498): the row and level each rule serves -------------------
#
# docs/design/suspects-coverage.md lists the rows rco covers (IN) and the rows GitHub
# covers (OUT). Every rule and check names its row and level here. A few rules from card
# 1466 sit in an OUT row; they keep their behavior and are listed in LEGACY_OUT, so the
# coverage test can hold every other rule to an IN row and stop that list from growing.

LEVELS = ("text", "structure", "behavior")

COVERAGE: dict[str, tuple[str, str]] = {
    # hidden execution
    "dyn-eval": ("import-time payloads", "structure"),
    "ruby-eval": ("import-time payloads", "structure"),
    "eval-callback": ("import-time payloads", "structure"),
    "lit-eval": ("import-time payloads", "structure"),
    "new-function": ("import-time payloads", "structure"),
    "vm-run": ("import-time payloads", "structure"),
    "deserialize": ("import-time payloads", "structure"),
    "reflect-process": ("import-time payloads", "structure"),
    "dyn-import": ("import-time payloads", "structure"),
    "globals-lookup": ("import-time payloads", "structure"),
    "builtin-lookup": ("import-time payloads", "structure"),
    "php-eval-input": ("backdoors and time bombs", "structure"),
    "php-create-function": ("import-time payloads", "structure"),
    "ps-iex": ("download-and-execute", "structure"),
    "shell-eval": ("import-time payloads", "structure"),
    "sql-dyn": ("own-code and workflow vulnerabilities", "structure"),
    "cobol-system": ("import-time payloads", "structure"),
    "decode-tag": ("obfuscation", "structure"),
    "decode-run-line": ("obfuscation", "structure"),
    # obfuscation
    "packed-js": ("obfuscation", "text"),
    "obfuscator-names": ("obfuscation", "text"),
    "escape-run": ("obfuscation", "text"),
    "chr-chain": ("obfuscation", "text"),
    "jsfuck": ("obfuscation", "text"),
    "homoglyph": ("obfuscation", "text"),
    "long-base64": ("obfuscation", "text"),
    "long-hex": ("obfuscation", "text"),
    "bidi-control": ("obfuscation", "text"),
    "zero-width": ("obfuscation", "text"),
    "high-entropy": ("obfuscation", "text"),
    "rebuilt-concat": ("obfuscation", "text"),
    "rot13-text": ("obfuscation", "text"),
    # install and build hooks
    "fetch-pipe-shell": ("download-and-execute", "text"),
    "setup-run": ("install hooks", "structure"),
    "pth-import": ("install hooks", "structure"),
    "startup-module": ("install hooks", "structure"),
    "npm-lifecycle-risky": ("install hooks", "structure"),
    "npm-lifecycle": ("install hooks", "structure"),
    "composer-hook": ("install hooks", "structure"),
    "build-backend-path": ("install hooks", "structure"),
    "build-rs-spawn": ("install hooks", "structure"),
    "go-generate-fetch": ("install hooks", "structure"),
    "cmake-fetch": ("install hooks", "structure"),
    "terraform-provisioner": ("install hooks", "structure"),
    "workflow-target": ("malicious workflow steps or PRs", "structure"),
    "workflow-inject": ("own-code and workflow vulnerabilities", "structure"),
    # auth backdoors
    "cred-literal": ("leaked secrets", "text"),
    "token-shape": ("leaked secrets", "text"),
    "credential-compare": ("backdoors and time bombs", "structure"),
    "token-compare": ("backdoors and time bombs", "structure"),
    "magic-user": ("backdoors and time bombs", "structure"),
    "request-secret-compare": ("backdoors and time bombs", "structure"),
    "auth-off-name": ("backdoors and time bombs", "structure"),
    "auth-hard-true": ("backdoors and time bombs", "structure"),
    # trigger conditions
    "gate-date-epoch": ("backdoors and time bombs", "structure"),
    "gate-date-now": ("backdoors and time bombs", "structure"),
    "gate-host": ("backdoors and time bombs", "structure"),
    "gate-user": ("backdoors and time bombs", "structure"),
    "gate-env": ("backdoors and time bombs", "structure"),
    "gate-weekday": ("backdoors and time bombs", "structure"),
    "gate-random": ("backdoors and time bombs", "structure"),
    "gate-counter": ("backdoors and time bombs", "structure"),
    # network
    "raw-listener": ("backdoors and time bombs", "behavior"),
    "http-listener": ("backdoors and time bombs", "behavior"),
    "hard-ip": ("backdoors and time bombs", "text"),
    "reverse-shell": ("backdoors and time bombs", "behavior"),
    "exfil-endpoint": ("env and credential exfiltration", "text"),
    "miner-pool": ("miners", "text"),
    "miner-client": ("miners", "text"),
    "miner-algo-pool": ("miners", "text"),
    "dns-subshell": ("env and credential exfiltration", "behavior"),
    "dns-built-name": ("env and credential exfiltration", "behavior"),
    # exfiltration
    "secret-read": ("env and credential exfiltration", "behavior"),
    "send-tag": ("env and credential exfiltration", "behavior"),
    "download-tag": ("download-and-execute", "behavior"),
    # process and file abuse
    "shell-spawn": ("download-and-execute", "structure"),
    "shell-interp": ("download-and-execute", "structure"),
    "ps-flags": ("download-and-execute", "structure"),
    "ps-encoded": ("obfuscation", "text"),
    "chmod-wide": ("persistence", "structure"),
    "chmod-x-tag": ("download-and-execute", "structure"),
    "startup-write": ("persistence", "structure"),
    "path-hijack": ("persistence", "structure"),
    # weakened checks
    "tls-off": ("own-code and workflow vulnerabilities", "structure"),
    "auth-open": ("own-code and workflow vulnerabilities", "structure"),
    "test-skip": ("own-code and workflow vulnerabilities", "structure"),
    "ci-loosen": ("malicious workflow steps or PRs", "structure"),
    "workflow-write-perm": ("malicious workflow steps or PRs", "structure"),
    "debug-on": ("own-code and workflow vulnerabilities", "structure"),
    # checks outside the line-rule table (rco.ci.suspects and rco.ci.suspect_diff)
    "minified": ("vendored code", "structure"),
    "decode-then-run": ("obfuscation", "structure"),
    "secret-then-send": ("env and credential exfiltration", "behavior"),
    "gated-risky-call": ("backdoors and time bombs", "behavior"),
    "download-then-chmod": ("download-and-execute", "behavior"),
    "typosquat-name": ("typosquat by name similarity", "text"),
    "typosquat-package": ("typosquat by name similarity", "text"),
    "dep-source": ("install hooks", "structure"),
    "dep-unpinned": ("dependency hygiene", "structure"),
    "action-unpinned": ("dependency hygiene", "structure"),
    "action-branch": ("dependency hygiene", "structure"),
    "action-tag": ("dependency hygiene", "structure"),
    "image-unpinned": ("dependency hygiene", "structure"),
    "lock-alone": ("dependency hygiene", "structure"),
    "auth-removed": ("own-code and workflow vulnerabilities", "structure"),
    "gate-removed": ("malicious workflow steps or PRs", "structure"),
    "test-deleted": ("own-code and workflow vulnerabilities", "structure"),
    "power-gained": ("compromised-version capability changes", "behavior"),
    "vendored-changed": ("vendored code", "structure"),
    "outside-scope": ("own-code and workflow vulnerabilities", "structure"),
    # structure level (card 1498, layer 2)
    "wipe-device": ("destructive logic", "structure"),
    "delete-root-or-home": ("destructive logic", "structure"),
    "fork-bomb": ("destructive logic", "structure"),
    "import-time-call": ("import-time payloads", "structure"),
    "startup-payload": ("persistence", "structure"),
    "shipped-binary": ("shipped binaries", "structure"),
    # behavior level (card 1498, layer 3)
    "spyware-exfil": ("spyware", "behavior"),
    "miner-compute-net": ("miners", "behavior"),
    "home-walk-delete": ("destructive logic", "behavior"),
    "persist-with-net": ("persistence", "behavior"),
    "download-and-run": ("download-and-execute", "behavior"),
    "graph-import-payload": ("import-time payloads", "behavior"),
    "graph-spyware-exfil": ("spyware", "behavior"),
    "graph-secret-exfil": ("env and credential exfiltration", "behavior"),
    "graph-download-exec": ("download-and-execute", "behavior"),
    "graph-miner-net": ("miners", "behavior"),
    "graph-persist-net": ("persistence", "behavior"),
    # agent instruction files (0.3.2)
    "skill-fetch-exec": ("download-and-execute", "text"),
    "skill-decode-exec": ("obfuscation", "text"),
    "skill-secret-exfil": ("env and credential exfiltration", "text"),
    "skill-instruction-override": ("backdoors and time bombs", "text"),
    "skill-hidden-comment": ("obfuscation", "text"),
    "skill-invisible-chars": ("obfuscation", "text"),
}

# Rules from before the matrix that sit in an OUT row. Kept as they are for compatibility;
# retiring them is a separate decision. No new rule may join this list.
LEGACY_OUT: frozenset[str] = frozenset({
    "sql-dyn", "workflow-inject", "cred-literal", "token-shape",
    "tls-off", "auth-open", "test-skip", "debug-on",
    "dep-unpinned", "action-unpinned", "action-branch", "action-tag", "image-unpinned", "lock-alone",
    "auth-removed", "test-deleted", "outside-scope",
})


def coverage_of(rule_id: str) -> tuple[str, str]:
    """(row, level) of a rule or check id, or ("", "") when it declares none."""
    return COVERAGE.get(rule_id, ("", ""))


from dataclasses import replace as _replace  # noqa: E402

RULES = tuple(_replace(r, row=COVERAGE.get(r.id, ("", ""))[0], level=COVERAGE.get(r.id, ("", ""))[1])
              for r in RULES)

# the pieces of the "touches more than it says" and "gains a power" checks
DECLARATIVE_ROLE = _rx(
    r"(?i)(?:^|/)(?:model|models|schema|schemas|types?|constants?|consts?|enums?|dto|entity|entities|style|styles|"
    r"theme|i18n|locale|locales|fixtures?|data|static|assets)(?:/|\.|_|$)")

DOC_PATH = _rx(r"(?i)\.(?:md|markdown|rst|txt|adoc|org)$|(?:^|/)(?:LICENSE|COPYING|NOTICE|CHANGELOG)[^/]*$")
DATA_PATH = _rx(r"(?i)\.(?:json|jsonl|ndjson|csv|tsv|svg|map)$")  # data nothing runs; only path-scoped rules read it
LOCK_PATH = _rx(
    r"(?:^|/)(?:package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|uv\.lock|Pipfile\.lock|Cargo\.lock|"
    r"Gemfile\.lock|go\.sum|composer\.lock)$")
TESTY_PATH = _rx(r"(?i)(?:^|/)(?:tests?|spec|__tests__|testdata|fixtures?)/|(?:^|/)test_[^/]*$|_test\.[a-z]+$|\.(?:test|spec)\.[a-z]+$")
