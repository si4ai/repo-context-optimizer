"""The rco commands; rco.cli routes to them (cards 1372, 1379).

A command is a Command or ReportCommand (rco.commands.common) plus a Spec:
its name, its help line, a parser that adds --repo, --format and --out once
in the base class, and a run(args) -> Exit. The commands with logic of their
own (pack, check, tree, update, metrics_measure) have a file each; the rest
are in reports.py. The logic lives in rco.core, rco.measure, rco.ci or
rco.init; tests/test_commands_cap.py keeps the runs thin (no loops, no try,
few branches, no nested or async functions beyond the run itself).
"""
