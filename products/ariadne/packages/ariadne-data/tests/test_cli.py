"""Local JSON CLI (ticket #8): the five operations as flat subcommands.

Public-seam tests: every invocation goes through ``ariadne.cli.main(argv, stdin)``
(the exact target of the ``ariadne`` console script) and asserts the §4 JSON
contract — exactly one JSON value + newline on stdout for success, exactly one
``{"error": {"type", "message"}}`` object on stderr plus a nonzero exit for
failure, and no success value on stdout for a failed invocation. The synthetic
retail project is one REAL native Knowledge Base (public initializer plus Git
Authoring admission); the database is deterministic — no network, no LLM.
Behavior parity is asserted against the public project runtime factory.
"""

import asyncio
import io
import json
import os
import re
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path

import pytest  # pyright: ignore[reportMissingImports] — analysis env may lack site-packages

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:  # keep tests runnable from the source tree
    sys.path.insert(0, str(REPO_ROOT))

from ariadne.authoring import AuthoringProject  # noqa: E402
from ariadne.cli import main as cli  # noqa: E402
from ariadne.query import QueryRuntime  # noqa: E402
from tests.test_git_authoring import approved, complete_bundle_project, run_git  # noqa: E402
from tests.test_serve import (  # noqa: E402
    GOLDEN_OKF,
    GOLDEN_OSI,
    GOLDEN_POLICY_EMEA,
    GOLDEN_POLICY_STATUS,
    GOTCHA_1,
    GOTCHA_2,
    seed_demo_db,
)

# The retail demo's authored native identity (spec0035 §2: one explicit
# namespace, machine-local private profile and publication destination OUTSIDE
# the content repository, beside the project root) and the one catalog asset
# whose generated native Table profile binds ``demo.main.orders``.
NAMESPACE = "urn:uuid:retail-demo-cli"
_PRIVATE_PROFILE = "ariadne-private-profile.json"
_PUBLISHED = "published"
_DEMO_ASSET = {"source": "demo", "catalog": "demo", "schema": "main", "table": "orders"}

# Each governed OSI metric's typed Policy closure: the seed-note rules its
# sanctioned expression implements — the fixture's preserved financial meaning
# (billable-status exclusion for every number, the EMEA cutover for amounts).
# gross_margin is a model-scoped composition of AGG(orders.<metric>) terms; the other
# metrics are dataset-scoped on ``orders`` (identity key ``orders.<metric>``).
_DERIVED = {"gross_margin"}


def _key(metric: str) -> str:
    return metric if metric in _DERIVED else f"orders.{metric}"


_METRIC_CLOSURE = {
    "gross_margin": ("order-status-billing", "emea-currency-cutover"),
    "gross_revenue": ("order-status-billing", "emea-currency-cutover"),
    "cogs": ("order-status-billing", "emea-currency-cutover"),
    "order_count": ("order-status-billing",),
}
# The OSI model's governed meanings, authored beside their definitions.
_METRIC_DESCRIPTIONS = {
    "gross_margin": "Ratio of sums, not an average of per-row margins",
    "gross_revenue": "Billed revenue in USD excluding non-billable statuses",
    "cogs": "Direct cost of goods in USD excluding non-billable statuses",
    "order_count": "Count of billable orders",
}
# The gross-margin page keeps the golden governed-definition body (both
# gotcha rules, verbatim); the base metrics restate their own rule citations.
_METRIC_BODIES = {
    "gross_margin": GOLDEN_OKF.split("---", 2)[2],
    "gross_revenue": (
        f"# gross_revenue\n\nGoverned definition: {GOTCHA_1}; pre-2024 EMEA "
        f"amounts follow the cutover rule ({GOTCHA_2}).\n"
    ),
    "cogs": (
        f"# cogs\n\nGoverned definition: {GOTCHA_1}; pre-2024 EMEA product "
        f"costs follow the cutover rule ({GOTCHA_2}).\n"
    ),
    "order_count": f"# order_count\n\nGoverned definition: {GOTCHA_1}.\n",
}


def _native_policy_page(slug: str, title: str, rule: str, tag: str, body: str) -> str:
    """One producer-native Policy page: the original Golden policy body
    verbatim inside its typed native wrapper (identity/metadata unchanged)."""
    return (
        "---\n"
        f'id: "entity:{slug}"\n'
        f'title: "{title}"\n'
        "entity_types:\n  - policy\n"
        f"tags: [policy, {tag}]\n"
        f'summary: "{rule}."\n'
        "lifecycle: approved\n"
        "visibility: public\n"
        "sources:\n"
        "  - id: seed-notes\n"
        "    title: Seed notes\n"
        "ariadne_profile:\n"
        "  version: 1\n"
        "  kind: policy\n"
        "  required_policies: []\n"
        "  native:\n"
        "    type: policy\n"
        f"    title: {title}\n"
        f"    description: {rule}.\n"
        f"    tags: [policy, {tag}]\n"
        "    status: stable\n"
        "    stale_after: 2027-12-31\n"
        "    sources:\n"
        "      - id: seed-notes\n"
        "        title: Seed notes\n"
        "        resource: data/seed_notes.md\n"
        f"---{body}"
    )


def _native_metric_page(metric: str, policies: tuple[str, ...]) -> str:
    """One producer-native Metric page: ``metric_ref`` binds the OSI metric,
    ``required_policies`` carries its typed Policy closure (spec0035 §5)."""
    required = "".join(
        f"    - namespace: {NAMESPACE}\n      entity_id: entity:{policy}\n" for policy in policies
    )
    sources = "".join(f"  - id: {policy}\n    title: {policy}\n" for policy in policies)
    native_sources = "".join(
        f"      - id: {policy}\n        title: {policy}\n        resource: policies/{policy}.md\n"
        for policy in policies
    )
    description = _METRIC_DESCRIPTIONS[metric]
    return (
        "---\n"
        f'id: "entity:{metric.replace("_", "-")}"\n'
        f'title: "{metric}"\n'
        "entity_types:\n  - metric\n"
        "tags: [metric]\n"
        f'summary: "{description}."\n'
        "lifecycle: approved\n"
        "visibility: public\n"
        f"sources:\n{sources}"
        "ariadne_profile:\n"
        "  version: 1\n"
        "  kind: metric\n"
        "  metric_ref:\n"
        f"    model: orders\n    metric: {_key(metric)}\n"
        "  required_policies:\n"
        f"{required}"
        "  native:\n"
        "    type: metric\n"
        "    status: stable\n"
        f"    title: {metric}\n"
        f"    description: {description}.\n"
        "    tags: [metric]\n"
        "    stale_after: 2027-12-31\n"
        "    sources:\n"
        f"{native_sources}"
        f"    governed_by: policies/{policies[0]}.md\n"
        "    dimensions:\n      - region\n      - status\n      - order_date\n"
        "    grain:\n      primary_key: [order_id]\n"
        "      cardinality_enforcement: strict_1_to_1\n"
        f"---\n{_METRIC_BODIES[metric]}"
    )


def _selector_text(support_revision: int = 4) -> str:
    """The revision-4 integrated selector: the §10.1 opt-in plus the authored
    binding inventory classifying every metric's complete typed closure."""
    bindings = "".join(
        f"    - subject: {{kind: metric, identity: orders::{_key(metric)}}}\n"
        f"      policy: {{namespace: {NAMESPACE}, entity_id: entity:{policy}}}\n"
        "      operations: [get_metric, query_metrics]\n"
        "      enforcement: null\n"
        for metric, policies in _METRIC_CLOSURE.items()
        for policy in policies
    )
    return (
        "version: 1\nmode: integrated\nsubtree: knowledge\n"
        f"namespace: {NAMESPACE}\nprofile: ariadne-context/1\n"
        f"support_revision: {support_revision}\n"
        f"policy_bindings:\n  version: 1\n  bindings:\n{bindings}"
    )


def create_git_demo_project(
    root: Path,
    support_revision: int = 4,
    *,
    native_catalog: Path | None = None,
    dataset_policies: bool = False,
    join_example: bool = False,
    file_view: bool = False,
    extra_registry: str = "",
) -> tuple[Path, Path]:
    """Build and human-admit the synthetic retail project as one real native
    Knowledge Base: the public initializer scaffolds ``knowledge/`` (explicit
    namespace and machine-local private profile, actual Control File + Source
    Reference Manifest), the human base revision adds the demo SQLite source,
    the OSI model and the typed native metric/Policy pages, and one Git
    proposal carries the generated Table profile (``refresh_schema``), full
    native validation and the composite human admission."""
    from ariadne import admission
    from ariadne.init import _scaffold

    root.mkdir(parents=True, exist_ok=True)
    run_git(root, "init", "-q")
    run_git(root, "config", "user.name", "Ariadne Tests")
    run_git(root, "config", "user.email", "tests@ariadne.local")
    _scaffold(root, NAMESPACE, root.parent / _PRIVATE_PROFILE)
    db = seed_demo_db(root / "data" / "demo.db")
    registry = "sources:\n  - name: demo\n    type: sqlite\n    path: data/demo.db\n"
    if native_catalog is not None:
        registry += f"  - name: cat\n    type: duckdb\n    path: {native_catalog}\n"
    if file_view:
        (root / "data" / "sample.csv").write_text("n\n7\n", encoding="utf-8")
        registry += "  - name: file\n    type: csv\n    path: data/sample.csv\n    table: sample\n"
    (root / "ariadne.yaml").write_text(registry + extra_registry, encoding="utf-8")
    (root / "data" / "seed_notes.md").write_text(
        "# Seed notes\n\nExclude CANCELLED and RETURNED rows. "
        "Convert pre-2024 EMEA EUR/GBP values before aggregation.\n",
        encoding="utf-8",
    )
    model = root / "semantic_layer" / "models" / "orders.yml"
    model.parent.mkdir(parents=True, exist_ok=True)
    model.write_text(GOLDEN_OSI, encoding="utf-8")
    pages = {
        "policies/order-status-billing.md": _native_policy_page(
            "order-status-billing",
            "Order status billing",
            GOTCHA_1,
            "billing",
            GOLDEN_POLICY_STATUS.split("---", 2)[2],
        ),
        "policies/emea-currency-cutover.md": _native_policy_page(
            "emea-currency-cutover",
            "EMEA currency cutover",
            GOTCHA_2,
            "currency",
            GOLDEN_POLICY_EMEA.split("---", 2)[2],
        ),
        **{
            f"metrics/{metric}.md": _native_metric_page(metric, policies)
            for metric, policies in _METRIC_CLOSURE.items()
        },
    }
    selector = _selector_text(support_revision)
    if join_example:
        import sqlite3

        with sqlite3.connect(db) as con:
            con.executescript("""
                CREATE TABLE parents (id INTEGER PRIMARY KEY, amount INTEGER);
                INSERT INTO parents VALUES (1, 10), (2, 20);
                CREATE TABLE children (id INTEGER PRIMARY KEY, parent_id INTEGER);
                INSERT INTO children VALUES (3, 1), (4, 1), (5, 2);
            """)
        (model.parent / "family.yml").write_text(
            """\
version: 0.3.0.dev0
name: family
datasets:
- name: parents
  source: demo.main.parents
  primary_key: [id]
  fields: [{name: id, expression: {sql: id}}]
- name: children
  source: demo.main.children
  primary_key: [id]
  fields:
  - {name: id, expression: {sql: id}}
  - {name: parent_id, expression: {sql: parent_id}}
""",
            encoding="utf-8",
        )
        (model.parents[1] / "graph.yml").write_text(
            """\
version: 1
relationships:
- name: children_to_parents
  from: children
  from_columns: [parent_id]
  to: parents
  to_columns: [id]
  cardinality: many_to_one
""",
            encoding="utf-8",
        )
    if dataset_policies:
        import yaml

        doc = yaml.safe_load(GOLDEN_OSI)
        doc["datasets"].append(
            {
                "name": "paid_orders",
                "source": "WITH paid AS (SELECT order_id FROM demo.main.orders "
                "WHERE status = 'COMPLETED') SELECT order_id FROM paid",
                "primary_key": ["order_id"],
                "fields": [{"name": "order_id", "expression": {"sql": "order_id"}}],
            }
        )
        model.write_text(yaml.safe_dump(doc), encoding="utf-8")
        for name, dataset, policy in (
            ("billing", "osi-dataset:WyJvcmRlcnMiLCJvcmRlcnMiXQ", "order-status-billing"),
            ("paid", "osi-dataset:WyJvcmRlcnMiLCJwYWlkX29yZGVycyJd", "emea-currency-cutover"),
        ):
            selector += (
                f"    - subject: {{kind: dataset, identity: {dataset}}}\n"
                f"      policy: {{namespace: {NAMESPACE}, entity_id: entity:{policy}}}\n"
                "      operations: [sql]\n      enforcement: null\n"
            )
            pages[f"references/{name}-dataset.md"] = (
                "---\n"
                f"id: entity:{name}-dataset\ntitle: {name} dataset\n"
                "entity_types: [reference]\ntags: [orders]\n"
                "lifecycle: approved\nvisibility: public\n"
                "sources: [{id: seed-notes, title: Seed notes}]\n"
                "ariadne_profile:\n  version: 1\n  kind: reference\n"
                f"  core_ref: {{kind: semantic, id: {dataset}}}\n"
                f"  required_policies: [{{namespace: {NAMESPACE}, entity_id: entity:{policy}}}]\n"
                "  native:\n    type: reference\n"
                f"    title: {name} dataset\n    description: Reviewed orders definition.\n"
                "    tags: [orders]\n    stale_after: 2027-12-31\n"
                "    sources: [{id: seed-notes, title: Seed notes, resource: data/seed_notes.md}]\n"
                f"---\n\n# {name} dataset\n\nReviewed orders definition.\n"
            )
    kb = root / "knowledge"
    for rel, content in pages.items():
        page = kb / rel
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(content, encoding="utf-8")
    (root / "context_integration.yaml").write_text(selector, encoding="utf-8")
    tracked = [
        "AGENTS.md",
        ".env.example",
        ".gitignore",
        "ariadne.yaml",
        "data/seed_notes.md",
        "semantic_layer/models/orders.yml",
        "context_integration.yaml",
        "knowledge",
    ]
    if join_example:
        tracked += ["semantic_layer/models/family.yml", "semantic_layer/graph.yml"]
    run_git(root, "add", "--", *tracked)
    run_git(root, "commit", "-q", "-m", "human: synthetic retail project", "--", *tracked)
    api = AuthoringProject(root)
    started = api.start_proposal()
    approved(api, root, started)
    assets = [_DEMO_ASSET]
    if support_revision >= 5:
        # The golden OSI dataset's derived source joins orders to these rates.
        assets.append({**_DEMO_ASSET, "table": "currency_conversion_rate"})
    if join_example:
        assets += [{**_DEMO_ASSET, "table": name} for name in ("children", "parents")]
    refreshed = api.refresh_schema(started["proposal"], started["candidate_revision"], assets)
    validated = api.validate_proposal(started["proposal"], refreshed["revision"])
    assert validated["ok"] is True, validated["errors"]
    review = api.review_proposal(started["proposal"])
    assert review["revision"] == validated["revision"]
    with redirect_stdout(io.StringIO()):
        composite = admission.overall_review(
            root,
            review["proposal"],
            review["revision"],
            review["review_digest"],
            destination=root.parent / _PUBLISHED,
            expected_current="none",
        )
        admission.admit_revision(
            root,
            review["proposal"],
            review["revision"],
            review["review_digest"],
            confirmed_by="human:synthetic-operator",
            overall_preview=composite,
            confirmed_overall_digest=composite["digest"],
        )
    return root, db


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    """A synthetic retail project with its exact validated Git revision admitted."""
    return create_git_demo_project(tmp_path_factory.mktemp("cli") / "project")


@pytest.fixture(scope="module")
def served_v5(tmp_path_factory):
    return create_git_demo_project(tmp_path_factory.mktemp("cli-v5") / "project", 5)


def run_cli(served, _unused_path, *args, stdin=None):
    project, _db = served
    return cli([*args, "--project", str(project), "--json"], stdin=stdin)


def error_payload(err: str):
    """Parse and shape-check one §4 JSON error object (stderr must be exactly it)."""
    payload = json.loads(err)
    assert payload["error"]["message"]
    assert set(payload) == {"error"} and set(payload["error"]) == {"type", "message"}
    return payload["error"]


def make_runtime(served, _unused_path):
    project, _db = served
    return QueryRuntime.open_project(project)


def project_refs(served):
    project, _db = served
    return run_git(project, "for-each-ref", "--format=%(refname)=%(objectname)", "refs/heads")


# B2's function classes use the plan's independent examples.
@pytest.mark.parametrize(
    ("query", "rows"),
    [
        ("SELECT 2 + 3 AS v, 'abc' LIKE 'a%' AS matches", [{"v": 5, "matches": True}]),
        (
            "WITH x AS (SELECT 1 AS v UNION ALL SELECT 2 UNION ALL SELECT 3) "
            "SELECT COUNT(*) AS n, quantile_cont(v, 0.5) AS q FROM x",
            [{"n": 3, "q": 2.0}],
        ),
        (
            "WITH x AS (SELECT 10 AS v UNION ALL SELECT 20) "
            "SELECT v, ROW_NUMBER() OVER (ORDER BY v) AS n FROM x ORDER BY v",
            [{"v": 10, "n": 1}, {"v": 20, "n": 2}],
        ),
        ("SELECT ABS(-3) AS v", [{"v": 3}]),
        (
            "SELECT YEAR(DATE '2024-01-02') AS y, "
            "CAST(DATE '2024-01-31' - INTERVAL 1 DAY AS DATE) AS d",
            [{"y": 2024, "d": "2024-01-30"}],
        ),
        ("SELECT UPPER('ab') AS s, string_split('a,b', ',')[2] AS t", [{"s": "AB", "t": "b"}]),
        ("SELECT nullif(0, 0) AS n, split_part('a,b', ',', 2) AS s", [{"n": None, "s": "b"}]),
    ],
    ids=["operators", "aggregate", "window", "math", "date", "string", "system-macros"],
)
def test_sql_allowed_function_classes(served_v5, tmp_path, capsys, query, rows):
    code = run_cli(served_v5, tmp_path, "sql", query)
    captured = capsys.readouterr()
    assert code == 0, captured.err
    result = json.loads(captured.out)
    assert result["governed"] is False
    assert result["rows"] == rows
    assert result["result"] == {
        "status": "complete",
        "complete": True,
        "scope": "requested_query",
        "returned_rows": len(rows),
    }


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("SELECT * FROM read_csv('~/.env')", "sql_function_not_allowed"),
        ("SELECT * FROM 'private.csv'", "sql_relation_unqualified"),
        ("SELECT * FROM postgres_query('db', 'select 1')", "sql_function_not_allowed"),
        ("SELECT * FROM glob('*')", "sql_function_not_allowed"),
        ("SELECT unnest([1, 2])", "sql_function_not_allowed"),
        ("SHOW TABLES", "sql_unsupported"),
        ("DESCRIBE demo.main.orders", "sql_unsupported"),
        ("SUMMARIZE demo.main.orders", "sql_unsupported"),
        ("PIVOT demo.main.orders ON status USING count(*)", "sql_unsupported"),
        ("WITH RECURSIVE x AS (SELECT 1) SELECT * FROM x", "sql_unsupported"),
        ("EXPLAIN SELECT 1", "sql_unsupported"),
        ("EXPLAIN ANALYZE SELECT 1", "sql_unsupported"),
        ("COPY (SELECT 1) TO 'outside.csv'", "sql_unsupported"),
        ("ATTACH 'outside.db' AS other", "sql_unsupported"),
        ("SET threads = 1", "sql_unsupported"),
        ("CREATE SECRET s (TYPE S3)", "sql_unsupported"),
        ("SELECT 1; SELECT 2", "not_one_statement"),
        ("SELECT * FROM orders", "sql_relation_unqualified"),
        ("WITH x AS (SELECT * FROM x) SELECT * FROM x", "sql_relation_unqualified"),
        (
            "WITH x AS (SELECT * FROM y), y AS (SELECT 1) SELECT * FROM x",
            "sql_relation_unqualified",
        ),
        ("SELECT * FROM demo.main.not_served", "relation_not_served"),
    ],
)
def test_sql_refuses_unsafe_statements(served_v5, tmp_path, capsys, query, expected):
    code = run_cli(served_v5, tmp_path, "sql", query)
    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    refusal = json.loads(captured.err)
    assert refusal["error"]["code"] == expected
    assert refusal["rows"] == []
    assert refusal["result"] == {"status": "refused", "complete": False, "returned_rows": 0}
    assert refusal["persistence"] == {"status": "not_saved"}
    assert query not in captured.err


def test_sql_from_first_and_window_over_served_table(served_v5, tmp_path, capsys):
    queries = [
        ("FROM demo.main.orders SELECT count(*) AS n", [{"n": 500}]),
        (
            "SELECT order_id, row_number() OVER (ORDER BY order_id) AS n "
            "FROM demo.main.orders QUALIFY n <= 2 ORDER BY order_id",
            [{"order_id": 1, "n": 1}, {"order_id": 2, "n": 2}],
        ),
    ]
    for query, rows in queries:
        assert run_cli(served_v5, tmp_path, "sql", query) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["rows"] == rows
        assert result["governed"] is False
        assert result["served_revision"]
        assert len(result["tables"]) == 1
        assert result["tables"][0]["name"] == "demo.main.orders"
        assert result["tables"][0]["resource"].startswith("ariadne://table/")
        assert all(p["policy_applicability"] != "enforced" for p in result["policies"])
    # SEMI/ANTI membership filters still read their right-hand relation (spec 0040 §4.2.2).
    for join in ("SEMI", "ANTI"):
        query = (
            f"SELECT count(*) AS n FROM demo.main.orders o {join} JOIN demo.main.customers c "
            "ON o.customer_id = c.id"
        )
        assert run_cli(served_v5, tmp_path, "sql", query) == 0
        tables = json.loads(capsys.readouterr().out)["tables"]
        assert {table["name"] for table in tables} == {"demo.main.orders", "demo.main.customers"}


def test_sql_rejects_nested_unlisted_function(served_v5, tmp_path, capsys):
    query = "WITH x AS (SELECT md5('secret') AS v) SELECT v FROM x"
    assert run_cli(served_v5, tmp_path, "sql", query) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    refusal = json.loads(captured.err)
    assert refusal["error"]["code"] == "sql_function_not_allowed"
    assert refusal["rows"] == []
    assert query not in captured.err


def test_sql_refuses_catalog_macros_but_accepts_system_nullif(tmp_path, capsys):
    import duckdb

    catalog = tmp_path / "macros.duckdb"
    with duckdb.connect(str(catalog)) as con:
        con.execute("CREATE TABLE orders AS SELECT 'north' AS name, 5 AS amount")
        con.execute("CREATE MACRO upper(x) AS 'catalog'")
        con.execute("CREATE MACRO nullif(a,b) AS b")
    served = create_git_demo_project(tmp_path / "project", 5, native_catalog=catalog)
    for expression in ("cat.main.upper(name)", "cat.main.nullif(amount, 0)"):
        assert run_cli(served, tmp_path, "sql", f"SELECT {expression} FROM cat.main.orders") == 1
        captured = capsys.readouterr()
        assert captured.out == ""
        assert json.loads(captured.err)["error"]["code"] == "sql_function_non_system"
    query = "SELECT nullif(amount, 0) AS v FROM cat.main.orders"
    assert run_cli(served, tmp_path, "sql", query) == 0
    assert json.loads(capsys.readouterr().out)["rows"] == [{"v": 5}]


def test_sql_current_date_rejects_column_ambiguity(served_v5, tmp_path, capsys):
    query = "WITH x AS (SELECT 1 AS current_date) SELECT current_date FROM x"
    assert run_cli(served_v5, tmp_path, "sql", query) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    refusal = json.loads(captured.err)
    assert refusal["error"]["code"] == "sql_current_date_ambiguous"
    assert refusal["rows"] == []
    assert run_cli(served_v5, tmp_path, "sql", "SELECT current_date AS d") == 0
    result = json.loads(capsys.readouterr().out)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", result["rows"][0]["d"])


def test_sql_save_flag_is_not_accepted_in_b2(served_v5, tmp_path, capsys):
    assert run_cli(served_v5, tmp_path, "sql", "SELECT 1", "--save", "x") == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err)["error"]["type"] == "UsageError"


def test_sql_discloses_table_and_advisory_policy_shape(tmp_path, capsys):
    served_v5 = create_git_demo_project(tmp_path / "project", 5, dataset_policies=True)
    query = "SELECT count(*) AS n FROM demo.main.orders"
    assert run_cli(served_v5, tmp_path, "sql", query) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["rows"] == [{"n": 500}]
    assert result["columns"] == ["n"]
    assert len(result["tables"]) == len(result["policies"]) == 1
    table = result["tables"][0]
    assert set(table) == {"name", "resource"}
    assert table["name"] == "demo.main.orders"
    assert table["resource"].startswith("ariadne://table/")
    policy = result["policies"][0]
    assert policy["resource"] == table["resource"]
    assert policy["policy_applicability"] in ("advisory", "unknown")
    assert isinstance(policy["direct"], list)
    assert isinstance(policy["candidates"], list)
    assert "enforced" not in json.dumps(result["policies"])
    assert policy["policy_applicability"] == "unknown"
    assert policy["direct"] == []
    assert {candidate["dataset"]: candidate["policies"] for candidate in policy["candidates"]} == {
        "osi-dataset:WyJvcmRlcnMiLCJvcmRlcnMiXQ": [
            {"namespace": NAMESPACE, "entity_id": "entity:order-status-billing"}
        ],
        "osi-dataset:WyJvcmRlcnMiLCJwYWlkX29yZGVycyJd": [
            {"namespace": NAMESPACE, "entity_id": "entity:emea-currency-cutover"}
        ],
    }
    assert {
        "code": "policy_unknown",
        "tables": ["demo.main.orders"],
        "relationship": None,
    } in result["warnings"]
    # Only the orders dataset joins the rates table: one candidate set, so advisory.
    query = "SELECT count(*) AS n FROM demo.main.currency_conversion_rate"
    assert run_cli(served_v5, tmp_path, "sql", query) == 0
    result = json.loads(capsys.readouterr().out)
    [policy] = result["policies"]
    assert policy["policy_applicability"] == "advisory" and policy["direct"] == []
    assert policy["candidates"] == [
        {
            "dataset": "osi-dataset:WyJvcmRlcnMiLCJvcmRlcnMiXQ",
            "policies": [{"namespace": NAMESPACE, "entity_id": "entity:order-status-billing"}],
        }
    ]
    assert not any(warning["code"] == "policy_unknown" for warning in result["warnings"])


def test_sql_unavailable_policy_metadata_refuses_generically_on_cli_and_mcp(tmp_path, capsys):
    """AC15 (approved amendment): a missing mandatory Policy view refuses
    `metadata_unavailable` identically on CLI and MCP, before binding or reading,
    without hidden names, paths or counts."""
    import shutil

    from ariadne import execution, sources
    from tests.mcp_inproc import call

    served = create_git_demo_project(tmp_path / "project", 5, dataset_policies=True)
    project, _db = served
    shutil.rmtree(project.parent / _PUBLISHED)  # the served knowledge is gone

    def unreachable(*args, **kwargs):  # pragma: no cover - only on a regression
        raise AssertionError("metadata refusal opened a source")

    query = "SELECT count(*) AS n FROM demo.main.orders"
    patch = pytest.MonkeyPatch()
    try:
        patch.setattr(sources, "build_connection", unreachable)
        patch.setattr(execution, "build_connection", unreachable)
        assert run_cli(served, tmp_path, "sql", query) == 1
        captured = capsys.readouterr()
        is_error, mcp = call(project, "sql", {"query": query})
    finally:
        patch.undo()
    assert captured.out == ""
    refusal = json.loads(captured.err)
    assert is_error and mcp == refusal
    assert refusal["error"]["code"] == "metadata_unavailable"
    assert refusal["error"]["exhausted_bound"] == {}
    assert refusal["error"]["observed"] == {}
    assert refusal["rows"] == []
    for hidden in (_PUBLISHED, str(project), "emea-currency-cutover", "osi-dataset:"):
        assert hidden not in captured.err


@pytest.mark.parametrize(
    ("case", "diagnostic"),
    [
        ("stale_anchor", "stale or invalid OSI dataset identity"),
        ("duplicate_anchor", "duplicate OSI dataset Reference"),
        ("missing_classification", "has no authored policy_bindings classification"),
        ("unregistered_relation", "lineage is unproved"),
        ("recursive_source", "WITH RECURSIVE"),
        ("table_function_source", "table function"),
    ],
)
def test_v5_dataset_policy_admission_refuses_incomplete_lineage(tmp_path, case, diagnostic):
    """AC15 admission matrix (approved amendment): a stale or duplicate anchor, a
    missing transitive classification or an unprovable dataset lineage refuses the
    whole revision-5 validation; the served release keeps its old mapping."""
    import yaml

    from ariadne import admission, draft

    root, _db = create_git_demo_project(tmp_path / "project", 5, dataset_policies=True)
    served = admission.load_current(root)
    assert served is not None
    api = AuthoringProject(root)
    started = api.start_proposal()
    view = draft.status(root)
    assert view is not None
    pin = (view["generation"], view["candidate_revision"])
    model_rel = "semantic_layer/models/orders.yml"
    page_rel = "knowledge/references/paid-dataset.md"
    paid = "osi-dataset:WyJvcmRlcnMiLCJwYWlkX29yZGVycyJd"
    edits = {}
    if case == "stale_anchor":
        page = (root / page_rel).read_text(encoding="utf-8")
        edits[page_rel] = page.replace(paid, "osi-dataset:WyJvcmRlcnMiLCJnb25lIl0")
    elif case == "duplicate_anchor":
        page = (root / page_rel).read_text(encoding="utf-8")
        # A new page cannot author system-stamped trust claims.
        edits["knowledge/references/paid-copy.md"] = page.replace(
            "entity:paid-dataset", "entity:paid-copy"
        ).replace("    stale_after: 2027-12-31\n", "")
    elif case == "missing_classification":
        selector = yaml.safe_load((root / "context_integration.yaml").read_text())
        rows = selector["policy_bindings"]["bindings"]
        rows[:] = [row for row in rows if row["subject"]["identity"] != paid]
        edits["context_integration.yaml"] = yaml.safe_dump(selector, sort_keys=False)
    else:
        source = {
            "unregistered_relation": "SELECT order_id FROM demo.main.absent_orders",
            "recursive_source": "WITH RECURSIVE r AS (SELECT 1 AS order_id UNION ALL "
            "SELECT order_id + 1 FROM r WHERE order_id < 3) SELECT order_id FROM r",
            "table_function_source": "SELECT order_id FROM read_csv('data/orders.csv')",
        }[case]
        doc = yaml.safe_load((root / model_rel).read_text(encoding="utf-8"))
        next(d for d in doc["datasets"] if d["name"] == "paid_orders")["source"] = source
        edits[model_rel] = yaml.safe_dump(doc)
    for rel, content in edits.items():
        pin = (pin[0], draft.edit_artifact(root, pin, rel, content)["revision"])
    validated = api.validate_proposal(started["proposal"], pin[1])
    assert validated["ok"] is False
    assert any(diagnostic in error for error in validated["errors"]), validated["errors"]
    current = admission.load_current(root)
    assert current is not None and current["commit"] == served["commit"]


def test_sql_run_log_records_only_normalized_success_and_refusal_codes(tmp_path, capsys):
    import duckdb

    from ariadne import profile_pair

    served = create_git_demo_project(tmp_path / "project", 5)
    project, _ = served
    log = project / ".ariadne" / "runs.duckdb"
    lumio = project.parent / _PRIVATE_PROFILE
    sibling = profile_pair.sibling_path(lumio)
    profile_pair.write_private(sibling, json.dumps(profile_pair.default_sibling(NAMESPACE)))
    profile_pair.record(project, lumio, sibling)
    before_parse = "SELECT 1; SELECT 2 -- postgres://fake_user:fake_password@private.invalid/db"
    missing_table = (
        "SELECT order_id AS Alice_Refusal FROM demo.main.private_unserved -- PrivateNote"
    )
    success = (
        "WITH Alice_Cte AS (SELECT 'PrivateLiteral' AS Alice_Column) "
        "SELECT Alice_Column AS Alice_Output FROM Alice_Cte -- PrivateSuccess"
    )
    for query in (before_parse, missing_table):
        assert run_cli(served, tmp_path, "sql", query) == 1
        capsys.readouterr()
    assert run_cli(served, tmp_path, "sql", success) == 0
    assert json.loads(capsys.readouterr().out)["rows"] == [{"Alice_Output": "PrivateLiteral"}]
    assert (log.stat().st_mode & 0o777) == 0o600
    assert (
        run_git(project, "check-ignore", ".ariadne/runs.duckdb").strip() == ".ariadne/runs.duckdb"
    )
    with duckdb.connect(str(log), read_only=True) as con:
        records = con.execute(
            "SELECT operation, outcome, normalized_sql, row_count FROM runs ORDER BY occurred_at"
        ).fetchall()
    assert records == [
        ("sql", "not_one_statement", None, 0),
        ("sql", "relation_not_served", None, 0),
        ("sql", "ok", "WITH c1 AS (SELECT ? AS a1) SELECT a1 AS a2 FROM c1", 1),
    ]
    disk = log.read_bytes()
    assert all(
        value not in disk
        for value in (
            b"postgres://",
            b"fake_password",
            b"Alice",
            b"PrivateNote",
            b"PrivateLiteral",
            b"PrivateSuccess",
        )
    )

    log.rename(log.with_suffix(".offline"))
    log.mkdir()
    assert run_cli(served, tmp_path, "sql", "SELECT 7 AS n") == 0
    assert json.loads(capsys.readouterr().out)["run_log"] == "unavailable"
    log.rmdir()
    settings = profile_pair.load(project)
    path = Path(settings.pop("ariadne_settings"))
    settings.pop("lumio_profile")
    settings["run_log"]["enabled"] = False
    path.write_text(json.dumps(settings), encoding="utf-8")
    assert run_cli(served, tmp_path, "sql", "SELECT 8 AS n") == 0
    assert "run_log" not in json.loads(capsys.readouterr().out)
    assert not log.exists()


def test_sql_denies_unavailable_file_view_by_exact_reviewed_identity(tmp_path, monkeypatch):
    from ariadne import sources
    from ariadne.query_results import QueryResultError

    project, _ = create_git_demo_project(tmp_path / "project", 5, file_view=True)
    assert QueryRuntime.sql(project, 'SELECT n FROM file."sample"')["rows"] == [{"n": 7}]
    path = project / "data" / "sample.csv"
    path.rename(path.with_suffix(".offline"))

    def no_connection(*args, **kwargs):
        pytest.fail("a request denied from its exact file declaration must not open a source")

    def review_orders_only(ref):
        if ref["resource"] != sources.table_resource("demo", "demo", "main", "orders"):
            raise QueryResultError("data_grant_missing", f"No table grant for {ref['name']}")

    monkeypatch.setattr(sources, "build_connection", no_connection)
    for query, code in (
        ('SELECT n FROM file."sample"', "data_grant_missing"),
        ("SELECT n FROM file.absent", "relation_not_served"),
    ):
        with pytest.raises(QueryResultError) as raised:
            QueryRuntime.sql(project, query, authorize_table=review_orders_only)
        assert raised.value.code == code
        if code == "data_grant_missing":
            assert 'file."sample"' in str(raised.value)


def test_sql_aggregate_distinguishes_declared_fanout_from_undeclared_join(tmp_path, capsys):
    served = create_git_demo_project(tmp_path / "project", 5, join_example=True)
    for key, amount, warning_codes in (
        ("parent_id", 40, {"fanout"}),  # three matching rows: 10 + 10 + 20
        ("id", None, {"undeclared_join", "grain_unknown"}),  # disjoint keys
    ):
        query = (
            "SELECT sum(p.amount) AS amount FROM demo.main.parents p "
            f"JOIN demo.main.children c ON p.id = c.{key}"
        )
        assert run_cli(served, tmp_path, "sql", query) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["rows"] == [{"amount": amount}]
        assert {warning["code"] for warning in result["warnings"]} == warning_codes
        assert all(
            set(warning["tables"]) == {"demo.main.parents", "demo.main.children"}
            and warning["relationship"] == ("children_to_parents" if key == "parent_id" else None)
            for warning in result["warnings"]
        )


def test_sql_output_budget_preserves_duplicate_labels_and_refuses_exhaustion(
    served_v5, tmp_path, capsys
):
    root, _ = served_v5
    registry = root / "ariadne.yaml"
    original = registry.read_text(encoding="utf-8")
    try:
        registry.write_text(
            original + "\nquery:\n  output_budget_enabled: true\n  max_rows: 2\n  cell_bytes: 32\n",
            encoding="utf-8",
        )
        query = "SELECT 1 AS x, 2 AS x, 3 AS x_1; -- keep statement terminators valid"
        assert run_cli(served_v5, tmp_path, "sql", query) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["columns"] == ["x", "x_2", "x_1"]
        assert result["rows"] == [{"x": 1, "x_2": 2, "x_1": 3}]

        query = "SELECT '🦆; -- value' AS v /* trailing comment */ ; -- outside the statement"
        assert run_cli(served_v5, tmp_path, "sql", query) == 0
        assert json.loads(capsys.readouterr().out)["rows"] == [{"v": "🦆; -- value"}]

        query = "SELECT 1; SELECT 2"
        assert run_cli(served_v5, tmp_path, "sql", query) == 1
        assert json.loads(capsys.readouterr().err)["error"]["code"] == "not_one_statement"

        query = "SELECT rpad('a', 1000000, 'b') AS private_alias"
        assert run_cli(served_v5, tmp_path, "sql", query) == 1
        captured = capsys.readouterr()
        assert captured.out == ""
        refusal = json.loads(captured.err)
        assert refusal["error"]["code"] == "result_cell_limit"
        assert refusal["error"]["exhausted_bound"] == {"cell_bytes": 32}
        assert "private_alias" not in captured.err
        assert refusal["rows"] == []

        query = "SELECT order_id FROM demo.main.orders ORDER BY order_id"
        assert run_cli(served_v5, tmp_path, "sql", query) == 1
        captured = capsys.readouterr()
        assert captured.out == ""
        refusal = json.loads(captured.err)
        assert refusal["error"]["code"] == "result_row_limit"
        assert refusal["error"]["exhausted_bound"] == {"max_rows": 2}
        assert refusal["error"]["observed"] == {"rows_lower_bound": 3}
        assert refusal["rows"] == []
    finally:
        registry.write_text(original, encoding="utf-8")


# --- All five commands: parity with the runtime + the one-value JSON contract --


def test_list_metrics_matches_runtime_one_json_value(served, tmp_path, capsys):
    code = run_cli(served, tmp_path / "staging", "metrics")
    assert code == 0
    out = capsys.readouterr().out
    assert out.endswith("\n") and out.count("\n") == 1  # exactly one JSON value + newline
    assert json.loads(out) == asyncio.run(make_runtime(served, tmp_path / "staging").list_metrics())


def test_list_datasets_matches_runtime(served, tmp_path, capsys):
    code = run_cli(served, tmp_path / "staging", "datasets")
    assert code == 0
    assert json.loads(capsys.readouterr().out) == asyncio.run(
        make_runtime(served, tmp_path / "staging").list_datasets()
    )


def test_get_metric_matches_runtime_including_context(served, tmp_path, capsys):
    code = run_cli(served, tmp_path / "staging", "query", "gross_margin", "--by", "region")
    assert code == 0
    result = json.loads(capsys.readouterr().out)
    expected = asyncio.run(
        make_runtime(served, tmp_path / "staging").get_metric("gross_margin", ["region"])
    )
    # Row order is not guaranteed across independent executions (no ORDER BY in
    # the compiled SQL) — compare order-independently, shape and values exactly.
    assert sorted(result["rows"], key=lambda r: r["region"]) == sorted(
        expected["rows"], key=lambda r: r["region"]
    )
    result["rows"] = expected["rows"]
    # The advisory data_signals view carries the assessment instant of ITS OWN
    # execution (issue #53: every read is a fresh pure assessment) — like row
    # order above, it is not stable across independent executions; compare the
    # view with the instant normalized out, everything else exactly.
    result["data_signals"]["assessed_at"] = expected["data_signals"]["assessed_at"]
    assert result == expected  # metric/dimensions/columns/sql/governed/context
    assert result["governed"] is True
    assert result["rows"] and "CANCELLED" in result["sql"]


def test_get_metric_repeats_dimensions(served, tmp_path, capsys):
    code = run_cli(
        served,
        tmp_path / "staging",
        "query",
        "order_count",
        "--by",
        "region",
        "--by",
        "status",
    )
    assert code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["dimensions"] == ["region", "status"]
    assert result["rows"] and {"region", "status"} <= set(result["rows"][0])


def test_get_metric_serializes_temporal_values_as_iso(served, tmp_path, capsys):
    code = run_cli(served, tmp_path / "staging", "query", "order_count", "--by", "order_date")
    assert code == 0
    result = json.loads(capsys.readouterr().out)
    dates = [row["order_date"] for row in result["rows"]]
    assert dates and all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) for value in dates)


@pytest.mark.parametrize(
    "argv", [("query", "gross_margin", "--by", "region"), ("query", "nonexistent"), ("datasets",)]
)
def test_read_commands_close_the_connection_they_own(served, tmp_path, monkeypatch, argv):
    opened = []
    real = QueryRuntime.open_project.__func__

    def spy(cls, *args, **kwargs):
        opened.append(real(cls, *args, **kwargs))
        return opened[-1]

    monkeypatch.setattr(QueryRuntime, "open_project", classmethod(spy))
    run_cli(served, tmp_path / "staging", *argv)  # success and refusal alike
    assert len(opened) == 1
    with pytest.raises(Exception, match="closed"):
        opened[0].con.execute("SELECT 1")


def test_get_metric_unknown_metric_error_shape(served, tmp_path, capsys):
    code = run_cli(served, tmp_path / "staging", "query", "nonexistent")
    assert code == 1
    captured = capsys.readouterr()
    assert captured.out == ""  # no success value on stdout
    error = error_payload(captured.err)
    assert error["type"] == "ValueError"
    # §7/§8.12: unknown-metric message verbatim — available metrics + ad-hoc route
    assert "unknown metric" in error["message"]
    assert "gross_margin" in error["message"]


def test_local_cli_runs_with_mcp_import_blocked(served, tmp_path):
    """§7/AC-1 in-suite: with ``mcp`` blocked, the base import chain
    (ariadne.query + ariadne.cli) still serves the full local interface."""
    root, db = served
    code = (
        "import sys; sys.modules['mcp'] = None; "
        "import ariadne.cli, ariadne.query; "
        "sys.exit(ariadne.cli.main(sys.argv[1:]))"
    )
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            code,
            "metrics",
            "--json",
            "--project",
            str(root),
        ],
        capture_output=True,
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT)},
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0
    names = json.loads(proc.stdout)
    assert any("gross_margin" in str(entry) for entry in names)


# --- ariadne-serve: the optional-extra hint, without masking -------------------


def _serve_args(served, tmp_path):
    root, _db = served
    return ["--project", str(root)]


def test_serve_main_hints_mcp_extra_when_mcp_absent(served, tmp_path):
    # A fresh interpreter keeps earlier MCP tests from caching the imported SDK.
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; sys.modules['mcp'] = None; "
            "from ariadne.serve import main; sys.exit(main(sys.argv[1:]))",
            *_serve_args(served, tmp_path),
        ],
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT)},
        timeout=120,
        check=False,
    )
    assert proc.returncode == 1
    assert "pip install 'ariadne-data[mcp]'" in proc.stderr


def test_serve_main_does_not_mask_unrelated_missing_modules(served, tmp_path, monkeypatch):
    from ariadne import serve

    def boom(facade, **kwargs):  # G6: build_app now carries the toolset kwarg
        raise ModuleNotFoundError("No module named 'flask'", name="flask")

    monkeypatch.setattr(serve, "build_app", boom)
    with pytest.raises(ModuleNotFoundError):
        serve.main(_serve_args(served, tmp_path))


def test_serve_main_startup_failure_not_masked_as_missing_mcp(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "mcp", None)
    from ariadne import serve

    code = serve.main(["--project", str(tmp_path / "missing-project")])
    assert code == 1
    err = capsys.readouterr().err
    assert "pip install 'ariadne-data[mcp]'" not in err  # the hint never masks startup failures
    assert "error:" in err  # the runtime startup failure itself


def test_revision4_upgrade_refuses_old_build_and_removed_bindings_until_v5(
    tmp_path, capsys, monkeypatch
):
    """AC19: after the B2 build lands, the revision-4 release is refused by its build
    identity (status names it), the removed operations report operation_removed, a v5
    draft still binding define_metric is refused by name, and once the binding is gone
    the v5 release validates, admits and answers governed and sql queries."""
    import yaml

    from ariadne import admission, lumio_context

    root, _db = create_git_demo_project(tmp_path / "project")
    selector = yaml.safe_load((root / "context_integration.yaml").read_text())
    bound = selector["policy_bindings"]["bindings"][0]
    bound["operations"].append("define_metric")  # a legal revision-4 binding
    real = lumio_context.execution_identity()
    monkeypatch.setattr(lumio_context, "execution_identity", lambda: {**real, "build": "b2"})

    cli(["status", "--project", str(root), "--json"])
    report = json.loads(capsys.readouterr().out)
    assert report["ready"] is False and "execution identity" in report["ready_reason"]
    assert cli(["query", "order_count", "--project", str(root), "--json"]) == 1
    assert "execution identity" in capsys.readouterr().err
    assert cli(["sql", "SELECT 1", "--project", str(root), "--json"]) == 1
    capsys.readouterr()
    assert cli(["define-metric", "--project", str(root), "--json"]) == 1
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "operation_removed"

    from ariadne import draft

    api = AuthoringProject(root)
    started = api.start_proposal()
    selector["support_revision"] = 5
    rel = "context_integration.yaml"
    view = draft.status(root)
    assert view is not None
    pin = (view["generation"], view["candidate_revision"])
    revision = draft.edit_artifact(root, pin, rel, yaml.safe_dump(selector, sort_keys=False))
    refused = api.validate_proposal(started["proposal"], revision["revision"])
    assert refused["ok"] is False
    assert any("'define_metric'" in error for error in refused["errors"]), refused["errors"]

    bound["operations"].remove("define_metric")
    pin = (pin[0], revision["revision"])
    revision = draft.edit_artifact(root, pin, rel, yaml.safe_dump(selector, sort_keys=False))
    assets = [_DEMO_ASSET, {**_DEMO_ASSET, "table": "currency_conversion_rate"}]
    refreshed = api.refresh_schema(started["proposal"], revision["revision"], assets)
    validated = api.validate_proposal(started["proposal"], refreshed["revision"])
    assert validated["ok"] is True, validated["errors"]
    review = api.review_proposal(started["proposal"])
    served = admission.load_current(root)
    assert served is not None
    with redirect_stdout(io.StringIO()):
        composite = admission.overall_review(
            root,
            review["proposal"],
            review["revision"],
            review["review_digest"],
            destination=root.parent / _PUBLISHED,
            expected_current=served["bound_release"]["knowledge"]["published_version"],
        )
        admission.admit_revision(
            root,
            review["proposal"],
            review["revision"],
            review["review_digest"],
            confirmed_by="human:synthetic-operator",
            overall_preview=composite,
            confirmed_overall_digest=composite["digest"],
        )
    assert cli(["query", "order_count", "--project", str(root), "--json"]) == 0, capsys.readouterr()
    capsys.readouterr()
    query = "SELECT count(*) AS n FROM demo.main.orders"
    assert cli(["sql", query, "--project", str(root), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["governed"] is False


def test_query_metrics_without_admission_errors_per_the_json_contract(tmp_path, capsys):
    """A project without a human admission fails closed with one JSON error."""
    project = tmp_path / "no-admission"
    code = cli(
        ["query", "gross_margin", "--project", str(project), "--json"],
    )
    assert code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    error = json.loads(captured.err)
    assert error["error"]["type"] == "ValueError"
    assert "admission" in error["error"]["message"].lower()


# --- the one CLI: the exhaustive command table and the removals (spec 0040 §3.1) --

_TABLE = (
    "init add draft validate diff preview approve status query detail metrics datasets "
    "search page serve skill profile migrate"
).split()


@pytest.mark.parametrize(
    "removed",
    [
        "list-metrics",
        "list-datasets",
        "get-metric",
        "query-metrics",
        "query-detail",
        "search-context",
        "search-examples",
        "save-example",
        "resolve-term",
        "review",
        "setup",
    ],
)
def test_removed_commands_have_no_alias(removed, capsys):
    assert cli([removed]) == 1
    error = error_payload(capsys.readouterr().err)
    assert error["type"] == "UsageError"


@pytest.mark.parametrize("operation", ["define_metric", "query_records"])
def test_retired_query_commands_name_sql_without_opening_a_project(tmp_path, capsys, operation):
    command = operation.replace("_", "-")
    assert cli([command, "--project", str(tmp_path / "absent"), "--json"]) == 1
    captured = capsys.readouterr()
    assert not captured.out
    refusal = json.loads(captured.err)
    assert refusal["rows"] == []
    assert refusal["result"] == {"status": "refused", "complete": False, "returned_rows": 0}
    error = refusal["error"]
    assert error["code"] == "operation_removed"
    assert operation in error["message"] and "sql" in error["message"]
    with pytest.raises(SystemExit) as exc:
        cli(["--help"])
    assert exc.value.code == 0
    assert command not in capsys.readouterr().out


def test_every_documented_subcommand_has_working_help(capsys):
    from ariadne.cli import build_parser

    commands = list(_TABLE)
    for command in commands:
        with pytest.raises(SystemExit) as exc:  # argparse prints the help, then exits 0
            build_parser().parse_args([command, "--help"])
        assert exc.value.code == 0
        assert command in capsys.readouterr().out


def test_skill_accepts_json_and_every_table_command_takes_it(capsys):
    """Finding 6: `--json` works for `skill` too (one JSON value on stdout)."""
    assert cli(["skill", "path", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True and payload["output"]


def test_operator_retains_exact_catalog_evidence_only_after_byte_review(
    tmp_path, capsys, monkeypatch
):
    """Spec 0040 catalog evidence: only a terminal operator draft with a confirmed target
    retains the exact canonical projection; decline registers nothing. Expected bytes
    follow the spec encoding by hand (DuckDB reports SQLite INTEGER as BIGINT)."""
    import hashlib
    import sqlite3

    from lumio_wiki.source_references import load_source_reference_manifest
    from lumio_wiki.source_registry import SourceRegistry

    from ariadne import draft

    class Tty(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    project = tmp_path / "proj"
    project.mkdir()
    run_git(project, "init", "-q")
    run_git(project, "config", "user.name", "Operator")
    run_git(project, "config", "user.email", "operator@example.test")

    def run(argv, answers=""):
        shown = Tty()
        monkeypatch.setattr(sys, "stdin", Tty(answers))
        monkeypatch.setattr(sys, "stdout", shown)
        code = cli([*argv, "--project", str(project), "--json"])
        out = shown.getvalue()
        return code, out, capsys.readouterr().err

    assert run(["init", str(project)])[0] == 0
    (project / "data").mkdir(exist_ok=True)
    with sqlite3.connect(project / "data" / "orders.sqlite") as con:
        con.execute("CREATE TABLE orders (id INTEGER NOT NULL, amount INTEGER)")
    edit = tmp_path / "edit.json"
    entry = {"name": "orders", "type": "sqlite", "path": "data/orders.sqlite"}
    edit.write_text(json.dumps({"kind": "sources", "entries": [entry], "storages": {}}))
    code, out, err = run(["draft", "edit", str(edit)])
    assert code == 0, err
    source_digest = json.loads(out)["source_digest"]
    assert run(["approve"], "yes\n")[0] == 0  # sources-only approval: reads allowed
    asset = '{"source":"orders","catalog":"orders","schema":"main","table":"orders"}'
    capture = ["draft", "refresh-schema", "--retain-catalog", "--asset", asset]

    edit.write_text(json.dumps({"kind": "seed_notes", "content": "# Orders\n"}))
    assert run(["draft", "edit", str(edit)])[0] == 0  # unattended: usable, ineligible
    code, _out, err = run(capture, "yes\nyes\n")
    assert code == 1 and "not operator-originated" in err
    view = draft.status(project)
    assert view is not None
    draft.discard(project, (view["generation"], view["candidate_revision"]))
    assert run(["draft", "edit", str(edit), "--operator"], "yes\n")[0] == 0
    code, _out, err = run(capture, "yes\nyes\n")
    assert code == 1 and "target" in err  # no confirmed retention target yet
    assert run(["target", "configure"], "operator-only\nyes\n")[0] == 0

    table = (
        '{"asset":["orders","orders","main","orders"],"columns":[["id","BIGINT",false],'
        f'["amount","BIGINT",true]],"kind":"table","source_binding":"{source_digest}","v":1}}'
    )
    overview = (
        '{"asset":["orders","orders","main"],"kind":"collection","members":'
        f'[["orders","orders","main","orders"]],"source_binding":"{source_digest}","v":1}}'
    )
    record = json.loads((project / ".ariadne/profile.json").read_text())
    profile = json.loads(Path(record["lumio_profile"]).read_text())
    registry = Path(profile["source_registry"])
    manifest_before = (project / "knowledge/.lumio-authoring.yaml").read_bytes()

    code, _out, err = run(capture, "yes\nno\n")  # read, review, then decline
    assert code == 1 and table in err and overview in err
    assert "catalog-orders-main-orders" in err and "catalog-orders-main" in err
    assert not any(s.source_id.startswith("catalog-") for s in SourceRegistry(registry).list())

    code, out, err = run(capture, "yes\nyes\n")
    assert code == 0, err
    view = draft.status(project)
    assert view is not None
    slot = json.loads((project / draft.DRAFT_REL).read_text())
    worktree = project / ".ariadne/worktrees" / slot["proposal"]
    manifest = load_source_reference_manifest(worktree / "knowledge")
    assert manifest is not None
    expected = {
        "catalog-orders-main-orders": hashlib.sha256(table.encode()).hexdigest(),
        "catalog-orders-main": hashlib.sha256(overview.encode()).hexdigest(),
    }
    bound = {s: d for b in manifest.bindings.values() for s, d in b.items()}
    assert bound == expected
    assert {manifest.sources[s] for s in expected} == {"active"}
    store = Path(profile["artifact_store"]["root"])
    for source_id, digest in expected.items():
        version = SourceRegistry(registry).find_version(source_id, digest)
        assert version is not None and version.content_type == "application/json"
        assert any(digest in str(path) for path in store.rglob("*"))
    assert (project / "knowledge/.lumio-authoring.yaml").read_bytes() == manifest_before


def test_json_prompts_go_to_stderr_and_stdout_is_only_the_result(tmp_path, capsys, monkeypatch):
    """Finding 6 (second pass): interactive commands under --json keep their prompt off
    stdout: `draft discard --json` and `init --json` (Git identity prompts) write one JSON
    value to stdout and the prompt to stderr."""
    import io
    import os

    from ariadne import draft
    from ariadne.authoring import AuthoringProject

    class Tty(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.setenv("HOME", str(tmp_path / "home"))  # never the real ~/.config/ariadne
    (tmp_path / "home").mkdir()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    for key in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL"):
        monkeypatch.delenv(key, raising=False)
    project = complete_bundle_project(tmp_path)
    AuthoringProject(project).start_proposal()
    assert draft.status(project) is not None
    answers, shown = Tty("yes\n"), Tty()
    monkeypatch.setattr(sys, "stdin", answers)
    monkeypatch.setattr(sys, "stdout", shown)
    err = Tty()
    monkeypatch.setattr(sys, "stderr", err)
    assert cli(["draft", "discard", "--json", "--project", str(project)]) == 0
    assert "[yes/no]" in err.getvalue() and "[yes/no]" not in shown.getvalue()
    assert json.loads(shown.getvalue())["discarded"] is True

    fresh = tmp_path / "fresh"
    fresh.mkdir()
    subprocess.run(["git", "init", "-q", str(fresh)], check=True)
    answers, shown, err = Tty("Name\nn@example.test\n"), Tty(), Tty()
    monkeypatch.setattr(sys, "stdin", answers)
    monkeypatch.setattr(sys, "stdout", shown)
    monkeypatch.setattr(sys, "stderr", err)
    code = cli(["init", str(fresh), "--json", "--project", str(fresh)], stdin=answers)
    assert code == 0, err.getvalue()
    assert "Git user.name" in err.getvalue() and "Git user.name" not in shown.getvalue()
    initialized = json.loads(shown.getvalue())
    assert initialized["initialized"] is True
    assert (Path.home() / ".config" / "ariadne").is_dir()  # profiles landed under the test HOME

    # Local inspection must work without the Workspace or a write to project state.
    for key in tuple(os.environ):
        if key.startswith("LUMIO_WORKSPACE_"):
            monkeypatch.delenv(key)
    state_before = set((fresh / ".ariadne").rglob("*"))
    shown.seek(0)
    shown.truncate()
    assert cli(["target", "inspect", "--project", str(fresh), "--json"]) == 0
    inventory = json.loads(shown.getvalue())
    assert inventory["checkout"] == str(fresh)
    assert inventory["knowledge_base"] == str(fresh / "knowledge")
    assert inventory["mode"] is None
    assert inventory["profile"]["namespace"] == initialized["namespace"]
    assert inventory["profile"]["retention"] == "required"
    assert inventory["history"] == []
    assert set((fresh / ".ariadne").rglob("*")) == state_before

    # Init and an unattended invocation cannot select a mode. The terminal
    # operator must name it and confirm the exact displayed declaration.
    configure = ["target", "configure", "--project", str(fresh), "--json"]
    assert cli(configure, stdin=io.StringIO("operator-only\nyes\n")) == 1
    assert set((fresh / ".ariadne").rglob("*")) == state_before
    shown.seek(0)
    shown.truncate()
    err.seek(0)
    err.truncate()
    assert cli(configure, stdin=Tty("operator-only\nyes\n")) == 0, err.getvalue()
    assert json.loads(shown.getvalue())["mode"] == "operator-only"
    assert initialized["namespace"] in err.getvalue() and "[yes/no]" in err.getvalue()

    import shutil

    assert (fresh / ".ariadne/target.json").stat().st_mode & 0o777 == 0o600
    clone = tmp_path / "copied"
    shutil.copytree(fresh, clone)
    shown.seek(0)
    shown.truncate()
    assert cli(["target", "inspect", "--project", str(clone), "--json"]) == 0
    assert json.loads(shown.getvalue())["confirmed"] is False

    profile = Path(initialized["profile"])
    declaration = json.loads(profile.read_text())
    declaration["artifact_store"]["root"] += "-different"
    profile.write_text(json.dumps(declaration))
    shown.seek(0)
    shown.truncate()
    inspect = ["target", "inspect", "--project", str(fresh), "--json"]
    assert cli(inspect) == 0
    assert json.loads(shown.getvalue())["confirmed"] is False
    assert not Path(declaration["artifact_store"]["root"]).exists()

    class MovesTarget(Tty):
        def readline(self, *args):
            value = super().readline(*args)
            if value == "yes\n":
                declaration["artifact_store"]["root"] += "-during-review"
                profile.write_text(json.dumps(declaration))
            return value

    prior = (fresh / ".ariadne/target.json").read_bytes()
    assert cli(configure, stdin=MovesTarget("operator-only\nyes\n")) == 1
    assert "changed during review" in err.getvalue()
    assert (fresh / ".ariadne/target.json").read_bytes() == prior

    # a normal terminal operator whose STDERR is redirected (not a TTY) is still prompted:
    # the interaction check stays on stdin/stdout, only the prompt text moves
    redirected = tmp_path / "redirected"
    redirected.mkdir()
    subprocess.run(["git", "init", "-q", str(redirected)], check=True)
    answers, shown, err = Tty("Name\nn@example.test\n"), Tty(), io.StringIO()  # err: no isatty
    monkeypatch.setattr(sys, "stdin", answers)
    monkeypatch.setattr(sys, "stdout", shown)
    monkeypatch.setattr(sys, "stderr", err)
    code = cli(["init", str(redirected), "--json", "--project", str(redirected)], stdin=answers)
    assert code == 0, err.getvalue()
    assert "Git user.name" in err.getvalue()

    # stdout NOT a terminal: no prompt may be allowed, whatever stderr is
    nonterminal = tmp_path / "nonterminal"
    nonterminal.mkdir()
    subprocess.run(["git", "init", "-q", str(nonterminal)], check=True)
    answers, shown, err = Tty("Name\nn@example.test\n"), io.StringIO(), Tty()
    monkeypatch.setattr(sys, "stdin", answers)
    monkeypatch.setattr(sys, "stdout", shown)
    monkeypatch.setattr(sys, "stderr", err)
    assert cli(["init", str(nonterminal), "--json", "--project", str(nonterminal)]) == 1
    assert "no Git identity resolves" in err.getvalue()
