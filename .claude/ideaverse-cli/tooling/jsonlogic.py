"""Compose JsonLogic expressions from shorthand flags and/or a raw JSON arg.

Semantics (contract, documented in the reference doc and relied on by skills):
- All given conditions AND together; a single condition passes through bare.
- --tag T           -> {"in": [T, {"var": "tags"}]}   (exact, NOT hierarchical:
                       "year" does not match "year/2026")
- --folder F        -> anchored regexp on the escaped "F/" prefix (unlike raw
                       JsonLogic glob, this does not cross into sibling trees)
- --frontmatter K   -> {"!!": {"var": "frontmatter.K"}}  (existence)
- --frontmatter K=V -> equality; V parsed as JSON when possible so priority=1
                       compares numerically
- --links-to P      -> {"in": [P, {"var": "links"}]}
"""

from __future__ import annotations

import json
import re
from typing import Any


def build(expr: str | None = None,
          tags: list[str] | None = None,
          folders: list[str] | None = None,
          frontmatter: list[str] | None = None,
          links_to: list[str] | None = None) -> dict[str, Any]:
    conditions: list[dict[str, Any]] = []
    if expr:
        raw = json.loads(expr)
        if not isinstance(raw, dict):
            raise ValueError("JsonLogic expression must be a JSON object")
        conditions.append(raw)
    for tag in tags or []:
        conditions.append({"in": [tag, {"var": "tags"}]})
    for folder in folders or []:
        prefix = folder.rstrip("/") + "/"
        conditions.append({"regexp": ["^" + re.escape(prefix), {"var": "path"}]})
    for spec in frontmatter or []:
        key, sep, value = spec.partition("=")
        var = {"var": f"frontmatter.{key}"}
        if not sep:
            conditions.append({"!!": var})
        else:
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                parsed = value
            conditions.append({"==": [var, parsed]})
    for path in links_to or []:
        conditions.append({"in": [path, {"var": "links"}]})

    if not conditions:
        raise ValueError("No query given: pass a JsonLogic object and/or shorthand flags "
                         "(--tag, --folder, --frontmatter, --links-to).")
    return conditions[0] if len(conditions) == 1 else {"and": conditions}
