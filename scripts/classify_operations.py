#!/usr/bin/env python3
"""Classify every in-scope operation by action, blast radius and recoverability.

This is the evidence behind ADR-010's capability model, and it becomes the input
to policy._GATES. Deriving the model from the data rather than from one workflow
is the point: the ticket ladder in ADR-003 is right for tickets and was wrong when
generalised by eye - it gave the sharpest gate to the scariest-feeling action
rather than to the widest-reaching one.

Emits analysis/operation-classification.csv. Offline; reads the inventory and
analysis/classification-overrides.csv.

The patterns below only see the path and the title, so they are a first guess. Every
correction is a row in the overrides file, with the sentence from Zendesk's document
that supports it, or a note that it is our judgement. tests/test_classification.py
checks those sentences against specs/, and that nothing the documents call permanent
is rated as undoable.

A row shows the worst its operation can do. `radius` is record, bulk (many named
records), cascade (one named record, and others change with it) or config.
An update that drops whatever the caller leaves out is `recoverable-with-effort`:
putting it back needs the old values, which nothing kept.
"""
from __future__ import annotations

import collections
import csv
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
IN = ROOT / "analysis/operation-inventory.csv"
OUT = ROOT / "analysis/operation-classification.csv"
OVERRIDES = ROOT / "analysis/classification-overrides.csv"
CORRECTABLE = ("action", "radius", "recoverability", "outward_facing")
IN_SCOPE = {"ticketing", "help_center"}

# Config surfaces: one call changes behaviour for every future ticket.
CONFIG = re.compile(r"trigger|automation|macro|/views|sla|ticket_field|ticket_form|custom_field|"
                    r"webhook|target|schedule|routing|brand|custom_role|account/settings|"
                    r"dynamic_content|user_field|organization_field|permission|"
                    r"sharing_agreement|resource_collection", re.I)
BULK = re.compile(r"_many|/bulk|/import|create_many|update_many|destroy_many", re.I)
# The API's own vocabulary for the point of no return.
PERMANENT = re.compile(r"permanently|purge|obfuscate", re.I)
PURGE = re.compile(r"/deleted_tickets/|/deleted_users/", re.I)   # a DELETE only: a PUT there restores
MERGE = re.compile(r"/merge$|/merge\.json$", re.I)
# Zendesk's user migrations: it picks the action itself (update, clone, merge or move references),
# and documents no undo. The GET on the same path is only a preview.
MIGRATE = re.compile(r"/users/[^/]+/(clone|migrate|move_references)$|/users/migrate_many$", re.I)
# Marking as spam also suspends the requester. Deleting a suspended ticket destroys unread mail.
SPAM = re.compile(r"/mark_as_spam$|/mark_many_as_spam$", re.I)
SUSPENDED = re.compile(r"/suspended_tickets/", re.I)
OUTWARD = re.compile(r"side_conversation|/notify|satisfaction_ratings/"
                     r"|/requests|send", re.I)


def action(method: str) -> str:
    if method == "GET":
        return "read"
    if method == "DELETE":
        return "delete"
    return "write"


def radius(path: str) -> str:
    if CONFIG.search(path):
        return "config"
    if BULK.search(path):
        return "bulk"
    return "record"


def recoverability(row: dict) -> str:
    """Least recoverable classification wins."""
    if row["method"] == "GET":
        return "n/a"
    blob = row["path"] + " " + row["summary"]
    if PERMANENT.search(blob) or (row["method"] == "DELETE" and PURGE.search(row["path"])):
        return "irreversible-permanent"
    if MERGE.search(row["path"]) or SPAM.search(row["path"]):
        return "irreversible"
    if MIGRATE.search(row["path"]):
        return "irreversible"
    if row["method"] == "DELETE" and SUSPENDED.search(row["path"]):
        return "irreversible"
    if row["method"] == "DELETE":
        return "recoverable-with-effort"   # Zendesk soft-deletes most things first
    return "reversible"


def domain(row: dict) -> str:
    p = row["path"]
    if row["capability"] == "help_center":
        return "hc"
    if CONFIG.search(p):
        return "admin"
    if re.search(r"/users|/organizations|identit|group_membership|organization_membership"
                 r"|/groups", p, re.I):
        return "people"
    return "ticket"


def classify(overrides: list[dict] | None = None) -> list[dict]:
    if overrides is None:
        with OVERRIDES.open(newline="", encoding="utf-8") as fh:
            overrides = list(csv.DictReader(fh))
    fixes = {(o["method"], o["path"]): o for o in overrides}
    if len(fixes) != len(overrides):
        raise ValueError("an operation is corrected twice in classification-overrides.csv")
    with IN.open(newline="", encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["capability"] in IN_SCOPE]
    out = []
    for r in rows:
        guess = {
            "capability_area": r["capability"], "family": r["family"],
            "method": r["method"], "path": r["path"],
            "domain": domain(r), "action": action(r["method"]),
            "radius": radius(r["path"]), "recoverability": recoverability(r),
            # A read contacts nobody, whichever part of the product it belongs to.
            "outward_facing": "yes" if r["method"] != "GET" and OUTWARD.search(r["path"]) else "",
        }
        fix = fixes.pop((r["method"], r["path"]), {})
        row = guess | {k: fix[k] for k in CORRECTABLE if fix.get(k)}
        if row["outward_facing"] == "no":   # a blank correction means "keep the guess"
            row["outward_facing"] = ""
        # What was sent to somebody can't be unsent (ADR-016), whatever else can be put back.
        if row["outward_facing"] and not row["recoverability"].startswith("irreversible"):
            row["recoverability"] = "irreversible"
        out.append(row)
    if fixes:
        raise ValueError(f"corrections that match no operation: {sorted(fixes)}")
    return out


def write(out: list[dict]) -> None:
    with OUT.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)


def main() -> int:
    out = classify()
    write(out)
    print(f"{len(out)} in-scope operations -> {OUT.relative_to(ROOT)}\n")
    print(f"{'domain':<9}{'read':>6}{'write':>7}{'delete':>8}   {'config':>7}{'bulk':>6}")
    by = collections.defaultdict(collections.Counter)
    for o in out:
        by[o["domain"]][o["action"]] += 1
        if o["radius"] != "record":
            by[o["domain"]][o["radius"]] += 1
    for dom in ("ticket", "people", "hc", "admin"):
        c = by[dom]
        print(f"{dom:<9}{c['read']:>6}{c['write']:>7}{c['delete']:>8}   "
              f"{c['config']:>7}{c['bulk']:>6}")

    print(f"\n{'recoverability':<26}{'count':>6}")
    for k, n in collections.Counter(o["recoverability"] for o in out).most_common():
        print(f"  {k:<24}{n:>6}")
    print(f"\noutward-facing operations: {sum(1 for o in out if o['outward_facing'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
