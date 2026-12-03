# rco map  (SHA=46ac956)
# built from 46ac956 (git); HEAD 46ac956; current; working tree matches

## Forest
- src/app: layer 2; Defines function main. Owns command app. (depends on: src/app/core)
- src/app/core: layer 1; Defines function run. (depends on: src/app/util) (used by: src/app)

## Trees (files imported by --for src/app/cli.py; the --for files are under Own files)
### src/app/core
module app.core.engine
  def run() -> int  # Run. Returns int. Calls helpers.py:clamp. Called by cli.py:main.

## Own files (`parts`: the --for files' nodes; look these up instead of reading the file)
### src/app/cli.py  (no base: the outline)
module app.cli
  def main() -> int
CLI: app
  --fast action=store_true
