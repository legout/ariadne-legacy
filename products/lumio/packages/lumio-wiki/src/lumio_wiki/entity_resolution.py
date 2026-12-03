"""Read-only Entity resolution and the separate operator preparation seam."""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import os
from collections.abc import Callable
from functools import cached_property
from pathlib import Path
from typing import Any, Literal

import msgspec

from lumio_wiki.composition import load_lancedb_module, require_lancedb
from lumio_wiki.embeddings import Embedder
from lumio_wiki.graph_context import visible_set_identity
from lumio_wiki.knowledge_base import KnowledgeBaseError
from lumio_wiki.location import (
    VERSIONS_DIR_NAME,
    KnowledgeBaseSnapshot,
    PublishedFilesystemLocation,
)
from lumio_wiki.records import (
    EmbeddingModelInfo,
    EntityCandidate,
    EntityCandidateResult,
    EntityEncoding,
    EntityPolicy,
    EntityQueryVector,
    EntityVectorManifest,
)

_ENTITY_ROLES = ("document:encode", "query:encode", "entity-title-alias-summary-v1")


class _LocalEntityEmbedder:
    """The symmetric sentence-transformers adapter, with no provider or download path."""

    def __init__(self, path: Path, model_name: str) -> None:
        self._path, self._model_name = path, model_name

    @cached_property
    def _model(self) -> Any:
        path = self._path
        if not path.is_absolute() or not path.is_dir():
            raise KnowledgeBaseError("Entity encoding requires an immutable local model directory")
        try:
            factory = importlib.import_module("sentence_transformers").SentenceTransformer
            return factory(str(path), local_files_only=True, trust_remote_code=False, token=False)
        except Exception as exc:
            raise KnowledgeBaseError(
                "Local Entity encoder unavailable; install lumio-lancedb[embeddings] "
                "and provision the configured model offline"
            ) from exc

    @property
    def model_info(self) -> EmbeddingModelInfo:
        model = self._model
        width = (
            getattr(model, "get_embedding_dimension", None)
            or model.get_sentence_embedding_dimension
        )
        dimension = width()
        if not isinstance(dimension, int) or dimension <= 0:
            raise KnowledgeBaseError("Local Entity model does not expose a valid embedding width")
        return EmbeddingModelInfo(self._model_name, dimension)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self._model.encode(
            texts, prompt="", normalize_embeddings=True, show_progress_bar=False
        ).tolist()

    def token_count(self, text: str) -> int:
        # Use the same model preprocessing and special tokens as encode, with truncation off.
        features = self._model.preprocess(
            [text], prompt="", processing_kwargs={"text": {"truncation": False, "padding": False}}
        )
        return len(features["input_ids"][0])


def _load_entity_policy(path: Path) -> EntityPolicy:
    return msgspec.json.decode(path.read_bytes(), type=EntityPolicy)


def _configured_entity_embedder() -> _LocalEntityEmbedder | None:
    # The operator binds this provisioned snapshot to its immutable public identity.
    name = os.environ.get("LUMIO_ENTITY_MODEL_NAME", "").strip()
    path = os.environ.get("LUMIO_ENTITY_MODEL_PATH")
    return _LocalEntityEmbedder(Path(path), name) if path and name else None


def _entity_query_settings(
    path: Path | None,
) -> tuple[EntityPolicy | None, _LocalEntityEmbedder | None]:
    policy = _load_entity_policy(path) if path is not None else None
    embedder = _configured_entity_embedder() if policy and policy.allow_query_encoding else None
    return policy, embedder


def _prepare_local_entity_vectors(
    snapshot: KnowledgeBaseSnapshot, *, store: Path, policy_path: Path
) -> EntityVectorManifest:
    policy = _load_entity_policy(policy_path)
    embedder = _configured_entity_embedder()
    if embedder is None:
        raise KnowledgeBaseError(
            "Local Entity preparation needs LUMIO_ENTITY_MODEL_NAME and LUMIO_ENTITY_MODEL_PATH"
        )
    return prepare_entity_vectors(
        snapshot, store=store, encoding=policy.encoding, embedder=embedder
    )


def _entity_guidance(reason: str) -> str:
    if reason in ("corpus_vectors_unavailable", "lexical_projection_unavailable"):
        return "Prepare Entity vectors for the authorized Published Version."
    if reason == "adapter_unavailable":
        return "Install the optional LanceDB adapter, with embeddings for local text encoding."
    if reason in ("invalid_query_vector", "query_encoding_denied"):
        return "Supply a compatible, finite nonzero query-role vector."
    return "Configure a compatible local Entity policy and encoder, or supply a compatible vector."


def _digest(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _binding(snapshot: KnowledgeBaseSnapshot) -> dict[str, str]:
    if not (
        snapshot.published_version
        and snapshot.validation_report.is_valid
        and snapshot.audience_identity
    ):
        raise KnowledgeBaseError(
            "Entity vectors need a valid Published Version and a trusted audience"
        )
    pages = snapshot.pages
    canonical = snapshot.knowledge_base.canonical_pages
    return {
        "namespace": snapshot.namespace,
        "published_version": snapshot.published_version,
        "audience_identity": snapshot.audience_identity,
        "visible_set": visible_set_identity(pages),
        "input_digest": _digest(
            {page.path: hashlib.sha256(canonical[page.path]).hexdigest() for page in pages}
        ),
    }


def _projection_path(
    snapshot: KnowledgeBaseSnapshot, store: str | Path, binding: dict[str, str]
) -> Path:
    root = Path(store).resolve()
    path = root / _digest(binding)
    if path.is_symlink():
        raise KnowledgeBaseError("Entity projection directory must not be a symlink")
    if isinstance(snapshot.location, PublishedFilesystemLocation):
        versions = (snapshot.location.path / VERSIONS_DIR_NAME).resolve()
        if root.is_relative_to(versions):
            raise KnowledgeBaseError("Entity store must be outside Published Versions")
    return path


def _unit_vector(values: list[float]) -> list[float]:
    if not values or not all(type(v) in (float, int) and math.isfinite(v) for v in values):
        raise ValueError("expected a finite nonzero Entity vector")
    scale = max(map(abs, values))
    if not scale:
        raise ValueError("expected a finite nonzero Entity vector")
    scaled = [v / scale for v in values]
    norm = math.hypot(*scaled)
    return [v / norm for v in scaled]


def _encoding_mismatch(expected: EntityEncoding, actual: EntityEncoding, width: int) -> str | None:
    if expected.model.name != actual.model.name:
        return "model_mismatch"
    if expected.model.dimension != actual.model.dimension or width != expected.model.dimension:
        return "dimension_mismatch"
    if (expected.document_role, expected.query_role) != (actual.document_role, actual.query_role):
        return "role_mismatch"
    if expected.preprocessing != actual.preprocessing:
        return "preprocessing_mismatch"
    return None


def prepare_entity_vectors(
    snapshot: KnowledgeBaseSnapshot,
    *,
    store: str | Path,
    encoding: EntityEncoding,
    embedder: Embedder,
) -> EntityVectorManifest:
    """Prepare Entity vectors for the exact authorized view; never a Reader operation."""
    binding = _binding(snapshot)
    path = _projection_path(snapshot, store, binding)
    if (encoding.document_role, encoding.query_role, encoding.preprocessing) != _ENTITY_ROLES:
        raise ValueError("unsupported Entity encoder roles or preprocessing")
    if encoding.model != embedder.model_info:
        raise ValueError(
            "Entity document encoder does not match the configured model and dimension"
        )
    return require_lancedb()._prepare_entity_projection(snapshot, path, binding, encoding, embedder)


def entity_candidates(
    snapshot: KnowledgeBaseSnapshot,
    text: str | None = None,
    *,
    store: str | Path | None = None,
    mode: Literal["lexical", "semantic"] = "lexical",
    policy: EntityPolicy | None = None,
    embedder: Embedder | None = None,
    query_vector: EntityQueryVector | None = None,
    critical: bool = True,
    limit: int = 5,
) -> EntityCandidateResult:
    """Resolve one mention, with operator-controlled optional candidate search."""
    return _entity_candidates(
        snapshot,
        text,
        store=store,
        mode=mode,
        policy=policy,
        embedder=embedder,
        query_vector=query_vector,
        critical=critical,
        limit=limit,
    )


def _entity_candidates(
    snapshot: KnowledgeBaseSnapshot,
    text: str | None,
    *,
    store: str | Path | None,
    mode: Literal["lexical", "semantic"],
    policy: EntityPolicy | None,
    embedder: Embedder | None,
    query_vector: EntityQueryVector | None,
    critical: bool,
    limit: int = 5,
    before_encode: Callable[[str], str | None] | None = None,
) -> EntityCandidateResult:
    if text is not None and not isinstance(text, str):
        raise ValueError("Entity text must be a string")
    text = (text or "").strip()
    if not (text or query_vector) or (query_vector is not None and mode != "semantic"):
        raise ValueError("supply nonblank Entity text or, in semantic mode, a query vector")
    if (
        mode not in ("lexical", "semantic")
        or type(limit) is not int
        or limit <= 0
        or type(critical) is not bool
    ):
        raise ValueError("invalid Entity candidate mode, limit or criticality")
    if mode == "lexical":
        policy = None
    encoding = policy.encoding if policy is not None else None
    result = EntityCandidateResult(
        published_version=snapshot.published_version or "",
        visible_set=visible_set_identity(snapshot.pages),
        outcome="needs_clarification" if critical else "unresolved_incidental",
        reason="no_candidates",
        fallback=None if critical else "basic",
        encoding=encoding,
        score_threshold=policy.score_threshold if policy is not None else None,
        min_margin=policy.min_margin if policy is not None else None,
    )

    def unavailable(reason: str) -> EntityCandidateResult:
        return msgspec.structs.replace(
            result, outcome="capability_unavailable", reason=reason, fallback=None
        )

    if text:
        exact = snapshot.knowledge_base.resolve_entity(text)
        if exact.entity is not None:
            return msgspec.structs.replace(
                result,
                outcome="seeded_exact",
                reason=exact.matched_by,
                fallback=None,
                seeded_entity_id=exact.entity.id,
                candidates=[EntityCandidate(exact.entity, exact.matched_by)],
            )
        if exact.candidates:
            return msgspec.structs.replace(
                result,
                reason="exact_ambiguity",
                candidates=[
                    EntityCandidate(entity, exact.matched_by)
                    for entity in sorted(exact.candidates, key=lambda e: e.id)
                ],
            )

    missing = (
        "lexical_projection_unavailable" if mode == "lexical" else "corpus_vectors_unavailable"
    )
    adapter = load_lancedb_module() if store is not None else None
    projection = None
    if adapter is not None and store is not None:
        try:
            binding = _binding(snapshot)
            path = _projection_path(snapshot, store, binding)
        except (KnowledgeBaseError, KeyError, OSError):
            pass
        else:
            projection = adapter._open_entity_projection(snapshot, path, binding)
    lexical = projection.lexical(text, limit) if projection is not None and text else None
    if lexical:
        result.candidates.extend(lexical)
    if mode == "semantic" and policy is None:
        return unavailable("semantic_disabled")
    if store is not None and adapter is None:
        return unavailable("adapter_unavailable")
    if projection is None:
        return unavailable(missing)
    if mode == "lexical":
        if lexical is None:
            return unavailable(missing)
        reason = "lexical_only" if lexical else "no_candidates"
        return msgspec.structs.replace(result, reason=reason)

    assert policy is not None and encoding is not None
    corpus = projection.manifest.encoding
    supplied = query_vector is not None
    # Compare identities stage by stage, so model and width take precedence over roles.
    mismatch = _encoding_mismatch(encoding, corpus, corpus.model.dimension)
    if query_vector is not None:
        result = msgspec.structs.replace(result, query_source="supplied")
        query_mismatch = _encoding_mismatch(
            encoding, query_vector.encoding, len(query_vector.values)
        )
        mismatch = next(
            (
                r
                for r in (
                    "model_mismatch",
                    "dimension_mismatch",
                    "role_mismatch",
                    "preprocessing_mismatch",
                )
                if r in (mismatch, query_mismatch)
            ),
            None,
        )
    if mismatch:
        return unavailable(mismatch)
    if query_vector is not None:
        values = query_vector.values
    else:
        if not policy.allow_query_encoding:
            return unavailable("query_encoding_denied")
        if embedder is None:
            return unavailable("adapter_unavailable")
        try:
            model = embedder.model_info
        except Exception:
            return unavailable("adapter_unavailable")
        if model.name != encoding.model.name:
            return unavailable("model_mismatch")
        if model.dimension != encoding.model.dimension:
            return unavailable("dimension_mismatch")
        if before_encode is not None and (reason := before_encode(text)) is not None:
            return unavailable(reason)
        result = msgspec.structs.replace(result, query_source="product")
        try:
            batch = embedder.embed([text])
            if len(batch) != 1:
                return unavailable("query_encoding_failed")
            values = batch[0]
            if len(values) != encoding.model.dimension:
                return unavailable("dimension_mismatch")
        except Exception:
            return unavailable("query_encoding_failed")
    try:
        unit = _unit_vector(values)
    except (ValueError, TypeError, OverflowError):
        return unavailable("invalid_query_vector" if supplied else "query_encoding_failed")

    ranked = projection.semantic(unit)
    if ranked is None:
        return unavailable("corpus_vectors_unavailable")
    if not ranked:
        return result
    result.candidates.extend(ranked[:limit])
    top = ranked[0].score
    runner = ranked[1].score if len(ranked) > 1 else None
    margin = top - runner if runner is not None else None
    result = msgspec.structs.replace(result, top_score=top, runner_up_score=runner, margin=margin)
    if top <= policy.score_threshold:
        return msgspec.structs.replace(result, reason="score_not_above_threshold")
    if margin is None:
        return msgspec.structs.replace(result, reason="no_runner_up")
    if margin <= policy.min_margin:
        return msgspec.structs.replace(result, reason="margin_not_above_threshold")
    return msgspec.structs.replace(
        result,
        outcome="seeded_semantic",
        reason="score_and_margin",
        fallback=None,
        seeded_entity_id=ranked[0].entity.id,
    )
