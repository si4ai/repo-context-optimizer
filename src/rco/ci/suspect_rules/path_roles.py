from __future__ import annotations

from .vetoes import _rx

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
