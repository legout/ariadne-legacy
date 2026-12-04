"""DuckDB's read-only, positive parse-tree guard for caller-written SQL."""

from __future__ import annotations

import base64
import json
import re
from string import ascii_lowercase, ascii_uppercase

import duckdb

from ariadne.execution import NoDeadline
from ariadne.query_results import QueryResultError

OPERATORS = frozenset("+ - * / // % || ~~ ~~* !~~ !~~*".split())
AGGREGATES = frozenset(
    """sum count count_star avg min max median stddev stddev_pop stddev_samp variance
    string_agg count_if approx_count_distinct quantile_cont quantile_disc mode any_value
    arg_max arg_min bool_and bool_or corr covar_pop regr_slope""".split()
)
WINDOWS = frozenset(
    """row_number rank dense_rank ntile lag lead first_value last_value nth_value
    cume_dist percent_rank""".split()
)
SYSTEM_MACROS = frozenset({"nullif", "if", "date_add", "split_part"})
FUNCTIONS = (
    OPERATORS
    | AGGREGATES
    | WINDOWS
    | SYSTEM_MACROS
    | frozenset(
        """abs ceil floor round trunc sign sqrt exp ln log power greatest least
    year quarter month day hour minute second date_part date_trunc datediff date_diff
    date_sub epoch epoch_ms make_date make_time make_timestamp now today age last_day
    dayofweek isodow week to_days to_months to_years length upper lower trim substring
    left right concat replace contains starts_with ends_with regexp_matches regexp_extract
    regexp_replace strftime strptime string_split lpad rpad strpos position""".split()
    )
)
NODES = frozenset(
    """SELECT_NODE SET_OPERATION_NODE BASE_TABLE EMPTY JOIN SUBQUERY STAR
    ORDER_MODIFIER LIMIT_MODIFIER DISTINCT_MODIFIER ORDER_DEFAULT ASCENDING DESCENDING
    COLUMN_REF VALUE_CONSTANT FUNCTION WINDOW_AGGREGATE WINDOW_ROW_NUMBER WINDOW_RANK
    WINDOW_DENSE_RANK WINDOW_NTILE WINDOW_LAG WINDOW_LEAD WINDOW_FIRST_VALUE
    WINDOW_LAST_VALUE WINDOW_NTH_VALUE WINDOW_CUME_DIST WINDOW_PERCENT_RANK
    CASE_EXPR OPERATOR_CAST TYPE OPERATOR_COALESCE OPERATOR_IS_NULL OPERATOR_IS_NOT_NULL
    COMPARE_BETWEEN COMPARE_IN COMPARE_NOT_IN COMPARE_EQUAL COMPARE_NOTEQUAL
    COMPARE_LESSTHAN COMPARE_GREATERTHAN COMPARE_LESSTHANOREQUALTO
    COMPARE_GREATERTHANOREQUALTO COMPARE_DISTINCT_FROM COMPARE_NOT_DISTINCT_FROM
    CONJUNCTION_AND CONJUNCTION_OR OPERATOR_NOT ARRAY_EXTRACT""".split()
)
_IDENT_CASE = str.maketrans(ascii_uppercase, ascii_lowercase)
_KEYWORD = re.compile(rb"[a-z]+\b", re.I)


def ident(name: str) -> str:
    # DuckDB folds ASCII, even in quoted identifiers, but not Unicode.
    return name.translate(_IDENT_CASE)


def _unsupported() -> QueryResultError:
    return QueryResultError("sql_unsupported", "SQL requires one supported SELECT statement")


def _function_forbidden() -> QueryResultError:
    return QueryResultError("sql_function_not_allowed", "SQL calls an unsupported function")


def _non_system() -> QueryResultError:
    return QueryResultError("sql_function_non_system", "SQL function is not proven system-owned")


def children(node: dict):
    return (value for value in node.values() if isinstance(value, (dict, list)))


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in children(value):
            yield from walk(child)
    elif isinstance(value, list):
        for item in value:
            yield from walk(item)


def _named_call(node: dict) -> str | None:
    if node.get("class") not in {"WINDOW", "FUNCTION"}:
        return None
    name = ident(node["function_name"])
    if name not in FUNCTIONS:
        raise _function_forbidden()
    if node["schema"] or node["catalog"] or len(node["qualified_name"]["path"]) != 1:
        raise _non_system()
    return name


def path_of(node: dict) -> tuple[str, ...]:
    return tuple(map(ident, node["qualified_name"]["path"]))


def _shape(value, ctes: frozenset[str] = frozenset(), functions: bool = True) -> None:
    if isinstance(value, list):
        for child in value:
            _shape(child, ctes, functions)
    elif isinstance(value, dict):
        kind = value.get("type")
        if kind == "TABLE_FUNCTION":
            raise _function_forbidden()
        if functions:
            _named_call(value)
        if kind is not None and kind not in NODES:
            raise _unsupported()
        if value.get("sample") or value.get("at_clause") or value.get("named_param_map"):
            raise _unsupported()
        if kind == "BASE_TABLE":
            path = path_of(value)
            if len(path) == 1 and path[0] not in ctes:
                raise QueryResultError(
                    "sql_relation_unqualified", "SQL relations must be explicitly qualified"
                )
            if len(path) not in {1, 2, 3}:
                raise _unsupported()
        if "cte_map" in value:
            for entry in value["cte_map"]["map"]:
                body = entry["value"]
                name = ident(entry["key"])
                _shape(body, ctes, functions)
                ctes = ctes | {name}
        for key, child in value.items():
            if key != "cte_map":
                _shape(child, ctes, functions)


def _select_span(sql: str) -> str:
    # DuckDB's token offsets are bytes, not Python character offsets.
    encoded = sql.encode("utf-8")
    tokens = duckdb.tokenize(sql)
    start, end = 0, len(encoded)
    seen_statement = previous_with = False
    for offset, kind in tokens:
        if kind == duckdb.token_type.comment:
            continue
        if kind == duckdb.token_type.operator and encoded[offset] == ord(";"):
            if not seen_statement:
                start = offset + 1
            continue
        seen_statement = True
        keyword = _KEYWORD.match(encoded, offset) if kind == duckdb.token_type.keyword else None
        word = keyword[0].lower() if keyword else b""
        # DuckDB drops RECURSIVE from the tree if the CTE happens not to recurse.
        if previous_with and word == b"recursive":
            raise _unsupported()
        previous_with = word == b"with"
    for offset, kind in reversed(tokens):
        if kind == duckdb.token_type.comment or (
            kind == duckdb.token_type.operator and encoded[offset] == ord(";")
        ):
            end = offset
        else:
            break
    return encoded[start:end].rstrip(b" \t\r\n\v\f").decode("utf-8")


def parse(sql: str, budget=None, *, functions: bool = True) -> tuple[str, dict]:
    """Return the exact checked SELECT span and tree, without binding or source I/O.

    ``functions=False`` skips only the caller allowlist, for compiler-generated governed SQL.
    """
    try:
        with duckdb.connect(config={"enable_external_access": "false", "threads": 1}) as con:
            with (budget or NoDeadline()).guard(con):
                statements = con.extract_statements(sql)
                if len(statements) != 1:
                    raise QueryResultError(
                        "not_one_statement", "SQL requires exactly one statement"
                    )
                if statements[0].type != duckdb.StatementType.SELECT:
                    raise _unsupported()
                span = _select_span(sql)
                document = json.loads(
                    con.execute("SELECT json_serialize_sql(?)", [span]).fetchall()[0][0]
                )
                if document["error"] or len(document["statements"]) != 1:
                    raise _unsupported()
                tree = document["statements"][0]
                _shape(tree, functions=functions)
                return span, tree
    except (duckdb.Error, KeyError, TypeError, RecursionError, UnicodeError, json.JSONDecodeError):
        raise _unsupported() from None


def check_functions(con, tree: dict) -> None:
    """Prove default-session system origin before any caller SQL is bound."""
    names = {name for node in walk(tree) if (name := _named_call(node)) is not None}
    if not names:
        return
    if con.execute("SELECT current_setting('search_path')").fetchall()[0][0]:
        raise _non_system()
    rows = con.execute(
        """SELECT DISTINCT lower(function_name), database_name, function_type, internal
        FROM duckdb_functions()
        WHERE lower(function_name) IN (SELECT unnest(?)) AND (
            database_name = 'system' OR
            (database_name = current_database() AND schema_name = current_schema()) OR
            (database_name = 'temp' AND schema_name = 'main'))""",
        [sorted(names)],
    ).fetchall()
    approved = {
        name
        for name, database, kind, internal in rows
        if database == "system"
        and internal
        and (kind in {"scalar", "aggregate", "window"} or kind == "macro" and name in SYSTEM_MACROS)
    }
    if approved != names or any(db != "system" or not internal for _, db, _, internal in rows):
        raise _non_system()


def table_path(table: dict) -> tuple[str, ...]:
    tail = (table["schema"], table["name"])
    return (table["catalog"], *tail) if table["catalog"] is not None else tail


def table_ref(table: dict) -> dict:
    def quote(part):
        if re.fullmatch(r"[a-z_][a-z_0-9]*", part) and duckdb.tokenize(part) == [
            (0, duckdb.token_type.identifier)
        ]:
            return part
        return '"' + part.replace('"', '""') + '"'

    return {"name": ".".join(map(quote, table_path(table))), "resource": table["resource"]}


def reachable_paths(tree: dict) -> set[tuple[str, ...]]:
    """Potential reads of the result, excluding checked but unused CTEs."""

    def visit(value, ctes, found):
        if isinstance(value, list):
            for item in value:
                visit(item, ctes, found)
        elif isinstance(value, dict):
            if value.get("type") == "BASE_TABLE":
                path = path_of(value)
                if len(path) == 1:
                    body, scope, cache = ctes[path[0]]
                    if not cache:
                        tables = set()
                        visit(body, scope, tables)
                        cache.append(tables)
                    found.update(cache[0])
                else:
                    found.add(path)
                return
            if entries := value.get("cte_map", {}).get("map"):
                for entry in entries:
                    key = ident(entry["key"])
                    ctes = {**ctes, key: (entry["value"]["query_node"], ctes, [])}
            for key, child in value.items():
                if key != "cte_map":
                    visit(child, ctes, found)

    found: set[tuple[str, ...]] = set()
    visit(tree, {}, found)
    return found


def dataset_id(model: str, dataset: str) -> str:
    payload = json.dumps([model, dataset], ensure_ascii=False, separators=(",", ":")).encode()
    return "osi-dataset:" + base64.urlsafe_b64encode(payload).decode().rstrip("=")


def dataset_lineage(datasets, catalog, *, con=None) -> dict[str, list[str]]:
    """Analyze every dataset with the same FROM/SELECT interpretation as validation."""
    from ariadne.validate import _wrap_source

    result = {}
    for dataset in datasets:
        key = dataset_id(dataset.model, dataset.name)
        try:
            _, tree = parse(_wrap_source(dataset.source)[1:-1])
            paths = reachable_paths(tree)
            if con is not None:
                resolved = resolve(tree, catalog)
                check_functions(con, tree)
            else:
                # The live validation checked unused CTEs; only result inputs need Table pages.
                resolved = resolve_paths(paths, catalog)
            result[key] = sorted({resolved[path]["resource"] for path in paths})
        except QueryResultError as exc:
            raise ValueError(f"v5 dataset {key} lineage is unproved: {exc}") from None
    return result


def physical_paths(tree: dict) -> set[tuple[str, ...]]:
    return {
        path
        for node in walk(tree)
        if node.get("type") == "BASE_TABLE" and len(path := path_of(node)) > 1
    }


def resolve_paths(paths, catalog):
    by_path: dict[tuple[str, ...], list[dict]] = {}
    for source in catalog:
        for table in source["tables"]:
            by_path.setdefault(tuple(map(ident, table_path(table))), []).append(table)
    resolved = {}
    for path in paths:
        matches = by_path.get(path, [])
        if len(matches) != 1:
            raise QueryResultError("relation_not_served", "SQL relation is not served")
        resolved[path] = matches[0]
    return resolved


def resolve(tree: dict, catalog: list[dict]) -> dict[tuple[str, ...], dict]:
    """Resolve only against the exact registry-backed table identities of this catalog."""
    resolved = resolve_paths(physical_paths(tree), catalog)
    check_date_scope(tree, resolved)
    return resolved


def with_columns(resolved: dict, con) -> dict:
    """Authorized tables with their column names (catalog metadata, no user rows)."""
    return {
        path: {
            **table,
            "columns": [
                {"name": row[0]}
                for row in con.execute(f"DESCRIBE {table_ref(table)['name']}").fetchall()
            ],
        }
        for path, table in resolved.items()
    }


def check_date_scope(tree: dict, resolved: dict, con=None) -> None:
    if not any(_current_date(node) for node in walk(tree)):
        return
    if con is not None:
        resolved = with_columns(resolved, con)
    _check_date_scope(tree["node"], resolved, {}, [])


def join_warnings(tree, graph, lineage, resolved):
    """Only a matching declared key proves the grain of a physical join."""
    edges = []
    if graph is not None:
        for edge in graph.relationships:
            left, right = (graph.datasets[name] for name in (edge.from_dataset, edge.to_dataset))
            many = lineage[dataset_id(left.model, left.name)]
            one = lineage[dataset_id(right.model, right.name)]
            if len(many) != 1 or len(one) != 1:
                continue
            columns = [
                tuple(ident(dataset.expressions[field]) for field in fields)
                for dataset, fields in ((left, edge.from_fields), (right, edge.to_fields))
            ]
            edges.append((many[0], one[0], *columns, edge))

    def sides(node):
        if node.get("type") != "BASE_TABLE" or (table := resolved.get(path_of(node))) is None:
            return None
        if node["column_name_alias"]:
            return None
        columns = frozenset(ident(column["name"]) for column in table.get("columns") or [])
        return table["resource"], ident(node["alias"] or table["name"]), columns

    def joins(node):
        if node["type"] == "JOIN":
            yield node
            yield from joins(node["left"])
            yield from joins(node["right"])

    def equalities(condition):
        if not condition:
            return []
        if condition["type"] == "CONJUNCTION_AND":
            return [pair for child in condition["children"] for pair in equalities(child)]
        if condition["type"] == "COMPARE_EQUAL":
            parts = [condition[key].get("column_names") for key in ("left", "right")]
            if all(parts):
                return [frozenset(tuple(map(ident, part)) for part in parts)]
        return []

    def matching_edge(join, left, right):
        if left is None or right is None:
            return None
        pairs = equalities(join.get("condition"))
        using_columns = set(map(ident, join["using_columns"]))
        for many, one, many_keys, one_keys, edge in edges:
            for first, second in ((left, right), (right, left)):
                if (first[0], second[0]) != (many, one):
                    continue
                if all(
                    frozenset(((first[1], a), (second[1], b))) in pairs
                    or a == b
                    and a in using_columns
                    for a, b in zip(many_keys, one_keys, strict=True)
                ):
                    return edge, second, first
        return None

    def on_side(parts, one, many):
        """A qualified operand names its side; a bare one only when just that side has it."""
        if len(parts) >= 2:
            return ident(parts[-2]) == one[1]
        return len(parts) == 1 and ident(parts[0]) in one[2] - many[2]

    def owned(value):
        """``walk`` within one SELECT: a nested SELECT owns its own aggregates and operands."""
        if isinstance(value, list):
            for item in value:
                yield from owned(item)
        elif isinstance(value, dict) and value.get("type") != "SELECT_NODE":
            yield value
            for child in children(value):
                yield from owned(child)

    def scope(table):
        """``(alias, columns)`` per relation of a nested FROM; ``None`` columns when unknown.

        Columns are the names the relation exposes, after any explicit column alias list.
        """
        if table["type"] == "EMPTY":
            return []
        if table["type"] == "JOIN":
            return scope(table["left"]) + scope(table["right"])
        known = alias = None
        if table["type"] == "BASE_TABLE":
            alias = path_of(table)[-1]
            if found := resolved.get(path_of(table)):
                names = [ident(column["name"]) for column in found.get("columns") or []]
                known = set(_aliased_columns(names, table["column_name_alias"])) or None
        return [(ident(table.get("alias") or "") or ident(alias or ""), known)]

    def outer_bound(parts, scopes):
        """Whether the nearest SQL scope supplying this operand is the joined SELECT.

        As in DuckDB, a nested relation binds an operand only when it supplies that column
        (under the qualifying alias, if any); unknown columns bind it (no warning).
        """
        column = ident(parts[-1]) if parts else ""
        for relations in reversed(scopes):
            for alias, columns in relations:
                if len(parts) >= 2 and ident(parts[-2]) != alias:
                    continue
                if columns is None or column in columns:
                    return False
        return True

    def correlated(value, scopes=()):
        """``owned`` plus nested SELECTs, which may read the outer join per row.

        Yields ``(node, scopes)``: the nested FROM scopes between it and the joined SELECT.
        """
        if isinstance(value, list):
            for item in value:
                yield from correlated(item, scopes)
        elif isinstance(value, dict):
            if value.get("type") == "SELECT_NODE":
                scopes = (*scopes, scope(value["from_table"]))
                value = {k: v for k, v in value.items() if k not in {"cte_map", "from_table"}}
            else:
                yield value, scopes
            for child in children(value):
                yield from correlated(child, scopes)

    def feeds(aggregates, one, many):
        return any(
            value.get("type") == "COLUMN_REF"
            and on_side((parts := value.get("column_names") or []), one, many)
            and outer_bound(parts, scopes)
            for aggregate, outer in aggregates
            for value, scopes in correlated(aggregate, outer)
        )

    result = []
    for node in walk(tree):
        if node.get("type") != "SELECT_NODE":
            continue
        fed = [
            (expr, scopes)
            for key, value in node.items()
            if key not in {"cte_map", "from_table"}
            for expr, scopes in correlated(value)
            if ident(expr.get("function_name") or "") in AGGREGATES
        ]
        aggregates = [
            expr
            for key, value in node.items()
            if key not in {"cte_map", "from_table"}
            for expr in owned(value)
            if ident(expr.get("function_name") or "") in AGGREGATES
        ]
        for join in joins(node["from_table"]):
            left, right = (sides(join[key]) for key in ("left", "right"))
            matched = matching_edge(join, left, right)
            tables = sorted(
                {
                    table_ref(resolved[path])["name"]
                    for path in physical_paths(join)
                    if path in resolved
                }
            )
            if not tables:
                continue
            codes = []
            relationship = None
            if matched is None:
                if left is not None and right is not None:
                    codes.append("undeclared_join")
                if aggregates:
                    codes.append("grain_unknown")
            else:
                edge, one, many = matched
                if (
                    edge.cardinality == "many_to_one"
                    and feeds(fed, one, many)
                    and join["join_type"] not in {"SEMI", "ANTI"}
                ):
                    codes.append("fanout")
                    relationship = edge.name
            for code in codes:
                warning = {"code": code, "tables": tables, "relationship": relationship}
                if warning not in result:
                    result.append(warning)
    return result


def _current_date(node: dict) -> bool:
    parts = node.get("column_names") or []
    return node.get("type") == "COLUMN_REF" and list(map(ident, parts)) == ["current_date"]


def _columns(group):
    return [column for _, names in group for column in names]


def _aliased_columns(columns, aliases):
    return list(map(ident, aliases)) + columns[len(aliases) :]


def _check_date_scope(node, resolved, ctes, outer):
    def expressions(value, visible):
        if isinstance(value, list):
            for item in value:
                expressions(item, visible)
        elif isinstance(value, dict):
            if _current_date(value) and "current_date" in visible:
                raise QueryResultError(
                    "sql_current_date_ambiguous", "CURRENT_DATE conflicts with a column in scope"
                )
            if value.get("class") == "SUBQUERY":
                _check_date_scope(value["subquery"]["node"], resolved, ctes, visible)
                expressions(value["child"], visible)
            else:
                for child in children(value):
                    expressions(child, visible)

    def relations(table, visible):
        kind = table["type"]
        if kind == "JOIN":
            left = relations(table["left"], visible)
            right = relations(table["right"], visible + _columns(left))
            combined = left + right
            expressions(table["condition"], visible + _columns(combined))
            return combined
        if kind == "EMPTY":
            return []
        if kind == "BASE_TABLE":
            path = path_of(table)
            if len(path) == 1:
                columns = ctes[path[0]]
            else:
                columns = [ident(col["name"]) for col in resolved[path]["columns"]]
            name = table["alias"] or path[-1]
        else:  # SUBQUERY relation
            columns = _check_date_scope(table["subquery"]["node"], resolved, ctes, visible)
            name = table["alias"]
        return [(ident(name), _aliased_columns(columns, table["column_name_alias"]))]

    ctes = ctes.copy()
    for entry in node["cte_map"]["map"]:
        body = entry["value"]
        columns = _check_date_scope(body["query_node"], resolved, ctes, outer)
        ctes[ident(entry["key"])] = _aliased_columns(columns, body["aliases"])
    if node["type"] == "SET_OPERATION_NODE":
        left = _check_date_scope(node["left"], resolved, ctes, outer)
        right = _check_date_scope(node["right"], resolved, ctes, outer)
        columns = left + right if node["setop_type"] == "UNION_BY_NAME" else left
        expressions(node["modifiers"], outer + columns)
        return columns
    tables = relations(node["from_table"], outer)
    visible = outer + _columns(tables)
    for key, value in node.items():
        if key not in {"cte_map", "from_table"}:
            expressions(value, visible)
    columns = []
    for projection in node["select_list"]:
        if projection["alias"]:
            columns.append(ident(projection["alias"]))
        elif projection["type"] == "COLUMN_REF":
            columns.append(ident(projection["column_names"][-1]))
        elif projection["type"] == "STAR":
            relation = ident(projection["relation_name"])
            included = _columns(
                [(name, cols) for name, cols in tables if not relation or name == relation]
            )
            excluded = set(map(ident, projection["exclude_list"]))
            renames = {
                ident(e["key"]["column"]): ident(e["value"]) for e in projection["rename_list"]
            }
            columns.extend(renames.get(col, col) for col in included if col not in excluded)
        else:
            columns.append("")  # non-reference expressions have no bare default identifier
    return columns
