"""CLI commands and flags for clap Parser structs and Command::new (tree-contract section 6).

Read from one file, nothing compiled or run. A `#[derive(Parser)]` struct
is a COMMAND named by `#[command(name = "...")]` or the kebab-case struct
name. A `#[derive(Subcommand)]` enum's variants are subcommands (`shop serve`
when a Parser in the same file has a `#[command(subcommand)]` field of that
enum type). `#[arg(short, long)]` fields and tuple-variant `Args` structs
are FLAG children. `Command::new("shop")` with `.arg(Arg::new(...))` and
`.subcommand(Command::new(...))` is the same shape. A file that names none
of clap, Parser, Subcommand or Command::new gives no nodes.
A flag declared by its own trait, `impl Flag for Name` with
`fn name_long(&self) -> &'static str { "long-name" }` (ripgrep's shape), is a
FLAG node named `--long-name`, with `negated` when `name_negated` returns
`Some("...")` (card 1544).
"""

from __future__ import annotations

from .attrs import (
    _STR,
    _CHAR,
    _CMD_NEW,
    _ARG_NEW,
    _STRUCT,
    _ENUM,
    _DERIVE,
    _FIELD,
    _VARIANT,
    _IDENT,
    _kebab,
    _strings,
    _doc_anchor,
    _split_commas,
    _kw,
    _attr_list,
    _flag_from_arg,
    _field_flag,
    _derive_kinds,
    _command_meta,
    _struct_fields,
    _variant_body_flags,
)
from .derive import _derive_commands
from .builder import _parse_arg_new, _parse_command_new, _builder_commands
from .trait_flags import _IMPL_FLAG, _NAME_LONG, _NAME_NEG, trait_flags
from .extract import commands, RustCliExtractor

__all__ = [
    "_STR",
    "_CHAR",
    "_CMD_NEW",
    "_ARG_NEW",
    "_STRUCT",
    "_ENUM",
    "_DERIVE",
    "_FIELD",
    "_VARIANT",
    "_IDENT",
    "_kebab",
    "_strings",
    "_doc_anchor",
    "_split_commas",
    "_kw",
    "_attr_list",
    "_flag_from_arg",
    "_field_flag",
    "_derive_kinds",
    "_command_meta",
    "_struct_fields",
    "_variant_body_flags",
    "_derive_commands",
    "_parse_arg_new",
    "_parse_command_new",
    "_builder_commands",
    "_IMPL_FLAG",
    "_NAME_LONG",
    "_NAME_NEG",
    "trait_flags",
    "commands",
    "RustCliExtractor",
]
