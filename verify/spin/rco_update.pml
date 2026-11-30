/*
 * rco_update.pml -- SPIN model of `rco map --preload` (until 0.1.9 named
 * `rco update`; card 1403), plus plain `rco map` reading the store with a
 * lazy fill (cards 1388, 1403) and `rco map --clear` (card 1403).
 * Protocol from ../../docs/design/ ("Fingerprints", "Incremental update after
 * each merge", "Verification"); the preload code is src/rco/core/update.py.
 * The file keeps its old name because verify/validator/ reads it by path.
 *
 * World
 *   Default branch: linear SHAs 0..NS, each a descendant of the previous,
 *   so "NEW descends from P" (git merge-base --is-ancestor P NEW) is NEW >= P.
 *   Two modules, m0 and m1. C(s,m) = module content (git tree id) at SHA s.
 *   T(m,c) = TreeHash of the extracted Tree for content c (deterministic).
 *
 *        sha0  sha1  sha2  sha3
 *   m0    c0    c1    c1    c1     c0->c1 at sha1 is a contract change
 *   m1    c0    c0    c1    c2     c0->c1 internal (same TreeHash), c1->c2 contract
 *
 *   store[m*NC+c]  content-addressed Tree store (Tree for module m, content c)
 *   idx[s]       commit SHA -> module hashes entry for s
 *   pointer        the published SHA ("main" pointer)
 *   forestT[m]     TreeHash the Forest prose of m was written for
 *   stale[m]       stored stale flag (STALE==0 only)
 *
 * Actors: merger (merges 1..NS, can redeliver an old job = duplicate run),
 *   NU preloader processes (`rco map --preload`, was `rco update`) (any interleaving = races and late finishers;
 *   nondeterministic crash midway, always before the pointer write),
 *   one async Forest prose rewriter.
 *
 * Knobs (pass with spin -DNAME=VALUE):
 *   GUARD  0 naive pointer write: publish if the value's hash checks out
 *            (README: "idempotent, with a hash check on the value")
 *          1 guarded, check then write: read pointer, is-ancestor check,
 *            then write (two separate steps, as a script would do it)
 *          2 guarded, atomic compare-and-swap of check+write
 *   TOUCH  0 re-extract only modules in `git diff OLD NEW` (README step 1-2)
 *          1 before the pointer write, check every module of NEW against the
 *            store (cheap rev-parse per module) and extract any miss
 *   STALE  0 Forest staleness is a stored flag set in step 5, cleared by the rewriter
 *          1 staleness is derived at read time: ForestHash's TreeHash != TreeHash
 *   QAFTER 0 prose rewrite queued in step 5 (before the pointer write)
 *          1 prose rewrite queued after the pointer write
 *   PCRASH 0 crashes only before the pointer write (as above)
 *          1 a preloader can also crash after the pointer write, before it
 *            queues prose rewrites (card 1318: kill between swap and queue)
 *   QFROM  (with QAFTER 1) what the queue after the pointer write holds
 *          0 modules whose TreeHash differs between the job's OLD and NEW
 *          1 modules whose TreeHash differs between the pointer this update
 *            replaced and NEW; nothing when NEW was already published
 *            (rco 0.1.0 src/rco/update.py)
 *          2 every module of NEW with no prose for its TreeHash and not
 *            queued yet, also when NEW was already published (card 1318)
 *   PROSE  0 no prose rewriter runs (map cells: P9-P12 do not read prose)
 *   NU     1 or 2 preloaders (default 2; map cells use 1)
 *   READER 1 one `rco map` reader of a merged SHA runs alongside (P9-P12)
 *   LAZY   0 the reader writes nothing: it uses the store when the SHA is
 *            indexed and every Tree is there, else builds from git
 *            (src/rco/core/pack.py on release/0.1.9)
 *          1 lazy fill (cards 1388, 1403; design target, code pending):
 *            a reader that built from git saves the missing Trees, then
 *            the sha index; it never moves a pointer
 *   CLEAR  1 one `rco map --clear` runs at any point (card 1403; design
 *            target, code pending): deletes Trees, index, prose and the pointer
 *   CLEARATOM 1 the clear is one transaction (default)
 *          0 mutant: Trees, then the index, then the pointer, in 3 steps
 *   TXCHECK 0 index and pointer writes do not re-check the Trees they name
 *            (preload on release/0.1.9 checks them once, before the index)
 *          1 the index write and the pointer CAS each run in one transaction
 *            that first checks NEW's Trees are in the store; a preload that
 *            finds them gone re-extracts (proposed fix for --clear)
 *   mutants (must FAIL; each shows one property can fail):
 *   RPARTIAL 1 reader returns the stored Trees it found, dropping missing ones
 *   LAZYPTR  1 reader moves the pointer to the SHA it read
 *   LAZYORD  1 lazy fill writes the index first, unchecked, then the Trees
 *   PROP   which property this build checks (1..12, see below)
 *   MAXCRASH, MAXDUP  bounds on crashes and duplicate deliveries
 */

#ifndef GUARD
#define GUARD 0
#endif
#ifndef TOUCH
#define TOUCH 0
#endif
#ifndef STALE
#define STALE 0
#endif
#ifndef QAFTER
#define QAFTER 0
#endif
#ifndef PROP
#define PROP 1
#endif
#ifndef PCRASH
#define PCRASH 0
#endif
#ifndef QFROM
#define QFROM 0
#endif
#ifndef MAXCRASH
#define MAXCRASH 1
#endif
#ifndef MAXDUP
#define MAXDUP 1
#endif
#ifndef PROSE
#define PROSE 1
#endif
#ifndef READER
#define READER 0
#endif
#ifndef LAZY
#define LAZY 1
#endif
#ifndef CLEAR
#define CLEAR 0
#endif
#ifndef CLEARATOM
#define CLEARATOM 1
#endif
#ifndef TXCHECK
#define TXCHECK 0
#endif
#ifndef RPARTIAL
#define RPARTIAL 0
#endif
#ifndef LAZYPTR
#define LAZYPTR 0
#endif
#ifndef LAZYORD
#define LAZYORD 0
#endif

#define NS 3          /* latest SHA */
#define NM 2          /* modules */
#define NC 3          /* content values per module */
#ifndef NU
#define NU 2          /* concurrent preloaders (map cells use 1) */
#endif
#define NONE 255      /* no pointer (after --clear) / no prose */

#define C(s,m)  cont[(s)*NM+(m)]
#define T(m,c)  th[(m)*NC+(c)]
#define TREE_AT(s,m) T(m, C(s,m))
#define HAS_STORED(s) (store[0*NC+C(s,0)] && store[1*NC+C(s,1)])
#define HAS_TREES(s) (idx[s] && HAS_STORED(s))
#define PTR_OK (pointer == NONE || HAS_TREES(pointer))
#define IDX_OK(s) (!idx[s] || HAS_STORED(s))

byte cont[(NS+1)*NM];
byte th[NM*NC];

bool store[NM*NC];
bool idx[NS+1];
byte pointer = 0;
byte forestT[NM];
bool stale[NM];

/* bookkeeping for properties */
bool backward = false;     /* P1: a pointer write moved it backwards */
byte crashes = 0;
byte dups = 0;
byte sent = 0;             /* jobs delivered */
byte finished = 0;         /* jobs done or crashed */
bool mergerDone = false;
bool lastCrashed = false;  /* some run of the job for the latest merge crashed */

#if QFROM == 2
bool prose[NM*NC];         /* content-addressed prose: module m, TreeHash t */
bool inq[NM];              /* module m is waiting in the rewrite queue */
#endif
#if READER
bool partial = false;      /* P9: a reader returned a map missing a module */
#endif
#if PROP == 10
bool pub[NS+1];            /* P10: SHAs a preload CAS published */
#endif
#if PROP == 8
bool rerunSent = false;    /* the rerun of the latest update was queued */
bool rerunDone = false;    /* the rerun of the latest update has finished */
#endif

chan jobs = [8] of { byte, byte };   /* (OLD, NEW) */
chan rq = [16] of { byte };          /* prose rewrite queue: module */

/* shown as current by `rco pack` for module m */
#if STALE == 0
#define SHOWN_CURRENT(m) (!stale[m])
#else
#define SHOWN_CURRENT(m) (forestT[m] == TREE_AT(pointer,m))
#endif
#define FOREST_OK(m) (!SHOWN_CURRENT(m) || forestT[m] == TREE_AT(pointer,m))
#define FRESH(m) (forestT[m] == TREE_AT(pointer,m))

inline maybe_crash() {
  if
  :: atomic { (crashes < MAXCRASH) -> crashes++ };
       printf("EV preloader %d crashed during update %d->%d\n", _pid, o, n);
       if :: (n == NS) -> lastCrashed = true :: else -> skip fi;
       goto crashed
  :: true -> skip
  fi
}

inline extract(mm) {
  /* step 3: re-extract (parse, no LLM) and publish to the content store */
  c = C(n, mm);
  if
  :: !store[mm*NC+c] -> store[mm*NC+c] = true;
       printf("EV preloader %d stored Tree m%d/c%d (update %d->%d)\n", _pid, mm, c, o, n)
  :: else -> skip       /* content-addressed: already there, no redo */
  fi
}

proctype preloader() {
  byte o, n, m, c, cur;
#if TXCHECK == 1
  bool retry;
#endif
end_idle:
  do
  :: jobs?o,n ->
       printf("EV preloader %d starts update %d->%d\n", _pid, o, n);
       /* steps 1-5 for each module */
#if TXCHECK == 1
again:
#endif
       m = 0;
       do
       :: (m < NM) ->
            maybe_crash();
            if
            :: (TOUCH == 1 || C(o,m) != C(n,m)) ->   /* step 1-2: touched? */
                 extract(m);
                 if
                 :: (T(m,C(o,m)) != T(m,C(n,m))) ->  /* step 5: contract moved */
#if STALE == 0
                      stale[m] = true; printf("EV preloader %d marked Forest m%d stale\n", _pid, m);
#endif
#if QAFTER == 0
                      rq!m;
#else
                      skip;
#endif
                 :: else -> skip                     /* step 4: copy Forest forward */
                 fi
            :: else -> skip
            fi;
            m++
       :: else -> break
       od;
#if TXCHECK == 1
       atomic { if :: HAS_STORED(n) -> idx[n] = true; retry = false
                   :: else -> retry = true fi };
       if :: retry -> printf("EV preloader %d finds Trees of sha%d gone: re-extracts\n", _pid, n); goto again
          :: else -> skip fi;
#else
       idx[n] = true;          /* commit SHA -> module hashes */
#endif
       printf("EV preloader %d wrote index for sha%d\n", _pid, n);
       maybe_crash();
       /* pointer write, last */
#if GUARD == 0
       atomic {
         if
         :: idx[n] -> if :: (n < pointer) -> backward = true :: else -> skip fi;
                        printf("EV preloader %d writes pointer sha%d (was sha%d)\n", _pid, n, pointer);
                        pointer = n
         :: else -> skip
         fi
       }
#elif GUARD == 1
       if
       :: (n >= pointer) ->       /* git merge-base --is-ancestor POINTER NEW */
            printf("EV preloader %d checks sha%d descends from pointer sha%d: yes\n", _pid, n, pointer);
            atomic { printf("EV preloader %d writes pointer sha%d (was sha%d)\n", _pid, n, pointer); if :: (n < pointer) -> backward = true :: else -> skip fi;
                     pointer = n }
       :: else -> skip
       fi;
#else
       atomic {
         cur = pointer;
#if TXCHECK == 1
         retry = !HAS_TREES(n);
         if
         :: retry -> skip
         :: else ->
#endif
         if
         :: (pointer == NONE || n >= pointer) ->
              printf("EV preloader %d CAS pointer sha%d (was sha%d)\n", _pid, n, pointer);
#if PROP == 10
              pub[n] = true;
#endif
              pointer = n
         :: else -> skip
         fi
#if TXCHECK == 1
         fi
#endif
       }
#if TXCHECK == 1
       ;
       if :: retry -> printf("EV preloader %d finds Trees of sha%d gone at the CAS: re-extracts\n", _pid, n); goto again
          :: else -> skip fi
#endif
#endif
#if PCRASH == 1
       maybe_crash();
#endif
#if QAFTER == 1
       m = 0;
       do
       :: (m < NM) ->
#if QFROM == 0
            if
            :: (T(m,C(o,m)) != T(m,C(n,m))) -> rq!m
            :: else -> skip
            fi;
#elif QFROM == 1
            if
            :: (n > cur && T(m,C(cur,m)) != T(m,C(n,m))) -> rq!m
            :: else -> skip
            fi;
#else
            atomic {
              if
              :: ((cur == NONE || n >= cur) && !prose[m*NC+TREE_AT(n,m)] && !inq[m]) ->
                   inq[m] = true; rq!m;
                   printf("EV preloader %d queued m%d (no prose for its TreeHash)\n", _pid, m)
              :: else -> skip
              fi
            };
#endif
            m++
       :: else -> break
       od;
#endif
#if PROP == 8
       if :: rerunSent -> rerunDone = true :: else -> skip fi;
#endif
       printf("EV preloader %d finished update %d->%d, pointer=sha%d\n", _pid, o, n, pointer);
       finished++;
       goto next;
crashed:
       finished++;
next:
       skip
  od
}

proctype rewriter() {
  byte m, p, t;
end_idle:
  do
  :: rq?m ->
#if QFROM == 2
       inq[m] = false;
#endif
       p = pointer;              /* read the published SHA */
#if CLEAR
       if :: (p == NONE) -> goto skipped   /* drain_queue: nothing published */
          :: else -> skip fi;
#endif
       printf("EV rewriter starts prose for m%d at pointer sha%d\n", m, p);
       t = TREE_AT(p, m);        /* Tree it will describe */
       /* ... LLM prose generation happens here (async, slow) ... */
       atomic { forestT[m] = t;
#if QFROM == 2
                prose[m*NC+t] = true;
#endif
#if STALE == 0
                stale[m] = false;
#endif
              }
       printf("EV rewriter wrote Forest m%d for TreeHash %d (fresh)\n", m, t)
#if CLEAR
       ;
skipped:
       skip
#endif
  od
}

#if READER
/* `rco map SHA` (src/rco/core/pack.py _map_from_store): read the sha index,
 * then each Tree in its own step; any miss means build from git. */
proctype reader() {
  byte s, m;
  bool miss = false;
  select (s : 1 .. NS);
  printf("EV reader starts map at sha%d\n", s);
  if
  :: idx[s] ->
       m = 0;
       do
       :: (m < NM) ->
            if :: !store[m*NC+C(s,m)] -> miss = true :: else -> skip fi;
            m++
       :: else -> break
       od;
       if
       :: miss ->
#if RPARTIAL == 1
            partial = true;
            printf("EV reader returns sha%d from the store without a missing Tree (partial)\n", s)
#else
            printf("EV reader finds a Tree of sha%d missing: builds from git\n", s)
#endif
       :: else -> printf("EV reader returns sha%d from the store\n", s)
       fi
  :: else -> miss = true; printf("EV reader finds sha%d not indexed: builds from git\n", s)
  fi;
#if LAZY == 1
  if
  :: miss ->
#if LAZYORD == 1
       idx[s] = true; printf("EV reader writes index for sha%d before its Trees\n", s);
#endif
       m = 0;
       do
       :: (m < NM) -> store[m*NC+C(s,m)] = true;
            printf("EV reader saves Tree m%d/c%d (lazy fill)\n", m, C(s,m)); m++
       :: else -> break
       od;
#if LAZYORD == 0
#if TXCHECK == 1
       atomic { if :: HAS_STORED(s) -> idx[s] = true; printf("EV reader writes index for sha%d\n", s)
                   :: else -> printf("EV reader skips index for sha%d: Trees gone\n", s) fi }
#else
       idx[s] = true; printf("EV reader writes index for sha%d\n", s)
#endif
#else
       skip
#endif
  :: else -> skip
  fi;
#endif
#if LAZYPTR == 1
  atomic { printf("EV reader moves pointer to sha%d (was sha%d)\n", s, pointer); pointer = s };
#endif
#if PROP == 11
  /* P11 (CLEAR 0 only): once a map read of s finishes, s's Trees are stored */
  assert(HAS_STORED(s));
#endif
  skip
}
#endif

#if CLEAR
/* `rco map --clear` (card 1403): Trees, index, prose and the pointer */
inline wipe_trees() { m = 0; do :: (m < NM*NC) -> store[m] = false; m++ :: else -> break od }
inline wipe_rest() {
  m = 0; do :: (m <= NS) -> idx[m] = false; m++ :: else -> break od;
  forestT[0] = NONE; forestT[1] = NONE;
#if QFROM == 2
  m = 0; do :: (m < NM*NC) -> prose[m] = false; m++ :: else -> break od;
#endif
  skip
}
proctype clearer() {
  byte m;
#if CLEARATOM == 1
  atomic { wipe_trees(); wipe_rest(); pointer = NONE; m = 0;
           printf("EV clear: Trees, index, prose and pointer deleted\n") }
#else
  atomic { wipe_trees(); m = 0; printf("EV clear (split): Trees deleted\n") };
  atomic { wipe_rest(); m = 0; printf("EV clear (split): index and prose deleted\n") };
  atomic { pointer = NONE; printf("EV clear (split): pointer deleted\n") }
#endif
}
#endif

proctype merger() {
  byte s = 1, k;
  do
  :: (s <= NS) ->
       printf("EV merge sha%d, job %d->%d queued\n", s, s-1, s);
       jobs!(s-1),s;               /* CI on push to the default branch */
       sent++;
       if                          /* redelivery of any earlier job (webhook retry) */
       :: (dups < MAXDUP) ->
            k = 1;
            do
            :: (k < s) -> k++
            :: break
            od;
            dups++;
            printf("EV duplicate job %d->%d queued\n", k-1, k);
            jobs!(k-1),k; sent++
       :: true -> skip
       fi;
       s++
  :: else -> break
  od;
#if PROP == 8
  /* after every update has finished (one may have crashed), the operator
   * runs `rco update` again for the latest SHA: OLD is the pointer it finds */
  atomic { (finished == sent) ->
    printf("EV rerun of update %d->%d queued\n", pointer, NS);
    jobs!pointer,NS; sent++; rerunSent = true };
#endif
  mergerDone = true
}

#define QUIET (mergerDone && finished == sent)

/* ---- properties ---- */
#if PROP == 1
/* P1 pointer only moves forward */
proctype mon() { end: atomic { backward -> assert(!backward) } }
#elif PROP == 2
/* P2 a published pointer always has its Trees in the store */
/* (after --clear the pointer may be absent) */
proctype mon() { end: atomic { !PTR_OK -> assert(PTR_OK) } }
#elif PROP == 3
/* P3 a stale Forest is never shown as current */
proctype mon() {
  end: atomic { !(FOREST_OK(0) && FOREST_OK(1)) -> assert(FOREST_OK(0) && FOREST_OK(1)) }
}
#elif PROP == 4
/* P4 duplicate runs: final state equals the single-run final state
 * (no crashes in this build; MAXDUP duplicates). Single run of 1..NS ends
 * with pointer=NS, every index entry, and exactly the reachable Trees. */
proctype mon() {
  end: atomic { QUIET ->
    assert(pointer == NS && idx[1] && idx[2] && idx[3] &&
           store[0*NC+0] && store[0*NC+1] && !store[0*NC+2] &&
           store[1*NC+0] && store[1*NC+1] && store[1*NC+2]) }
}
#elif PROP == 5
/* P5 no changed module is skipped: once all updates have finished and the
 * latest merge's update did not crash, every module's Tree for the latest SHA
 * is in the store and indexed */
proctype mon() {
  end: atomic { QUIET -> assert(lastCrashed || HAS_TREES(NS)) }
}
#elif PROP == 6
/* P6 liveness: merges stop; unless the latest merge's update crashes,
 * the pointer eventually reaches the latest SHA and stays there */
ltl p6 { ([] !lastCrashed) -> <> [] (pointer == NS) }
#elif PROP == 7
/* P7 (extra) liveness: with no crashes, every Forest eventually becomes
 * fresh for the published pointer and stays fresh */
ltl p7 { ([] (crashes == 0)) -> <> [] (FRESH(0) && FRESH(1)) }
#elif PROP == 8
/* P8 (card 1318) liveness: an update killed at any point, including after
 * the pointer write and before the queue, is repaired by running the update
 * again: once that rerun has finished, every Forest becomes fresh for the
 * published pointer and stays fresh */
ltl p8 { <> rerunDone -> <> [] (FRESH(0) && FRESH(1)) }
#elif PROP == 9
/* P9 a map read never returns a map missing a module of its SHA */
proctype mon() { end: atomic { partial -> assert(!partial) } }
#elif PROP == 10
/* P10 the pointer only ever names a SHA that a preload CAS published:
 * readers (lazy fill) and --clear never point it at a SHA */
proctype mon() { end: atomic { !(pointer == NONE || pub[pointer]) ->
                               assert(pointer == NONE || pub[pointer]) } }
#elif PROP == 12
/* P12 the sha index never names a Tree the store lacks */
proctype mon() {
  end: atomic { !(IDX_OK(0) && IDX_OK(1) && IDX_OK(2) && IDX_OK(3)) ->
                assert(IDX_OK(0) && IDX_OK(1) && IDX_OK(2) && IDX_OK(3)) }
}
#endif

init {
  atomic {
    /* contents */
    C(0,0)=0; C(0,1)=0;
    C(1,0)=1; C(1,1)=0;
    C(2,0)=1; C(2,1)=1;
    C(3,0)=1; C(3,1)=2;
    /* TreeHash of each content */
    T(0,0)=0; T(0,1)=1; T(0,2)=2;
    T(1,0)=0; T(1,1)=0; T(1,2)=1;
    /* SHA 0 fully published, Forest fresh */
    store[0*NC+0] = true; store[1*NC+0] = true;
    idx[0] = true; pointer = 0;
    forestT[0] = 0; forestT[1] = 0;
#if QFROM == 2
    prose[0*NC+0] = true; prose[1*NC+0] = true;
#endif
#if PROP == 10
    pub[0] = true;
#endif
    run merger();
#if PROSE
    run rewriter();
#endif
    run preloader();
#if NU == 2
    run preloader();
#endif
#if READER
    run reader();
#endif
#if CLEAR
    run clearer();
#endif
#if PROP <= 5 || PROP == 9 || PROP == 10 || PROP == 12
    run mon()
#endif
  }
}
