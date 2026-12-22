"""Doc-to-contract links by exact name (card 1488). Deterministic, no model.

A contract is a map node with a name an agent types: a command, a flag, a
route, a class, a function or a method. A doc mention is that name written
as code: in backticks or a fenced block of a README or a docs/ Markdown
file, or in backticks inside a Python docstring or the doc comment of a file in
another language (rco.lang.doccomments). A link joins the two by
normalized name: flags and commands drop dashes, underscores and case
(`--dry-run`, `dry_run` and `dryRun` are one key), and a flag is scoped by
its command path, so `--repo` under `rco map` never links to `--repo`
under `rco diff`. Code names match exactly (case kept); a bare name with
more than MAX_CANDIDATES nodes is ambiguous and links to none.

A link is a pointer, never text: the doc file's path relative to the git
work-tree root (the same paths git ls-tree --full-tree gives, so a run from
a subdirectory gives the same answer) and the 1-based inclusive lines of
the span: the fenced block, the table row, the list item, the heading or
the paragraph that holds the mention. Span text is only read by
render_spans, for --doc-text, as raw Markdown with each span once.
"""
from __future__ import annotations

from rco.core.doclinks.index import (
    Index,
    _METHODS,
    _distinct,
    _near,
    annotate_map,
    contracts_of_map,
    doc_files,
    merge,
    modules_of_map,
    spans_by_contract,
)
from rco.core.doclinks.mentions import (
    _FENCE,
    _HEAD,
    _ITEM,
    _PY_FENCES,
    _ROW,
    _TEXT_FENCES,
    _TICK,
    _TOKEN,
    _block_end,
    _block_start,
    _chunk_mentions,
    _item_start,
    _mention_obj,
    _mention_of,
    _mentions_of,
    _plain_words,
    _span_mentions,
    doc_mentions,
    docstring_mentions,
    markdown_mentions,
)
from rco.core.doclinks.query import (
    DocsReport,
    Stale,
    _STALE_KINDS,
    _STALE_OPS,
    _implied_commands,
    _node_spans,
    _pointer_line,
    _touched,
    answer,
    contract_of_key,
    map_docs,
    out_format,
    render_spans,
    span_text,
    stale_docs,
    stale_markdown,
    with_stale,
)
from rco.core.doclinks.refs import (
    RefsReport,
    _ROOT_SKIP,
    _SUBWORD,
    _flag_mentions,
    _flag_spellings,
    _public,
    _sections_all,
    dead_refs,
    doc_refs,
    flag_mentions,
    map_format,
    sections,
)
from rco.core.doclinks.types import (
    Contract,
    Link,
    MAX_CANDIDATES,
    Mention,
    Span,
    _CODE_KINDS,
    _LINKED_KINDS,
    _COMPLETION_DIRS,
    _FLAG_TEXT_SUFFIX,
    _PY,
    _fixture,
    _completion_path,
    _word,
    is_doc_path,
    is_flag_text_path,
    norm,
)

__all__ = ["Contract", "Index", "Link", "Mention", "Span", "doc_mentions", "is_doc_path", "norm"]
