"""The privacy guard's reading of GitHub's own text (#43). The file walk tests itself."""

import importlib.util
import pathlib

SCRIPT = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "check_public_safe.py"
spec = importlib.util.spec_from_file_location("check_public_safe", SCRIPT)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

# Assembled, so this file doesn't hold what the guard hunts for.
LEAK = "someone" + "@" + "madeup-company.com"


def _api(**planted):
    """GitHub, holding one clean record of each kind except where `planted` says otherwise."""
    asked = []

    def api(path):
        asked.append(path)
        kind = path.split("?")[0].replace("/", "_")
        text = planted.get(kind, "fine")
        record = {"html_url": f"https://example/{kind}", "body": text, "title": "t", "number": 7}
        if kind == "issues":
            record["pull_request"] = {}
        if kind == "commits":
            record["commit"] = {"message": text}
        return [record, {**record, "body": None, "commit": {"message": None}}]

    return api, asked


def test_every_public_surface_is_read_and_a_leak_in_any_of_them_fails(capsys):
    for kind in ("issues", "issues_comments", "pulls_comments", "releases", "pulls_7_reviews"):
        api, _ = _api(**{kind: "write to " + LEAK})
        assert guard.check_github([], "c", api) == 1, kind
        out = capsys.readouterr().out
        assert f"https://example/{kind}: email address" in out
        assert LEAK not in out  # the output may be public too


def test_a_commit_message_is_reported_without_failing(capsys):
    api, _ = _api(commits=LEAK)
    assert guard.check_github([], "c", api) == 0
    assert "https://example/commits: email address" in capsys.readouterr().out


def test_a_private_term_is_found_but_never_printed(capsys):
    api, _ = _api(issues="about Madeup Corp")
    assert guard.check_github(["madeup corp"], "c", api) == 1
    assert "madeup" not in capsys.readouterr().out.lower()


def test_clean_text_passes_and_says_what_was_read(capsys):
    api, asked = _api()
    assert guard.check_github([], "structural only", api) == 0
    out = capsys.readouterr().out
    assert "2 x comment" in out and "coverage: structural only" in out
    assert sum("reviews" in path for path in asked) == 2


def test_only_sign_off_lines_and_the_update_bot_are_passed_over():
    commits = [{"html_url": "u", "commit": {"message": m}} for m in ("x\n\nCo-Authored-By: A <" + LEAK + ">", LEAK)]
    tool = "Co-Authored-By: X <noreply@" + "anthropic.com>"
    issues = [{"html_url": "u", "body": LEAK, "user": {"login": n}} for n in ("dependabot[bot]", "someone")]
    issues += [{"html_url": "u", "body": b} for b in (tool, "Signed-off-by: A <" + LEAK + ">")]

    def api(path):
        return commits if path.startswith("commits") else issues if path.startswith("issues?") else []

    leaking = [kind for kind, _, text in guard.github_texts(api) if guard.findings_in(text, [])]
    assert leaking == ["issue or pull request", "issue or pull request", "commit message"]
