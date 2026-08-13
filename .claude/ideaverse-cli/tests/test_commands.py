"""Live end-to-end runs of cli.py as a subprocess — exactly how skills call it.

Covers every registered command's happy path, the open-guard's no-create
promise, graph's JSONL contract (wiki-retract Greps that output), and --json
parseability.
"""

from __future__ import annotations

import json

from lib import VAULT, check, run_cli

PROBE_NOTE = "wiki/AI Engineering/Prompt Caching.md"


def main() -> None:
    # -- every command's happy path exits 0 -----------------------------------
    happy = [
        ("status",),
        ("search", "prompt caching", "--limit", "3"),
        ("search", "prompt caching", "--files-only", "--limit", "3"),
        ("query", "--tag", "databases"),
        ("read", PROBE_NOTE, "--key", "title"),
        ("map", PROBE_NOTE),
        ("ls", "wiki/Finance"),
        ("tags", "--limit", "5"),
        ("graph", "--prefix", "wiki/"),
        ("backlinks", PROBE_NOTE),
        ("bridges", "--domain", "AI Engineering"),
        ("active",),
        ("mocs", "--all"),
        ("mocs", "AI Engineering", "--bridges-only"),
        ("index", "names", "prompt"),
        ("index", "check", "--advisory"),
    ]
    for argv in happy:
        proc = run_cli(*argv)
        check("strict", f"`{' '.join(argv)}` exits 0", proc.returncode == 0,
              f"exit={proc.returncode}: {proc.stderr[:150]}")

    # -- graph JSONL contract (wiki-retract Greps this) -----------------------
    proc = run_cli("graph", "--prefix", "wiki/")
    lines = [l for l in proc.stdout.splitlines() if l.strip()]
    parsed = [json.loads(l) for l in lines]
    check("strict", "graph output is valid JSONL with path on every line",
          bool(parsed) and all("path" in rec for rec in parsed), f"{len(parsed)} lines")
    field_names = {k for rec in parsed for k in rec}
    expected = {"path", "links", "backlinks", "aliases", "derivedFrom", "tags"}
    check("strict", "graph JSONL carries the 5 contract fields",
          expected <= field_names, f"missing: {expected - field_names}")

    # -- open guard: typo path exits 1 and creates NOTHING --------------------
    typo = "wiki/zz-open-guard-probe-should-never-exist.md"
    proc = run_cli("open", typo)
    check("strict", "open on missing path exits 1", proc.returncode == 1,
          f"exit={proc.returncode}")
    check("strict", "open on missing path creates no file",
          not (VAULT / typo).exists())

    # -- --json parses on the commands whose JSON shape is contract -----------
    for argv in (("search", "prompt caching", "--limit", "3"),
                 ("map", PROBE_NOTE),
                 ("mocs", "--all",),
                 ("index", "names", "prompt"),
                 ("backlinks", PROBE_NOTE),
                 ("bridges", "--domain", "AI Engineering")):
        proc = run_cli("--json", *argv)
        try:
            json.loads(proc.stdout)
            ok = proc.returncode == 0
            detail = ""
        except json.JSONDecodeError as error:
            ok, detail = False, str(error)
        check("strict", f"--json {argv[0]} parses", ok, detail)

    # -- exit-2 usage from a mode-required subcommand -------------------------
    proc = run_cli("index")
    check("strict", "`index` without a mode exits 2", proc.returncode == 2,
          f"exit={proc.returncode}")

    # -- mocs returns navigation, not content ---------------------------------
    # The contract that matters after the 2026-08-13 redesign: `mocs` must NOT
    # emit a MOC's inventory by default. If `## Notes` content shows up without
    # --clusters, the command has drifted back into whole-file reading.
    proc = run_cli("mocs", "ai engineering")
    check("strict", "mocs focus emits a Routing block", "-- Routing --" in proc.stdout)
    check("strict", "mocs focus omits the Notes inventory unless --clusters asked",
          "-- Notes --" not in proc.stdout)
    with_clusters = run_cli("mocs", "ai engineering", "--clusters")
    check("strict", "mocs --clusters does include the Notes inventory",
          "-- Notes --" in with_clusters.stdout)
    check("strict", "mocs --clusters is larger than the default",
          len(with_clusters.stdout) > len(proc.stdout))

    full = sum(len(p.read_text(encoding="utf-8", errors="replace"))
               for p in (VAULT / "wiki").rglob("*MOC.md"))
    check("info", "mocs focus output is smaller than reading all MOCs whole",
          len(proc.stdout) < full,
          f"mocs={len(proc.stdout)}B vs full={full}B")
