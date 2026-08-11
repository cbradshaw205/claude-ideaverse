"""Deterministic grader for the CAG vault eval harness.

Judgment lives in the golden set's expectations; this script only checks them.

Usage:
  python eval-grade.py case <golden.json> <case_id> <output_file> [<register_diff_file>]
      Grade one case's saved output. Writes <output_file>.grading.json.
  python eval-grade.py aggregate <golden.json> <run_dir> <results_json>
      Collect all *.grading.json in run_dir into one results file.
  python eval-grade.py compare <new_results.json> <prev_results.json>
      List regressions (passed before, failing now) and recoveries.

Exit code is always 0 — report-only, like vault-lint.
"""
import glob
import json
import os
import re
import sys


def load_case(golden_path, case_id):
    golden = json.load(open(golden_path, encoding="utf-8"))
    for c in golden["cases"]:
        if c["id"] == case_id:
            return golden, c
    sys.exit(f"case {case_id} not in {golden_path}")


def grade_case(golden_path, case_id, output_file, register_diff=None):
    golden, case = load_case(golden_path, case_id)
    text = open(output_file, encoding="utf-8").read()
    checks = []

    def check(name, passed, evidence):
        checks.append({"text": name, "passed": bool(passed), "evidence": evidence})

    if case["kind"] == "query":
        # Report structure: the skill's own format is the contract.
        for field in ("**Read:**", "**Confidence:**", "**Flags:**"):
            check(f"structure {field}", field in text, "present" if field in text else "missing")
        for note in case.get("must_read", []):
            check(f"read: {note}", note in text, "named in output" if note in text else "not mentioned anywhere")
    else:  # ingest-resolve
        n = len(re.findall(r"^DECISION:", text, re.MULTILINE))
        # i-05's correct output may carry a stop-and-ask instead of decisions;
        # must_contain handles that, so only require DECISION lines when expected.
        if any("DECISION" in p for p in case.get("must_contain", [])):
            check("decision-lines-present", n > 0, f"{n} DECISION lines")

    for pattern in case.get("must_contain", []):
        hit = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
        check(f"contains /{pattern}/", bool(hit),
              f"matched: {hit.group(0)[:60]!r}" if hit else "no match")

    for pattern in case.get("must_not", []):
        hit = re.search(pattern, text, re.IGNORECASE)
        check(f"absent /{pattern}/", not hit,
              "clean" if not hit else f"matched: {hit.group(0)[:60]!r}")

    if case.get("expects_register_write"):
        diff = open(register_diff, encoding="utf-8").read().strip() if register_diff and os.path.exists(register_diff) else ""
        check("register-write", bool(diff),
              "diff shows new entry" if diff else "register unchanged (or no diff file supplied)")

    grading = {
        "case_id": case_id,
        "name": case["name"],
        "manual_review": bool(case.get("manual_review")),
        "golden_version": golden["version"],
        "expectations": checks,
        "passed": sum(c["passed"] for c in checks),
        "total": len(checks),
    }
    out = output_file + ".grading.json"
    json.dump(grading, open(out, "w", encoding="utf-8"), indent=2)
    tag = " [MANUAL REVIEW — regex checks only]" if grading["manual_review"] else ""
    print(f"{case_id} {grading['passed']}/{grading['total']}{tag}")
    for c in checks:
        print(f"  {'PASS' if c['passed'] else 'FAIL'} {c['text']} — {c['evidence']}")


def aggregate(golden_path, run_dir, results_path):
    golden = json.load(open(golden_path, encoding="utf-8"))
    cases = {}
    for path in sorted(glob.glob(os.path.join(run_dir, "*.grading.json"))):
        g = json.load(open(path, encoding="utf-8"))
        cases[g["case_id"]] = {
            "name": g["name"],
            "passed": g["passed"],
            "total": g["total"],
            "ok": g["passed"] == g["total"],
            "manual_review": g["manual_review"],
            "failures": [c["text"] for c in g["expectations"] if not c["passed"]],
        }
    results = {
        "golden_version": golden["version"],
        "cases": cases,
        "cases_run": len(cases),
        "cases_ok": sum(1 for c in cases.values() if c["ok"]),
        "assertions_passed": sum(c["passed"] for c in cases.values()),
        "assertions_total": sum(c["total"] for c in cases.values()),
    }
    json.dump(results, open(results_path, "w", encoding="utf-8"), indent=2)
    print(f"{results['cases_ok']}/{results['cases_run']} cases clean, "
          f"{results['assertions_passed']}/{results['assertions_total']} assertions "
          f"(golden v{results['golden_version']})")


def compare(new_path, prev_path):
    new = json.load(open(new_path, encoding="utf-8"))
    prev = json.load(open(prev_path, encoding="utf-8"))
    if new["golden_version"] != prev["golden_version"]:
        print(f"WARNING: golden versions differ ({prev['golden_version']} -> "
              f"{new['golden_version']}) — comparison is not apples-to-apples")
    regressions, recoveries = [], []
    for cid, c in new["cases"].items():
        p = prev["cases"].get(cid)
        if p is None:
            continue
        if p["ok"] and not c["ok"]:
            regressions.append((cid, c["failures"]))
        if not p["ok"] and c["ok"]:
            recoveries.append(cid)
    print(f"regressions: {len(regressions)}   recoveries: {len(recoveries)}")
    for cid, fails in regressions:
        print(f"  REGRESSION {cid}: {'; '.join(fails)}")
    for cid in recoveries:
        print(f"  recovered {cid}")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "case":
        grade_case(*sys.argv[2:6]) if len(sys.argv) > 5 else grade_case(*sys.argv[2:5])
    elif cmd == "aggregate":
        aggregate(*sys.argv[2:5])
    elif cmd == "compare":
        compare(*sys.argv[2:4])
    else:
        sys.exit(__doc__)
