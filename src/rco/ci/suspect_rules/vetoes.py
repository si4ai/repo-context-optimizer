from __future__ import annotations

import re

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
_SAFE_YAML_LOADER = _rx(r"\b(?:C?SafeLoader|C?BaseLoader)\b")
_SAFE_TORCH_WEIGHTS = _rx(r"\bweights_only\s*=\s*True\b")
_SAFE_PHP_UNSERIALIZE = _rx(r"['\"]allowed_classes['\"]\s*=>\s*false\b", re.IGNORECASE)


def _safe_deserialize(m: re.Match[str], line: str) -> bool:
    """Veto quoted-word table entries and safe deserialization options on the same line."""
    if _quoted_word(m, line):
        return True
    hit = m.group(0)
    if hit.startswith(("yaml.load", "jsyaml.load", "jsYaml.load")):
        return bool(_SAFE_YAML_LOADER.search(line))
    if hit.startswith("torch.load"):
        return bool(_SAFE_TORCH_WEIGHTS.search(line))
    if hit.lower().startswith(("unserialize", "maybe_unserialize")):
        return bool(_SAFE_PHP_UNSERIALIZE.search(line))
    return False
