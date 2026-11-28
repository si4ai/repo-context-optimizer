"""The rco commands; rco.cli routes to them (card 1372).

A command is a `Spec` (rco.commands.common): its name, its help line, a
parser function with its own arguments, and a run(args) -> Exit that reads
the parsed arguments, calls the algorithm in rco.core, rco.measure, rco.ci
or rco.init, and emits the report. The commands with logic of their own
(pack, check, tree, update, metrics_measure) have a file each; the rest are
in reports.py. The logic lives in those packages; tests/test_commands_cap.py
keeps the runs thin (no loops, no try, few branches, no nested or async
functions beyond the run itself).
"""
