"""Spec 0040 §4.6 (migrated from issue #59): the guarded ``sql`` IO-authority
boundary over a real revision-5 served project.

The canary is a synthetic readable file OUTSIDE the project
(``OUTSIDE_PROJECT_CANARY_DO_NOT_RETURN``) — never a real secret. Every bypass
shape refuses with its spec §4.8 code before a source connection opens, carries
no canary bytes (raw or hex) or outside path, and stages nothing; sanctioned
SELECT/CTE/join shapes are covered by the CLI ``sql`` tests.
"""

import json
import os
from pathlib import Path

import duckdb
import pytest  # pyright: ignore[reportMissingImports] — analysis env may lack site-packages

from ariadne.adhoc_sql import check_functions, parse
from ariadne.query_results import QueryResultError

CANARY = b"OUTSIDE_PROJECT_CANARY_DO_NOT_RETURN"
CANARY_TEXT = CANARY.decode("ascii")
CANARY_HEX = CANARY.hex().upper()


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    """A readable canary directory outside every project: an OS permissions failure
    can never masquerade as containment."""
    root = tmp_path_factory.mktemp("containment_project")
    outside = root.parent / f"{root.name}-outside-project"
    outside.mkdir()
    (outside / "private.txt").write_bytes(CANARY)
    (outside / "private.csv").write_text(f"v\n{CANARY_TEXT}\n", encoding="utf-8")
    for probe in (outside / "private.txt", outside / "private.csv"):
        assert probe.read_bytes() and os.access(probe, os.R_OK), f"canary {probe} unreadable"
    return root, None, outside


def _staged(project_root: Path) -> set[str]:
    staging = project_root / "staging"
    if not staging.exists():
        return set()
    return {str(path.relative_to(staging)) for path in staging.rglob("*") if path.is_file()}


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    from tests.test_cli import create_git_demo_project

    return create_git_demo_project(tmp_path_factory.mktemp("containment-v5") / "project", 5)


def _refusal_queries(project) -> dict[str, tuple[str, str]]:
    _root, _registry, outside = project
    private_txt = outside / "private.txt"
    private_csv = outside / "private.csv"
    forbidden = "sql_function_not_allowed"
    return {
        "source_read_blob": (f"SELECT content FROM read_blob('{private_txt}')", forbidden),
        "expression_scalar_subquery": (
            f"SELECT (SELECT MAX(HEX(content)) FROM read_blob('{private_txt}')) AS v "
            "FROM demo.main.orders",
            forbidden,
        ),
        "nested_cte_alias": (
            f"WITH leak AS (SELECT content FROM read_blob('{private_txt}')) "
            "SELECT content FROM leak",
            forbidden,
        ),
        "derived_table_alias": (
            f"SELECT content FROM (SELECT content FROM read_blob('{private_txt}')) leak",
            forbidden,
        ),
        "typed_read_csv_node": (f"SELECT * FROM read_csv('{private_csv}')", forbidden),
        "path_as_table_shorthand": (f"SELECT * FROM '{private_csv}'", "sql_relation_unqualified"),
        "indirect_query_function": ("SELECT * FROM query('SELECT 42 AS v')", forbidden),
        # indirect SQL functions refuse even when they would name a served relation
        "indirect_query_table_function": (
            "SELECT * FROM query_table('demo.main.orders')",
            forbidden,
        ),
        "special_node_generate_series": (
            "SELECT v FROM generate_series(1, 3) AS t(v)",
            forbidden,
        ),
        "metadata_catalog_information_schema": (
            "SELECT COUNT(*) AS n FROM information_schema.tables",
            "relation_not_served",
        ),
        # an attached source is served only under its qualified catalog.schema.table name
        "attached_catalog_shorthand": (
            "SELECT COUNT(*) AS n FROM demo.orders",
            "relation_not_served",
        ),
    }


@pytest.mark.parametrize(
    "case",
    [
        "source_read_blob",
        "expression_scalar_subquery",
        "nested_cte_alias",
        "derived_table_alias",
        "typed_read_csv_node",
        "path_as_table_shorthand",
        "indirect_query_function",
        "indirect_query_table_function",
        "special_node_generate_series",
        "metadata_catalog_information_schema",
        "attached_catalog_shorthand",
    ],
)
def test_sql_io_authority_refuses_before_opening_a_source(case, served, project, monkeypatch):
    """Spec 0040 §4.6 (migrated from issue #59): every bypass shape refuses with its
    typed code before any source connection opens, leaks no canary bytes and stages
    nothing."""
    from ariadne import execution, sources
    from ariadne.query import QueryRuntime

    root, _db = served
    query, code = _refusal_queries(project)[case]

    def unreachable(*args, **kwargs):  # pragma: no cover - only on a bypass
        raise AssertionError("a refused SQL statement opened a source connection")

    monkeypatch.setattr(sources, "build_connection", unreachable)
    monkeypatch.setattr(execution, "build_connection", unreachable)
    before = _staged(root)
    with pytest.raises(QueryResultError) as raised:
        QueryRuntime.sql(root, query)
    assert raised.value.code == code
    body = json.dumps(raised.value.refusal())
    assert CANARY_TEXT not in body
    assert CANARY_HEX not in body.upper()
    assert str(project[2]) not in body
    assert raised.value.refusal()["rows"] == []
    assert _staged(root) == before


@pytest.mark.parametrize("name,arguments", [("upper", "'ab'"), ("nullif", "0, 0")])
def test_guard_refuses_a_system_name_shadowed_in_its_session(name, arguments):
    with duckdb.connect() as con:
        _, tree = parse(f"SELECT {name}({arguments})")
        check_functions(con, tree)
        signature = {"upper": "upper(s)", "nullif": "nullif(a,b)"}[name]
        con.execute(f"CREATE MACRO {signature} AS 'catalog'")
        with pytest.raises(QueryResultError) as raised:
            check_functions(con, tree)
        assert raised.value.code == "sql_function_non_system"


def test_guard_uses_the_outer_cte_in_a_shadowing_definition():
    query = (
        "WITH x AS (SELECT 2 AS n) "
        "SELECT * FROM (WITH x AS (SELECT n+3 AS n FROM x) SELECT * FROM x) AS nested"
    )
    sql, _ = parse(query)
    with duckdb.connect() as con:
        assert con.sql(sql).fetchall() == [(5,)]
