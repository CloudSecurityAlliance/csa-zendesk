"""Allowlists: which objects may be acted on at all.

The third operator control (whole-project design §1). Toolsets select surface,
capabilities grant authority, allowlists select SUBJECT - and all three are
enforced at the same seam so a library embedder gets the same refusal an MCP
client does.

**This is a blast-radius control, not a security boundary.** The server acts as
the operating user, so nothing is reachable here that is not already reachable
in Zendesk. It protects against the agent doing the wrong thing; it does not
protect against a user exceeding their authority, and for an administrator it
constrains almost nothing. Anyone who grants this tool a wider credential
believing the allowlist will hold it has misread it.

Shape adopted from csa-google-workspace's allowlist.py: configured in the
environment so the policy lives where the operator declares the server and can
see it; three outcomes, where unusable means NOTHING permitted; and `*` distinct
from empty, because one is a deliberate decision and the other is a typo.
"""

from __future__ import annotations

import functools
import os
import re
from dataclasses import dataclass
from typing import Any

from . import exceptions as exc

_ID = re.compile(r"^[0-9]+$")

#: The one list these rules are read from: they name tickets by who holds them (#82) or who is
#: involved in them (#134), for writes.
WRITE = "CSA_ZD_ALLOWLIST_WRITE"
ASSIGNED_ME, GROUP_MINE, HANDOFF = "assigned:me", "group:mine", "handoff"
REQUESTED_ME, COMMENTED_ME, COPIED_ME, INVOLVED_ME = "requested:me", "commented:me", "copied:me", "involved:me"
#: What `involved:me` stands for.
_INVOLVED = frozenset({ASSIGNED_ME, REQUESTED_ME, COMMENTED_ME, COPIED_ME})
_NAMED = (INVOLVED_ME, ASSIGNED_ME, REQUESTED_ME, COMMENTED_ME, COPIED_ME, GROUP_MINE, HANDOFF)
_RULE = re.compile(rf"^(?:{'|'.join(_NAMED)}|group:[0-9]+)$")


class AllowlistError(exc.ZendeskError):
    """The allowlist is configured but unusable. Never degrades to 'no restrictions'."""


@dataclass(frozen=True, slots=True)
class Listing:
    all_subjects: bool
    ids: frozenset[str] = frozenset()
    rules: frozenset[str] = frozenset()


def read_listing(var: str) -> Listing:
    raw = os.environ.get(var, "")
    if raw.strip() == "*":
        return Listing(all_subjects=True)
    ids: set[str] = set()
    rules: set[str] = set()
    for line in raw.splitlines():
        line = re.sub(r"(^|\s)#.*$", "", line).strip()
        for piece in (p.strip() for p in line.split(",")):
            if not piece:
                continue
            if _RULE.match(piece):
                if var != WRITE:
                    raise AllowlistError(
                        f"{var}: {piece!r} works only in {WRITE}. Nothing is permitted while this value is unusable."
                    )
                rules.add(piece)
                continue
            if not _ID.match(piece):
                raise AllowlistError(
                    f"{var}: {piece!r} is not a numeric id. Entries are Zendesk ids, one per line "
                    f"or comma-separated, with `#` starting a comment. {WRITE} also takes "
                    f"{', '.join(_NAMED)} and group:<id>. Nothing is permitted while this value is unusable."
                )
            ids.add(piece)
    return Listing(all_subjects=False, ids=frozenset(ids), rules=frozenset(rules))


def permits(listing: Listing, subject: str) -> bool:
    return listing.all_subjects or subject in listing.ids


#: A group that is on no list: what a ticket's group is when Zendesk, not the call, will decide it.
_UNKNOWN = -1


class _Actor:
    """Who is signed in and which groups they are in, asked of Zendesk at most once per write."""

    def __init__(self, backend: Any) -> None:
        self._backend = backend

    @functools.cached_property
    def id(self) -> int:
        me = self._backend._my_id()
        if not isinstance(me, int):
            # Zendesk answers `id: null` to a caller it doesn't know, and an unassigned ticket's
            # assignee is null too: compared directly, every unassigned ticket would be "mine".
            raise exc.PolicyError(
                f"{WRITE} names tickets by the person using it, and Zendesk did not say who is signed in, so "
                f"nothing was written."
            )
        return me

    @functools.cached_property
    def groups(self) -> frozenset[int]:
        return frozenset(g for g in self._backend._group_ids(self.id) if isinstance(g, int))


def _holds(rules: frozenset[str], assignee: Any, group: Any, actor: _Actor) -> bool:
    return (
        f"group:{group}" in rules
        or (ASSIGNED_ME in rules and assignee == actor.id)
        or (GROUP_MINE in rules and group in actor.groups)
    )


def _takes_part(rules: frozenset[str], ticket_id: int, ticket: dict[str, Any], actor: _Actor, backend: Any) -> bool:
    """Whether the person filed this ticket, is copied on it or has commented on it, as far as `rules` ask.

    Unlike holding a ticket, none of these ends when it is reassigned. The comments come last: the ticket
    names everybody else, and they are the only part that costs another request.
    """
    if REQUESTED_ME in rules and actor.id in (ticket.get("requester_id"), ticket.get("submitter_id")):
        return True
    if COPIED_ME in rules and any(
        actor.id in (ticket.get(field) or ()) for field in ("follower_ids", "email_cc_ids", "collaborator_ids")
    ):
        return True
    return COMMENTED_ME in rules and bool(backend._has_comment_by(ticket_id=ticket_id, user_id=actor.id))


def _may_read(ticket_id: str) -> bool:
    """Whether a refusal may say who holds this ticket: only if the read allowlist would."""
    try:
        return permits(read_listing("CSA_ZD_ALLOWLIST_READ"), ticket_id)
    except AllowlistError:
        return False


def _after(assignee: Any, group: Any, change: dict[str, Any], actor: _Actor) -> tuple[Any, Any]:
    """Who would hold the ticket after this assignment, as far as the call alone decides it.

    Zendesk keeps an assignee inside the ticket's group: it moves the ticket to the group of a new
    assignee who isn't in it, and may drop an assignee who isn't in a new group. Where that could
    happen the answer is `_UNKNOWN`, which is in nobody's scope.
    """
    new_group, new_assignee = change.get("group_id"), change.get("assignee_id")
    if change.get("unassign"):
        return None, group if new_group is None else new_group
    if new_assignee is not None:
        if new_group is None:
            stays = new_assignee == assignee or (new_assignee == actor.id and group in actor.groups)
            return new_assignee, group if stays else _UNKNOWN
        return new_assignee, new_group
    if new_group is None or new_group == group:
        return assignee, group
    return assignee if assignee == actor.id and new_group in actor.groups else _UNKNOWN, new_group


def permitted_as_of(tool: str, listing: Listing, backend: Any, kwargs: dict[str, Any]) -> str:
    """Refuse, or return the ticket's `updated_at`: the write is allowed only while it still matches."""
    ticket_id = kwargs["ticket_id"]
    if not hasattr(backend, "_only_if_unchanged"):
        raise exc.PolicyError(
            f"`{tool}` may not act on the ticket {ticket_id}: {WRITE} names tickets by who is involved in them, and "
            f"this backend can't check that."
        )
    ticket = backend.get_ticket(ticket_id=ticket_id).get("ticket") or {}
    assignee, group, stamp = ticket.get("assignee_id"), ticket.get("group_id"), ticket.get("updated_at")
    actor = _Actor(backend)
    named = ", ".join(sorted(listing.rules))
    rules = listing.rules | _INVOLVED if INVOLVED_ME in listing.rules else listing.rules
    holds = _holds(rules, assignee, group, actor)
    # Asked at most once, and only where the answer matters: it may read every comment on the ticket.
    takes_part = functools.cache(lambda: _takes_part(rules, ticket_id, ticket, actor, backend))
    if not holds and not takes_part():
        holder = ""
        if _may_read(str(ticket_id)):
            holder = f" Its assignee is {assignee or 'nobody'} and its group is {group or 'none'}."
        raise exc.PolicyError(
            f"`{tool}` may not act on the ticket {ticket_id}: {WRITE} permits {named}, and this ticket is not "
            f"one of those.{holder}"
        )
    if tool == "assign_ticket" and HANDOFF not in rules:
        if not _holds(rules, *_after(assignee, group, kwargs, actor), actor) and not takes_part():
            raise exc.PolicyError(
                f"`{tool}` would, or could, move the ticket {ticket_id} out of what {WRITE} permits ({named}), "
                f"where this server could no longer change it. Name a `group_id` that is permitted, or have the "
                f"operator add `{HANDOFF}` to {WRITE}."
            )
    if not isinstance(stamp, str) or not stamp:
        raise exc.PolicyError(
            f"`{tool}` was refused: Zendesk gave no `updated_at` for the ticket {ticket_id}, so the write could "
            f"not be made conditional on the ticket staying as it was checked."
        )
    return stamp
