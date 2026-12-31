"""The rules in the write allowlist: who holds a ticket (#82) and who is involved in it (#134)."""

import json

import httpx
import pytest

from csa_zendesk import _scope, policy, server
from csa_zendesk import exceptions as exc
from csa_zendesk._http import HttpClient
from csa_zendesk.backend import ApiBackend, FakeBackend

ME, OTHER, MINE, MINE_TOO, THEIRS = 11, 12, 21, 22, 29
STAMP = "2026-01-02T03:04:05Z"
VAR = "CSA_ZD_ALLOWLIST_WRITE"


class Zendesk:
    """Answers the lookups and records the writes."""

    def __init__(
        self, *, assignee=ME, group=THEIRS, me=ME, fail=None, stamp=STAMP, write=200, comments=((OTHER,),), **ticket
    ):
        self.ticket = {"id": 7, "assignee_id": assignee, "group_id": group, "updated_at": stamp, **ticket}
        self.comments = comments  # the authors on each page
        self.me, self.fail, self.write = me, fail, write
        self.reads: list[str] = []
        self.writes: list[dict] = []

    def __call__(self, request):
        path = request.url.path
        if request.method == "PUT":
            self.writes.append(json.loads(request.content)["ticket"])
            return httpx.Response(self.write, json={"ticket": {}, "error": "UpdateConflict"})
        self.reads.append(path)
        if self.fail and self.fail in path:
            return httpx.Response(403, json={"error": "Forbidden"})
        if path == "/api/v2/users/me":
            return httpx.Response(200, json={"user": {"id": self.me}})
        if path.endswith("/group_memberships"):
            assert path == f"/api/v2/users/{ME}/group_memberships"  # `/users/me/...` answers 400
            second = "page[after]" in request.url.params
            return httpx.Response(
                200,
                json={
                    "group_memberships": [{"group_id": MINE_TOO if second else MINE}],
                    "meta": {"has_more": not second, "after_cursor": "c"},
                },
            )
        if path.endswith("/comments"):
            at = int(request.url.params.get("page[after]", 0))
            more = at + 1 < len(self.comments)
            return httpx.Response(
                200,
                json={
                    "comments": [{"author_id": a} for a in self.comments[at]],
                    "meta": {"has_more": more, "after_cursor": str(at + 1) if more else None},
                },
            )
        return httpx.Response(200, json={"ticket": self.ticket})

    def backend(self):
        http = HttpClient(subdomain="example", token_provider=lambda: "t", transport=httpx.MockTransport(self))
        return policy.PolicyBackend(ApiBackend(http), policy.Policy(policy.ALL_CAPABILITIES))


@pytest.fixture
def allow(monkeypatch):
    return lambda value: monkeypatch.setenv(VAR, value)


def test_my_own_ticket_may_be_changed_and_only_if_it_has_not_moved(allow):
    allow("assigned:me")
    zendesk = Zendesk()
    zendesk.backend().update_ticket(ticket_id=7, fields={"priority": "high"})
    assert zendesk.writes == [{"priority": "high", "safe_update": True, "updated_stamp": STAMP}]


def test_every_ticket_write_carries_the_condition(allow, monkeypatch):
    allow("assigned:me")
    monkeypatch.setenv("CSA_ZD_ALLOW_REACH", "true")
    zendesk = Zendesk()
    backend = zendesk.backend()
    backend.update_ticket(ticket_id=7, fields={"priority": "high"})
    backend.assign_ticket(ticket_id=7, assignee_id=ME)
    backend.add_internal_note(ticket_id=7, body="b")
    backend.reply_publicly(ticket_id=7, body="b")
    backend.solve_ticket(ticket_id=7)
    assert [w["updated_stamp"] for w in zendesk.writes] == [STAMP] * 5
    assert [w["comment"]["public"] for w in zendesk.writes if "comment" in w] == [False, True]


def test_somebody_elses_ticket_is_refused_and_the_refusal_says_why(allow):
    allow("assigned:me")
    zendesk = Zendesk(assignee=OTHER)
    with pytest.raises(exc.PolicyError, match=rf"assigned:me.*assignee is {OTHER}.*group is {THEIRS}"):
        zendesk.backend().solve_ticket(ticket_id=7)
    assert zendesk.writes == []


@pytest.mark.parametrize("group", [MINE, MINE_TOO])
def test_an_unassigned_ticket_in_any_of_my_groups_may_be_changed(allow, group):
    allow("group:mine")
    zendesk = Zendesk(assignee=None, group=group)
    zendesk.backend().solve_ticket(ticket_id=7)
    assert len(zendesk.writes) == 1


@pytest.mark.parametrize("group", [THEIRS, None])
def test_a_ticket_outside_my_groups_is_refused(allow, group):
    allow("group:mine")
    zendesk = Zendesk(group=group)
    with pytest.raises(exc.PolicyError, match="group:mine"):
        zendesk.backend().solve_ticket(ticket_id=7)
    assert zendesk.writes == []


def test_a_named_group_needs_no_membership_lookup(allow):
    allow(f"group:{THEIRS}")
    zendesk = Zendesk(assignee=OTHER)
    zendesk.backend().solve_ticket(ticket_id=7)
    assert len(zendesk.writes) == 1 and not any("memberships" in path for path in zendesk.reads)


def test_a_listed_ticket_needs_no_lookup_and_star_keeps_working(allow):
    for value in ("7, assigned:me", "*"):
        allow(value)
        zendesk = Zendesk(assignee=OTHER)
        zendesk.backend().solve_ticket(ticket_id=7)
        assert zendesk.reads == [] and zendesk.writes == [{"status": "solved"}]


@pytest.mark.parametrize("fail", ["/tickets/", "/users/me", "/group_memberships"])
def test_a_failed_lookup_refuses_the_write(allow, fail):
    allow("group:mine")
    zendesk = Zendesk(group=MINE, fail=fail)
    with pytest.raises(exc.ZendeskError):
        zendesk.backend().solve_ticket(ticket_id=7)
    assert zendesk.writes == []


def test_an_unassigned_ticket_is_not_mine_when_zendesk_does_not_know_me(allow):
    allow("assigned:me")
    zendesk = Zendesk(assignee=None, me=None)
    with pytest.raises(exc.PolicyError, match="who is signed in"):
        zendesk.backend().solve_ticket(ticket_id=7)
    assert zendesk.writes == []


def test_a_ticket_without_a_timestamp_is_refused(allow):
    allow("assigned:me")
    zendesk = Zendesk(stamp=None)
    with pytest.raises(exc.PolicyError, match="updated_at"):
        zendesk.backend().solve_ticket(ticket_id=7)
    assert zendesk.writes == []


def test_a_ticket_that_moved_in_between_is_reported_as_that(allow):
    allow("assigned:me")
    with pytest.raises(exc.ApiError, match="changed.*[Rr]ead it again") as e:
        Zendesk(write=409).backend().solve_ticket(ticket_id=7)
    assert e.value.status == 409


@pytest.mark.parametrize(
    ("value", "change"),
    [
        ("assigned:me", {"assignee_id": OTHER}),
        ("assigned:me", {"unassign": True}),
        ("assigned:me", {"group_id": THEIRS}),  # Zendesk may drop an assignee who isn't in the new group
        ("group:mine", {"group_id": THEIRS}),
        ("group:mine", {"assignee_id": OTHER}),  # Zendesk may move the ticket to that person's group
    ],
)
def test_handing_a_ticket_out_of_scope_needs_handoff(allow, value, change):
    allow(value)
    zendesk = Zendesk(group=MINE)
    with pytest.raises(exc.PolicyError, match="handoff"):
        zendesk.backend().assign_ticket(ticket_id=7, **change)
    assert zendesk.writes == []
    allow(value + ", handoff")
    zendesk.backend().assign_ticket(ticket_id=7, **change)
    assert len(zendesk.writes) == 1


@pytest.mark.parametrize(
    ("value", "change"),
    [
        ("assigned:me", {"assignee_id": ME}),
        ("assigned:me", {"group_id": MINE_TOO}),
        ("group:mine", {"group_id": MINE_TOO, "assignee_id": OTHER}),
        ("group:mine", {"unassign": True}),
        ("group:mine", {"assignee_id": ME, "group_id": MINE}),
    ],
)
def test_a_reassignment_that_stays_in_scope_is_allowed(allow, value, change):
    allow(value)
    zendesk = Zendesk(group=MINE)
    zendesk.backend().assign_ticket(ticket_id=7, **change)
    assert len(zendesk.writes) == 1


def test_handoff_alone_permits_nothing(allow):
    allow("handoff")
    zendesk = Zendesk()
    with pytest.raises(exc.PolicyError):
        zendesk.backend().solve_ticket(ticket_id=7)
    assert zendesk.writes == [] and zendesk.reads == []


@pytest.mark.parametrize("value", ["assigned:them", "group:", "group:mine2", "group:-1", "assigned:me:x"])
def test_a_mistyped_rule_makes_the_whole_list_unusable(allow, value):
    allow("7, " + value)
    with pytest.raises(_scope.AllowlistError):
        _scope.read_listing(VAR)


@pytest.mark.parametrize("var", ["CSA_ZD_ALLOWLIST_READ", "CSA_ZD_ALLOWLIST_ADMIN"])
def test_the_rules_are_for_writes_only(monkeypatch, var):
    monkeypatch.setenv(var, "assigned:me")
    with pytest.raises(_scope.AllowlistError, match="only in CSA_ZD_ALLOWLIST_WRITE"):
        _scope.read_listing(var)


def test_a_backend_that_cannot_look_things_up_is_refused(allow):
    allow("assigned:me")
    fake = FakeBackend(tickets={7: {"id": 7, "assignee_id": ME}})
    with pytest.raises(exc.PolicyError, match="can't check"):
        policy.PolicyBackend(fake, policy.Policy(policy.ALL_CAPABILITIES)).solve_ticket(ticket_id=7)


def test_naming_the_group_a_ticket_is_already_in_moves_nothing(allow):
    allow("assigned:me")
    zendesk = Zendesk()  # assigned to me, in a group I'm not in
    zendesk.backend().assign_ticket(ticket_id=7, group_id=THEIRS)
    assert len(zendesk.writes) == 1


@pytest.mark.parametrize(
    ("value", "says"),
    [
        ("7, assigned:me", "1 listed id(s) and tickets matching the rules"),
        ("handoff", "nothing is permitted"),
        ("", "nothing is permitted"),
    ],
)
def test_the_configuration_report_names_the_rules(allow, value, says):
    allow(value)
    report = server._describe_listing(VAR)
    assert says in report["detail"]
    assert report["rules"] == [r for r in ("assigned:me", "handoff") if r in value]


def test_a_membership_without_a_group_does_not_claim_tickets_without_one(allow, monkeypatch):
    allow("group:mine")
    monkeypatch.setattr(ApiBackend, "_group_ids", lambda self, user_id: [None, MINE])
    zendesk = Zendesk(group=None)
    with pytest.raises(exc.PolicyError, match="group:mine"):
        zendesk.backend().solve_ticket(ticket_id=7)
    assert zendesk.writes == []


@pytest.mark.parametrize("read", ["", "8", "not-an-id"])
def test_a_refusal_does_not_say_who_holds_a_ticket_this_install_may_not_read(allow, monkeypatch, read):
    allow("assigned:me")
    monkeypatch.setenv("CSA_ZD_ALLOWLIST_READ", read)
    with pytest.raises(exc.PolicyError, match="assigned:me") as e:
        Zendesk(assignee=OTHER).backend().solve_ticket(ticket_id=7)
    assert str(OTHER) not in str(e.value) and str(THEIRS) not in str(e.value)


INVOLVED = [
    ("assigned:me", {"assignee": ME}),
    ("requested:me", {"requester_id": ME}),
    ("requested:me", {"submitter_id": ME}),
    ("copied:me", {"follower_ids": [OTHER, ME]}),
    ("copied:me", {"email_cc_ids": [ME]}),
    ("copied:me", {"collaborator_ids": [ME]}),
    ("commented:me", {"comments": ((OTHER, ME),)}),
]


@pytest.mark.parametrize(("rule", "how"), INVOLVED)
def test_each_way_of_being_involved_has_its_own_rule_and_involved_me_means_all_of_them(allow, rule, how):
    ticket = {"assignee": OTHER, **how}
    for value in (rule, "involved:me"):
        allow(value)
        zendesk = Zendesk(**ticket)
        zendesk.backend().solve_ticket(ticket_id=7)
        assert zendesk.writes == [{"status": "solved", "safe_update": True, "updated_stamp": STAMP}]
    others = {r for r, _ in INVOLVED} - {rule}
    allow(",".join(others))
    zendesk = Zendesk(**ticket)
    with pytest.raises(exc.PolicyError):
        zendesk.backend().solve_ticket(ticket_id=7)
    assert zendesk.writes == []


@pytest.mark.parametrize("empty", [{}, {"follower_ids": None, "email_cc_ids": None, "requester_id": None}])
def test_a_ticket_i_have_no_part_in_is_refused(allow, empty):
    allow("involved:me")
    zendesk = Zendesk(assignee=OTHER, comments=((OTHER, None), ()), **empty)
    with pytest.raises(exc.PolicyError, match="involved:me"):
        zendesk.backend().solve_ticket(ticket_id=7)
    assert zendesk.writes == []


def test_a_comment_of_mine_on_a_later_page_counts(allow):
    allow("commented:me")
    zendesk = Zendesk(assignee=OTHER, comments=((OTHER,), (OTHER,), (ME,)))
    zendesk.backend().solve_ticket(ticket_id=7)
    assert len(zendesk.writes) == 1


def test_comments_are_read_only_when_nothing_else_makes_the_ticket_mine(allow):
    allow("involved:me")
    zendesk = Zendesk(assignee=OTHER, requester_id=ME)
    zendesk.backend().solve_ticket(ticket_id=7)
    assert len(zendesk.writes) == 1 and not any(path.endswith("/comments") for path in zendesk.reads)


def test_comments_are_looked_up_once_newest_first_and_a_hundred_at_a_time(allow, monkeypatch):
    allow("involved:me")
    zendesk, asked = Zendesk(assignee=OTHER, comments=((ME,),)), []
    get = HttpClient.get

    def spy(self, path, **kwargs):
        if path.endswith("/comments"):
            asked.append(kwargs["params"])
        return get(self, path, **kwargs)

    monkeypatch.setattr(HttpClient, "get", spy)
    zendesk.backend().assign_ticket(ticket_id=7, assignee_id=OTHER, group_id=THEIRS)
    assert len(zendesk.writes) == 1
    assert asked == [{"sort": "-created_at", "page[size]": 100, "page[after]": None}]


def test_a_failed_comment_lookup_refuses_the_write(allow):
    allow("involved:me")
    zendesk = Zendesk(assignee=OTHER, fail="/comments")
    with pytest.raises(exc.ZendeskError):
        zendesk.backend().solve_ticket(ticket_id=7)
    assert zendesk.writes == []


def test_comment_pages_that_never_advance_end_in_a_refusal(allow, monkeypatch):
    allow("commented:me")
    zendesk = Zendesk(assignee=OTHER)
    stuck = {"comments": [{"author_id": OTHER}], "meta": {"has_more": True, "after_cursor": "same"}}
    real = zendesk.__call__

    def answer(request):
        return httpx.Response(200, json=stuck) if request.url.path.endswith("/comments") else real(request)

    http = HttpClient(subdomain="example", token_provider=lambda: "t", transport=httpx.MockTransport(answer))
    with pytest.raises(exc.PolicyError):
        policy.PolicyBackend(ApiBackend(http), policy.Policy(policy.ALL_CAPABILITIES)).solve_ticket(ticket_id=7)
    assert zendesk.writes == []


@pytest.mark.parametrize("how", [how for rule, how in INVOLVED if rule != "assigned:me"])
def test_handing_over_a_ticket_i_am_still_part_of_needs_no_handoff(allow, how):
    allow("involved:me")
    zendesk = Zendesk(**{"assignee": ME, **how})
    zendesk.backend().assign_ticket(ticket_id=7, assignee_id=OTHER)
    assert len(zendesk.writes) == 1


def test_handing_over_a_ticket_i_was_only_assigned_needs_handoff(allow):
    allow("involved:me")
    zendesk = Zendesk()
    with pytest.raises(exc.PolicyError, match="handoff"):
        zendesk.backend().assign_ticket(ticket_id=7, assignee_id=OTHER)
    assert zendesk.writes == []


def test_a_listed_ticket_and_an_involved_one_are_both_allowed(allow):
    allow("8, involved:me")
    zendesk = Zendesk(assignee=OTHER, requester_id=ME)
    zendesk.backend().solve_ticket(ticket_id=8)
    assert zendesk.reads == []
    zendesk.backend().solve_ticket(ticket_id=7)
    assert len(zendesk.writes) == 2
