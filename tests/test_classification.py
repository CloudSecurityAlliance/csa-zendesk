"""The operation classification says what Zendesk's documents say, and the scope follows it (#116).

Expected values are written out here, by method and path, so that the table and its generator are
never the only source. The documents in specs/ are the second one.
"""

import csv
import importlib.util
import pathlib
import re

import pytest

yaml = pytest.importorskip("yaml")
ROOT = pathlib.Path(__file__).resolve().parent.parent


def _script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _rows(name):
    with (ROOT / "analysis" / name).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


TABLE = {(r["method"], r["path"]): r for r in _rows("operation-classification.csv")}
OVERRIDES = _rows("classification-overrides.csv")
IRREVERSIBLE = {"irreversible", "irreversible-permanent"}

R, C, B, K = "record", "config", "bulk", "cascade"
IRR, PERM, EFFORT, REV = "irreversible", "irreversible-permanent", "recoverable-with-effort", "reversible"
CO = "/custom_objects/{custom_object_key}"
MIG = "/brands/{brand_id}/user_migrations/{migration_id}/users"

# method, path, action, radius, recoverability, reaches a person, scope bucket
EXPECTED = [
    ("PUT", "/users/{user_id}", "write", R, IRR, "yes", "now"),
    ("PUT", "/users/update_many", "write", B, IRR, "yes", "now"),
    ("DELETE", "/users/{user_id}", "delete", K, IRR, "", "later"),
    ("DELETE", "/users/destroy_many", "delete", B, IRR, "", "later"),
    ("PUT", "/tickets/{ticket_id}/comments/{ticket_comment_id}/redact", "write", R, PERM, "", "later"),
    (
        "PUT",
        "/tickets/{ticket_id}/comments/{comment_id}/attachments/{attachment_id}/redact",
        "write",
        R,
        PERM,
        "",
        "later",
    ),
    ("PUT", "/comment_redactions/{ticket_comment_id}", "write", R, PERM, "", "later"),
    ("PUT", "/chat_redactions/{ticket_id}", "write", R, PERM, "", "later"),
    ("PUT", "/chat_file_redactions/{ticket_id}", "write", R, PERM, "", "later"),
    ("POST", "/organization_memberships", "write", K, EFFORT, "", "now"),
    ("POST", "/organization_memberships/create_many", "write", B, EFFORT, "", "now"),
    ("POST", "/users/{user_id}/organization_memberships", "write", K, EFFORT, "", "now"),
    ("DELETE", CO, "delete", K, PERM, "", "later"),
    ("DELETE", CO + "/records", "delete", K, PERM, "", "later"),
    ("DELETE", CO + "/records/{custom_object_record_id}", "delete", K, PERM, "", "later"),
    ("PUT", "/organization_fields/{organization_field_id}", "write", C, IRR, "", "later"),
    ("PUT", "/user_fields/{user_field_id}", "write", C, IRR, "", "later"),
    ("PATCH", "/approval_workflow_instances/{workflow_instance_id}/withdraw", "write", K, IRR, "", "later"),
    ("POST", "/task_lists/{task_list_id}/wont_do", "write", R, IRR, "", "later"),
    ("POST", MIG + "/migrate_many", "write", B, IRR, "", "never"),
    ("POST", MIG + "/preview_many", "read", B, "n/a", "", "never"),
    ("POST", "/oauth/tokens/delete_many", "delete", B, IRR, "", "never"),
    ("GET", "/email_notification_templates", "read", C, "n/a", "", "later"),
    ("PUT", "/email_notification_templates/{email_notification_template_id}", "write", C, REV, "", "later"),
    # Found while fixing the rows above.
    ("PUT", "/tickets/mark_many_as_spam", "write", B, IRR, "", "never"),
    ("PUT", "/tickets/{ticket_id}/mark_as_spam", "write", K, IRR, "", "never"),
    ("PUT", "/tickets/{ticket_id}", "write", R, IRR, "yes", "now"),
    ("PUT", "/tickets/update_many", "write", B, IRR, "yes", "now"),
    ("PUT", "/ticket_fields/{ticket_field_id}", "write", C, IRR, "", "now"),
    ("PUT", "/suspended_tickets/{id}/recover", "write", R, EFFORT, "", "now"),
    ("DELETE", "/suspended_tickets/{id}", "delete", R, IRR, "", "never"),
    ("POST", "/suspended_tickets/export", "write", R, IRR, "yes", "now"),
    ("PUT", "/deleted_tickets/{ticket_id}/restore", "write", R, REV, "", "now"),
    ("PUT", "/groups/{group_id}", "write", R, IRR, "", "now"),
    ("PUT", "/organizations/{organization_id}", "write", R, EFFORT, "", "now"),
    ("POST", "/tickets/{ticket_id}/merge", "write", K, IRR, "yes", "now"),
]


@pytest.mark.parametrize(("method", "path", "action", "radius", "recoverability", "reach", "bucket"), EXPECTED)
def test_a_risky_operation_is_rated_and_scoped_as_documented(
    method, path, action, radius, recoverability, reach, bucket
):
    row = TABLE[(method, "/api/v2" + path)]
    assert (row["action"], row["radius"], row["recoverability"], row["outward_facing"]) == (
        action,
        radius,
        recoverability,
        reach,
    )
    triage = _script("triage")
    _, families, exceptions = triage.load()
    assert triage.bucket_of(row, families, exceptions)[0] == bucket


def test_a_read_reaches_nobody_and_has_nothing_to_undo():
    wrong = [
        k
        for k, r in TABLE.items()
        if r["action"] == "read" and (r["outward_facing"], r["recoverability"]) != ("", "n/a")
    ]
    assert not wrong


@pytest.fixture(scope="module")
def documents():
    """What each operation's own document says, request fields included, as one line of text."""
    loader = getattr(yaml, "CBaseLoader", yaml.BaseLoader)
    out = {}
    for name in ("support", "help-center"):
        doc = yaml.load((ROOT / f"specs/zendesk-{name}-oas.yaml").read_text(encoding="utf-8"), Loader=loader)

        def text(node, seen, doc=doc):
            if isinstance(node, list):
                for item in node:
                    yield from text(item, seen)
            elif isinstance(node, dict):
                if "$ref" in node:
                    if node["$ref"] not in seen:
                        seen.add(node["$ref"])
                        target = doc
                        for part in node["$ref"].lstrip("#/").split("/"):
                            target = target[part]
                        yield from text(target, seen)
                    return
                for key, value in node.items():
                    if key in ("description", "summary") and isinstance(value, str):
                        yield value
                    elif key not in ("example", "examples"):
                        yield from text(value, seen)

        for path, item in doc["paths"].items():
            for method in {"post", "put", "patch", "delete"} & set(item):
                op = item[method]
                own = " ".join(f"{op.get('summary', '')} {op.get('description', '')}".split())
                fields = " ".join(" ".join(text([op.get("requestBody"), op.get("parameters")], set())).split())
                out[(method.upper(), path)] = (own, fields)
    return out


def test_every_change_the_document_calls_permanent_is_rated_irreversible(documents):
    """The guard for the next one: it reads the documents, not our list."""
    says = re.compile(
        r"permanently (?:delet|remov|redact)|not recoverable|can't be undone|cannot be undone"
        r"|not possible to undo|irreversible|redaction is permanent",
        re.I,
    )
    missed = [
        key
        for key, (own, _) in documents.items()
        if key in TABLE and says.search(own) and TABLE[key]["recoverability"] not in IRREVERSIBLE
    ]
    assert not missed
    itself = re.compile(r"\bPermanently (?:deletes|removes) |redaction is permanent", re.I)
    missed = [
        key
        for key, (own, _) in documents.items()
        if key in TABLE and itself.search(own) and TABLE[key]["recoverability"] != "irreversible-permanent"
    ]
    assert not missed


def test_a_change_whose_document_uses_a_known_wording_for_sending_reaches_a_person(documents):
    """It knows the wordings below, request fields included. A new wording needs adding here."""
    says = re.compile(
        r"\bsends (?:the|a|an|them) [\w ]{0,30}e?-?mail|email notification is sent|sending email notifications"
        r"|invitation is sent"
        r"|receiving a [\w ]+ email notification|instruct an agent's browser",
        re.I,
    )
    missed = [
        key
        for key, (own, fields) in documents.items()
        if key in TABLE and says.search(own + " " + fields) and not TABLE[key]["outward_facing"]
    ]
    assert not missed


def test_what_was_sent_cannot_be_taken_back():
    assert not [k for k, r in TABLE.items() if r["outward_facing"] and r["recoverability"] not in IRREVERSIBLE]


@pytest.mark.parametrize("row", OVERRIDES, ids=lambda r: f"{r['method']} {r['path']}")
def test_a_correction_quotes_the_document_or_says_it_is_our_judgement(row, documents):
    assert len(row["evidence"]) > 15
    if row["source"] == "judgement":
        assert len(row["evidence"]) > 20
        return
    assert row["source"] == "document"
    assert row["evidence"] in " ".join(documents[(row["method"], row["path"])])


def test_the_committed_table_is_what_the_generator_writes(tmp_path):
    generator = _script("classify_operations")
    generator.OUT = tmp_path / "out.csv"
    generator.write(generator.classify())
    with generator.OUT.open(newline="", encoding="utf-8") as fh:
        assert list(csv.DictReader(fh)) == list(TABLE.values())


def test_a_correction_can_say_that_an_operation_reaches_nobody():
    generator = _script("classify_operations")
    path = "/api/v2/requests"
    assert (
        next(r for r in generator.classify([]) if (r["method"], r["path"]) == ("POST", path))["outward_facing"] == "yes"
    )
    fixed = generator.classify([{"method": "POST", "path": path, "outward_facing": "no"}])
    assert next(r for r in fixed if (r["method"], r["path"]) == ("POST", path))["outward_facing"] == ""


def test_a_misspelled_bucket_in_an_exception_is_refused(monkeypatch, capsys):
    triage = _script("triage")
    ops, families, exceptions = triage.load()
    key = next(iter(exceptions))
    monkeypatch.setattr(
        triage, "load", lambda: (ops, families, exceptions | {key: {**exceptions[key], "bucket": "nevr"}})
    )
    assert triage.main() == 1
    assert "nevr" in capsys.readouterr().err


def test_a_correction_that_matches_nothing_is_refused():
    generator = _script("classify_operations")
    stale = [{**OVERRIDES[0], "path": "/api/v2/gone"}]
    with pytest.raises(ValueError, match="gone"):
        generator.classify(stale)
