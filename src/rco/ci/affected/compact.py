"""Compact paged Markdown summary of `rco tests` (card 1682)."""
from __future__ import annotations

import dataclasses


@dataclasses.dataclass(frozen=True)
class CompactTests:
    """Compact Markdown summary of an `rco tests` report (card 1682).

    The default Markdown output lists one page of the selected tests (page 1,
    20 items) with the total counts and a footer that says how many remain and
    how to list them, so a short page is never mistaken for the full selection.
    JSON (to_obj) stays the complete report. Precision vs recall: the page
    limit is a token-cost choice, not a filter on the selection; the selected
    set stays complete in JSON and across pages.
    """

    report: object
    page: int = 1
    limit: int = 20
    text: str | None = None
    show_all: bool = False
    again: str = "rco tests"

    def to_obj(self) -> dict:
        return self.report.to_obj()

    def exit_code(self):
        return self.report.exit_code()

    def _items(self) -> tuple[str, ...]:
        rep = self.report
        if hasattr(rep, "result"):
            r = rep.result
            return tuple(r.nodes) if r.nodes and not r.run_all else tuple(r.tests)
        return tuple(rep.nodes or rep.tests)

    def _counts(self) -> list[str]:
        rep = self.report
        if hasattr(rep, "result"):
            r = rep.result
            lines = [f"# rco tests {r.base[:12]}..{r.head[:12]}", "",
                     f"select: {r.select}; {len(r.changed)} changed files; "
                     f"{len(r.tests)} of {len(r.all_tests)} test files selected; "
                     f"{len(r.nodes)} test nodes."]
            if r.passed is not None:
                lines.append(f"already passed: {r.passed.mode} ({r.passed.reason}).")
            if r.run_all:
                lines += ["run all: the import graph cannot see who reads:"]
                lines += [f"- {x}" for x in r.reasons]
            elif not r.tests:
                lines.append("no tests needed: every change is ignored or docs no code file names.")
            return lines
        c = rep.counts
        lines = [f"# rco tests --os {rep.os} ({rep.head[:12]})", "",
                f"{len(rep.tests)} of {len(rep.all_tests)} test files run on {rep.os}"
                + (" (intersected with the change)" if rep.diff is not None else "")
                + f"; {len(rep.nodes)} test nodes.",
                "classes over all test files: "
                + ", ".join(f"{k} {c.get(k, 0)}" for k in (
                    "os-independent", "os-spawn", "os-sensitive", "linux-only",
                    "windows-only", "macos-only", "unix")) + "."]
        if rep.os != "linux":
            lines.append(f"smoke set kept: {len(rep.smoke)}.")
        return lines

    def to_markdown(self) -> str:
        items = self._items()
        if self.text:
            needle = self.text.lower()
            items = tuple(i for i in items if needle in i.lower())
        total = len(items)
        limit = total if self.show_all or self.limit == 0 else self.limit
        start = (self.page - 1) * limit
        shown = items[start:start + limit] if limit else ()
        pages = max(1, -(-total // limit)) if limit else 1
        out = self._counts()
        head = f"## Selected ({total}"
        if self.text:
            head += f" matching --filter {self.text}"
        head += f"), page {self.page} of {pages}"
        out += ["", head, ""]
        why = getattr(self.report, "why", {}) if getattr(self.report, "explain", False) else {}
        out += [f"- `{i}`" + (f": {why[i]}" if i in why else "") for i in shown] or ["- none"]
        rest = max(0, total - (start + len(shown)))
        flags = f" --filter {self.text}" if self.text else ""
        out.append("")
        if rest:
            out.append(f"{rest} more not shown: `{self.again} --page {self.page + 1} --limit {limit}{flags}`, "
                       f"`{self.again} --all{flags}` for every item, or `{self.again} --json` "
                       "for the full selection.")
        elif start >= total and total:
            out.append(f"page {self.page} is past the end ({pages} pages): `{self.again} --page {pages}{flags}`.")
        elif self.page > 1 and shown:
            # a later page holds only its own slice, so it never says "all N shown"
            out.append(f"end of list: page {self.page} of {pages} "
                       f"(showing {start + 1}-{start + len(shown)} of {total}); "
                       f"`{self.again} --json` gives the full selection.")
        else:
            out.append(f"all {total} shown; `{self.again} --json` gives the full selection.")
        return "\n".join(out) + "\n"


def check_paging(args) -> None:
    """Refuse paging values that cannot name a page or a size (exit 2, with a valid value)."""
    from rco.core.output import UsageError
    if args.page is not None and args.page < 1:
        raise UsageError(f"--page {args.page} is not a page; pages start at 1, use --page 1")
    if args.limit is not None and args.limit < 0:
        raise UsageError(f"--limit {args.limit} is below 0; use --limit N with N of 1 or more, "
                         "or --limit 0 (or --all) to show every selected test")
    paging = args.page is not None or args.limit is not None or args.show_all or args.text is not None
    if args.as_list and paging:
        raise UsageError("--list prints every selected test, one per line, and takes no "
                         "--page, --limit, --all or --filter; drop --list for the paged "
                         "Markdown summary")


def _again(args) -> str:
    parts = ["rco tests", *(x for x in (args.base, args.head) if x)]
    if args.snapshot:
        parts.append(f"--{args.snapshot}")
    if args.os_name:
        parts.append(f"--os {args.os_name}")
    return " ".join(parts)


def emit_tests(report, args):
    """Print an `rco tests` report: --list plain, JSON complete, --record as before,
    Markdown as the compact paged summary (card 1682)."""
    from rco.core.output import emit
    check_paging(args)
    if args.as_list:
        return emit(report, "markdown", args.out)
    if getattr(report, "rec", None) is not None:
        # a pass record is read by CI: JSON unless Markdown is asked for
        return emit(report, args.format if args.format_given else "json", args.out)
    if args.format == "json":
        return emit(report, "json", args.out)
    compact = CompactTests(report, args.page or 1, 20 if args.limit is None else args.limit,
                           args.text, args.show_all, _again(args))
    return emit(compact, "markdown", args.out)
