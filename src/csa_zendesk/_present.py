"""What the MCP server leaves out of Zendesk's answers before a model reads them.

Only the server uses this. The library (`client.py`) hands back Zendesk's envelope as it
arrived, so a caller who wants the raw record has it.

Two jobs:

- `trim` takes padding and personal data nobody asked for out of ticket envelopes (#49, #50),
  and counts what it took in a top-level `trimmed` key, because a modification is disclosed
  (DEC-021). No key means nothing was taken.
- the `*_summary` functions reduce administrative lists and a ticket's history to what a caller
  can use. The raw field list alone was 200 KB on the account this was built against.

Pure functions, no I/O; none of them changes its argument.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable
from typing import Any

from . import exceptions as exc
from .backend import Envelope

#: Zendesk records these for the requester on a comment, and for whoever runs this server on
#: every write. Neither helps anyone work a ticket.
_LOCATION_KEYS = frozenset({"ip_address", "location", "latitude", "longitude"})

#: One field here had 116 options. Naming the field returns them all.
_OPTIONS_SHOWN = 25


def trim(envelope: Envelope) -> Envelope:
    """`envelope` without empty custom fields, the second copy of them, or locations."""
    taken: Counter[str] = Counter()
    result: Envelope = _trim(envelope, taken)
    return {**result, "trimmed": dict(taken)} if taken else result


def _trim(node: Any, taken: Counter[str]) -> Any:
    if isinstance(node, list):
        return [_trim(item, taken) for item in node]
    if not isinstance(node, dict):
        return node
    result = dict(node)
    custom = node.get("custom_fields")
    if isinstance(custom, list):
        # Compared, not assumed: only an exact second copy is dropped.
        if node.get("fields") == custom:
            del result["fields"]
            taken["repeated_fields_lists"] += 1
        # `is None` only: False, 0 and "" are answers.
        filled = [f for f in custom if not (isinstance(f, dict) and f.get("value", 0) is None)]
        if len(filled) < len(custom):
            taken["empty_custom_fields"] += len(custom) - len(filled)
            result["custom_fields"] = filled
    metadata = node.get("metadata")
    if isinstance(metadata, dict) and isinstance(metadata.get("system"), dict):
        system = metadata["system"]
        found = _LOCATION_KEYS & system.keys()
        if found:
            taken["location_values"] += len(found)
            kept = {k: v for k, v in system.items() if k not in found}
            result["metadata"] = {**metadata, "system": kept}
    return {key: _trim(value, taken) for key, value in result.items()}


def _pick(record: dict[str, Any], *keys: str) -> dict[str, Any]:
    return {k: record[k] for k in keys if record.get(k) is not None}


def _records(envelope: Envelope, key: str) -> Iterable[dict[str, Any]]:
    return [r for r in envelope.get(key) or [] if isinstance(r, dict)]


def _listed(envelope: Envelope, key: str) -> Iterable[dict[str, Any]]:
    """The records an answer is supposed to hold. Their absence is a fault, never "there are none"."""
    if not isinstance(envelope.get(key), list):
        raise exc.ApiError(f"Zendesk's answer has no list of {key}, so nothing can be said about them.")
    return _records(envelope, key)


def _field(field: dict[str, Any], *, in_full: bool) -> dict[str, Any]:
    result = _pick(field, "id", "title", "type")
    result["required_to_solve"] = bool(field.get("required"))
    if not field.get("active"):
        result["active"] = False
    if field.get("agent_can_edit") is False:
        result["agent_can_edit"] = False
    if field.get("description") != field.get("title"):
        result.update(_pick(field, "description"))
    result.update(_pick(field, "agent_description", "regexp_for_validation", "max_selections"))
    options = [
        _pick(o, "id", "status_category", "agent_label")
        if key == "custom_statuses"
        else {"name": o.get("name"), "value": o.get("value")}
        for key in ("custom_field_options", "system_field_options", "custom_statuses")
        for o in _records(field, key)
        if o.get("active", True)  # only custom statuses can be retired
    ]
    if options:
        result["options"] = options if in_full else options[:_OPTIONS_SHOWN]
        if len(result["options"]) < len(options):
            result["options_not_shown"] = len(options) - _OPTIONS_SHOWN
    return result


def ticket_fields_summary(envelope: Envelope, field_ids: Collection[int] | None = None) -> Envelope:
    """Active fields, or exactly the named ones with every option each accepts."""
    fields = _listed(envelope, "ticket_fields")
    if not field_ids:
        return {"ticket_fields": [_field(f, in_full=False) for f in fields if f.get("active")]}
    named = [f for f in fields if f.get("id") in field_ids]
    result: Envelope = {"ticket_fields": [_field(f, in_full=True) for f in named]}
    missing = sorted(set(field_ids) - {f["id"] for f in named})
    return {**result, "not_found": missing} if missing else result


def ticket_forms_summary(envelope: Envelope) -> Envelope:
    keys = ("id", "name", "default", "ticket_field_ids", "agent_conditions")
    return {"ticket_forms": [_pick(f, *keys) for f in _listed(envelope, "ticket_forms")]}


def views_summary(envelope: Envelope) -> Envelope:
    return {"views": [_pick(v, "id", "title", "description") for v in _listed(envelope, "views")]}


def groups_summary(envelope: Envelope) -> Envelope:
    return {"groups": [_pick(g, "id", "name", "description", "default") for g in _listed(envelope, "groups")]}


#: What an event says happened. Deliberately not `body`, `html_body` or `subject`: the messages
#: are `list_comments`' job, and every notification repeats one.
_EVENT_KEYS = ("id", "type", "public", "field_name", "previous_value", "value", "recipients", "macro_title")


def _event(event: dict[str, Any]) -> dict[str, Any]:
    result = {k: event[k] for k in _EVENT_KEYS if k in event}
    # A trigger or automation can act inside somebody's update. Without this, its change would
    # read as theirs.
    via = event.get("via")
    if isinstance(via, dict) and via.get("channel") == "rule":
        source = via.get("source") or {}
        result["done_by_rule"] = {"kind": source.get("rel"), **_pick(source.get("from") or {}, "id", "title")}
    return result


def history_summary(envelope: Envelope) -> Envelope:
    audits = []
    for audit in _listed(envelope, "audits"):
        entry = _pick(audit, "id", "created_at", "author_id")
        via = audit.get("via")
        if isinstance(via, dict) and via.get("channel"):
            entry["channel"] = via["channel"]
        # Kept even when null: "was empty before" and "was cleared" are the point.
        entry["events"] = [_event(e) for e in _records(audit, "events")]
        audits.append(entry)
    return {"audits": audits}
