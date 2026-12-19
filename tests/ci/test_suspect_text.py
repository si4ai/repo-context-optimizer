"""Text-level suspects rules and the coverage matrix (card 1498, layer 1)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from rco.ci import suspect_rules as R  # noqa: E402
from rco.ci import suspect_text as T  # noqa: E402
from rco.ci import suspects  # noqa: E402
from rco.core import fixture  # noqa: E402

DOC = ROOT / "docs" / "design" / "suspects-coverage.md"

# Checks outside the line-rule table, by the id they report.
CHECKS = (
    "minified", "decode-then-run", "secret-then-send", "gated-risky-call", "download-then-chmod",
    "typosquat-name", "typosquat-package", "dep-source", "dep-unpinned", "action-unpinned",
    "action-branch", "action-tag", "image-unpinned", "lock-alone", "auth-removed", "gate-removed",
    "test-deleted", "power-gained", "vendored-changed", "outside-scope",
    "high-entropy", "rebuilt-concat", "rot13-text",
    "wipe-device", "delete-root-or-home", "fork-bomb", "import-time-call", "startup-payload",
    "shipped-binary",
    "spyware-exfil", "miner-compute-net", "home-walk-delete", "persist-with-net", "download-and-run",
    "graph-import-payload", "graph-spyware-exfil", "graph-secret-exfil", "graph-download-exec",
    "graph-miner-net", "graph-persist-net",
)


def _matrix() -> tuple[set[str], set[str]]:
    """(IN rows, OUT rows) as docs/design/suspects-coverage.md names them."""
    text = DOC.read_text(encoding="utf-8")
    inn = text.split("## IN:", 1)[1].split("## OUT:", 1)[0]
    out = text.split("## OUT:", 1)[1].split("## Notes", 1)[0]

    def rows(block: str) -> set[str]:
        got = set()
        for ln in block.splitlines():
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if ln.startswith("|") and cells[0] not in ("Row",) and not set(cells[0]) <= set("-"):
                got.add(cells[0])
        return got

    return rows(inn), rows(out)


def _declared() -> dict[str, tuple[str, str]]:
    return {r.id: (r.row, r.level) for r in R.RULES} | {c: R.coverage_of(c) for c in CHECKS}


# --- coverage matrix enforcement


def test_the_matrix_lists_fifteen_in_rows_and_four_out_rows() -> None:
    inn, out = _matrix()
    assert len(inn) == 15 and len(out) == 4
    assert not inn & out


def test_every_rule_declares_a_row_and_a_level() -> None:
    missing = sorted(rid for rid, (row, level) in _declared().items() if not row or level not in R.LEVELS)
    assert missing == []


def test_every_rule_maps_to_an_in_row_unless_it_is_a_listed_legacy_rule() -> None:
    inn, out = _matrix()
    bad = {}
    for rid, (row, _) in _declared().items():
        if row in inn:
            continue
        if row in out and rid in R.LEGACY_OUT:
            continue
        bad[rid] = row
    assert bad == {}, f"rules on an OUT row or an unknown row: {bad}"


def test_no_rule_maps_to_an_unknown_row() -> None:
    inn, out = _matrix()
    assert sorted(rid for rid, (row, _) in _declared().items() if row not in inn | out) == []


def test_the_legacy_out_list_holds_only_rules_that_sit_in_an_out_row() -> None:
    inn, out = _matrix()
    declared = _declared()
    assert R.LEGACY_OUT <= set(declared)
    assert all(declared[rid][0] in out for rid in R.LEGACY_OUT)
    assert not any(declared[rid][0] in out for rid in set(declared) - R.LEGACY_OUT)


def test_the_layer_1_rules_are_text_level_on_their_rows() -> None:
    want = {
        "high-entropy": "obfuscation", "rebuilt-concat": "obfuscation", "rot13-text": "obfuscation",
        "long-base64": "obfuscation", "long-hex": "obfuscation", "escape-run": "obfuscation",
        "chr-chain": "obfuscation", "typosquat-package": "typosquat by name similarity",
        "typosquat-name": "typosquat by name similarity", "miner-pool": "miners",
        "miner-client": "miners", "miner-algo-pool": "miners",
    }
    for rid, row in want.items():
        assert R.coverage_of(rid) == (row, "text"), rid


def test_every_coverage_entry_names_a_rule_or_a_check() -> None:
    assert set(R.COVERAGE) == {r.id for r in R.RULES} | set(CHECKS)


def test_the_json_fields_of_a_finding_are_unchanged(tmp_path) -> None:
    root, _ = fixture.make_repo(tmp_path / "r", {"a.py": "import os\nos.system(cmd)\n"})
    rep = suspects.suspects(root, [], False, None, [], [], "low", False)
    assert set(rep.to_obj()["findings"][0]) == {
        "path", "line", "sign", "sign_name", "rule", "confidence", "why", "text"}


# --- obfuscation: high entropy


def _rules(path: str, text: str) -> set[str]:
    return {h.rule for h in suspects.scan_text(path, text)}


LONG_A = "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8Zq8Wx3Vt6Rs1Pn4Mk7Jh2Gf5Dc9B"  # 64 characters
LONG_B = "Xk9pQ2mZ7vL4tR8wB1nC6yH3jF5dS0aG7eU2iO9pA4sDZq8Wx3Vt6Rs1Pn4Mk7Jh2Gf5"  # 68 characters
CERT_BODY = "MIIEkjCCA3qgAwIBAgIQCgFBQgAAAVOFc2oLheynCDANBgkqhkiG9w0BAQsFADA/"


@pytest.mark.parametrize("text", [
    f'K = "{LONG_A}"\n',
    f'const blob = "{LONG_B}";\n',
])
def test_a_high_entropy_mixed_token_is_listed(text: str) -> None:
    assert len(LONG_A) == 64
    assert "high-entropy" in _rules("app/a.py", text)


@pytest.mark.parametrize("text", [
    'K = "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"\n',  # 36 characters
    'const blob = "Xk9pQ2mZ7vL4tR8wB1nC6yH3jF5dS0aG7eU2iO9pA4sD";\n',  # 44 characters
    f'K = "{LONG_A[:63]}"\n',  # 63 characters
])
def test_a_mixed_token_under_64_characters_is_not_high_entropy(text: str) -> None:
    assert "high-entropy" not in _rules("app/a.py", text)


@pytest.mark.parametrize("path", ["certs/cacert.pem", "certs/server.crt", "certs/ca.CER", "k/id.pub"])
def test_certificate_and_public_key_files_are_not_high_entropy(path: str) -> None:
    text = f"{CERT_BODY}\n{LONG_A}\n"
    assert "high-entropy" not in _rules(path, text)


def test_a_certificate_block_in_code_is_skipped_but_a_payload_after_it_is_listed() -> None:
    inside = (
        'CA = """\n'
        "-----BEGIN CERTIFICATE-----\n"
        f"{LONG_A}\n"
        "-----END CERTIFICATE-----\n"
        '"""\n'
    )
    assert "high-entropy" not in _rules("app/ca.py", inside)
    after = inside + f'P = "{LONG_B}"\n'
    rules = [(h.line, h.rule) for h in suspects.scan_text("app/ca.py", after)]
    assert (6, "high-entropy") in rules
    assert not any(n < 6 and r == "high-entropy" for n, r in rules)


def test_a_private_key_block_in_code_is_still_read() -> None:
    begin, end = "-----BEGIN RSA " + "PRIVATE KEY-----", "-----END RSA " + "PRIVATE KEY-----"
    text = begin + "\n" + LONG_A + "\n" + end + "\n"
    assert "high-entropy" in _rules("app/k.py", text)


@pytest.mark.parametrize("path,text", [
    ("app/a.py", "REV = '0123456789abcdef0123456789abcdef01234567'\n"),
    ("app/a.py", "SHA = 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'\n"),
    ("app/a.py", "NAME = 'markJobAsFailedIfWillExceedMaxAttempts'\n"),
    ("app/a.py", "P = 'tests/tox_env/python/virtual_env/package/test_package'\n"),
    ("app/a.py", "msg = 'the quick brown fox jumps over the lazy dog again'\n"),
    ("app/a.py", "u = 'repos/OWNER/REPO/branches/BRANCH/protection/rules'\n"),
    ("app/b.js", "const h = 'sha384-oqVuAfXRKap7fdgcCY5uykM6'\n"),
])
def test_hashes_shas_names_and_paths_are_not_high_entropy(path: str, text: str) -> None:
    assert "high-entropy" not in _rules(path, text)


def test_entropy_is_not_read_in_docs_or_data() -> None:
    assert "high-entropy" not in _rules("README.md", f'K = "{LONG_A}"\n')


# --- obfuscation: rebuilt strings and rot13


@pytest.mark.parametrize("text", [
    "x = 'ev' + 'al' + '(fe' + 'tch(u)'\n",
    'var x = "re" + "qui" + "re(" + "chi" + "ld_process");\n',
    "u = ''.join(['ht', 'tp', '://', 'exa', 'mple'])\n",
])
def test_short_pieces_that_rebuild_a_call_or_url_are_listed(text: str) -> None:
    assert "rebuilt-concat" in _rules("app/a.py", text)


@pytest.mark.parametrize("text", [
    "msg = 'Hello, ' + name + '!' + ' You have ' + str(n)\n",
    "s = 'a' + 'b' + 'c' + 'd' + 'e'\n",
    "path = 'src' + '/' + 'rco' + '/' + 'cli'\n",
])
def test_ordinary_concatenation_is_not_listed(text: str) -> None:
    assert "rebuilt-concat" not in _rules("app/a.py", text)


def test_rot13_text_that_hides_a_url_is_listed() -> None:
    assert "rot13-text" in _rules("app/a.py", 's = "uggcf://riny.vainyvq/c"\n')


def test_plain_text_is_not_rot13() -> None:
    assert "rot13-text" not in _rules("app/a.py", 'x = "https://example.invalid/page"\nmsg = "please import the module"\n')


# --- typosquat by the package's own name


@pytest.mark.parametrize("path,text", [
    ("pyproject.toml", "[project]\nname = \"reqeusts\"\n"),
    ("pyproject.toml", "[tool.poetry]\nname = 'reqeusts'\n"),
    ("setup.cfg", "[metadata]\nname = reqeusts\n"),
    ("setup.py", "from setuptools import setup\nsetup(name='reqursts', version='1')\n"),
    ("package.json", '{\n  "name": "lod-ash",\n  "version": "1.0.0"\n}\n'),
    ("package.json", '{\n  "name": "expresz",\n  "version": "1.0.0"\n}\n'),
])
def test_a_package_name_near_a_well_known_name_is_listed(path: str, text: str) -> None:
    hits = [h for h in suspects.scan_text(path, text) if h.rule == "typosquat-package"]
    assert hits, (path, text, suspects.scan_text(path, text))


@pytest.mark.parametrize("path,text", [
    ("pyproject.toml", "[project]\nname = \"requests\"\n"),
    ("pyproject.toml", "[project]\nname = \"repo-context-optimizer\"\n"),
    ("package.json", '{\n  "name": "@types/reqeusts",\n  "version": "1.0.0"\n}\n'),
    ("package.json", '{\n  "name": "express",\n  "version": "1.0.0"\n}\n'),
    ("pyproject.toml", "[project]\nname = \"flask\"\n\n[project.optional-dependencies]\ndev = [\"reqeusts\"]\n"),
    ("vendor/lib/pyproject.toml", "[project]\nname = \"reqeusts\"\n"),
])
def test_exact_scoped_unrelated_and_vendored_names_are_not_listed(path: str, text: str) -> None:
    assert not [h for h in suspects.scan_text(path, text) if h.rule == "typosquat-package"]


def test_two_edits_count_only_for_longer_names() -> None:
    assert T.near_popular("reqeusts")[0] == "requests"
    assert T.near_popular("numpy") is None
    assert T.near_popular("@scope/reqeusts") is None
    assert T._dl("kitten", "sitting", 5) == 3
    assert T._dl("reqeusts", "requests", 2) == 1


def test_an_archive_top_folder_name_near_a_well_known_name_is_listed(tmp_path) -> None:
    root, _ = fixture.make_repo(tmp_path / "r", {
        "reqeusts-2.31.0/PKG-INFO": "Metadata-Version: 2.1\nName: reqeusts\n",
        "reqeusts-2.31.0/reqeusts/__init__.py": "x = 1\n",
    })
    rep = suspects.suspects(root, [], False, None, [], [], "medium", False)
    assert any(f.rule == "typosquat-package" for f in rep.findings), rep.findings


def test_a_repo_with_several_top_folders_is_not_read_as_an_archive(tmp_path) -> None:
    root, _ = fixture.make_repo(tmp_path / "r", {
        "reqeusts-2.31.0/PKG-INFO": "Name: x\n",
        "src/a.py": "x = 1\n",
    })
    rep = suspects.suspects(root, [], False, None, [], [], "medium", False)
    assert not any(f.rule == "typosquat-package" for f in rep.findings)


# --- miners


@pytest.mark.parametrize("path,text", [
    ("bin/m.sh", "./xmrig -o pool.example.invalid:3333\n"),
    ("bin/m.sh", "./miner --donate-level 1\n"),
    ("bin/m.sh", "./miner --coin monero\n"),
    ("app/m.py", "POOL = 'stratum2+tcp://pool.example.invalid:3333'\n"),
    ("app/m.py", "POOL = 'stratum+ssl://pool.example.invalid:3333'\n"),
    ("bin/m.sh", "./miner --algo randomx --url pool.example.invalid:3333\n"),
])
def test_miner_shapes_are_listed(path: str, text: str) -> None:
    assert {h.rule for h in suspects.scan_text(path, text)} & {"miner-client", "miner-algo-pool", "miner-pool"}


@pytest.mark.parametrize("path,text", [
    ("app/c.py", "from cryptography.hazmat.primitives import hashes\n"),
    ("app/c.py", "digest = hashlib.sha256(data).hexdigest()\n"),
    ("app/c.py", "algo = 'randomx'  # a proof-of-work hash named in a table\n"),
    ("app/c.py", "NAMES = ['xmrig', 'other']\n"),
])
def test_ordinary_crypto_code_is_not_a_miner(path: str, text: str) -> None:
    assert not ({h.rule for h in suspects.scan_text(path, text)} & {"miner-client", "miner-algo-pool", "miner-pool"})
