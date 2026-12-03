"""Private, best-effort run records (spec 0040 §4.5). Never execution authority."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import stat
import time
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb

from ariadne import adhoc_sql, profile_pair, proposals
from ariadne.query_results import QueryResultError

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    occurred_at TIMESTAMP NOT NULL, operation VARCHAR NOT NULL,
    served_revision VARCHAR, draft_revision VARCHAR, relations VARCHAR[],
    outcome VARCHAR NOT NULL, error_code VARCHAR, warnings VARCHAR[],
    row_count UBIGINT, duration_ms UBIGINT,
    normalized_sql VARCHAR, question_length UBIGINT, question_sha256 VARCHAR
)
"""
_REVISION = re.compile(r"[0-9a-f]{40,64}\Z")
_PARAM = re.compile(r"\$[1-9][0-9]*\b")


def _normalize(tree, resolved) -> str | None:
    """DuckDB's deparser sees sanitized AST only. Unproved tokens drop the whole text."""
    aliases: dict[str, str] = {}
    ctes: dict[str, str] = {}
    identifiers = set(adhoc_sql.FUNCTIONS)
    parameter = 0

    def name(raw, mapping, prefix):
        if not raw:
            return raw
        value = mapping.setdefault(adhoc_sql.ident(raw), f"{prefix}{len(mapping) + 1}")
        identifiers.add(value)
        return value

    def visit(value):
        nonlocal parameter
        if isinstance(value, list):
            return [visit(item) for item in value]
        if not isinstance(value, dict):
            return value
        alias = name(value.get("alias"), aliases, "a")
        if value.get("type") == "VALUE_CONSTANT":
            parameter += 1
            return {
                "type": "VALUE_PARAMETER",
                "class": "PARAMETER",
                "identifier": str(parameter),
                "alias": alias,
            }
        out = {}
        if "cte_map" in value:
            out["cte_map"] = {
                "map": [
                    {"key": name(entry["key"], ctes, "c"), "value": visit(entry["value"])}
                    for entry in value["cte_map"]["map"]
                ]
            }
        out.update((k, visit(v)) for k, v in value.items() if k != "cte_map")
        if "alias" in value:
            out["alias"] = alias
        for field in ("column_names", "aliases", "column_name_alias", "using_columns"):
            if field in value:
                out[field] = [name(item, aliases, "a") for item in value[field]]
        if value.get("type") == "BASE_TABLE":
            path = adhoc_sql.path_of(value)
            if len(path) == 1:
                parts = (name(path[0], ctes, "c"),)
            else:
                parts = adhoc_sql.table_path(resolved[path])
                if any(not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", part) for part in parts):
                    raise ValueError("unproved identifier in normalization")
                identifiers.update(map(adhoc_sql.ident, parts))
            out.update(
                qualified_name={"path": list(parts)},
                table_name=parts[-1],
                schema_name=parts[-2] if len(parts) >= 2 else "",
                catalog_name=parts[-3] if len(parts) == 3 else "",
            )
        return out

    try:
        sanitized = {"error": False, "statements": [visit(tree)]}
        with duckdb.connect(config={"enable_external_access": "false", "threads": 1}) as con:
            normalized = con.execute(
                "SELECT json_deserialize_sql(?)", [json.dumps(sanitized)]
            ).fetchall()[0][0]
        normalized = _PARAM.sub("?", normalized)
        tokens = duckdb.tokenize(normalized)
        data = normalized.encode()
        for index, (start, kind) in enumerate(tokens):
            end = tokens[index + 1][0] if index + 1 < len(tokens) else len(data)
            if kind == duckdb.token_type.identifier:
                token = data[start:end].decode().strip().strip('"')
                if adhoc_sql.ident(token) not in identifiers:
                    return None
            elif kind in (
                duckdb.token_type.string_const,
                duckdb.token_type.numeric_const,
                duckdb.token_type.comment,
            ):
                return None
        return normalized
    except (ValueError, KeyError, TypeError, RecursionError, duckdb.Error):
        return None


@contextmanager
def _locked(directory: Path):
    fd = os.open(directory / "append.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        end = time.monotonic() + 0.1
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    raise
                time.sleep(0.01)
        yield
    finally:
        os.close(fd)


def _write(project, now, retention_days, row):
    state = project / ".ariadne"
    path = state / "runs.duckdb"
    directory = state / ".runs"
    proposals._refuse_symlinked_component(project, Path(".ariadne/.runs"))
    directory.mkdir(mode=0o700, exist_ok=True)
    if stat.S_IMODE(directory.stat().st_mode) != 0o700:
        raise ValueError("run-log journal directory is not private")
    backed = directory / path.name
    with _locked(directory):
        # DuckDB creates its WAL next to the file. Keep the WAL inside the private directory.
        for file in (path, backed):
            if file.exists() or file.is_symlink():
                mode = file.lstat().st_mode
                if not stat.S_ISREG(mode) or stat.S_IMODE(mode) != 0o600:
                    raise ValueError("run log is not a private regular file")
        if path.exists() and (not backed.exists() or not path.samefile(backed)):
            raise ValueError("run log does not match its journal location")
        with duckdb.connect(str(backed), config={"threads": 1}) as con:
            backed.chmod(0o600)
            con.execute(SCHEMA)
            con.begin()
            latest = con.execute("SELECT MAX(occurred_at) FROM runs").fetchall()[0][0]
            if latest is None or latest.date() < now.date():
                con.execute(
                    "DELETE FROM runs WHERE occurred_at < ?", [now - timedelta(days=retention_days)]
                )
            con.execute("INSERT INTO runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", row)
            con.commit()
            con.execute("CHECKPOINT")
        if not path.exists():
            # Expose only the checkpointed 0600 database, not DuckDB's ephemeral sidecars.
            os.link(backed, path)


def _revision(value):
    return value if isinstance(value, str) and _REVISION.fullmatch(value) else None


class Run:
    def __init__(self):
        self.result = None
        self.served_revision = None
        self.draft_revision = None
        self.relations = []
        self.tree = None
        self.resolved = None

    def finish(self, result, *, catalog=None, served_revision=None):
        self.result = result
        if served_revision is not None:
            self.served_revision = served_revision
        if catalog is not None:
            with suppress(ValueError, duckdb.Error):
                _, tree = adhoc_sql.parse(result["sql"])
                resolved = adhoc_sql.resolve_paths(adhoc_sql.physical_paths(tree), catalog)
                self.relations = sorted(
                    {
                        adhoc_sql.table_ref(resolved[path])["name"]
                        for path in adhoc_sql.reachable_paths(tree)
                    }
                )
                # Unlike checked caller SQL, governed SQL can use arbitrary compiler functions.
        return result

    def write(self, project, operation, question, start, error):
        from ariadne import admission, draft

        try:
            if not (project / profile_pair.RECORD_REL).exists():
                return True  # legacy admission without the private settings pair
            settings = profile_pair.load(project)["run_log"]
            if not settings["enabled"]:
                return True
            served, candidate = self.served_revision, self.draft_revision
            result = self.result or {}
            with suppress(ValueError, OSError):
                if served is None:
                    served = result.get("served_revision") or (
                        admission.load_current(project) or {}
                    ).get("commit")
                if candidate is None:
                    candidate = result.get("draft_revision") or (
                        draft.status_readonly(project) or {}
                    ).get("candidate_revision")
            text = (
                _normalize(self.tree, self.resolved)
                if error is None and self.tree is not None
                else None
            )
            code = error.code if isinstance(error, QueryResultError) else None
            now = datetime.now(UTC).replace(tzinfo=None)
            _write(
                project,
                now,
                settings["retention_days"],
                [
                    now,
                    operation,
                    _revision(served),
                    _revision(candidate),
                    self.relations,
                    code or ("error" if error is not None else "ok"),
                    "operation_error" if error is not None and code is None else None,
                    sorted(
                        {
                            warning["code"]
                            for warning in result.get("warnings", [])
                            if isinstance(warning, dict) and "code" in warning
                        }
                    ),
                    len(result.get("rows") or []),
                    int((time.monotonic() - start) * 1000),
                    text,
                    len(question) if question is not None else None,
                    hashlib.sha256(question.encode()).hexdigest() if question is not None else None,
                ],
            )
            return True
        except Exception:
            return False


@contextmanager
def capture(project, operation, *, question=None):
    run = Run()
    start = time.monotonic()
    try:
        yield run
    except Exception as exc:
        if not run.write(Path(project).resolve(), operation, question, start, exc):
            exc.__dict__["run_log_unavailable"] = True
        raise
    else:
        if not run.write(Path(project).resolve(), operation, question, start, None):
            if run.result is not None:
                run.result["run_log"] = "unavailable"
