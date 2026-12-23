"""scripts/inventory.py records the pagination a document declares, in every form Zendesk writes it."""

import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("inventory", ROOT / "scripts" / "inventory.py")
assert _spec and _spec.loader
inventory = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inventory)


def _params(*names):
    return [{"name": n, "in": "query"} for n in names]


@pytest.mark.parametrize(
    ("on_path", "on_operation", "expected"),
    [
        ([], [], ""),
        ([], ["query"], ""),
        ([], ["page", "per_page"], "offset"),
        ([], ["page[size]", "page[after]"], "cursor"),
        ([], ["page", "per_page", "page[size]"], "dual"),
        (["page[size]"], ["query"], "cursor"),
        (["page"], ["page[size]"], "dual"),
    ],
)
def test_paging_is_read_from_the_path_and_the_operation(on_path, on_operation, expected):
    item = {"parameters": _params(*on_path)}
    assert inventory.paging_of({}, {"parameters": _params(*on_operation)}, item) == expected


@pytest.mark.parametrize(("ref", "expected"), [("CursorPaginationPage", "cursor"), ("DualPaginationPage", "dual")])
def test_a_shared_paging_parameter_says_which_kind_it_is(ref, expected):
    doc = {"components": {"parameters": {ref: {"name": "page", "in": "query"}}}}
    op = {"parameters": [{"$ref": f"#/components/parameters/{ref}"}]}
    assert inventory.paging_of(doc, op, {}) == expected
