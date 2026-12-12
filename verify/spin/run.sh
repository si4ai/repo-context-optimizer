#!/usr/bin/env bash
# Run every property of rco_update.pml against every variant.
# Two sets: the preload cells (P1-P8, results/summary.txt, the set
# verify/validator/spin_gate.py gates) and the map cells (P1, P2, P4,
# P9-P12 with a map reader and --clear; results/map-summary.txt).
# Each cell has an expected result (PASS or FAIL) from the results table
# in README.md. The run exits nonzero when any check differs from its
# expectation, when spin or the C compiler fails, or when a search is
# not exhaustive.
#
# Usage: ./run.sh            (all)      ./run.sh a 1   (one variant, one property)
#        ./run.sh design "2 9"   (a map variant writes to results/map-summary.txt)
set -uo pipefail
cd "$(dirname "$0")"
command -v spin >/dev/null || { echo "run.sh: spin not found (apt-get install spin, or build github.com/nimble-code/Spin)" >&2; exit 2; }
command -v gcc >/dev/null || { echo "run.sh: no C compiler (gcc)" >&2; exit 2; }

OUT=results; mkdir -p "$OUT"
SUM="$OUT/summary.txt"
emit() { printf '%s\n' "$*" | tee -a "$SUM"; }

MAPBASE="-DGUARD=2 -DTOUCH=1 -DSTALE=1 -DQAFTER=1 -DNU=1 -DPROSE=0 -DREADER=1"
# variant name -> spin -D flags
# variant name -> spin -D flags (a case lookup, not declare -A: macOS ships bash 3.2, which has no associative arrays)
vflags_of() {   # sets vflags; returns 1 for an unknown key
  vflags=""
  case "$1" in
  a) vflags="-DGUARD=0 -DTOUCH=0 -DSTALE=0 -DQAFTER=0" ;;
  b) vflags="-DGUARD=1 -DTOUCH=0 -DSTALE=0 -DQAFTER=0" ;;
  bcas) vflags="-DGUARD=2 -DTOUCH=0 -DSTALE=0 -DQAFTER=0" ;;
  fixed) vflags="-DGUARD=2 -DTOUCH=1 -DSTALE=1 -DQAFTER=1" ;;
  # one-fix ablations on top of bcas, to show which fix closes which property
  bcas_touch) vflags="-DGUARD=2 -DTOUCH=1 -DSTALE=0 -DQAFTER=0" ;;
  bcas_derived) vflags="-DGUARD=2 -DTOUCH=0 -DSTALE=1 -DQAFTER=0" ;;
  bcas_qafter) vflags="-DGUARD=2 -DTOUCH=0 -DSTALE=0 -DQAFTER=1" ;;
  # card 1318: a kill after the pointer write, then a rerun (property 8 only)
  code010) vflags="-DGUARD=2 -DTOUCH=1 -DSTALE=1 -DQAFTER=1 -DPCRASH=1 -DQFROM=1" ;;
  code1318) vflags="-DGUARD=2 -DTOUCH=1 -DSTALE=1 -DQAFTER=1 -DPCRASH=1 -DQFROM=2" ;;
  # map cells (cards 1388, 1403): preload as on release/0.1.9 (fixed), one
  # preloader, no prose rewriter, one `rco map` reader, optionally --clear
  code019) vflags="$MAPBASE -DLAZY=0" ;;
  design_noclear) vflags="$MAPBASE -DLAZY=1 -DTXCHECK=1" ;;
  design) vflags="$MAPBASE -DLAZY=1 -DTXCHECK=1 -DCLEAR=1" ;;
  clear_on_019) vflags="$MAPBASE -DLAZY=1 -DTXCHECK=0 -DCLEAR=1" ;;
  # mutants of design: each must FAIL the property it targets
  mut_partial) vflags="$MAPBASE -DLAZY=1 -DTXCHECK=1 -DCLEAR=1 -DRPARTIAL=1" ;;
  mut_lazyptr) vflags="$MAPBASE -DLAZY=1 -DTXCHECK=1 -DCLEAR=1 -DLAZYPTR=1" ;;
  mut_lazyorder) vflags="$MAPBASE -DLAZY=1 -DTXCHECK=1 -DCLEAR=1 -DLAZYORD=1" ;;
  mut_clearsplit) vflags="$MAPBASE -DLAZY=1 -DTXCHECK=1 -DCLEAR=1 -DCLEARATOM=0" ;;
  *) return 1 ;;
  esac
}
ORDER="a b bcas fixed bcas_touch bcas_derived bcas_qafter"
# property -> bounds
# property -> bounds
bounds_of() {   # sets bounds; returns 1 for an unknown key
  bounds=""
  case "$1" in
  1) bounds="-DMAXCRASH=1 -DMAXDUP=1" ;;
  2) bounds="-DMAXCRASH=1 -DMAXDUP=1" ;;
  3) bounds="-DMAXCRASH=1 -DMAXDUP=1" ;;
  4) bounds="-DMAXCRASH=0 -DMAXDUP=1" ;;
  5) bounds="-DMAXCRASH=1 -DMAXDUP=0" ;;
  6) bounds="-DMAXCRASH=1 -DMAXDUP=1" ;;
  7) bounds="-DMAXCRASH=0 -DMAXDUP=1" ;;
  8) bounds="-DMAXCRASH=1 -DMAXDUP=1" ;;
  9) bounds="-DMAXCRASH=1 -DMAXDUP=1" ;;
  10) bounds="-DMAXCRASH=1 -DMAXDUP=1" ;;
  11) bounds="-DMAXCRASH=1 -DMAXDUP=1" ;;
  12) bounds="-DMAXCRASH=1 -DMAXDUP=1" ;;
  *) return 1 ;;
  esac
}

# Expected verdict for each variant:property, from the Results tables in README.md.
# Expected verdict for each variant:property, from the Results tables in README.md.
expect_of() {   # sets expect; returns 1 for an unknown key
  expect=""
  case "$1" in
  a:1) expect="FAIL" ;;
  a:2) expect="FAIL" ;;
  a:3) expect="FAIL" ;;
  a:4) expect="FAIL" ;;
  a:5) expect="FAIL" ;;
  a:6) expect="FAIL" ;;
  a:7) expect="FAIL" ;;
  b:1) expect="FAIL" ;;
  b:2) expect="FAIL" ;;
  b:3) expect="FAIL" ;;
  b:4) expect="FAIL" ;;
  b:5) expect="FAIL" ;;
  b:6) expect="FAIL" ;;
  b:7) expect="FAIL" ;;
  bcas:1) expect="PASS" ;;
  bcas:2) expect="FAIL" ;;
  bcas:3) expect="FAIL" ;;
  bcas:4) expect="PASS" ;;
  bcas:5) expect="FAIL" ;;
  bcas:6) expect="PASS" ;;
  bcas:7) expect="FAIL" ;;
  fixed:1) expect="PASS" ;;
  fixed:2) expect="PASS" ;;
  fixed:3) expect="PASS" ;;
  fixed:4) expect="PASS" ;;
  fixed:5) expect="PASS" ;;
  fixed:6) expect="PASS" ;;
  fixed:7) expect="PASS" ;;
  bcas_touch:1) expect="PASS" ;;
  bcas_touch:2) expect="PASS" ;;
  bcas_touch:3) expect="FAIL" ;;
  bcas_touch:4) expect="PASS" ;;
  bcas_touch:5) expect="PASS" ;;
  bcas_touch:6) expect="PASS" ;;
  bcas_touch:7) expect="FAIL" ;;
  bcas_derived:1) expect="PASS" ;;
  bcas_derived:2) expect="FAIL" ;;
  bcas_derived:3) expect="PASS" ;;
  bcas_derived:4) expect="PASS" ;;
  bcas_derived:5) expect="FAIL" ;;
  bcas_derived:6) expect="PASS" ;;
  bcas_derived:7) expect="FAIL" ;;
  code010:8) expect="FAIL" ;;
  code1318:8) expect="PASS" ;;
  bcas_qafter:1) expect="PASS" ;;
  bcas_qafter:2) expect="FAIL" ;;
  bcas_qafter:3) expect="FAIL" ;;
  bcas_qafter:4) expect="PASS" ;;
  bcas_qafter:5) expect="FAIL" ;;
  bcas_qafter:6) expect="PASS" ;;
  bcas_qafter:7) expect="PASS" ;;
  # map cells (README table "map --preload, --clear and lazy fill")
  code019:1) expect="PASS" ;;
  code019:2) expect="PASS" ;;
  code019:4) expect="PASS" ;;
  code019:9) expect="PASS" ;;
  code019:10) expect="PASS" ;;
  code019:11) expect="FAIL" ;;
  code019:12) expect="PASS" ;;
  design_noclear:1) expect="PASS" ;;
  design_noclear:2) expect="PASS" ;;
  design_noclear:4) expect="PASS" ;;
  design_noclear:9) expect="PASS" ;;
  design_noclear:10) expect="PASS" ;;
  design_noclear:11) expect="PASS" ;;
  design_noclear:12) expect="PASS" ;;
  design:1) expect="PASS" ;;
  design:2) expect="PASS" ;;
  design:9) expect="PASS" ;;
  design:10) expect="PASS" ;;
  design:12) expect="PASS" ;;
  clear_on_019:2) expect="FAIL" ;;
  clear_on_019:9) expect="PASS" ;;
  clear_on_019:10) expect="PASS" ;;
  clear_on_019:12) expect="FAIL" ;;
  mut_partial:9) expect="FAIL" ;;
  mut_lazyptr:10) expect="FAIL" ;;
  mut_lazyorder:12) expect="FAIL" ;;
  mut_clearsplit:2) expect="FAIL" ;;
  *) return 1 ;;
  esac
}
MAPCELLS="code019:1 code019:2 code019:4 code019:9 code019:10 code019:11 code019:12
  design_noclear:1 design_noclear:2 design_noclear:4 design_noclear:9 design_noclear:10 design_noclear:11 design_noclear:12
  design:1 design:2 design:9 design:10 design:12
  clear_on_019:2 clear_on_019:9 clear_on_019:10 clear_on_019:12
  mut_partial:9 mut_lazyptr:10 mut_lazyorder:12 mut_clearsplit:2"
is_map() { case " $(echo $MAPCELLS) " in *" $1:"*) return 0;; esac; return 1; }

# with no arguments: every variant in ORDER against P1-P7, then EXTRA cells
EXTRA="code010:8 code1318:8"
if [ $# -gt 0 ]; then
  CELLS=""; MCELLS=""
  for v in $1; do for p in ${2:-"1 2 3 4 5 6 7"}; do
    if is_map "$v"; then MCELLS="$MCELLS $v:$p"; else CELLS="$CELLS $v:$p"; fi
  done; done
else
  CELLS=""; for v in $ORDER; do for p in 1 2 3 4 5 6 7; do CELLS="$CELLS $v:$p"; done; done
  CELLS="$CELLS $EXTRA"
  MCELLS="$MAPCELLS"
fi
allfail=0

run_set() {   # run_set SUMMARY_FILE CELLS...
SUM="$1"; shift
: > "$SUM"
fail=0; n=0; npass=0; nfail=0
t0=$(date +%s)
emit "$(printf "%-14s %-4s %-6s %-5s %8s  %s" variant prop expect got states detail)"

for cell in "$@"; do v=${cell%%:*}; p=${cell#*:}
  n=$((n+1))
  expect=""; expect_of "$v:$p" || true
  if [ -z "$expect" ]; then
    emit "run.sh: no expectation for $v P$p"
    fail=1
    continue
  fi
  if ! vflags_of "$v"; then
    emit "run.sh: unknown variant $v"
    fail=1
    continue
  fi
  bounds=""; bounds_of "$p" || true
  d="$OUT/$v-P$p"; rm -rf "$d"; mkdir -p "$d"; cp rco_update.pml "$d/"
  # The check runs in a subshell that is not piped, so its exit status is kept.
  # shellcheck disable=SC2086
  ( cd "$d"
    spin $vflags $bounds -DPROP=$p -a rco_update.pml > spin.log 2>&1 || { echo "spin failed" >&2; cat spin.log >&2; exit 3; }
    if [ "$p" -le 5 ] || [ "$p" -ge 9 ]; then
      gcc -O2 -w -DSAFETY -o pan pan.c 2> gcc.log || { echo "$v P$p ERROR gcc (see $d/gcc.log)" >&2; exit 4; }
      ./pan -m100000 > pan.log 2>&1
      if ! grep -q 'errors: 0' pan.log; then
        # shortest counterexample for the write-up (-i needs -DREACH)
        gcc -O2 -w -DSAFETY -DREACH -o pan_i pan.c 2> gcc-reach.log || { echo "$v P$p ERROR gcc -DREACH (see $d/gcc-reach.log)" >&2; exit 7; }
        ./pan_i -i -m100000 > pan-shortest.log 2>&1 || { echo "$v P$p ERROR pan_i -i failed (see $d/pan-shortest.log)" >&2; exit 8; }
        grep -q 'errors: [1-9]' pan-shortest.log || { echo "$v P$p ERROR pan_i -i found no counterexample (see $d/pan-shortest.log)" >&2; exit 8; }
      fi
    else
      # Liveness: acceptance cycles. No -f: every process here does finite work, so
      # the only infinite runs are the stutter at quiescence and weak fairness
      # holds on them trivially. SPIN 6.5.1 with -f also drops that terminal
      # stutter and reports PASS for a run that ends with the pointer behind
      # (checked by hand on variant a), so -f would hide real failures.
      gcc -O2 -w -o pan pan.c 2> gcc.log || { echo "$v P$p ERROR gcc (see $d/gcc.log)" >&2; exit 4; }
      ./pan -a -m100000 > pan.log 2>&1
    fi
    if [ ! -f pan.log ] || ! grep -q "errors: [0-9]" pan.log; then
      echo "$v P$p: pan gave no result (killed?)" >&2
      exit 5
    fi
    if grep -qE "max search depth too small|out of memory|BITSTATE" pan.log; then
      echo "$v P$p: search not exhaustive, see $d/pan.log" >&2
      exit 6
    fi
    err=$(grep -o 'errors: [0-9]*' pan.log | head -1 | awk '{print $2}')
    st=$(grep -E '^ +[0-9]+ states, stored' pan.log | tail -1 | awk '{print $1}')
    if [ "${err:-1}" = "0" ]; then res=PASS; det=""; else
      res=FAIL
      spin $vflags $bounds -DPROP=$p -t rco_update.pml > trail.txt 2>&1 || { echo "$v P$p ERROR spin -t replay failed (see $d/trail.txt)" >&2; exit 9; }
      grep 'EV ' trail.txt | sed 's/^ *//' > trail-events.txt
      [ -s trail-events.txt ] || { echo "$v P$p ERROR spin -t replay gave no events (see $d/trail.txt)" >&2; exit 9; }
      det="trail: $d/trail-events.txt ($(wc -l < trail-events.txt | tr -d ' ') events)"
    fi
    rm -f pan pan_i pan.c pan.h pan.b pan.m pan.p pan.t   # keep logs and trails only
    printf "%s %s\n" "$res" "${st:-?}" > verdict.txt
    printf "%s\n" "$det" > detail.txt
  )
  rc=$?
  if [ $rc -ne 0 ]; then
    emit "$(printf "%-14s P%-3s %-6s %-5s %8s  %s" "$v" "$p" "$expect" ERROR "?" "spin or compiler failed (rc $rc), see $d")"
    fail=1
    continue
  fi
  got=$(awk '{print $1}' "$d/verdict.txt")
  st=$(awk '{print $2}' "$d/verdict.txt")
  det=$(cat "$d/detail.txt")
  mark=""
  if [ "$got" != "$expect" ]; then
    mark=" <-- differs from expectation"
    fail=1
  fi
  if [ "$got" = PASS ]; then npass=$((npass+1)); else nfail=$((nfail+1)); fi
  emit "$(printf "%-14s P%-3s %-6s %-5s %8s  %s" "$v" "$p" "$expect" "$got" "$st" "$det$mark")"
done

secs=$(( $(date +%s) - t0 ))
if [ "$SUM" = "$OUT/summary.txt" ]; then emit "spin: $(spin -V)"   # spin_gate reads this footer
else emit "spin version: $(spin -V | awk '{print $3}')"; fi
[ "$n" -gt 0 ] || { emit "run.sh: no checks ran"; fail=1; }
if [ "$fail" -eq 0 ]; then
  emit "checks: $n, seconds: $secs; exit 0"
  emit "every check matches its expectation: $npass PASS, $nfail FAIL"
else
  emit "checks: $n, seconds: $secs; exit 1"
fi
[ "$fail" -eq 0 ] || allfail=1
}

# shellcheck disable=SC2086
[ -z "${CELLS// /}" ] || run_set "$OUT/summary.txt" $CELLS
# shellcheck disable=SC2086
[ -z "${MCELLS// /}" ] || run_set "$OUT/map-summary.txt" $MCELLS
exit "$allfail"
