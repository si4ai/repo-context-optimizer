"""One thin file per rco command; rco.cli parses the arguments and routes here (card 1372).

Each module holds `run(args) -> Exit`: it reads the parsed arguments, calls
the algorithm in rco.core, rco.measure, rco.ci or rco.init, and emits the
report. The logic lives in those packages; tests/test_commands_cap.py keeps
these files thin (no loops, no try, few branches).
"""
