"""scripts/inventory.py records the pagination a document declares, in every form Zendesk writes it."""

import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("inventory", ROOT / "scripts" / "inventory.py")
assert _spec and _spec.loader
inventory = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inventory)


CURSOR_OBJECT = {"type": "object", "properties": {"after": {}, "before": {}, "size": {}}}
EITHER = {"oneOf": [{"type": "integer"}, CURSOR_OBJECT]}


def _params(*names):
    return [{"name": n, "in": "query"} for n in names]


@pytest.mark.parametrize(
    ("on_path", "on_operation", "expected"),
    [
        ([], [], ""),
        ([], ["query"], ""),
        ([], ["page", "per_page"], "offset"),
        ([], ["per_page"], "offset"),
        ([], ["page[size]", "page[after]"], "cursor"),
        ([], ["page", "per_page", "page[size]"], "dual"),
        (["page[size]"], ["query"], "cursor"),
        (["page"], ["page[size]"], "dual"),
        ([], ["cursor", "limit"], "cursor"),
        ([], ["cursor", "per_page"], "cursor"),  # per_page is a size, not a way to move on
        ([], ["after_cursor", "before_cursor"], "cursor"),
    ],
)
def test_paging_is_read_from_the_path_and_the_operation(on_path, on_operation, expected):
    item = {"parameters": _params(*on_path)}
    assert inventory.paging_of({}, {"parameters": _params(*on_operation)}, item) == expected


@pytest.mark.parametrize(
    ("schema", "expected"), [(CURSOR_OBJECT, "cursor"), (EITHER, "dual"), ({"type": "integer"}, "offset")]
)
def test_a_page_parameter_is_what_its_schema_says(schema, expected):
    """Zendesk calls all three `page`, and keeps both the parameter and its schema behind refs."""
    doc = {"parts": {"param": {"name": "page", "schema": {"$ref": "#/parts/schema"}}, "schema": schema}}
    assert inventory.paging_of(doc, {"parameters": [{"$ref": "#/parts/param"}]}, {}) == expected
