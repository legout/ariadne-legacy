"""Operator-local catalog evidence capture (spec 0040, approved catalog evidence amendment).

From ONE explicit, already-authorized native refresh, build the canonical Table and
Overview projections, show their exact bytes to the terminal operator, and only after a
separate yes register, retain and bind them in the active operator-originated draft.
Nothing here grants a source, SQL scope or publication; a decline registers nothing but
cannot undo the authorized refresh read.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from ariadne import authoring_sources, draft, profile_pair, proposals
from ariadne.sources import parse_resource

MANIFEST_REL = "knowledge/.lumio-authoring.yaml"
BASENAME = "catalog-evidence.json"
MEDIA_TYPE = "application/json"
_TYPES = frozenset(
    "BOOLEAN TINYINT SMALLINT INTEGER BIGINT HUGEINT UTINYINT USMALLINT UINTEGER UBIGINT "
    "UHUGEINT FLOAT DOUBLE VARCHAR BLOB DATE TIME TIMESTAMP INTERVAL UUID".split()
)


def encode(document: dict) -> bytes:
    """The v1 encoding: compact UTF-8 JSON, sorted keys, no trailing newline."""
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def table_projection(resource: str, columns: list[dict], binding: str) -> dict:
    nullable = {True: True, False: False}
    return {
        "asset": parse_resource(resource)[1],
        "columns": [
            [
                column["column"],
                column["type"] if column["type"] in _TYPES else None,
                nullable.get(column["nullable"]),
            ]
            for column in columns
        ],
        "kind": "table",
        "source_binding": binding,
        "v": 1,
    }


def overview_projection(resource: str, members: list[str], binding: str) -> dict:
    return {
        "asset": parse_resource(resource)[1],
        "kind": "collection",
        "members": [parse_resource(member)[1] for member in sorted(set(members))],
        "source_binding": binding,
        "v": 1,
    }


def _citations(project: Path, revision: str, resources: list[str]) -> dict[str, tuple]:
    """resource -> (entity id, source id) from the refreshed candidate pages."""
    from lumio_wiki.source_registry import SourceRegistryError, _validate_source_id

    from ariadne.authoring import _native_resource_pages

    pages, _paths = _native_resource_pages(project, revision)
    found = {}
    for resource in resources:
        meta = pages[resource]["meta"]
        native = meta["ariadne_profile"]["native"]
        ids = {
            entry.get("id")
            for entry in native.get("sources") or []
            if isinstance(entry, dict) and entry.get("resource") == resource
        }
        if len(ids) != 1:
            raise ValueError(
                f"{resource}: no single catalog citation on its page — resolve the citation "
                "by hand; nothing was registered"
            )
        (source_id,) = ids
        if not isinstance(source_id, str):
            raise ValueError(f"{resource}: its catalog citation carries no ID; nothing registered")
        try:
            _validate_source_id(source_id)
        except SourceRegistryError:
            # shortcut: no automatic cat-<hash> rename; a human resolves the citation identity
            raise ValueError(
                f"{resource}: its catalog citation ID is not a registry label — a reviewed "
                "citation resolution is required; nothing was registered"
            ) from None
        if not any(entry.get("id") == source_id for entry in meta.get("sources") or []):
            raise ValueError(f"{resource}: Lumio sources[] and native profile disagree")
        found[resource] = (meta["id"], source_id)
    return found


def _refuse_collisions(registry, plan: list[dict], manifest) -> None:
    """An existing lineage that is not catalog evidence (e.g. a whole-database original)
    or a retired source needs explicit human resolution, never an appended version."""
    for item in plan:
        source_id = item["source_id"]
        if manifest.sources.get(source_id) == "retired":
            raise ValueError(f"{source_id}: retired source — resolve by hand; nothing written")
        try:
            versions = registry.get(source_id).versions
        except Exception:  # noqa: BLE001 — unknown id: a new lineage
            continue
        if any(v.filename != BASENAME or v.content_type != MEDIA_TYPE for v in versions):
            raise ValueError(
                f"{source_id}: the citation ID already holds a different lineage — a human "
                "must review and resolve the identity (possibly a new Source ID); "
                "nothing was registered"
            )


def capture(project: str | Path, assets: list[dict], stdin: Any, display: Any) -> dict:
    """``ariadne draft refresh-schema --retain-catalog`` (terminal operator only)."""
    from lumio_wiki.artifact_store import retain_artifact
    from lumio_wiki.private_profile import load_private_profile, resolve_private_profile
    from lumio_wiki.source_references import (
        SourceReferenceManifest,
        parse_source_reference_manifest,
        serialize_source_reference_manifest,
    )

    from ariadne import approve
    from ariadne.authoring import refresh_schema

    project = Path(project).resolve()
    view = draft.status(project)
    if view is None:
        raise ValueError("there is no active draft; open one with 'draft edit --operator'")
    pin = (view["generation"], view["candidate_revision"])
    draft.require_operator_origin(project, pin)
    target = profile_pair.inspect_target(project)
    if not target["confirmed"] or target["mode"] != "operator-only":
        raise ValueError(
            "no confirmed retention target — run 'ariadne target configure'; nothing was read"
        )
    proposal = draft.proposal_of(project, pin)
    resolved, digest = authoring_sources.candidate_sources(project, pin[1])
    approval = authoring_sources.approval_state(project, resolved, digest)
    if not approval.get("approved"):
        raise ValueError("the draft's sources lack a current Source Approval; nothing was read")
    esc = approve.esc
    display.write(
        f"Draft generation {pin[0]}, candidate {pin[1]}\n"
        f"Effective Source Approval: {approval['approval_digest']}\n"
        f"Retention target: {esc(target['profile']['namespace'])} "
        f"({target['profile']['retention']}) at {esc(target['lumio_profile'])}\n"
        + "".join(f"Asset: {esc(json.dumps(asset, sort_keys=True))}\n" for asset in assets)
    )
    if not approve.ask(stdin, display, "Read these approved assets to refresh their schema?"):
        raise ValueError("refused at the prompt — nothing was read")
    refreshed = refresh_schema(project, proposal, pin[1], assets, pin=pin)
    pin = (pin[0], refreshed["revision"])
    evidence = refreshed["evidence"]
    by_name = {entry["name"]: entry for entry in resolved or []}
    bindings = approval.get("storage_bindings") or {}

    def source_binding(resource: str) -> str:
        entry = by_name[parse_resource(resource)[1][0]]
        own = authoring_sources.storage_bindings_from_identity([entry])
        assert all(bindings.get(key) == value for key, value in own.items())
        return authoring_sources.approval_digest(authoring_sources.resolved_digest([entry]), own)

    documents = {
        resource: table_projection(resource, columns, source_binding(resource))
        for resource, columns in evidence["tables"].items()
    } | {
        resource: overview_projection(resource, members, source_binding(resource))
        for resource, members in evidence["collections"].items()
    }
    citations = _citations(project, pin[1], sorted(documents))
    plan = []
    for resource in sorted(documents):
        raw = encode(documents[resource])
        entity, source_id = citations[resource]
        plan.append(
            {
                "resource": resource,
                "entity": entity,
                "source_id": source_id,
                "bytes": raw,
                "digest": hashlib.sha256(raw).hexdigest(),
            }
        )
    lumio = Path(target["lumio_profile"])
    kb = Path(target["knowledge_base"])
    sources = resolve_private_profile(
        load_private_profile(lumio, kb_root=kb), kb_root=kb, needs={"registry", "artifacts"}
    )
    registry, store = sources.source_registry, sources.artifact_store
    if registry is None or store is None:
        raise ValueError("the retention target resolves no registry or artifact store")
    blob = proposals._read_blob(project, pin[1], MANIFEST_REL)
    if blob is None:
        raise ValueError("the draft carries no Source Reference Manifest")
    manifest = parse_source_reference_manifest(blob)
    _refuse_collisions(registry, plan, manifest)
    display.write("Catalog evidence to retain (exact bytes, no line terminator):\n")
    for item in plan:
        display.write(
            f"  {esc(item['entity'])} / {esc(item['source_id'])} / {esc(item['resource'])}\n"
            f"    decoded: {esc(json.dumps(parse_resource(item['resource'])[1]))}\n"
            f"    sha256 {item['digest']}\n    {esc(item['bytes'].decode('utf-8'))}\n"
        )
    if not approve.ask(stdin, display, "Retain exactly these originals for these citations?"):
        raise ValueError("retention declined — nothing was registered or bound")

    with profile_pair.target_lock(project):
        if profile_pair.inspect_target(project) != target:
            raise ValueError("the retention target changed during review; nothing registered")
        current = draft.status(project)
        if current is None or (current["generation"], current["candidate_revision"]) != pin:
            raise ValueError("the draft changed during review; nothing was registered")
        again = authoring_sources.approval_state(project, resolved, digest)
        if again.get("approval_digest") != approval["approval_digest"]:
            raise ValueError("the Source Approval changed during review; nothing registered")
        for item in plan:
            registry.register_version(
                item["source_id"], item["bytes"], filename=BASENAME, content_type=MEDIA_TYPE
            )
            retained = retain_artifact(
                store,
                registry,
                source_id=item["source_id"],
                raw_bytes=item["bytes"],
                content_type=MEDIA_TYPE,
                filename=BASENAME,
            )
            assert retained == item["digest"]
        bound = {key: dict(value) for key, value in manifest.bindings.items()}
        for item in plan:
            bound.setdefault(item["entity"], {})[item["source_id"]] = item["digest"]
        staged = SourceReferenceManifest(
            version=manifest.version,
            namespace=manifest.namespace,
            sources={**manifest.sources, **{item["source_id"]: "active" for item in plan}},
            bindings=bound,
        )
        text = serialize_source_reference_manifest(staged).decode("utf-8")
        written = draft.edit_artifact(project, pin, MANIFEST_REL, text)
    return {
        "retained": [
            {key: item[key] for key in ("entity", "source_id", "resource", "digest")}
            for item in plan
        ],
        "revision": written["revision"],
        "draft": written["draft"],
    }
