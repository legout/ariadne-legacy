"""OKF exchange profiles: the public Knowledge Base import/export boundary.

Lumio OKF Exchange Profile 1 maps Lumio's canonical Compiled Page model onto the
Google Open Knowledge Format (OKF) v0.1 exchange unit, pinned to a single
upstream commit. Profile 2 adds a separately pinned OKF v0.2 boundary that
adopts standard structured Sources and derived status while preserving the same
canonical trust model. Both are optional, best-effort interchange profiles:
they never claim unqualified OKF compliance and never redefine Lumio's canonical
domain model. The Markdown body is preserved unchanged in the canonical source;
export may append ordinary links for typed Relationships so OKF-only consumers
can see the edge. OKF ``resource`` and legacy ``timestamp`` are omitted rather
than invented, and Lumio-owned semantics travel in a versioned ``lumio``
extension., and ``project/research/okf-comparison.md``.

Authorization boundary: the export serializers receive an **already-authorized**
page sequence from the Core SDK authorization layer (for the public MVP scope,
:meth:`KnowledgeBase.public_pages`) and cannot widen it — excluded pages are
never supplied to or inspectable by the serializers. They are pure (no
filesystem I/O) and deterministic: identical authorized pages always produce
byte-identical output.
"""

from __future__ import annotations

import functools
import hashlib
import posixpath
import re
from collections.abc import Mapping, Sequence
from datetime import date as _date_cls
from datetime import datetime as _datetime_cls
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urlsplit

import msgspec

from lumio_wiki.knowledge_base import (
    ACTIVITY_LOG_BASENAME,
    HOT_INDEX_BASENAME,
    NAV_INDEX_ARTIFACT,
    NAV_INDEX_BASENAME,
    NAV_INDEX_VERSION,
    RESERVED_ARTIFACT_MARKERS,
    RESERVED_ARTIFACT_VERSIONS,
    FrontmatterError,
    _as_sources,
    _as_string_list,
    _dir_index_body,
    _index_structure,
    _markdown_link_destination,
    _page_dir,
    _parse_frontmatter,
    _root_index_body,
)
from lumio_wiki.records import Relationship, Source

if TYPE_CHECKING:
    from lumio_wiki.records import CompiledPage

# Profile 1 identification, pinned to OKF v0.1 at upstream commit
# ee67a5ca27044ebe7c38385f5b6cffc2305a9c1a (2026-06-12). Profile 1 behavior never
# changes merely because upstream ``main`` moves; an incompatible upstream change
# requires a deliberate new Lumio profile.
OKF_PROFILE_NAME = "Lumio OKF Exchange Profile 1"
OKF_PROFILE_VERSION = 1
OKF_VERSION = "v0.1"
OKF_V0_1_PIN = "ee67a5ca27044ebe7c38385f5b6cffc2305a9c1a"

# Profile 2 identification, pinned to OKF v0.2 at upstream commit
# 3fcbb9f828c2f23d109c855ee403c3a4c81f3a96 (2026-07-24). Profile 2 adopts the
# standard provenance/status surface while preserving Lumio's canonical trust
# model and leaving Profile 1 unchanged.
OKF_PROFILE2_NAME = "Lumio OKF Exchange Profile 2"
OKF_PROFILE2_VERSION = 2
OKF_V0_2_VERSION = "v0.2"
OKF_V0_2_BUNDLE_VERSION = "0.2"
OKF_V0_2_PIN = "3fcbb9f828c2f23d109c855ee403c3a4c81f3a96"

# Profile 3 identification, pinned to OKF v0.3 at upstream commit
# 527e81aff55992be21507e97004286789126f88c (ADR-0034). Profile 3 replaces the
# bare ``lumio`` extension with the single top-level ``x-lumio-profile`` key.
OKF_PROFILE3_NAME = "Lumio OKF Exchange Profile 3"
OKF_PROFILE3_VERSION = 3
OKF_V0_3_VERSION = "v0.3"
OKF_V0_3_BUNDLE_VERSION = "0.3"
OKF_V0_3_PIN = "527e81aff55992be21507e97004286789126f88c"
OKF_PROFILE3_EXTENSION_KEY = "x-lumio-profile"

# Fixed OKF ``type`` values synthesized at the exchange boundary. They describe
# the exchange document and never expand canonical Compiled Page metadata.
OKF_TYPE_COMPILED_PAGE = "Lumio Compiled Page"
OKF_TYPE_NAVIGATION_INDEX = "Lumio Navigation Index"
OKF_TYPE_ATTESTED_COMPUTATION = "Attested Computation"

# The query values clients use to select an OKF profile on the export endpoint.
# Any other (or omitted) value preserves the current public Markdown export.
OKF_PROFILE1_QUERY = "okf-1"
OKF_PROFILE2_QUERY = "okf-2"
OKF_PROFILE3_QUERY = "okf-3"


class OkfExcludedRelationship(msgspec.Struct, frozen=True):
    """A typed relationship removed from export because its target was filtered.

    Relationships to targets outside the authorized set are dropped so an
    excluded page's title cannot travel through a kept page's structured edges.
    This diagnostic records the source page, the edge type, and a count of
    excluded edges — never the excluded target's title or content.
    """

    source_path: str
    type: str
    count: int


class OkfBrokenBodyLink(msgspec.Struct, frozen=True):
    """A Markdown body link on one source page whose target is absent from the bundle.

    Body links are emitted unchanged; this diagnostic reports links that break
    because their target page was filtered out (or is otherwise absent). It
    records the source page and a count of broken links with a non-leaking
    description — never the excluded target's path or title.
    """

    source_path: str
    count: int
    description: str = "broken Markdown body link to a target absent from the bundle"


class OkfExportDiagnostic(msgspec.Struct, frozen=True):
    """A non-blocking Profile 3 export note: a value kept out of standard OKF fields.

    ``kind`` names the field family (``generated``, ``verified``, ``actor``, ``license``);
    the message never carries page body content.
    """

    path: str
    kind: str
    message: str


class OkfProfile1Export(msgspec.Struct, frozen=True):
    """The logical OKF Exchange Profile 1 directory-tree export.

    ``files`` maps each exported relative path to its deterministic Markdown
    content. The mapping is the logical artifact; any client transport wraps it
    without altering paths or bytes. Compiled Pages keep their relative paths;
    regenerated root and directory Navigation Indexes occupy the reserved
    ``index.md`` paths. ``excluded_relationships`` records structured edges
    removed because their targets were outside the authorized set, and
    ``broken_body_links`` records body Markdown links whose targets are absent
    from the bundle.
    """

    profile: str
    profile_version: int
    okf_version: str
    okf_pin: str
    files: dict[str, str] = msgspec.field(default_factory=dict)
    public_page_count: int = 0
    excluded_relationships: list[OkfExcludedRelationship] = msgspec.field(default_factory=list)
    broken_body_links: list[OkfBrokenBodyLink] = msgspec.field(default_factory=list)


# Profile 2 uses the same logical directory-tree transport shape with different
# profile identification and OKF field mappings.
OkfProfile2Export = OkfProfile1Export


class OkfProfile3Export(OkfProfile1Export, frozen=True):
    """The Profile 3 export: the Profile 1/2 fields plus non-blocking ``diagnostics``."""

    diagnostics: list[OkfExportDiagnostic] = msgspec.field(default_factory=list)


# YAML double-quoted escape sequences for the backslash, quote, and ASCII control
# characters. Every control character must be escaped so a title or tag that
# decodes to one (for example a YAML-encoded ``\b`` or ``\0``) re-serializes to
# valid YAML rather than emitting a raw, unpresentable byte.
_YAML_NAMED_ESCAPES: dict[str, str] = {
    "\\": "\\\\",
    '"': '\\"',
    "\x00": "\\0",
    "\x07": "\\a",
    "\x08": "\\b",
    "\x09": "\\t",
    "\x0a": "\\n",
    "\x0b": "\\v",
    "\x0c": "\\f",
    "\x0d": "\\r",
    "\x1b": "\\e",
}


def _yaml_escape_control(ch: str) -> str:
    """Escape an unnamed control character as a hex YAML escape."""
    code = ord(ch)
    return f"\\x{code:02x}" if code <= 0xFF else f"\\u{code:04x}"


def _yaml_scalar(value: str) -> str:
    """Render a deterministic, always-double-quoted YAML scalar.

    Every value is double-quoted so export output stays stable regardless of
    content (colons, hashes, leading dashes). All control characters (ASCII
    controls, DEL, and C1 controls) are escaped with their YAML escape sequence,
    so a title or tag carrying a control character (e.g. a YAML-decoded ``\\b``
    or ``\\0``) re-serializes to valid YAML instead of an unpresentable raw byte.
    """
    out: list[str] = ['"']
    for ch in str(value):
        named = _YAML_NAMED_ESCAPES.get(ch)
        if named is not None:
            out.append(named)
            continue
        code = ord(ch)
        if code < 0x20 or code == 0x7F or 0x80 <= code <= 0x9F:
            out.append(_yaml_escape_control(ch))
            continue
        out.append(ch)
    out.append('"')
    return "".join(out)


def _lumio_profile_lines(
    indent: str,
    *,
    profile: str = OKF_PROFILE_NAME,
    profile_version: int = OKF_PROFILE_VERSION,
    okf_version: str = OKF_VERSION,
    okf_pin: str = OKF_V0_1_PIN,
) -> list[str]:
    """Return the versioned profile identification lines beneath ``lumio:``."""
    return [
        f"{indent}profile: {_yaml_scalar(profile)}",
        f"{indent}profile_version: {profile_version}",
        f"{indent}okf_version: {_yaml_scalar(okf_version)}",
        f"{indent}okf_pin: {_yaml_scalar(okf_pin)}",
    ]


def _page_relationships(page: CompiledPage, title_by_entity: dict[str, str]) -> list[Relationship]:
    """Project a page's accepted entity-to-entity Claims as title-level edges.

    The OKF exchange format carries typed edges resolved by title; since
    ADR-0021 the canonical source of those edges is accepted Claims.
    Dangling object entities (no live page) are skipped: the export's
    authorization filter reports scope-outs, not validation failures.
    """
    edges: list[Relationship] = []
    seen: set[tuple[str, str]] = set()
    for claim in page.claims:
        if claim.status != "accepted" or claim.object is None:
            continue
        target_title = title_by_entity.get(claim.object)
        if target_title is None:
            continue
        edge = (target_title, claim.predicate)
        if edge in seen:
            continue
        seen.add(edge)
        edges.append(Relationship(target=target_title, type=claim.predicate))
    return edges


def _materialize_relationship_body_links(
    page: CompiledPage,
    relationships: Sequence[Relationship],
    authorized_paths: dict[str, str],
    *,
    casefold_labels: bool = False,
) -> str:
    """Append missing typed-edge links for the authorized OKF bundle.

    The canonical body is never mutated. A link already resolving to the
    relationship target's exported path satisfies the compatibility rule,
    regardless of whether it is written as ``target.md``, ``./target.md``, or
    an encoded equivalent. Multiple typed edges to the same target need only
    one ordinary Markdown link because OKF consumers cannot represent the
    relationship type.
    """
    source_dir = _page_dir(page.path)
    existing_paths = {
        unquote(resolved)
        for raw_target in _iter_markdown_link_targets(page.body, casefold_labels=casefold_labels)
        if (resolved := _resolve_internal_link(raw_target, source_dir)) is not None
        and resolved.lower().endswith(".md")
    }

    missing_targets: list[str] = []
    seen_targets: set[str] = set()
    for relationship in relationships:
        target_path = authorized_paths[relationship.target]
        if target_path in existing_paths or relationship.target in seen_targets:
            continue
        seen_targets.add(relationship.target)
        missing_targets.append(relationship.target)

    if not missing_targets:
        return page.body

    materialized_lines: list[str] = []
    for target in missing_targets:
        safe_target = target.replace("[", "\\[").replace("]", "\\]")
        destination = _markdown_link_destination(
            posixpath.relpath(authorized_paths[target], start=source_dir or ".")
        )
        materialized_lines.append(f"See also [{safe_target}]({destination}).")
    materialized = "\n".join(materialized_lines)
    if not page.body:
        prefix = "\n\n"
    elif page.body.endswith("\n\n"):
        prefix = page.body
    elif page.body.endswith("\n"):
        prefix = page.body + "\n"
    else:
        prefix = page.body + "\n\n"
    return prefix + materialized + "\n"


def _render_compiled_page(
    page: CompiledPage,
    authorized_titles: set[str],
    authorized_paths: dict[str, str],
    page_relationships: list[Relationship],
) -> str:
    """Render one authorized Compiled Page as an OKF Profile 1 document.

    Standard OKF fields carry ``type``, ``title``, ``description`` (from
    summary), and ``tags``. OKF ``resource`` and ``timestamp`` are omitted. The
    Markdown body is preserved unless a surviving typed Relationship lacks a
    corresponding ordinary Markdown link; in that case export-time materialized
    link prose is appended for OKF-only consumers. Typed relationships to
    targets outside the authorized set are dropped (the caller reports them as
    diagnostics).
    """
    lines: list[str] = ["---"]
    lines.append(f"type: {_yaml_scalar(OKF_TYPE_COMPILED_PAGE)}")
    lines.append(f"title: {_yaml_scalar(page.title)}")
    if page.summary is not None:
        lines.append(f"description: {_yaml_scalar(page.summary)}")
    if page.tags:
        lines.append("tags:")
        for tag in page.tags:
            lines.append(f"  - {_yaml_scalar(tag)}")

    lines.append("lumio:")
    lines.extend(_lumio_profile_lines("  "))
    if page.aliases:
        lines.append("  aliases:")
        for alias in page.aliases:
            lines.append(f"    - {_yaml_scalar(alias)}")
    if page.lifecycle:
        lines.append(f"  lifecycle: {_yaml_scalar(page.lifecycle)}")
    if page.visibility:
        lines.append(f"  visibility: {_yaml_scalar(page.visibility)}")
    lines.append(f"  synthetic: {'true' if page.synthetic else 'false'}")
    if page.sources:
        lines.append("  sources:")
        for source in page.sources:
            lines.append(f"    - id: {_yaml_scalar(source.id)}")
            lines.append(f"      title: {_yaml_scalar(source.title)}")
            if source.url is not None:
                lines.append(f"      url: {_yaml_scalar(source.url)}")
    # Keep only edges whose targets survive in the authorized set; edges to
    # excluded targets are dropped and reported as diagnostics by the caller.
    included_relationships = [rel for rel in page_relationships if rel.target in authorized_titles]
    if included_relationships:
        lines.append("  relationships:")
        for rel in included_relationships:
            lines.append(f"    - target: {_yaml_scalar(rel.target)}")
            lines.append(f"      type: {_yaml_scalar(rel.type)}")
    lines.append("---")
    header = "\n".join(lines)
    # Materialization is export-only: the canonical page body remains untouched.
    body = _materialize_relationship_body_links(
        page,
        [rel for rel in included_relationships if rel.type],
        authorized_paths,
    )
    return header + body


def _okf_status_for_lifecycle(lifecycle: str | None) -> str:
    """Map Lumio Lifecycle to OKF v0.2 ``status`` at the exchange boundary."""
    if lifecycle == "approved":
        return "stable"
    if lifecycle == "deprecated":
        return "deprecated"
    return "draft"


def _okf_v2_source_resource(source: Source) -> str:
    """Return the OKF v0.2 ``resource`` value for a canonical Source.

    A URL travels unchanged. An id-only Source becomes a scope descriptor, which
    OKF v0.2 explicitly permits for provenance that is not a directly followable
    artifact.
    """
    return source.url or source.id or source.title


def _render_compiled_page_profile2(
    page: CompiledPage,
    authorized_titles: set[str],
    authorized_paths: dict[str, str],
    page_relationships: list[Relationship],
) -> str:
    """Render one authorized Compiled Page as an OKF Profile 2 document.

    Profile 2 adds standard OKF v0.2 ``sources`` and derived ``status`` while
    retaining the versioned ``lumio`` extension for exact canonical semantics.
    """
    lines: list[str] = ["---"]
    lines.append(f"type: {_yaml_scalar(OKF_TYPE_COMPILED_PAGE)}")
    lines.append(f"title: {_yaml_scalar(page.title)}")
    if page.summary is not None:
        lines.append(f"description: {_yaml_scalar(page.summary)}")
    if page.tags:
        lines.append("tags:")
        for tag in page.tags:
            lines.append(f"  - {_yaml_scalar(tag)}")
    lines.append(f"status: {_yaml_scalar(_okf_status_for_lifecycle(page.lifecycle))}")
    if page.review_after is not None:
        # review_after maps losslessly onto the OKF v0.2
        # standard ``stale_after`` freshness field at the Profile 2 boundary.
        lines.append(f"stale_after: {_yaml_scalar(page.review_after)}")
    if page.sources:
        lines.append("sources:")
        for source in page.sources:
            resource = _okf_v2_source_resource(source)
            if not resource:
                continue
            lines.append(f"  - id: {_yaml_scalar(source.id)}")
            lines.append(f"    title: {_yaml_scalar(source.title)}")
            lines.append(f"    resource: {_yaml_scalar(resource)}")

    lines.append("lumio:")
    lines.extend(
        _lumio_profile_lines(
            "  ",
            profile=OKF_PROFILE2_NAME,
            profile_version=OKF_PROFILE2_VERSION,
            okf_version=OKF_V0_2_VERSION,
            okf_pin=OKF_V0_2_PIN,
        )
    )
    if page.aliases:
        lines.append("  aliases:")
        for alias in page.aliases:
            lines.append(f"    - {_yaml_scalar(alias)}")
    if page.lifecycle:
        lines.append(f"  lifecycle: {_yaml_scalar(page.lifecycle)}")
    if page.visibility:
        lines.append(f"  visibility: {_yaml_scalar(page.visibility)}")
    lines.append(f"  synthetic: {'true' if page.synthetic else 'false'}")
    if page.sources:
        lines.append("  sources:")
        for source in page.sources:
            lines.append(f"    - id: {_yaml_scalar(source.id)}")
            lines.append(f"      title: {_yaml_scalar(source.title)}")
            if source.url is not None:
                lines.append(f"      url: {_yaml_scalar(source.url)}")
    included_relationships = [rel for rel in page_relationships if rel.target in authorized_titles]
    if included_relationships:
        lines.append("  relationships:")
        for rel in included_relationships:
            lines.append(f"    - target: {_yaml_scalar(rel.target)}")
            lines.append(f"      type: {_yaml_scalar(rel.type)}")
    lines.append("---")
    header = "\n".join(lines)
    body = _materialize_relationship_body_links(
        page,
        [rel for rel in included_relationships if rel.type],
        authorized_paths,
    )
    return header + body


def _okf_nav_frontmatter(
    *,
    profile_version: int = OKF_PROFILE_VERSION,
    root: bool = False,
) -> str:
    """Return the OKF Navigation Index frontmatter for a profile.

    Profile 2 declares the spec-standard top-level ``okf_version`` only on the
    bundle-root index. Directory indexes keep the deliberate Lumio marker
    extension without a second version declaration.
    """
    lines: list[str] = ["---"]
    lines.append(f"type: {_yaml_scalar(OKF_TYPE_NAVIGATION_INDEX)}")
    if profile_version == OKF_PROFILE2_VERSION and root:
        lines.append(f"okf_version: {_yaml_scalar(OKF_V0_2_BUNDLE_VERSION)}")
    lines.append("lumio:")
    lines.append(f"  artifact: {_yaml_scalar(NAV_INDEX_ARTIFACT)}")
    lines.append(f"  version: {NAV_INDEX_VERSION}")
    if profile_version == OKF_PROFILE2_VERSION:
        lines.extend(
            _lumio_profile_lines(
                "  ",
                profile=OKF_PROFILE2_NAME,
                profile_version=OKF_PROFILE2_VERSION,
                okf_version=OKF_V0_2_VERSION,
                okf_pin=OKF_V0_2_PIN,
            )
        )
    else:
        lines.extend(_lumio_profile_lines("  "))
    lines.append("---")
    return "\n".join(lines)


def _render_nav_indexes(
    pages: list[CompiledPage],
    *,
    profile_version: int = OKF_PROFILE_VERSION,
) -> dict[str, str]:
    """Regenerate every Navigation Index from the authorized page set only.

    Reuses the shared index-body renderers so OKF indexes are byte-identical to
    native indexes apart from their OKF frontmatter, and so excluded titles and
    summaries can never leak into a regenerated index.
    """
    pages_by_dir, index_dirs = _index_structure(pages)
    files: dict[str, str] = {}
    for dir_path in sorted(index_dirs):
        relative = f"{dir_path}/index.md" if dir_path else NAV_INDEX_BASENAME
        if dir_path == "":
            body = _root_index_body(pages_by_dir)
        else:
            body = _dir_index_body(dir_path, pages_by_dir, index_dirs)
        files[relative] = (
            _okf_nav_frontmatter(
                profile_version=profile_version,
                root=dir_path == "",
            )
            + "\n\n"
            + body
            + "\n"
        )
    return files


# Markdown link forms parsed for broken-link diagnostics: inline
# ``[label](dest)`` / ``[label](<dest>)``, and reference-style
# ``[label][ref]`` / ``[label][]`` / ``[label]`` resolved against
# ``[ref]: dest`` definitions. Images (``![alt](src)``) are excluded. Consumed
# matches are blanked with equal-length runs so later passes keep valid offsets.
_INLINE_LINK_RE = re.compile(r"(?<!\!)\[([^\]]*)\]\(([^)]*)\)")
_REFERENCE_LINK_RE = re.compile(r"(?<!\!)\[([^\]]*)\]\[\s*([^\]]*)\s*\]")
_SHORTCUT_LINK_RE = re.compile(r"(?<!\!)\[([^\]]+)\](?![\(\[])")
_LINK_DEFINITION_RE = re.compile(r"^ {0,3}\[([^\]]+)\]:\s*(?:<([^>]*)>|(\S+))(?:\s+.*)?$")


def _iter_markdown_link_targets(text: str, *, casefold_labels: bool = False):
    """Yield the raw destination of every Markdown link in ``text``.

    Handles inline ``[label](dest)`` and ``[label](<dest>)`` links plus
    reference-style ``[label][ref]`` / ``[label][]`` / ``[label]`` links, the
    latter resolved against ``[ref]: dest`` definitions found on their own
    lines. An optional title after the destination is dropped; angle brackets
    around a destination are stripped. Images are excluded. Reference labels
    are matched exactly (no case-folding) unless ``casefold_labels`` asks for
    CommonMark label matching (case fold, collapsed whitespace; Profile 3).
    """

    def _label(raw: str) -> str:
        return " ".join(raw.split()).casefold() if casefold_labels else raw.strip()

    definitions: dict[str, str] = {}
    scan_lines: list[str] = []
    for line in text.splitlines():
        match = _LINK_DEFINITION_RE.match(line)
        if match:
            label = _label(match.group(1))
            destination = match.group(2) if match.group(2) is not None else (match.group(3) or "")
            # CommonMark: the first definition of a label wins (Profile 3 only).
            if not (casefold_labels and label in definitions):
                definitions[label] = destination.strip()
        else:
            scan_lines.append(line)
    body = "\n".join(scan_lines)

    def _blank(match: re.Match) -> None:
        nonlocal body
        start, end = match.span()
        body = body[:start] + " " * (end - start) + body[end:]

    # Inline links, including angle-bracket destinations.
    for match in list(_INLINE_LINK_RE.finditer(body)):
        inner = match.group(2).strip()
        _blank(match)
        if not inner:
            continue
        destination = inner.split(None, 1)[0]
        if len(destination) >= 2 and destination.startswith("<") and destination.endswith(">"):
            destination = destination[1:-1]
        if destination:
            yield destination

    # Full and collapsed reference links: [label][ref] and [label][].
    for match in list(_REFERENCE_LINK_RE.finditer(body)):
        label, ref = match.group(1), match.group(2)
        _blank(match)
        key = _label(ref or label)
        if key in definitions:
            yield definitions[key]

    # Shortcut reference links: [label] with a matching definition.
    for match in _SHORTCUT_LINK_RE.finditer(body):
        key = _label(match.group(1))
        if key in definitions:
            yield definitions[key]


def _resolve_internal_link(target: str, source_dir: str, *, decode: bool = False) -> str | None:
    """Resolve a Markdown link destination to a normalized posix path, or None.

    Returns the normalized path for internal references; ``None`` for external
    URLs (whose first segment carries a scheme such as ``https:``), ``mailto:``
    links, anchor-only links, or empty destinations. A leading slash marks a
    root-relative reference resolved from the bundle root, not the source page's
    directory.
    """
    # Strip fragment and query before deciding whether the link is internal.
    for sep in ("#", "?"):
        idx = target.find(sep)
        if idx != -1:
            target = target[:idx]
    target = target.strip()
    if not target:
        return None
    if ":" in target.split("/", 1)[0]:
        return None
    if decode:
        # Percent-decode once BEFORE normalising, so ``..%2Fx.md`` is a parent step.
        target = unquote(target).replace("\\", "/")
    # A leading slash is root-relative: resolve from the bundle root, not the
    # source page's directory.
    if target.startswith("/"):
        target = target[1:]
        base_parts: tuple[str, ...] = ()
    else:
        base_parts = PurePosixPath(source_dir).parts
    parts: list[str] = []
    for part in (*base_parts, *PurePosixPath(target).parts):
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
            continue
        parts.append(part)
    return "/".join(parts)


def _bundle_paths(pages: list[CompiledPage]) -> set[str]:
    """Return every ``.md`` path that will exist in the exported bundle.

    Combines the authorized page paths with the regenerated Navigation Index
    paths, so a body link to a generated index is not misreported as broken.
    Derived solely from the authorized page set.
    """
    page_paths = {page.path for page in pages}
    _, index_dirs = _index_structure(pages)
    index_paths = {
        (f"{dir_path}/index.md" if dir_path else NAV_INDEX_BASENAME) for dir_path in index_dirs
    }
    return page_paths | index_paths


class ExportVisibilityScope(StrEnum):
    """The authorized visibility scope for an OKF profile export.

    The scope selects exactly which Compiled Page visibility classes the
    serializer receives. It is decided by the Core SDK authorization layer
    (clamped to the caller's privilege), never by the serializer, so a caller
    cannot widen its authorized scope by changing export parameters. Raw
    Knowledge Sources live under the ingest path and are never Compiled Pages,
    so they remain excluded regardless of the requested scope.

    ``PUBLIC`` is the portable exchange boundary (public pages only). ``ALL``
    is the explicitly privileged scope that selects every visibility class;
    it is honored only when the authorization layer permits it.
    """

    PUBLIC = "public"
    ALL = "all"


# The visibility classes each scope is authorized to export. Ordering is by
# privilege set: ALL is a strict superset of PUBLIC.
_EXPORT_VISIBILITIES: dict[ExportVisibilityScope, frozenset[str]] = {
    ExportVisibilityScope.PUBLIC: frozenset({"public"}),
    ExportVisibilityScope.ALL: frozenset({"public", "internal", "restricted"}),
}


def select_export_pages(
    pages: Sequence[CompiledPage],
    scope: ExportVisibilityScope,
) -> list[CompiledPage]:
    """Select exactly the Compiled Pages authorized for ``scope``.

    This is the Core SDK authorization selection for OKF profile export. The
    serializer receives only this already-authorized set and cannot widen it:
    excluded pages are never supplied to or inspectable by the serializer, so
    their titles and summaries cannot leak
    into the exported files, regenerated Navigation Indexes, lumio extension
    data, or generated metadata.

    Page order is preserved as supplied; the serializer sorts before rendering.
    """
    allowed = _EXPORT_VISIBILITIES[scope]
    return [page for page in pages if (page.visibility or "") in allowed]


def _export_okf_profile(
    pages: Sequence[CompiledPage],
    *,
    profile_version: int,
    bundle: Mapping[str, Any] | None = None,
) -> OkfProfile1Export:
    """Serialize an already-authorized page set as a pinned OKF profile."""
    authorized = sorted(pages, key=lambda page: page.path)
    page_paths = {page.path for page in authorized}
    authorized_titles = {page.title for page in authorized}
    authorized_paths = {page.title: page.path for page in authorized}
    title_by_entity = {page.id: page.title for page in authorized if page.id}
    known_paths = _bundle_paths(authorized)
    p3 = profile_version == OKF_PROFILE3_VERSION
    diagnostics: list[OkfExportDiagnostic] = []

    files: dict[str, str] = {}
    excluded_map: dict[tuple[str, str], int] = {}
    broken_map: dict[str, int] = {}
    for page in authorized:
        page_relationships = _page_relationships(page, title_by_entity)
        if profile_version == OKF_PROFILE3_VERSION:
            files[page.path] = _render_compiled_page_profile3(
                page,
                authorized_titles,
                authorized_paths,
                page_relationships,
                page_paths,
                known_paths,
                diagnostics,
            )
        elif profile_version == OKF_PROFILE2_VERSION:
            files[page.path] = _render_compiled_page_profile2(
                page, authorized_titles, authorized_paths, page_relationships
            )
        else:
            files[page.path] = _render_compiled_page(
                page, authorized_titles, authorized_paths, page_relationships
            )
        for rel in page_relationships:
            # Edges to targets outside the authorized set are removed and
            # reported. Empty targets are malformed rather than scoped-out, so
            # they are dropped silently.
            if rel.target and rel.target not in authorized_titles:
                key = (page.path, rel.type)
                excluded_map[key] = excluded_map.get(key, 0) + 1
        # Body links are emitted unchanged, but links that no longer resolve in
        # the exported bundle (typically to a filtered page) are reported. The
        # serializer detects them only against the authorized set it holds.
        source_dir = _page_dir(page.path)
        for raw_target in _iter_markdown_link_targets(page.body, casefold_labels=p3):
            resolved = _resolve_internal_link(raw_target, source_dir, decode=True)
            if resolved is None:
                continue
            if not resolved.lower().endswith(".md"):
                continue
            if resolved in known_paths:
                continue
            broken_map[page.path] = broken_map.get(page.path, 0) + 1

    if profile_version == OKF_PROFILE3_VERSION:
        files.update(
            _render_nav_indexes_profile3(authorized, bundle or {}, known_paths, diagnostics)
        )
    else:
        files.update(_render_nav_indexes(authorized, profile_version=profile_version))

    excluded = [
        OkfExcludedRelationship(source_path=src, type=typ, count=count)
        for (src, typ), count in sorted(excluded_map.items())
    ]
    broken = [
        OkfBrokenBodyLink(source_path=src, count=count) for src, count in sorted(broken_map.items())
    ]

    if profile_version == OKF_PROFILE3_VERSION:
        metadata = (
            OKF_PROFILE3_NAME,
            OKF_PROFILE3_VERSION,
            OKF_V0_3_VERSION,
            OKF_V0_3_PIN,
        )
    elif profile_version == OKF_PROFILE2_VERSION:
        metadata = (
            OKF_PROFILE2_NAME,
            OKF_PROFILE2_VERSION,
            OKF_V0_2_VERSION,
            OKF_V0_2_PIN,
        )
    else:
        metadata = (
            OKF_PROFILE_NAME,
            OKF_PROFILE_VERSION,
            OKF_VERSION,
            OKF_V0_1_PIN,
        )
    profile, version, okf_version, okf_pin = metadata
    result = OkfProfile1Export(
        profile=profile,
        profile_version=version,
        okf_version=okf_version,
        okf_pin=okf_pin,
        files=dict(sorted(files.items())),
        public_page_count=len(authorized),
        excluded_relationships=excluded,
        broken_body_links=broken,
    )
    if p3:
        return OkfProfile3Export(**msgspec.structs.asdict(result), diagnostics=diagnostics)
    return result


def export_okf_profile1(pages: Sequence[CompiledPage]) -> OkfProfile1Export:
    """Serialize an already-authorized page set as an OKF Exchange Profile 1 export.

    The caller (Core SDK authorization layer) selects the authorized pages — for
    the public MVP scope, :meth:`KnowledgeBase.public_pages`. The serializer
    trusts that set and cannot widen it: it never receives excluded pages, and
    Navigation Indexes are regenerated only from the supplied set. Typed
    relationships and body links to targets outside the authorized set are
    removed/reported. Surviving typed Relationships are materialized as ordinary
    body links only in the exported document; canonical page bodies are untouched.
    Raw Knowledge Sources live under
    the ingest path and are never Compiled Pages, so they are inherently absent.

    Pure and deterministic: identical authorized pages always yield byte-identical
    output.
    """
    return _export_okf_profile(pages, profile_version=OKF_PROFILE_VERSION)


def export_okf_profile2(pages: Sequence[CompiledPage]) -> OkfProfile2Export:
    """Serialize an already-authorized page set as an OKF Exchange Profile 2 export.

    Profile 2 keeps Profile 1's authorization and determinism guarantees while
    adding OKF v0.2 standard ``sources`` and derived ``status``. Exact Lumio
    Lifecycle, Visibility, synthetic status, Sources, and typed Relationships
    still travel in the versioned ``lumio`` extension.
    """
    return _export_okf_profile(pages, profile_version=OKF_PROFILE2_VERSION)


# ---------------------------------------------------------------------------
# OKF Exchange Profile 3 export (ADR-0034). Profiles 1 and 2 above are untouched.
# ---------------------------------------------------------------------------

# Ariadne profile kinds whose kind travels verbatim as the OKF ``type``.
_P3_VERBATIM_KINDS = frozenset(
    {"dataset", "table", "reference", "metric", "policy", "skill", "answer_example"}
)
_P3_ATX_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_P3_BAD_URI_RE = re.compile(r"[\s<>\"\\^`{|}]|%(?![0-9A-Fa-f]{2})")
_P3_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_P3_URI_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
# A value ending in a file extension looks like a path (owner decision 2026-11-29).
# The last dot followed only by letters and digits, at least one a letter (7z yes, 1.2 no).
_P3_FILE_EXTENSION_RE = re.compile(r"\.(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]+$")
_P3_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_P3_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-](?:[01]\d|2[0-3]):[0-5]\d)$"
)
# OKF §5.3 actors: ``producer/version`` or ``scheme:id``.
_P3_ACTOR_RE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+._-]*:\S+|[^\s/:]+/[^\s/]+)$")
# OKF §8.1: ``license`` is an SPDX expression or a path to a license file in the bundle.
_P3_SPDX_TOKEN_RE = re.compile(r"\(|\)|[^\s()]+")
_P3_SPDX_ID_RE = re.compile(
    r"^(?:(?:DocumentRef-[A-Za-z0-9.-]+:)?LicenseRef-[A-Za-z0-9.-]+|[A-Za-z0-9.-]+\+?)$"
)
_P3_SPDX_REF_RE = re.compile(
    r"^(?:DocumentRef-[A-Za-z0-9.-]+:)?LicenseRef-[A-Za-z0-9.-]+$"
)
# A bare license id ending in a dot and a letter is a file name, not an SPDX id (TERMS.md).
_P3_LICENSE_FILE_EXT_RE = re.compile(r"\.[A-Za-z][A-Za-z0-9]*$")
# Conventional license file stems are file names, never SPDX ids (``Unlicense`` is one).
_P3_LICENSE_FILE_STEMS = frozenset({"license", "licence", "copying", "notice"})
# Root-index keys the serializer owns; a reviewed bundle mapping cannot override them.
_P3_RESERVED_ROOT_KEYS = frozenset({"type", "okf_version", OKF_PROFILE3_EXTENSION_KEY, "lumio"})
# Bound on untrusted exchange data per document (one page or the root index), checked
# before anything is copied or serialised: nesting depth and total node count. Every
# mapping key, value and list item is one node, counted once per occurrence (an
# aliased node counts each time it appears), so alias bombs and cycles stop early.
P3_EXCHANGE_MAX_DEPTH = 32
P3_EXCHANGE_MAX_NODES = 10_000


def _p3_node_count(value: Any, limit: int) -> int | None:
    """Return the expanded node count of ``value``, or None past ``limit`` or the depth bound."""
    count = 0
    stack: list[tuple[Any, int]] = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        if depth > P3_EXCHANGE_MAX_DEPTH:
            return None
        count += 1
        if isinstance(item, Mapping):
            count += len(item)  # the keys; the values are counted when popped
            children: Any = item.values()
        else:
            children = item if isinstance(item, (list, tuple)) else ()
        if count > limit:
            return None
        stack.extend((child, depth + 1) for child in children)
    return count


def _p3_bounded(
    data: Mapping[str, Any], report, used: int = 0, keep: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Keep the keys of ``data`` that fit the per-document budget; ``report(key)`` the rest.

    ``used`` nodes are already spent (by ``keep``, existing data that is never dropped).
    """
    remaining = P3_EXCHANGE_MAX_NODES - used
    kept: dict[str, Any] = dict(keep or {})
    for key, value in data.items():
        count = _p3_node_count(value, remaining - 1)
        if count is None:
            report(key)
            continue
        remaining -= count + 1  # the key itself is a node
        kept[key] = value
    return kept


def _p3_same_value(left: Any, right: Any) -> bool:
    """Typed YAML equality: ``true`` is not ``1``, ``1`` is not ``1.0`` or ``"1"``."""
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        # Keys are typed too: {true: x} and {1: x} are equal to Python, not to YAML.
        right_keys = {(type(key), key): key for key in right}
        return len(left) == len(right) and all(
            (type(key), key) in right_keys
            and _p3_same_value(left[key], right[right_keys[(type(key), key)]])
            for key in left
        )
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        return len(left) == len(right) and all(map(_p3_same_value, left, right))
    return type(left) is type(right) and left == right


def _p3_bound_message(key: Any) -> str:
    return (
        f"exchange value {key!r} is cyclic or exceeds the bound (depth "
        f"{P3_EXCHANGE_MAX_DEPTH}, {P3_EXCHANGE_MAX_NODES} nodes); not retained"
    )


@functools.cache
def _p3_core_loader() -> type:
    """A safe PyYAML loader resolving plain scalars by the YAML 1.2 core schema (OKF §4).

    Only null/bool/int/float are resolved (``on`` stays a string, ``015`` is
    decimal); dates and instants stay strings, interpreted and validated only in
    the fields OKF defines as dates (``generated.at``, ``verified[].at``,
    ``stale_after``), so ``x-part-number: 2026-02-30`` is the string it is.
    """
    import yaml  # PyYAML ships with msgspec[yaml]

    base: type[yaml.SafeLoader] = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    Loader = type("P3CoreLoader", (base,), {})
    Loader.yaml_implicit_resolvers = {}
    for tag, pattern, first in (
        ("null", r"^(?:~|null|Null|NULL|)$", ["~", "n", "N", ""]),
        ("bool", r"^(?:true|True|TRUE|false|False|FALSE)$", list("tTfF")),
        ("int", r"^(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$", list("-+0123456789")),
        (
            "float",
            r"^(?:[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?"
            r"|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))$",
            list("-+0123456789."),
        ),
    ):
        Loader.add_implicit_resolver(f"tag:yaml.org,2002:{tag}", re.compile(pattern), first)

    def core_int(loader: Any, node: Any) -> int:
        text = loader.construct_scalar(node)
        if text.startswith(("0o", "0x")):
            return int(text[2:], 8 if text[1] == "o" else 16)
        return int(text, 10)

    Loader.add_constructor("tag:yaml.org,2002:int", core_int)
    return Loader


def _p3_decode_yaml(raw: str) -> Any:
    """Decode one YAML document with the safe core-schema loader."""
    loader = _p3_core_loader()(raw)
    try:
        return loader.get_single_data()
    finally:
        loader.dispose()


def _p3_relative_ref(target: str, source_dir: str) -> str:
    """Return the percent-encoded file-relative form of an in-bundle path reference.

    Absolute URIs and scheme-qualified scope descriptors travel unchanged;
    root-relative paths (decoded inventory names, as import stores them) become
    file-relative and are encoded once; relative paths are encoded once.
    """
    if target.startswith("//") or _P3_URI_SCHEME_RE.match(target):
        return target
    if not target.startswith("/"):
        return _markdown_link_destination(unquote(target))
    relative = posixpath.relpath(target.lstrip("/"), start=source_dir or ".")
    return _markdown_link_destination(relative)


def _p3_bundle_target(pointer: str, source_dir: str, included: set[str]) -> str | None:
    """Resolve a path pointer lexically to an included bundle file, never clamping.

    Returns None for absolute URIs, pointers leaving the bundle root, and
    targets outside ``included``.
    """
    target = _p3_lexical_target(pointer, source_dir)
    return target if target in included else None


def _p3_lexical_target(pointer: str, source_dir: str) -> str | None:
    """Resolve a path pointer (percent-decoded once) to a bundle-relative path.

    Returns None for empty pointers, absolute URIs and pointers leaving the root.
    """
    if not pointer or pointer.startswith("//") or _P3_URI_SCHEME_RE.match(pointer):
        return None
    path = unquote(pointer)
    if path.startswith("/"):
        base: tuple[str, ...] = ()
        path = path.lstrip("/")
    else:
        base = PurePosixPath(source_dir).parts if source_dir else ()
    parts: list[str] = []
    for part in (*base, *path.split("/")):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                return None
            parts.pop()
            continue
        parts.append(part)
    return "/".join(parts)


def _p3_is_spdx_expression(value: str) -> bool:
    """True when ``value`` parses as an SPDX license expression (SPDX Annex D syntax)."""
    tokens = _P3_SPDX_TOKEN_RE.findall(value)
    pos = 0

    def simple() -> bool:
        nonlocal pos
        if pos < len(tokens) and tokens[pos] not in {"AND", "OR", "WITH", "(", ")"}:
            tok = tokens[pos]
            # A bare id ending in a file extension is a file name (TERMS.md), not an SPDX id.
            # The "+" is an operator; only complete LicenseRef/DocumentRef ids are exempt.
            if _P3_SPDX_ID_RE.match(tok) and (
                _P3_SPDX_REF_RE.match(tok)
                or not _P3_LICENSE_FILE_EXT_RE.search(tok.removesuffix("+"))
            ):
                pos += 1
                return True
        return False

    def term() -> bool:
        nonlocal pos
        if pos < len(tokens) and tokens[pos] == "(":
            pos += 1
            if not expression() or pos >= len(tokens) or tokens[pos] != ")":
                return False
            pos += 1
            return True
        if not simple():
            return False
        if pos < len(tokens) and tokens[pos] == "WITH":
            pos += 1
            return simple()
        return True

    def expression() -> bool:
        nonlocal pos
        if not term():
            return False
        while pos < len(tokens) and tokens[pos] in {"AND", "OR"}:
            pos += 1
            if not term():
                return False
        return True

    return expression() and pos == len(tokens)


def _p3_license(value: str, known_paths: set[str]) -> str | None:
    """Classify a bundle license: URI, included file path, SPDX expression, else None."""
    if (
        _P3_URI_SCHEME_RE.match(value)
        and not re.search(r"\s", value)
        and not value.startswith("DocumentRef-")
    ):
        return value
    if (target := _p3_bundle_target(value, "", known_paths)) is not None:
        return _markdown_link_destination(target)
    if value.split(".", 1)[0].casefold() in _P3_LICENSE_FILE_STEMS:
        return None
    return value if _p3_is_spdx_expression(value) else None


def _p3_valid_instant(value: Any) -> bool:
    """True for an RFC 3339 timestamp with seconds and offset, or a calendar date."""
    if isinstance(value, _datetime_cls):
        return value.tzinfo is not None
    if isinstance(value, _date_cls):
        return True
    if not isinstance(value, str):
        return False
    try:
        if _P3_DATE_RE.match(value):
            _date_cls.fromisoformat(value)
            return True
        if _P3_TIMESTAMP_RE.match(value):
            _datetime_cls.fromisoformat(value.upper().replace("Z", "+00:00"))
            return True
    except ValueError:
        return False
    return False


def _p3_event(
    raw: Any, path: str, kind: str, diagnostics: list[OkfExportDiagnostic]
) -> tuple[str, str] | None:
    """Return a dated ``(by, at)`` event, or None (diagnosed) when unusable.

    A malformed actor is kept verbatim and diagnosed, never relabelled.
    """
    by = raw.get("by") if isinstance(raw, Mapping) else None
    at = raw.get("at") if isinstance(raw, Mapping) else None
    if not isinstance(by, str) or not by or not _p3_valid_instant(at):
        diagnostics.append(
            OkfExportDiagnostic(
                path=path,
                kind=kind,
                message=f"{kind} event needs an actor and an RFC 3339 date or timestamp",
            )
        )
        return None
    if not _P3_ACTOR_RE.match(by):
        diagnostics.append(
            OkfExportDiagnostic(
                path=path,
                kind="actor",
                message=f"{kind} actor is not producer/version or scheme:id; kept verbatim",
            )
        )
    return by, at.isoformat() if isinstance(at, (_datetime_cls, _date_cls)) else str(at)


_P3_UNDERLINE_RE = re.compile(r"^\s*(?:=+|-+)\s*$")


def _p3_has_sanctioned_computation(body: str) -> bool:
    """True when a fenced block sits in a ``Computation`` section (OKF v0.3 §10.3).

    The section runs to the next ATX heading of the same or a higher level;
    heading-like lines inside a code fence are not headings. Cautious rule: any line of
    only ``=`` or only ``-`` in the section outside a fence, before or after the fence,
    could be a Setext underline, so the section does not count.
    """
    section_level: int | None = None
    has_fence = underline_seen = False
    fence: str | None = None
    for line in body.splitlines():
        if fence is not None:
            stripped = line.strip()
            if stripped.startswith(fence) and set(stripped) == {fence[0]}:
                fence = None
            continue
        fence_match = _P3_FENCE_RE.match(line)
        if fence_match and not (fence_match.group(1)[0] == "`" and "`" in fence_match.group(2)):
            if section_level is not None:
                has_fence = True
            fence = fence_match.group(1)
            continue
        if section_level is not None and _P3_UNDERLINE_RE.match(line):
            underline_seen = True
        heading = _P3_ATX_HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            if section_level is not None and level <= section_level:
                if has_fence and not underline_seen:
                    return True
                section_level = None
            if section_level is None and (heading.group(2) or "").strip().lower() == "computation":
                section_level = level
                has_fence = underline_seen = False
    return section_level is not None and has_fence and not underline_seen


def _p3_is_checker_resource(value: Any, source_dir: str, included: set[str]) -> bool:
    """True for an http(s) URI or an in-bundle path to an included file; never a label."""
    if not isinstance(value, str) or not value:
        return False
    if _P3_URI_SCHEME_RE.match(value):
        if not value.isascii() or _P3_BAD_URI_RE.search(value):
            return False
        try:  # urlsplit, hostname and port raise on a malformed IPv6 literal or port
            parts = urlsplit(value)
            host, _ = parts.hostname, parts.port
        except ValueError:
            return False
        return parts.scheme.lower() in {"http", "https"} and bool(host)
    return _p3_bundle_target(value, source_dir, included) is not None


def _p3_superseded_by(page: CompiledPage, page_paths: set[str]) -> str | None:
    """Return the explicit reviewed forwarding address, only for an included target."""
    if page.lifecycle != "deprecated" or not isinstance(page.okf_exchange, Mapping):
        return None
    frontmatter = page.okf_exchange.get("frontmatter")
    if not isinstance(frontmatter, Mapping):
        return None
    pointer = frontmatter.get("superseded_by")
    if not isinstance(pointer, str):
        return None
    source_dir = _page_dir(page.path)
    target = _p3_bundle_target(pointer, source_dir, page_paths)
    if target is None or target == page.path:
        return None
    return _markdown_link_destination(posixpath.relpath(target, start=source_dir or "."))


def _p3_yaml_value(value: Any) -> str:
    """Render a typed scalar so a YAML 1.2 core reader recovers the same type."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value != value:
            return ".nan"
        if value in (float("inf"), float("-inf")):
            return ".inf" if value > 0 else "-.inf"
        return repr(value)
    if isinstance(value, Mapping) and not value:
        return "{}"
    if isinstance(value, (list, tuple)) and not value:
        return "[]"
    # Strings, dates and anything else travel as double-quoted strings.
    text = value.isoformat() if isinstance(value, (_datetime_cls, _date_cls)) else str(value)
    return _yaml_scalar(text)


def _p3_yaml_key(key: Any) -> str:
    """Keep typed scalar keys (``2026`` vs ``"2026"``) distinct; other keys are quoted strings."""
    if key is None or isinstance(key, (bool, int, float)):
        return _p3_yaml_value(key)
    return _yaml_scalar(str(key))


def _p3_yaml_block(value: Any, indent: str) -> list[str]:
    """Emit a mapping or list as block YAML with every string and key double-quoted."""
    lines: list[str] = []
    nested = (Mapping, list, tuple)
    if isinstance(value, Mapping):
        for key, item in value.items():
            if isinstance(item, nested) and item:
                lines.append(f"{indent}{_p3_yaml_key(key)}:")
                lines.extend(_p3_yaml_block(item, indent + "  "))
            else:
                lines.append(f"{indent}{_p3_yaml_key(key)}: {_p3_yaml_value(item)}")
    else:
        for item in value:
            if isinstance(item, nested) and item:
                lines.append(f"{indent}-")
                lines.extend(_p3_yaml_block(item, indent + "  "))
            else:
                lines.append(f"{indent}- {_p3_yaml_value(item)}")
    return lines


def _p3_exchange_frontmatter(page: CompiledPage) -> Mapping[str, Any]:
    """The page's reviewed ``okf_exchange.frontmatter`` mapping, or ``{}``."""
    exchange = page.okf_exchange if isinstance(page.okf_exchange, Mapping) else {}
    frontmatter = exchange.get("frontmatter")
    return frontmatter if isinstance(frontmatter, Mapping) else {}


def _p3_source_extras(
    exchange: Mapping[str, Any],
) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """Retained per-source extras keyed by source id, plus ids that occur more than once."""
    entries = exchange.get("sources")
    extras: dict[str, dict[str, Any]] = {}
    duplicates: set[str] = set()
    for entry in entries if isinstance(entries, list) else []:
        if isinstance(entry, Mapping) and isinstance(entry.get("id"), str) and entry["id"]:
            if entry["id"] in extras:
                duplicates.add(entry["id"])
            # ``resource`` stays: a retained scope descriptor (the emitter strips it).
            extras[entry["id"]] = _p3_extras(entry, {"id", "title", "url"})
    for source_id in duplicates:
        del extras[source_id]
    return extras, duplicates


def _p3_extras(raw: Any, owned: set[str] | frozenset[str]) -> dict[str, Any]:
    """Foreign children of a retained mapping: everything Lumio does not own or reserve."""
    if not isinstance(raw, Mapping):
        return {}
    return {
        key: value
        for key, value in raw.items()
        if key not in owned and key not in _P3_LUMIO_RESERVED_KEYS
    }


def _render_compiled_page_profile3(
    page: CompiledPage,
    authorized_titles: set[str],
    authorized_paths: dict[str, str],
    page_relationships: list[Relationship],
    page_paths: set[str],
    known_paths: set[str],
    diagnostics: list[OkfExportDiagnostic],
) -> str:
    """Render one authorized Compiled Page as an OKF Profile 3 document."""
    source_dir = _page_dir(page.path)
    profile = page.ariadne_profile
    native: Mapping[str, Any] = profile.native if profile is not None else {}

    attested = False
    if profile is None:
        okf_type = OKF_TYPE_COMPILED_PAGE
    elif profile.kind == "computation":
        runtime = native.get("runtime")
        attested = (
            isinstance(runtime, str)
            and bool(runtime.strip())
            and runtime != "pending"
            and native.get("attestation") != "pending"
            and _p3_is_checker_resource(native.get("attester"), source_dir, known_paths)
            and _p3_has_sanctioned_computation(page.body)
        )
        okf_type = OKF_TYPE_ATTESTED_COMPUTATION if attested else "computation"
    elif profile.kind in _P3_VERBATIM_KINDS:
        okf_type = profile.kind
    else:
        okf_type = OKF_TYPE_COMPILED_PAGE

    def over_budget(key: Any) -> None:
        diagnostics.append(
            OkfExportDiagnostic(path=page.path, kind="exchange", message=_p3_bound_message(key))
        )

    # Bounded before any traversal: reviewed exchange data may still be cyclic.
    exchange = _p3_bounded(_p3_exchange_frontmatter(page), over_budget)
    source_extras, ambiguous_ids = _p3_source_extras(exchange)
    # Ids Lumio generated at import (``okf_exchange.generated_source_ids``, never exported).
    listed = page.okf_exchange.get("generated_source_ids") if page.okf_exchange else None
    generated_ids = (
        {item for item in listed if isinstance(item, str)} if isinstance(listed, list) else set()
    )
    page_ids = [source.id for source in page.sources if source.id]
    shared_ids = {sid for sid in page_ids if page_ids.count(sid) > 1}
    if ambiguous_ids or shared_ids & source_extras.keys():
        ambiguous_ids |= shared_ids
        diagnostics.append(
            OkfExportDiagnostic(
                path=page.path,
                kind="sources",
                message="source metadata matches more than one source id; kept for review",
            )
        )

    lines: list[str] = ["---"]
    lines.append(f"type: {_yaml_scalar(okf_type)}")
    lines.append(f"title: {_yaml_scalar(page.title)}")
    if page.summary is not None:
        lines.append(f"description: {_yaml_scalar(page.summary)}")
    if page.tags:
        lines.append("tags:")
        for tag in page.tags:
            lines.append(f"  - {_yaml_scalar(tag)}")
    lines.append(f"status: {_yaml_scalar(_okf_status_for_lifecycle(page.lifecycle))}")
    if page.review_after is not None:
        lines.append(f"stale_after: {_yaml_scalar(page.review_after)}")
    # Reviewed exchange data (ADR-0034 retention): data, never authority.
    resource = native.get("resource") or exchange.get("resource")
    if isinstance(resource, str) and resource:
        lines.append(f"resource: {_yaml_scalar(_p3_relative_ref(resource, source_dir))}")
    if page.sources:
        lines.append("sources:")
        for source in page.sources:
            # Retained extras follow the source by persisted id, never by position;
            # an ambiguous id keeps its extras in the exchange data for review.
            entry = source_extras.get(source.id, {}) if source.id not in ambiguous_ids else {}
            descriptor = entry.get("resource")
            source_resource = _okf_v2_source_resource(source)
            # Only a URL is a path; a retained descriptor or id/title fallback is text.
            if source.url:
                source_resource = _p3_relative_ref(source_resource, source_dir)
            elif isinstance(descriptor, str) and descriptor:
                source_resource = descriptor
            if not source_resource:
                continue
            # A source that never had an id of its own is re-exported without one.
            if not source.id or source.id in generated_ids:
                lines.append(f"  - title: {_yaml_scalar(source.title)}")
            else:
                lines.append(f"  - id: {_yaml_scalar(source.id)}")
                lines.append(f"    title: {_yaml_scalar(source.title)}")
            lines.append(f"    resource: {_yaml_scalar(source_resource)}")
            extras = _p3_extras(entry, _P3_SOURCE_MAPPED_KEYS)
            author = extras.get("author")
            if author is not None and not (isinstance(author, str) and _P3_ACTOR_RE.match(author)):
                diagnostics.append(
                    OkfExportDiagnostic(
                        path=page.path,
                        kind="actor",
                        message="source author is not producer/version or scheme:id; kept verbatim",
                    )
                )
            lines.extend(_p3_yaml_block(extras, "    "))
    # Only dated events are exported (native, else reviewed exchange equivalents);
    # nothing is inferred and no tier is written.
    # A declared generation without a usable instant is not absence: its older
    # checks stay in the extension instead of reading as current standard evidence.
    events: Mapping[str, Any] = native
    imported = native.get("generated") is None and native.get("verified") is None
    unbound: dict[str, Any] = {}
    if imported:
        events = {key: exchange.get(key) for key in ("generated", "verified")}
        # Owner decision 2026-11-29: imported events are standard only while the body
        # still has the digest recorded at import; any edit (or no digest) ends that.
        digest = page.okf_exchange.get("content_sha256") if page.okf_exchange else None
        if (
            any(value is not None for value in events.values())
            and digest != hashlib.sha256(page.body.encode("utf-8")).hexdigest()
        ):
            unbound = {key: value for key, value in events.items() if value is not None}
            events = {}
            diagnostics.append(
                OkfExportDiagnostic(
                    path=page.path,
                    kind="binding",
                    message="imported generated/verified are not bound to the current "
                    "body; kept in x-lumio-profile, not standard",
                )
            )
    declared_generation = events.get("generated") is not None
    generated = (
        _p3_event(events["generated"], page.path, "generated", diagnostics)
        if declared_generation
        else None
    )
    if generated is not None:
        lines.append("generated:")
        lines.append(f"  by: {_yaml_scalar(generated[0])}")
        lines.append(f"  at: {_yaml_scalar(generated[1])}")
        if imported:
            lines.extend(_p3_yaml_block(_p3_extras(events["generated"], {"by", "at"}), "  "))
    raw_verified = events.get("verified")
    checks = [
        (parsed, raw)
        for raw in (raw_verified if isinstance(raw_verified, list) else [])
        if (parsed := _p3_event(raw, page.path, "verified", diagnostics)) is not None
    ]
    withheld_verified = checks if declared_generation and generated is None else []
    if withheld_verified:
        checks = []
    if checks:
        lines.append("verified:")
        for (by, at), raw in checks:
            lines.append(f"  - by: {_yaml_scalar(by)}")
            lines.append(f"    at: {_yaml_scalar(at)}")
            if imported:
                lines.extend(_p3_yaml_block(_p3_extras(raw, {"by", "at"}), "    "))
    if attested:
        lines.append(f"runtime: {_yaml_scalar(native['runtime'])}")
        lines.append("attester:")
        attester = _p3_relative_ref(native["attester"], source_dir)
        lines.append(f"  resource: {_yaml_scalar(attester)}")
        lines.extend(_p3_yaml_block(_p3_extras(exchange.get("attester"), {"resource"}), "  "))
        executor = exchange.get("executor")
        run = executor.get("resource") if isinstance(executor, Mapping) else None
        # A reviewed executor survives only on an attested page and with a followable resource.
        if isinstance(run, str) and (
            _p3_is_checker_resource(run, "", set())
            or (run.startswith("/") and run[1:] in known_paths)
        ):
            lines.append("executor:")
            lines.append(f"  resource: {_yaml_scalar(_p3_relative_ref(run, source_dir))}")
            lines.extend(_p3_yaml_block(_p3_extras(executor, {"resource"}), "  "))
    superseded_by = _p3_superseded_by(page, page_paths)
    if superseded_by is not None:
        lines.append(f"superseded_by: {_yaml_scalar(superseded_by)}")
    foreign = {
        key: value
        for key, value in exchange.items()
        if key not in _P3_SERIALIZER_PAGE_KEYS and key not in _P3_LUMIO_RESERVED_KEYS
    }
    lines.extend(_p3_yaml_block(foreign, ""))

    lines.append(f"{OKF_PROFILE3_EXTENSION_KEY}:")
    lines.extend(
        _lumio_profile_lines(
            "  ",
            profile=OKF_PROFILE3_NAME,
            profile_version=OKF_PROFILE3_VERSION,
            okf_version=OKF_V0_3_VERSION,
            okf_pin=OKF_V0_3_PIN,
        )
    )
    if page.aliases:
        lines.append("  aliases:")
        for alias in page.aliases:
            lines.append(f"    - {_yaml_scalar(alias)}")
    if page.lifecycle:
        lines.append(f"  lifecycle: {_yaml_scalar(page.lifecycle)}")
    if page.visibility:
        lines.append(f"  visibility: {_yaml_scalar(page.visibility)}")
    lines.append(f"  synthetic: {'true' if page.synthetic else 'false'}")
    if page.sources:
        lines.append("  sources:")
        for source in page.sources:
            lines.append(f"    - id: {_yaml_scalar(source.id)}")
            lines.append(f"      title: {_yaml_scalar(source.title)}")
            if source.url is not None:
                lines.append(f"      url: {_yaml_scalar(source.url)}")
    if withheld_verified:
        lines.append("  verified:")
        for (by, at), raw in withheld_verified:
            lines.append(f"    - by: {_yaml_scalar(by)}")
            lines.append(f"      at: {_yaml_scalar(at)}")
            if imported:
                lines.extend(_p3_yaml_block(_p3_extras(raw, {"by", "at"}), "      "))
    lines.extend(_p3_yaml_block(unbound, "  "))
    extension_extras = exchange.get(OKF_PROFILE3_EXTENSION_KEY)
    if isinstance(extension_extras, Mapping):
        extension_extras = {
            key: value
            for key, value in extension_extras.items()
            if key not in _P3_EXTENSION_OWNED_KEYS and key not in _P3_LUMIO_RESERVED_KEYS
        }
        lines.extend(_p3_yaml_block(extension_extras, "  "))
    included_relationships = [rel for rel in page_relationships if rel.target in authorized_titles]
    if included_relationships:
        lines.append("  relationships:")
        for rel in included_relationships:
            lines.append(f"    - target: {_yaml_scalar(rel.target)}")
            lines.append(f"      type: {_yaml_scalar(rel.type)}")
    lines.append("---")
    body = _materialize_relationship_body_links(
        page,
        [rel for rel in included_relationships if rel.type],
        authorized_paths,
        casefold_labels=True,
    )
    # The closing delimiter is its own line whatever the body starts with.
    return "\n".join(lines) + ("" if body.startswith("\n") else "\n") + body


def _render_nav_indexes_profile3(
    pages: list[CompiledPage],
    bundle: Mapping[str, Any],
    known_paths: set[str],
    diagnostics: list[OkfExportDiagnostic],
) -> dict[str, str]:
    """Regenerate Profile 3 indexes: root carries frontmatter, subdirectories none."""
    pages_by_dir, index_dirs = _index_structure(pages)
    bundle = _p3_bounded(
        bundle,
        lambda key: diagnostics.append(
            OkfExportDiagnostic(
                path=NAV_INDEX_BASENAME, kind="exchange", message=_p3_bound_message(key)
            )
        ),
    )
    files: dict[str, str] = {}
    for dir_path in sorted(index_dirs):
        if dir_path:
            files[f"{dir_path}/index.md"] = (
                _dir_index_body(dir_path, pages_by_dir, index_dirs) + "\n"
            )
            continue
        lines: list[str] = ["---"]
        lines.append(f"type: {_yaml_scalar(OKF_TYPE_NAVIGATION_INDEX)}")
        lines.append(f"okf_version: {_yaml_scalar(OKF_V0_3_BUNDLE_VERSION)}")
        for key in ("title", "description", "license"):
            value = bundle.get(key)
            if key == "license" and value is not None and not isinstance(value, str):
                value = ""  # supplied but unusable: omitted with a diagnostic below
            elif not isinstance(value, str) or not value:
                continue
            if key == "license":
                if (license_value := _p3_license(value, known_paths)) is None:
                    diagnostics.append(
                        OkfExportDiagnostic(
                            path=NAV_INDEX_BASENAME,
                            kind="license",
                            message="bundle license is neither an SPDX expression "
                            "nor an included file; omitted",
                        )
                    )
                    continue
                value = license_value
            lines.append(f"{key}: {_yaml_scalar(value)}")
        # Retained foreign root keys from the reviewed bundle mapping, sorted for determinism.
        foreign = {
            str(key): value
            for key, value in sorted(bundle.items(), key=lambda item: str(item[0]))
            if str(key) not in _P3_RESERVED_ROOT_KEYS
            and str(key) not in _P3_LUMIO_RESERVED_KEYS
            and str(key) not in {"title", "description", "license"}
        }
        if foreign:
            lines.extend(_p3_yaml_block(foreign, ""))
        lines.append(f"{OKF_PROFILE3_EXTENSION_KEY}:")
        lines.append(f"  artifact: {_yaml_scalar(NAV_INDEX_ARTIFACT)}")
        lines.append(f"  version: {NAV_INDEX_VERSION}")
        lines.extend(
            _lumio_profile_lines(
                "  ",
                profile=OKF_PROFILE3_NAME,
                profile_version=OKF_PROFILE3_VERSION,
                okf_version=OKF_V0_3_VERSION,
                okf_pin=OKF_V0_3_PIN,
            )
        )
        root_extension = _p3_extras(
            bundle.get(OKF_PROFILE3_EXTENSION_KEY), _P3_EXTENSION_OWNED_KEYS
        )
        lines.extend(_p3_yaml_block(root_extension, "  "))
        lines.append("---")
        files[NAV_INDEX_BASENAME] = (
            "\n".join(lines) + "\n\n" + _root_index_body(pages_by_dir) + "\n"
        )
    return files


def export_okf_profile3(
    pages: Sequence[CompiledPage],
    *,
    bundle: Mapping[str, Any] | None = None,
) -> OkfProfile3Export:
    """Serialize an already-authorized page set as an OKF Exchange Profile 3 export.

    ``bundle`` is the reviewed root exchange configuration (``okf_exchange.bundle``):
    optional ``title``, ``description`` and ``license`` plus retained foreign root
    keys; absent keys are omitted. Pure and deterministic like Profiles 1 and 2.
    """
    result = _export_okf_profile(pages, profile_version=OKF_PROFILE3_VERSION, bundle=bundle)
    assert isinstance(result, OkfProfile3Export)
    return result


# ---------------------------------------------------------------------------
# OKF Exchange Profile 1 import: the inverse of the export boundary.
#
# A safe generic Profile 1 directory tree is scanned (never trusting an imported
# ``index.md`` as authoritative inventory), classified by reserved basename, and
# mapped onto proposed Compiled Pages. Generic pages (no recognized ``lumio``
# extension) receive safe defaults (draft / internal / non-synthetic) and
# deterministic Source provenance derived from bundle identity and the document's
# relative path; OKF ``resource`` never becomes provenance. Every case-insensitive
# ``index.md`` is navigation input and every ``log.md`` is preview-only exchange
# history — neither becomes a Compiled Page or an audit event. See ADR-0007 and
# ``project/research/okf-comparison.md``.
# ---------------------------------------------------------------------------


class OkfImportError(ValueError):
    """Raised when an OKF Profile 1 bundle cannot be safely imported.

    Covers a missing bundle path, a non-directory path, or a path the importer
    refuses to walk. It is raised before any proposed page is produced so a
    rejected bundle never reaches the Ingest Proposal workflow.
    """


class OkfImportDiagnostic(msgspec.Struct, frozen=True):
    """One importer diagnostic naming a document path, kind, and message.

    ``severity`` is an outcome category a Maintainer can scan at a glance:

    * ``accepted`` — the document was proposed as a Compiled Page.
    * ``mapped`` — a field was mapped onto canonical semantics (e.g.
      ``description`` -> summary, or a title fallback).
    * ``ignored`` — a file was deliberately not proposed (a reserved
      ``index.md`` / ``log.md``, or a skipped non-Markdown file).
    * ``dropped`` — an exchange-only field or unknown producer extension key
      was dropped at canonicalization while the page stayed previewable.
    * ``warning`` — a non-blocking review concern (e.g. a broken body link).
    * ``blocking`` — the outcome blocks canonical publication (e.g. an
      unsupported profile). The ordinary Core SDK validation report remains
      the canonical gate; blocking importer diagnostics are translated into
      validation errors by the Ingest Proposal assembler.

    Diagnostics name paths, kinds, and outcomes only — they never carry page
    body content.
    """

    path: str
    kind: str
    message: str
    severity: str = "info"


class OkfImportPage(msgspec.Struct, frozen=True):
    """One proposed Compiled Page distilled from an imported OKF document.

    ``markdown`` is canonical Lumio frontmatter plus the unchanged OKF body:
    exchange-only fields (``type``, ``resource``, ``timestamp``, and the
    ``lumio`` profile identification) have been mapped or dropped, and safe
    generic defaults fill any absent Lumio semantics. The relative path is the
    document's path within the bundle, preserved so a round trip keeps its
    location.
    """

    relative_path: str
    title: str
    markdown: str


class OkfProfile1Import(msgspec.Struct, frozen=True):
    """The logical OKF Exchange Profile 1 import of a directory tree.

    ``proposed_pages`` are the candidate Compiled Pages; ``diagnostics`` carry
    review-only findings; ``navigation_index_count`` and ``log_count`` record
    reserved-path artifacts treated as navigation input / exchange history
    rather than pages; ``skipped_files`` lists unsupported non-Markdown files;
    ``bundle_identity`` is the deterministic digest used to derive Source
    provenance for generic pages.
    """

    profile: str
    profile_version: int
    okf_version: str
    okf_pin: str
    bundle_identity: str
    proposed_pages: list[OkfImportPage] = msgspec.field(default_factory=list)
    diagnostics: list[OkfImportDiagnostic] = msgspec.field(default_factory=list)
    navigation_index_count: int = 0
    log_count: int = 0
    skipped_files: list[str] = msgspec.field(default_factory=list)


# Profile 2 uses the same proposal/transport shape with different profile
# metadata and OKF v0.2 field handling.
OkfProfile2Import = OkfProfile1Import


# The generic external Compiled Page frontmatter vocabulary accepted by this
# import boundary. It is source-shape based: no producer name receives special
# treatment. ``description`` remains the OKF fallback for ``summary``.
_EXTERNAL_PAGE_KEYS = {
    "title",
    "summary",
    "description",
    "tags",
    "aliases",
    "lifecycle",
    "visibility",
    "sources",
    "relationships",
    "synthetic",
    "type",
    "resource",
    "timestamp",
}
# The OKF v0.2 standard frontmatter vocabulary recognized by Profile 2 import.
# Trust, freshness, credibility, and computation keys are recognized explicitly
# so diagnostics can distinguish standardized-but-uncanonicalized fields from
# arbitrary producer extensions.
_PROFILE2_OKF_KEYS = {
    "title",
    "description",
    "tags",
    "type",
    "resource",
    "timestamp",
    "sources",
    "usage_window",
    "generated",
    "verified",
    "status",
    "stale_after",
    "runtime",
    "parameters",
    "computation",
    "executor",
    "attester",
}
# The Profile identification block emitted beneath ``lumio:`` by the
# exporter (:func:`_lumio_profile_lines`). These keys are recognized profile
# identification — ``_classify_lumio_extension`` reads ``profile_version`` to
# identify the profile — but they carry no canonical Lumio semantics: they are
# exchange-boundary and absent from the re-imported canonical page. A Lumio
# export re-imported through the recognized extension must NOT diagnose its own
# identification block as unknown producer extensions.
_LUMIO_IDENTIFICATION_KEYS = frozenset({"profile", "profile_version", "okf_version", "okf_pin"})
# The semantic keys a recognized Lumio profile extension may carry that
# map onto canonical Compiled Page metadata. Any key beyond these and the
# identification block is an unknown producer extension: previewable, but
# dropped at canonicalization with a diagnostic stating the profile does not
# promise persistent lossless round-tripping.
_RECOGNIZED_LUMIO_KEYS = {
    "aliases",
    "lifecycle",
    "visibility",
    "synthetic",
    "sources",
    "relationships",
}


def _okf_bundle_identity(entries: list[tuple[str, bytes]]) -> str:
    """Return a deterministic digest over the safe bundle Markdown tree.

    The digest combines each document's relative path with its content digest,
    in sorted path order, so identical bundles always yield identical identity
    (and therefore identical generic-page Source provenance).
    """
    digest = hashlib.sha256()
    for rel, content in sorted(entries, key=lambda item: item[0]):
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(content).digest())
    return digest.hexdigest()


def _scan_okf_bundle(root: Path) -> tuple[list[tuple[str, Path]], list[str]]:
    """Return ``(markdown_files, skipped)`` under a safe bundle root.

    ``markdown_files`` is a sorted list of ``(relative_posix_path, absolute)``
    for every case-insensitive ``.md`` file that resolves inside ``root``.
    ``skipped`` lists non-Markdown files. The scan rejects — by raising
    :class:`OkfImportError` before any page is proposed — any path whose
    resolved location escapes the bundle root (absolute paths, parent
    traversal, symlink escape), any duplicate case-insensitive path (ambiguous
    canonical destination), and any two entries that resolve to the same real
    file (colliding entries). Collision checks apply to EVERY entry, not only
    Markdown files, so non-Markdown collisions are also rejected.
    """
    markdown_files: list[tuple[str, Path]] = []
    skipped: list[str] = []
    seen_folded: dict[str, str] = {}
    seen_resolved: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        resolved = path.resolve()
        try:
            resolved.relative_to(root)
        except ValueError as exc:
            raise OkfImportError(f"bundle path escapes the bundle root: {path}") from exc
        # The relative path reflects the bundle's own directory structure (the
        # entry's own location), not a symlink target — so two distinct entries
        # that alias the same real file keep distinct relative paths and are
        # caught by the colliding-entries check below.
        rel = path.relative_to(root).as_posix()
        folded = rel.lower()
        if folded in seen_folded:
            raise OkfImportError(
                f"duplicate case-insensitive bundle path: {rel} collides with {seen_folded[folded]}"
            )
        real = str(resolved)
        if real in seen_resolved:
            raise OkfImportError(
                f"colliding bundle entries resolve to the same file: {rel} "
                f"and {seen_resolved[real]}"
            )
        seen_folded[folded] = rel
        seen_resolved[real] = rel
        if path.suffix.lower() == ".md":
            markdown_files.append((rel, resolved))
        else:
            skipped.append(rel)
    return markdown_files, skipped


def _classify_okf_doc(rel: str) -> str:
    """Classify a Markdown document by its reserved basename.

    Returns ``"navigation-index"`` for any case-insensitive ``index.md``,
    ``"log"`` for any case-insensitive ``log.md`` (root or directory exchange
    history), ``"hot-index"`` for any case-insensitive ``hot.md`` (a reserved
    Hot Index artifact path, which conflicts with the derived-artifact role),
    and ``"page"`` otherwise. Classification is by basename only so reserved
    paths are recognized at any depth.
    """
    basename = PurePosixPath(rel).name.lower()
    if basename == NAV_INDEX_BASENAME:
        return "navigation-index"
    if basename == ACTIVITY_LOG_BASENAME:
        return "log"
    if basename == HOT_INDEX_BASENAME:
        return "hot-index"
    return "page"


def _record_reserved_artifact(
    rel: str,
    path: Path,
    basename: str,
    role: str,
    not_page: str,
    diagnostics: list[OkfImportDiagnostic],
) -> None:
    """Record a reserved artifact as ignored navigation/history input.

    A reserved ``index.md`` / ``log.md`` / ``hot.md`` is never a Compiled Page.
    If its frontmatter cannot be parsed, a file-specific ``malformed-reserved``
    warning is emitted. If the artifact lacks a valid Lumio marker for its
    reserved basename, a ``blocking`` diagnostic is produced so a Maintainer must
    resolve the conflict before canonical publication; otherwise it is treated as
    a recognized derived artifact and recorded as ``ignored`` for review only.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        text = ""
    if _reserved_artifact_is_malformed(text):
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="malformed-reserved",
                severity="warning",
                message=(
                    f"{basename} has unparseable frontmatter; treated as "
                    "preview-only and not proposed as a Compiled Page"
                ),
            )
        )
    if not _reserved_artifact_marker_is_valid(text, basename):
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="unmarked-reserved",
                severity="blocking",
                message=(
                    f"{basename} occupies a reserved artifact path but lacks a "
                    "valid Lumio marker; treated as preview-only and not proposed "
                    "as a Compiled Page. Canonical publication is blocked until "
                    "the file is marked or removed."
                ),
            )
        )
    diagnostics.append(
        OkfImportDiagnostic(
            path=rel,
            kind="reserved-artifact",
            severity="ignored",
            message=f"{basename} is {role}; {not_page}",
        )
    )


def _first_level_one_heading(body: str) -> str | None:
    """Return the text of the first level-one Markdown heading, or None."""
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return None


def _humanize_filename_stem(rel: str) -> str:
    """Return a reviewable title from a document's filename stem.

    Splits the stem on ``-``/``_`` and capitalizes each word, so
    ``deep-dive.md`` becomes ``"Deep Dive"`` and ``getting_started.md`` becomes
    ``"Getting Started"``.
    """
    stem = PurePosixPath(rel).stem
    words = [word for word in re.split(r"[-_]+", stem) if word]
    return " ".join(word.capitalize() for word in words) or stem


class _ImportParsingPolicy(StrEnum):
    """Internal policy selecting trusted frontmatter vocabulary during import."""

    GENERIC_OKF = "generic-okf"
    GENERIC_OKF_V2 = "generic-okf-v2"
    EXTERNAL_COMPILED_MARKDOWN = "external-compiled-markdown"


def _okf_description(data: dict[str, Any], parsing_policy: _ImportParsingPolicy) -> str | None:
    """Return a non-empty OKF description or external Compiled Page summary.

    Top-level ``summary`` is canonical Compiled Page vocabulary and is accepted
    only by the explicit external adapter. Generic OKF import maps only the
    standard ``description`` field.
    """
    keys = (
        ("summary", "description")
        if parsing_policy is _ImportParsingPolicy.EXTERNAL_COMPILED_MARKDOWN
        else ("description",)
    )
    for key in keys:
        value = data.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return None


def _classify_lumio_extension(
    lumio: Any,
    *,
    supported_profile_version: int = OKF_PROFILE_VERSION,
) -> str:
    """Classify a ``lumio`` frontmatter block for a supported import profile.

    Returns one of:

    * ``"recognized"`` — a dict declaring the supported integer
      ``profile_version``. Canonical profile semantics are applied; unknown keys
      are dropped with a diagnostic.
    * ``"unsupported-profile"`` — a dict declaring a different integer
      ``profile_version``. Parsed for preview only; explicit supported-profile
      selection or Maintainer approval is required before canonical publication.
    * ``"producer-extension"`` — a non-dict, or a dict without a parseable
      ``profile_version``. Treated as an unknown producer extension and dropped
      at canonicalization.
    * ``"absent"`` — no ``lumio`` block at all (a generic OKF document).
    """
    if lumio is None:
        return "absent"
    if not isinstance(lumio, dict):
        return "producer-extension"
    if "profile_version" not in lumio:
        return "producer-extension"
    raw_version = lumio.get("profile_version")
    # Strict type match: ``int()`` would accept ``true``, ``1.9``, ``"01"`` —
    # values that are not a supported profile declaration and must not enter the
    # recognized Lumio trust path.
    if not isinstance(raw_version, int) or isinstance(raw_version, bool):
        return "producer-extension"
    if raw_version == supported_profile_version:
        return "recognized"
    return "unsupported-profile"


def _diagnose_dropped_okf_fields(
    rel: str,
    data: dict[str, Any],
    diagnostics: list[OkfImportDiagnostic],
    parsing_policy: _ImportParsingPolicy,
) -> None:
    """Diagnose exchange-only OKF fields dropped at canonicalization.

    ``resource`` and legacy ``timestamp`` are always exchange-only. A non-empty
    ``type`` is never canonical Lumio metadata; Profile 2 recognizes the OKF
    v0.2 standard Attested Computation value explicitly while still dropping it
    from canonical metadata.
    """
    okf_type = str(data.get("type") or "").strip()
    if okf_type and okf_type not in (
        OKF_TYPE_COMPILED_PAGE,
        OKF_TYPE_NAVIGATION_INDEX,
    ):
        is_v2_standard_type = (
            parsing_policy is _ImportParsingPolicy.GENERIC_OKF_V2
            and okf_type == OKF_TYPE_ATTESTED_COMPUTATION
        )
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="type",
                severity="dropped",
                message=(
                    "OKF v0.2 'Attested Computation' is a standard exchange-only "
                    "type; the document remains previewable but Lumio does not "
                    "execute or canonicalize its computation contract"
                    if is_v2_standard_type
                    else "OKF 'type' has an unknown non-empty exchange-only value; "
                    "dropped at canonicalization while the page remains previewable"
                ),
            )
        )
    if data.get("resource") is not None:
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="resource",
                severity="dropped",
                message=(
                    "OKF 'resource' is exchange-only and is dropped at "
                    "canonicalization; it is never used as provenance"
                ),
            )
        )
    if data.get("timestamp") is not None:
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="timestamp",
                severity="dropped",
                message=(
                    "legacy OKF v0.1 'timestamp' is exchange-only and is dropped "
                    "at canonicalization"
                    if parsing_policy is _ImportParsingPolicy.GENERIC_OKF_V2
                    else "OKF 'timestamp' is exchange-only and is dropped at canonicalization"
                ),
            )
        )


def _diagnose_dropped_external_fields(
    rel: str,
    data: dict[str, Any],
    diagnostics: list[OkfImportDiagnostic],
    parsing_policy: _ImportParsingPolicy,
) -> None:
    """Disclose frontmatter outside the selected import policy's vocabulary."""
    if parsing_policy is _ImportParsingPolicy.EXTERNAL_COMPILED_MARKDOWN:
        accepted_keys = _EXTERNAL_PAGE_KEYS
    elif parsing_policy is _ImportParsingPolicy.GENERIC_OKF_V2:
        accepted_keys = _PROFILE2_OKF_KEYS
    else:
        accepted_keys = {"title", "description", "tags", "type", "resource", "timestamp"}
    for key in data:
        if key == "lumio" or key in accepted_keys:
            continue
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="external-key",
                severity="dropped",
                message=(
                    f"external frontmatter key {key!r} is not recognized; "
                    "dropped at canonicalization while the page remains previewable"
                ),
            )
        )


def _as_okf_v2_sources(
    rel: str,
    value: Any,
    diagnostics: list[OkfImportDiagnostic],
) -> list[Source]:
    """Map OKF v0.2 standard ``sources`` onto canonical Lumio Sources.

    ``resource`` is required by OKF within each entry and maps to Lumio's
    optional Source URL/reference slot. Credibility signals are recognized but
    have no canonical Lumio equivalent yet, so they are disclosed as dropped.
    """
    if value is None:
        return []
    if not isinstance(value, list):
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="sources",
                severity="warning",
                message=(
                    "OKF v0.2 'sources' is not a list; ignored while the page remains previewable"
                ),
            )
        )
        return []

    sources: list[Source] = []
    has_credibility_signals = False
    for item in value:
        if not isinstance(item, dict):
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="sources",
                    severity="warning",
                    message="OKF v0.2 source entry is not a mapping; skipped",
                )
            )
            continue
        resource = str(item.get("resource") or "").strip()
        if not resource:
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="sources",
                    severity="warning",
                    message=(
                        "OKF v0.2 source entry has no required 'resource'; mapped without a URL"
                    ),
                )
            )
        source = Source(
            id=str(item.get("id") or ""),
            title=str(item.get("title") or ""),
            url=resource or None,
        )
        if source.id or source.title or source.url:
            sources.append(source)
        if any(key in item for key in ("author", "usage_count", "last_modified", "usage_window")):
            has_credibility_signals = True

    if has_credibility_signals:
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="sources-credibility",
                severity="dropped",
                message=(
                    "OKF v0.2 source credibility signals are recognized but have "
                    "no canonical Lumio Source fields; dropped at canonicalization"
                ),
            )
        )
    return sources


def _okf_stale_after_to_review_after(
    rel: str,
    value: Any,
    diagnostics: list[OkfImportDiagnostic],
) -> str | None:
    """Map OKF v0.2 ``stale_after`` onto a proposed canonical ``review_after``.

    foreign freshness claims are reviewed, never silently trusted —
    a valid ISO date becomes a PROPOSED ``review_after`` with an explicit
    ``mapped`` diagnostic; anything else (malformed string, full timestamp)
    stays non-canonical with the standard dropped notice.
    """
    if value is None:
        return None
    iso: str | None = None
    if isinstance(value, _date_cls) and not isinstance(value, _datetime_cls):
        iso = value.isoformat()
    elif isinstance(value, str):
        # A quoted YAML scalar stays a string; Lumio's own export double-quotes
        # every scalar, so the round trip must accept both forms.
        try:
            iso = _date_cls.fromisoformat(value.strip()).isoformat()
        except ValueError:
            iso = None
    if iso is not None:
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="freshness",
                severity="mapped",
                message=(
                    "OKF v0.2 'stale_after' mapped to proposed canonical "
                    "'review_after'; the foreign freshness claim is reviewed, "
                    "not silently trusted"
                ),
            )
        )
        return iso
    diagnostics.append(
        OkfImportDiagnostic(
            path=rel,
            kind="freshness",
            severity="dropped",
            message=(
                "OKF v0.2 'stale_after' is recognized as freshness metadata "
                "but is not a plain ISO 8601 date; dropped at canonicalization"
            ),
        )
    )
    return None


def _diagnose_profile2_standard_fields(
    rel: str,
    data: dict[str, Any],
    body: str,
    diagnostics: list[OkfImportDiagnostic],
) -> None:
    """Recognize OKF v0.2 standard fields that remain non-canonical in Lumio."""
    if data.get("status") is not None:
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="status",
                severity="dropped",
                message=(
                    "OKF v0.2 'status' is recognized; generic import keeps "
                    "Lumio's safe draft lifecycle default and never auto-approves"
                ),
            )
        )
    if data.get("generated") is not None or data.get("verified") is not None:
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="trust",
                severity="dropped",
                message=(
                    "OKF v0.2 'generated'/'verified' are recognized as trust "
                    "metadata but are not canonical Lumio approval; dropped at "
                    "canonicalization"
                ),
            )
        )
    if data.get("usage_window") is not None:
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="sources-credibility",
                severity="dropped",
                message=(
                    "OKF v0.2 'usage_window' is recognized as source credibility "
                    "metadata but has no canonical Lumio field; dropped at "
                    "canonicalization"
                ),
            )
        )
    computation_keys = {"runtime", "parameters", "computation", "executor", "attester"}
    if any(key in data for key in computation_keys):
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="computation",
                severity="dropped",
                message=(
                    "OKF v0.2 Attested Computation fields are recognized as "
                    "exchange-only; Lumio preserves the body and never executes "
                    "executor or attester resources"
                ),
            )
        )
    if "\n# Citations" in body or body.startswith("# Citations"):
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="citations",
                severity="ignored",
                message=(
                    "legacy OKF v0.1 '# Citations' section is preserved as prose "
                    "and not promoted to canonical Sources"
                ),
            )
        )


def _diagnose_broken_body_links(
    rel: str,
    body: str,
    bundle_paths: set[str],
    diagnostics: list[OkfImportDiagnostic],
    *,
    decode: bool = False,
) -> None:
    """Report internal Markdown body links absent from the bundle.

    Each broken link is a ``warning``. Body links never become typed
    Relationships (those come only from a recognized ``lumio`` extension), and
    external URLs / anchor-only links are left untouched. Repeated links to the
    same absent target are reported once.
    """
    source_dir = PurePosixPath(rel).parent.as_posix()
    seen: set[str] = set()
    for target in _iter_markdown_link_targets(body):
        resolved = _resolve_internal_link(target, source_dir, decode=decode)
        if resolved is None or resolved in seen:
            continue
        seen.add(resolved)
        if resolved not in bundle_paths:
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="broken-link",
                    severity="warning",
                    message=(
                        "body link target is not present in the bundle; left as "
                        "prose and not promoted to a typed Relationship"
                    ),
                )
            )


def _reserved_artifact_is_malformed(text: str) -> bool:
    """Return whether a reserved artifact's frontmatter cannot be parsed."""
    try:
        _data, _body, _line = _parse_frontmatter(text, Path("reserved"))
    except FrontmatterError:
        return True
    return False


def _reserved_artifact_marker_is_valid(text: str, basename: str) -> bool:
    """Return whether a reserved artifact carries a valid Lumio marker (P3.4).

    A valid marker is a ``lumio`` mapping whose ``artifact`` matches the kind the
    basename reserves and whose ``version`` is a genuine integer in that
    artifact's supported set. An unmarked or malformed marker is invalid, which
    causes the importer to produce a blocking diagnostic rather than silently
    ignoring the reserved path.
    """
    expected_artifact = RESERVED_ARTIFACT_MARKERS.get(basename)
    if expected_artifact is None:
        return True  # not a known reserved basename; no marker required
    try:
        data, _body, _line = _parse_frontmatter(text, Path(basename))
    except FrontmatterError:
        return False
    lumio_meta = data.get("lumio")
    if not isinstance(lumio_meta, dict):
        return False
    if lumio_meta.get("artifact") != expected_artifact:
        return False
    version = lumio_meta.get("version")
    # Require a genuine integer (booleans and floats are rejected).
    is_int_version = isinstance(version, int) and not isinstance(version, bool)
    if not is_int_version:
        return False
    supported_versions = RESERVED_ARTIFACT_VERSIONS.get(expected_artifact, frozenset())
    return version in supported_versions


def _imported_document_source(
    rel: str,
    bundle_identity: str,
    bundle_origin: str | None,
    parsing_policy: _ImportParsingPolicy,
) -> Source:
    """Build deterministic provenance for one document in an imported tree.

    The identity combines the bundle digest with the document's relative path;
    the URL is the known bundle origin only when supplied. OKF ``resource`` is
    never substituted (the caller drops it before this is called).
    """
    profile = (
        "okf-profile2" if parsing_policy is _ImportParsingPolicy.GENERIC_OKF_V2 else "okf-profile1"
    )
    return Source(
        id=f"{profile}:{bundle_identity}:{rel}",
        title=rel,
        url=bundle_origin,
    )


def _diagnose_dropped_relationships(
    rel: str,
    raw_relationships: Any,
    diagnostics: list[OkfImportDiagnostic],
) -> None:
    """Disclose imported ``relationships`` frontmatter dropped at canonicalization.

    Since ADR-0021 the canonical graph is built from evidence-bearing Claims;
    title-based relationship frontmatter has no canonical equivalent, so any
    imported relationship metadata is dropped with a disclosure diagnostic.
    """
    if not raw_relationships:
        return
    diagnostics.append(
        OkfImportDiagnostic(
            path=rel,
            kind="external-key",
            severity="dropped",
            message=(
                "relationships frontmatter dropped at canonicalization; "
                "canonical edges are evidence-bearing Claims (ADR-0021)"
            ),
        )
    )


def _render_canonical_page_markdown(
    *,
    title: str,
    tags: list[str],
    summary: str | None,
    aliases: list[str],
    lifecycle: str,
    visibility: str,
    synthetic: bool,
    sources: list[Source],
    body: str,
    review_after: str | None = None,
    okf_exchange: Mapping[str, Any] | None = None,
) -> str:
    """Render canonical Lumio frontmatter plus the unchanged body.

    Exchange-only fields (OKF ``type``, ``resource``, ``timestamp``, the
    ``lumio`` profile identification) are absent. Tags are always present so an
    empty list surfaces as an explicit, reviewable blocking issue rather than a
    missing field. The body is appended verbatim.
    """
    lines: list[str] = ["---"]
    lines.append(f"title: {_yaml_scalar(title)}")
    if tags:
        lines.append("tags:")
        for tag in tags:
            lines.append(f"  - {_yaml_scalar(tag)}")
    else:
        lines.append("tags: []")
    if summary is not None:
        lines.append(f"summary: {_yaml_scalar(summary)}")
    if aliases:
        lines.append("aliases:")
        for alias in aliases:
            lines.append(f"  - {_yaml_scalar(alias)}")
    lines.append(f"lifecycle: {_yaml_scalar(lifecycle)}")
    lines.append(f"visibility: {_yaml_scalar(visibility)}")
    if review_after is not None:
        lines.append(f"review_after: {_yaml_scalar(review_after)}")
    lines.append(f"synthetic: {'true' if synthetic else 'false'}")
    if sources:
        lines.append("sources:")
        for source in sources:
            lines.append(f"  - id: {_yaml_scalar(source.id)}")
            lines.append(f"    title: {_yaml_scalar(source.title)}")
            if source.url is not None:
                lines.append(f"    url: {_yaml_scalar(source.url)}")
    if okf_exchange:
        lines.extend(_p3_yaml_block({"okf_exchange": okf_exchange}, ""))
    lines.append("---")
    return "\n".join(lines) + body


def _parse_okf_page(
    rel: str,
    text: str,
    bundle_identity: str,
    bundle_origin: str | None,
    bundle_paths: set[str],
    diagnostics: list[OkfImportDiagnostic],
    parsing_policy: _ImportParsingPolicy,
) -> OkfImportPage:
    """Parse one OKF Markdown document into a proposed Compiled Page.

    Standard OKF fields map onto canonical Lumio fields. A recognized
    ``lumio`` extension for the selected profile overrides the safe generic
    defaults with its aliases, lifecycle, visibility, synthetic status, sources,
    and relationships; any key it carries beyond the recognized set is dropped
    with a diagnostic stating the profile does not promise persistent lossless
    round-tripping. An unsupported or unidentified profile is parsed for
    preview only and recorded as a blocking outcome. Otherwise the page
    defaults to draft / internal / non-synthetic with deterministic Source
    provenance. Profile 2 also maps OKF v0.2 standard ``sources`` onto
    canonical Sources. A missing title yields a reviewable candidate from the
    first level-one heading or the humanized filename stem. Exchange-only OKF
    ``type``, ``resource``, and legacy ``timestamp`` are dropped, and broken
    internal body links are reported as warnings that never become typed
    Relationships.
    """
    try:
        data, body, _ = _parse_frontmatter(text, Path(rel))
    except FrontmatterError:
        data = {}
        body = text
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="frontmatter",
                severity="warning",
                message="document has no usable frontmatter; treating text as body",
            )
        )

    supported_profile_version = (
        OKF_PROFILE2_VERSION
        if parsing_policy is _ImportParsingPolicy.GENERIC_OKF_V2
        else OKF_PROFILE_VERSION
    )
    profile_name = (
        OKF_PROFILE2_NAME
        if parsing_policy is _ImportParsingPolicy.GENERIC_OKF_V2
        else OKF_PROFILE_NAME
    )
    classification = _classify_lumio_extension(
        data.get("lumio"),
        supported_profile_version=supported_profile_version,
    )
    lumio_candidate = data.get("lumio")
    lumio_raw: dict[str, Any] = (
        lumio_candidate
        if classification == "recognized" and isinstance(lumio_candidate, dict)
        else {}
    )

    # Title: OKF title, else first level-one heading, else humanized filename.
    title = str(data.get("title") or "").strip() or None
    if title is None:
        heading = _first_level_one_heading(body)
        if heading:
            title = heading
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="title",
                    severity="mapped",
                    message=(
                        "missing title; derived reviewable candidate from the "
                        "first level-one heading"
                    ),
                )
            )
        else:
            title = _humanize_filename_stem(rel)
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="title",
                    severity="mapped",
                    message=(
                        "missing title and level-one heading; derived reviewable "
                        "candidate from the filename stem"
                    ),
                )
            )

    summary = _okf_description(data, parsing_policy)
    if summary is not None:
        summary_key = (
            "summary"
            if parsing_policy is _ImportParsingPolicy.EXTERNAL_COMPILED_MARKDOWN
            and str(data.get("summary") or "").strip()
            else "description"
        )
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind=summary_key,
                severity="mapped",
                message=(
                    "external 'summary' mapped to canonical summary"
                    if summary_key == "summary"
                    else "OKF 'description' mapped to canonical summary"
                ),
            )
        )
    tags = _as_string_list(data.get("tags"))
    okf_v2_sources = (
        _as_okf_v2_sources(rel, data.get("sources"), diagnostics)
        if parsing_policy is _ImportParsingPolicy.GENERIC_OKF_V2
        else []
    )

    if classification == "recognized":
        aliases = _as_string_list(lumio_raw.get("aliases"))
        lifecycle = str(lumio_raw.get("lifecycle") or "").strip() or "draft"
        visibility = str(lumio_raw.get("visibility") or "").strip() or "internal"
        synthetic = bool(lumio_raw.get("synthetic"))
        sources = _as_sources(lumio_raw.get("sources"))
        _diagnose_dropped_relationships(rel, lumio_raw.get("relationships"), diagnostics)
        # The profile identification block (profile, profile_version,
        # okf_version, okf_pin) is recognized identification, not an unknown
        # producer extension; only keys beyond the identification block and the
        # recognized semantic keys are diagnosed and dropped.
        for key in lumio_raw:
            if key in _LUMIO_IDENTIFICATION_KEYS or key in _RECOGNIZED_LUMIO_KEYS:
                continue
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="extension-key",
                    severity="dropped",
                    message=(
                        f"producer extension key {key!r} is not recognized by "
                        f"{profile_name}; dropped at canonicalization. {profile_name} "
                        "does not promise persistent lossless round-tripping of "
                        "unknown producer extensions."
                    ),
                )
            )
    else:
        if parsing_policy is _ImportParsingPolicy.EXTERNAL_COMPILED_MARKDOWN:
            aliases = _as_string_list(data.get("aliases"))
            lifecycle = str(data.get("lifecycle") or "").strip() or "draft"
            visibility = str(data.get("visibility") or "").strip() or "internal"
            raw_synthetic = data.get("synthetic")
            synthetic = raw_synthetic if isinstance(raw_synthetic, bool) else False
            sources = _as_sources(data.get("sources"))
            _diagnose_dropped_relationships(rel, data.get("relationships"), diagnostics)
        else:
            aliases = []
            lifecycle = "draft"
            visibility = "internal"
            synthetic = False
            sources = okf_v2_sources
        if classification == "unsupported-profile":
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="profile",
                    severity="blocking",
                    message=(
                        "lumio extension declares an unsupported or unidentified "
                        "profile; parsed for preview only. Explicit supported-"
                        "profile selection or Maintainer approval is required "
                        "before canonical publication."
                    ),
                )
            )
        elif classification == "producer-extension":
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="extension",
                    severity="dropped",
                    message=(
                        f"lumio extension is not a recognized {profile_name} block; "
                        "treated as a producer extension and dropped at "
                        f"canonicalization. {profile_name} does not promise persistent "
                        "lossless round-tripping of unknown producer extensions."
                    ),
                )
            )

    imported_source = _imported_document_source(
        rel,
        bundle_identity,
        bundle_origin,
        parsing_policy,
    )
    if parsing_policy is _ImportParsingPolicy.EXTERNAL_COMPILED_MARKDOWN:
        if not synthetic:
            sources = [imported_source, *sources]
    elif classification != "recognized":
        sources = [imported_source, *sources]

    # Exchange-only OKF fields and unknown external metadata are disclosed at
    # canonicalization regardless of lumio classification.
    _diagnose_dropped_okf_fields(rel, data, diagnostics, parsing_policy)
    _diagnose_dropped_external_fields(rel, data, diagnostics, parsing_policy)
    # OKF v0.2 'stale_after' becomes a PROPOSED review_after with an
    # explicit mapped diagnostic (never silently trusted) only in Profile 2.
    review_after = None
    if parsing_policy is _ImportParsingPolicy.GENERIC_OKF_V2:
        review_after = _okf_stale_after_to_review_after(rel, data.get("stale_after"), diagnostics)
        _diagnose_profile2_standard_fields(rel, data, body, diagnostics)

    # Broken internal body links are warnings and never Relationships.
    _diagnose_broken_body_links(rel, body, bundle_paths, diagnostics)

    markdown = _render_canonical_page_markdown(
        title=title,
        tags=tags,
        summary=summary,
        aliases=aliases,
        lifecycle=lifecycle,
        visibility=visibility,
        synthetic=synthetic,
        sources=sources,
        body=body,
        review_after=review_after,
    )
    diagnostics.append(
        OkfImportDiagnostic(
            path=rel,
            kind="page",
            severity="accepted",
            message="document accepted as a proposed Compiled Page",
        )
    )
    return OkfImportPage(relative_path=rel, title=title, markdown=markdown)


def _import_markdown_tree(
    bundle_path: str | Path,
    bundle_origin: str | None,
    parsing_policy: _ImportParsingPolicy,
) -> OkfProfile1Import:
    """Parse a safe OKF directory tree into proposed pages.

    The importer scans the actual bundle tree (never trusting an imported
    bundle tree (never trusting an imported ``index.md`` as authoritative
    inventory), classifies each Markdown document by reserved basename, and maps
    the standard OKF fields onto proposed Compiled Pages with safe generic
    defaults. It is pure (it reads the bundle directory but performs no
    Knowledge Base mutation) and deterministic: identical bundles yield
    identical proposed pages.

    ``bundle_origin`` is an optional known URL identifying the bundle; it may
    become the Source URL for generic pages. OKF ``resource`` is never used as
    provenance. The result feeds the ordinary Ingest Proposal workflow
    (:func:`lumio.ingest.create_okf_import_proposal`), which supplies the diff,
    validation report, Blast Radius, affected pages, and blocked state.
    """
    root = Path(bundle_path).resolve()
    if not root.exists():
        raise OkfImportError(f"bundle path does not exist: {bundle_path}")
    if not root.is_dir():
        raise OkfImportError(f"bundle path is not a directory: {bundle_path}")

    markdown_files, skipped = _scan_okf_bundle(root)
    identity_entries = [(rel, path.read_bytes()) for rel, path in markdown_files]
    bundle_identity = _okf_bundle_identity(identity_entries)
    bundle_paths = {rel for rel, _ in markdown_files}

    diagnostics: list[OkfImportDiagnostic] = []
    proposed: list[OkfImportPage] = []
    nav_count = 0
    log_count = 0
    for rel, path in markdown_files:
        kind = _classify_okf_doc(rel)
        if kind == "navigation-index":
            nav_count += 1
            _record_reserved_artifact(
                rel,
                path,
                "index.md",
                "navigation input",
                "not proposed as a Compiled Page",
                diagnostics,
            )
            continue
        if kind == "log":
            log_count += 1
            _record_reserved_artifact(
                rel,
                path,
                "log.md",
                "preview-only exchange history",
                "not a Compiled Page or audit event",
                diagnostics,
            )
            continue
        if kind == "hot-index":
            _record_reserved_artifact(
                rel,
                path,
                "hot.md",
                "a reserved Hot Index artifact path",
                "a conflicting path that is not proposed as a Compiled Page",
                diagnostics,
            )
            continue

        text = path.read_text(encoding="utf-8")
        proposed.append(
            _parse_okf_page(
                rel,
                text,
                bundle_identity,
                bundle_origin,
                bundle_paths,
                diagnostics,
                parsing_policy,
            )
        )

    # Unsupported non-Markdown files are listed as skipped and surfaced as
    # ignored outcomes rather than silently dropped.
    for rel in skipped:
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="skipped",
                severity="ignored",
                message=(
                    "unsupported non-Markdown file listed as skipped; not "
                    "imported as a Compiled Page"
                ),
            )
        )

    if parsing_policy is _ImportParsingPolicy.GENERIC_OKF_V2:
        profile_metadata = (
            OKF_PROFILE2_NAME,
            OKF_PROFILE2_VERSION,
            OKF_V0_2_VERSION,
            OKF_V0_2_PIN,
        )
    else:
        profile_metadata = (
            OKF_PROFILE_NAME,
            OKF_PROFILE_VERSION,
            OKF_VERSION,
            OKF_V0_1_PIN,
        )
    profile, profile_version, okf_version, okf_pin = profile_metadata
    return OkfProfile1Import(
        profile=profile,
        profile_version=profile_version,
        okf_version=okf_version,
        okf_pin=okf_pin,
        bundle_identity=bundle_identity,
        proposed_pages=sorted(proposed, key=lambda page: page.relative_path),
        diagnostics=sorted(diagnostics, key=lambda d: (d.path, d.kind, d.severity, d.message)),
        navigation_index_count=nav_count,
        log_count=log_count,
        skipped_files=sorted(skipped),
    )


def import_okf_profile1(
    bundle_path: str | Path,
    bundle_origin: str | None = None,
) -> OkfProfile1Import:
    """Parse a generic OKF Profile 1 tree with safe canonical defaults."""
    return _import_markdown_tree(
        bundle_path,
        bundle_origin,
        _ImportParsingPolicy.GENERIC_OKF,
    )


def import_okf_profile2(
    bundle_path: str | Path,
    bundle_origin: str | None = None,
) -> OkfProfile2Import:
    """Parse a generic OKF Profile 2 tree with safe canonical defaults.

    OKF v0.2 standard ``sources`` map onto canonical Sources. Trust, freshness,
    status, credibility, and Attested Computation fields are recognized with
    explicit diagnostics but never auto-approve a page or execute code.
    """
    return _import_markdown_tree(
        bundle_path,
        bundle_origin,
        _ImportParsingPolicy.GENERIC_OKF_V2,
    )


# ---------------------------------------------------------------------------
# OKF Exchange Profile 3 import (ADR-0034 "Import"). Profiles 1 and 2 above are
# untouched. A bundle is untrusted input: only the safe inventory scan is read,
# path fields are resolved lexically against that inventory (never opened, never
# fetched), and no page is proposed approved, public or with accepted Claims.
# ---------------------------------------------------------------------------


class OkfProfile3Import(OkfProfile1Import, frozen=True):
    """The Profile 3 import: the Profile 1/2 fields plus ``bundle``.

    ``bundle`` is the proposed root exchange map (``okf_exchange.bundle`` in
    ``lumio.yaml``): the bundle-root frontmatter minus serializer-owned keys. It
    is returned for explicit retention; no Control File is created or rewritten.
    """

    bundle: dict[str, Any] = msgspec.field(default_factory=dict)


# Keys carrying Lumio meaning or authority; never retained from a bundle and
# never exported from reviewed exchange data (ADR-0034: data, not authority).
_P3_LUMIO_RESERVED_KEYS = frozenset(
    {
        "id",
        "summary",
        "aliases",
        "lifecycle",
        "visibility",
        "review_after",
        "claims",
        "synthetic",
        "entity_types",
        "ariadne_profile",
        "okf_exchange",
        "relationships",
        "lumio",
        "tier",
    }
)
# Page keys the Profile 3 serializer writes itself, or must not emit from exchange data.
_P3_SERIALIZER_PAGE_KEYS = frozenset(
    {
        "type",
        "title",
        "description",
        "tags",
        "status",
        "stale_after",
        "resource",
        "sources",
        "generated",
        "verified",
        "runtime",
        "parameters",
        "computation",
        "executor",
        "attester",
        "attestation",
        "timestamp",
        "superseded_by",
        OKF_PROFILE3_EXTENSION_KEY,
    }
)
# Source-entry keys mapped onto the canonical Source; the rest is retained.
_P3_SOURCE_MAPPED_KEYS = frozenset({"id", "title", "resource", "url"})
# x-lumio-profile keys the serializer writes; other nested keys are retained data.
_P3_EXTENSION_OWNED_KEYS = frozenset(
    {
        *_LUMIO_IDENTIFICATION_KEYS,
        *_RECOGNIZED_LUMIO_KEYS,
        "generated",
        "verified",
        "artifact",
        "version",
    }
)
_P3_KNOWN_STATUSES = frozenset({"draft", "stable", "deprecated"})


def _p3_present(value: Any) -> bool:
    """OKF v0.3 §11.2: null, "" and [] mean absent."""
    return value is not None and value != "" and value != []


def _p3_singleton_list(value: Any) -> list[Any]:
    """Accept one item as a singleton list (§11.2); drop absent entries."""
    if not _p3_present(value):
        return []
    items = value if isinstance(value, list) else [value]
    return [item for item in items if _p3_present(item)]


def _p3_declared_version(front: Mapping[str, Any]) -> str | None:
    """Return the bundle-root ``okf_version`` declaration as text, or None.

    A container is an invalid declaration and is never rendered.
    """
    value = front.get("okf_version")
    if isinstance(value, (Mapping, list, tuple)):
        return "<not a scalar>"
    return str(value).strip() if _p3_present(value) else None


def _p3_allows_root_fallback(declared: str | None) -> bool:
    """Root fallback for bare path fields applies only to <=0.2 or undeclared bundles."""
    if declared is None:
        return True
    try:
        return tuple(int(part) for part in declared.split(".")) <= (0, 2)
    except ValueError:
        return False


def _p3_import_path(
    rel: str,
    field: str,
    pointer: str,
    inventory: set[str],
    fallback: bool,
    diagnostics: list[OkfImportDiagnostic],
) -> str | None:
    """Map a path field to a root-relative ``/path``; URIs pass unchanged.

    Resolution is lexical against the safe inventory only: nothing is opened
    or fetched. A pointer leaving the root (also after percent-decoding) is
    dropped with a warning; a missing target keeps its file-relative meaning
    and is warned, never retargeted (except the <=0.2 bare-path root fallback).
    """
    if pointer.startswith("//") or _P3_URI_SCHEME_RE.match(pointer):
        return pointer
    target = _p3_lexical_target(pointer, _page_dir(rel))
    if target is None:
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind=field,
                severity="warning",
                message=f"{field} path leaves the bundle root; ignored and never read",
            )
        )
        return None
    if target in inventory:
        return f"/{target}"
    if fallback and not pointer.startswith("/"):
        root_target = _p3_lexical_target(pointer, "")
        if root_target is not None and root_target in inventory:
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind=field,
                    severity="mapped",
                    message=f"{field} path resolved from the bundle root (OKF <=0.2 fallback)",
                )
            )
            return f"/{root_target}"
    diagnostics.append(
        OkfImportDiagnostic(
            path=rel,
            kind=field,
            severity="warning",
            message=f"{field} path target is not in the bundle; kept file-relative",
        )
    )
    return f"/{target}"


def _p3_import_sources(
    rel: str,
    value: Any,
    inventory: set[str],
    fallback: bool,
    diagnostics: list[OkfImportDiagnostic],
) -> tuple[list[Source], list[dict[str, Any]], list[str]]:
    """Map OKF v0.3 sources to canonical Sources plus retained per-source extras.

    Extras are keyed by source ``id`` so they follow the same entry through a
    reorder; extras on an id-less or duplicate-id entry are kept unattached and
    flagged for review rather than misattached.
    """
    sources: list[Source] = []
    extras: list[dict[str, Any]] = []
    # Ambiguity is judged on the persisted (string) id: 7 and "7" are one identity.
    ids = [
        str(item["id"])
        for item in _p3_singleton_list(value)
        if isinstance(item, dict) and _p3_present(item.get("id"))
    ]
    # Id-less descriptors: one text used twice is one ambiguity case.
    # Keyed by list position: YAML aliases make two occurrences one object.
    bare_items = [
        (pos, item)
        for pos, item in enumerate(_p3_singleton_list(value))
        if isinstance(item, dict)
        and not _p3_present(item.get("id"))
        and isinstance(item.get("resource"), str)
    ]
    bare = [item["resource"] for _, item in bare_items]

    def identity(item: dict[str, Any]) -> tuple[str, str, str]:
        # Text, then title, then the other retained fields in key order: ties between
        # same-text sources never depend on the bundle order.
        rest = sorted((str(k), repr(v)) for k, v in item.items() if k not in {"resource", "title"})
        return item["resource"], str(item.get("title", "")), repr(rest)

    # Generated ids are allocated in that identity order, so which source gets which
    # id never depends on the order of the bundle.
    assigned: dict[int, str] = {}  # list position -> id
    reserved = set(ids)
    for pos, item in sorted(bare_items, key=lambda pi: identity(pi[1])):
        text = item["resource"]
        candidate, n = text, 1
        while candidate in reserved:
            n += 1
            candidate = f"{text}#{n}"
        reserved.add(candidate)
        assigned[pos] = candidate
    generated_ids: list[str] = []
    warned: set[str] = set()
    for pos, item in enumerate(_p3_singleton_list(value)):
        if not isinstance(item, dict):
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="sources",
                    severity="warning",
                    message="source entry is not a mapping; ignored",
                )
            )
            continue
        resource = item.get("resource")
        if not isinstance(resource, str) or not resource.strip():
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="sources",
                    severity="warning",
                    message="source entry has no required 'resource'; ignored",
                )
            )
            continue
        source_id = str(item["id"]) if _p3_present(item.get("id")) else ""
        raw_resource = resource
        resource = resource.strip()
        # A resource is a path only when it is a URI or resolves to a bundle file;
        # anything else is a scope descriptor (§5.1): text, re-exported verbatim.
        target = _p3_lexical_target(resource, _page_dir(rel))
        root_target = None if resource.startswith("/") else _p3_lexical_target(resource, "")
        uri = resource.startswith("//") or bool(_P3_URI_SCHEME_RE.match(resource))
        descriptor = not uri and target is not None and target not in inventory
        if descriptor and not (fallback and root_target in inventory):
            if root_target in inventory:
                diagnostics.append(
                    OkfImportDiagnostic(
                        path=rel,
                        kind="sources",
                        severity="warning",
                        message="sources path resolves only from the bundle root, which "
                        "OKF v0.3 does not allow; kept as given, not retargeted",
                    )
                )
            # Whitespace is never path-like: OKF §6 requires spaces in a path to be encoded.
            if (
                fallback
                and not any(ch.isspace() for ch in raw_resource)
                and ("/" in raw_resource or _P3_FILE_EXTENSION_RE.search(raw_resource))
            ):
                diagnostics.append(
                    OkfImportDiagnostic(
                        path=rel,
                        kind="sources",
                        severity="warning",
                        message=f"sources path {raw_resource!r} is found neither next to the "
                        "page nor at the bundle root; kept as given",
                    )
                )
            url = None
        else:
            descriptor = False
            url = _p3_import_path(rel, "sources", resource, inventory, fallback, diagnostics)
            if url is None:
                continue  # leaves the bundle root: the whole entry is dropped (warned)
        ambiguous = False
        if descriptor and not source_id:
            # An id-less descriptor is its own id unless the page already uses that
            # id (explicitly or derived); then the first free ``<text>#<n>``, n >= 2.
            ambiguous = bare.count(raw_resource) > 1
            source_id = assigned[pos]
            generated_ids.append(source_id)
        sources.append(
            Source(
                id=source_id,
                title=str(item["title"]) if _p3_present(item.get("title")) else "",
                url=url,
            )
        )
        extra = {
            key: entry
            for key, entry in item.items()
            if key not in _P3_SOURCE_MAPPED_KEYS and _p3_present(entry)
        }
        if descriptor:
            extra["resource"] = raw_resource
        if not extra:
            continue
        if ambiguous:
            # The descriptor stays on its own source; other extras attach to neither.
            extras.append({"id": source_id, "resource": extra.pop("resource")})
        if ambiguous or not source_id or ids.count(source_id) > 1:
            if not ambiguous or raw_resource not in warned:
                warned.add(raw_resource)
                diagnostics.append(
                    OkfImportDiagnostic(
                        path=rel,
                        kind="sources",
                        severity="warning",
                        message=(
                            "source metadata cannot be attached to one entry (missing or "
                            "duplicate id); retained unattached for review"
                        ),
                    )
                )
            if extra:
                extras.append(extra)
            continue
        extras.append({"id": source_id, **extra})
    return sources, extras, generated_ids


def _p3_retain_page_fields(
    rel: str,
    data: dict[str, Any],
    inventory: set[str],
    fallback: bool,
    diagnostics: list[OkfImportDiagnostic],
) -> tuple[dict[str, Any], str | None]:
    """Return the retained ``okf_exchange.frontmatter`` and a proposed ``review_after``."""
    retained: dict[str, Any] = {}
    review_after: str | None = None
    for key, value in data.items():
        if key in {"title", "description", "tags", "sources"} or not _p3_present(value):
            continue
        if key in _P3_LUMIO_RESERVED_KEYS:
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="external-key",
                    severity="dropped",
                    message=f"reserved Lumio key {key!r} grants nothing on import; dropped",
                )
            )
            continue
        if key == OKF_PROFILE3_EXTENSION_KEY:
            if isinstance(value, dict):
                nested = {
                    k: v
                    for k, v in value.items()
                    if k not in _P3_EXTENSION_OWNED_KEYS and _p3_present(v)
                }
                if nested:
                    retained[key] = nested
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="extension",
                    severity="warning",
                    message=(
                        "x-lumio-profile lifecycle, visibility and synthetic are not "
                        "applied; the page is proposed draft/internal for review"
                    ),
                )
            )
            continue
        if key == "stale_after":
            if isinstance(value, _datetime_cls) or (
                isinstance(value, str) and not _P3_DATE_RE.match(value.strip())
            ):
                retained[key] = value  # a full instant or malformed value: data, never fresh
            else:
                review_after = _okf_stale_after_to_review_after(rel, value, diagnostics)
                if review_after is None:
                    retained[key] = value
            continue
        if key == "verified":
            checks = []
            for check in _p3_singleton_list(value):
                if isinstance(check, dict) and all(_p3_present(check.get(k)) for k in ("by", "at")):
                    checks.append(check)
                else:
                    diagnostics.append(
                        OkfImportDiagnostic(
                            path=rel,
                            kind="verified",
                            severity="warning",
                            message="verified entry lacks required 'by'/'at'; ignored",
                        )
                    )
            if checks:
                retained[key] = checks
            continue
        if key == "parameters":
            params = []
            for param in _p3_singleton_list(value):
                if isinstance(param, dict) and all(
                    _p3_present(param.get(k)) for k in ("name", "type")
                ):
                    params.append(param)
                else:
                    diagnostics.append(
                        OkfImportDiagnostic(
                            path=rel,
                            kind="parameters",
                            severity="warning",
                            message="parameter lacks required 'name'/'type'; ignored",
                        )
                    )
            if params:
                retained[key] = params
            continue
        if key in {"executor", "attester"} and isinstance(value, dict):
            nested = dict(value)
            pointer = nested.pop("resource", None)
            if isinstance(pointer, str) and pointer.strip():
                field = f"{key}.resource"
                resolved = _p3_import_path(
                    rel, field, pointer.strip(), inventory, fallback, diagnostics
                )
                if resolved is not None:
                    nested = {"resource": resolved, **nested}
            if nested:
                retained[key] = nested
            continue
        if key in {"resource", "superseded_by"} and isinstance(value, str):
            pointer = _p3_import_path(rel, key, value.strip(), inventory, fallback, diagnostics)
            if pointer is not None:
                retained[key] = pointer
            continue
        if key == "status" and str(value) not in _P3_KNOWN_STATUSES:
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="status",
                    severity="warning",
                    message=f"unknown OKF status {value!r} kept raw; treated as non-current",
                )
            )
        retained[key] = value
    return retained, review_after


def _p3_tags(value: Any) -> list[str]:
    """Tags as a list; a single string is one tag, never split on commas."""
    return [str(tag) for tag in _p3_singleton_list(value)]


def _parse_okf_page_profile3(
    rel: str,
    data: dict[str, Any],
    body: str,
    bundle_identity: str,
    bundle_origin: str | None,
    inventory: set[str],
    fallback: bool,
    diagnostics: list[OkfImportDiagnostic],
) -> OkfImportPage:
    """Map one typed OKF v0.3 concept to a proposed draft/internal Compiled Page."""
    data = _p3_bounded(
        data,
        lambda key: diagnostics.append(
            OkfImportDiagnostic(
                path=rel, kind="exchange", severity="warning", message=_p3_bound_message(key)
            )
        ),
    )
    title = str(data["title"]).strip() if _p3_present(data.get("title")) else ""
    if not title:
        title = _first_level_one_heading(body) or _humanize_filename_stem(rel)
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="title",
                severity="mapped",
                message="missing title; derived from the first H1 or the filename",
            )
        )
    description = data.get("description")
    summary = str(description).strip() if _p3_present(description) else None
    sources, source_extras, generated_ids = _p3_import_sources(
        rel, data.get("sources"), inventory, fallback, diagnostics
    )
    retained, review_after = _p3_retain_page_fields(rel, data, inventory, fallback, diagnostics)
    if source_extras:
        retained["sources"] = source_extras
    provenance = Source(id=f"okf-profile3:{bundle_identity}:{rel}", title=rel, url=bundle_origin)
    _diagnose_broken_body_links(rel, body, inventory, diagnostics, decode=True)
    # Owner decision 2026-11-29: bind imported events to the proposed body (the
    # exact text the page loader returns for this markdown, UTF-8, unnormalised).
    exchange: dict[str, Any] = {"frontmatter": retained} if retained else {}
    exchange["content_sha256"] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    if generated_ids:
        exchange["generated_source_ids"] = generated_ids
    markdown = _render_canonical_page_markdown(
        title=title,
        tags=_p3_tags(data.get("tags")),
        summary=summary or None,
        aliases=[],
        lifecycle="draft",
        visibility="internal",
        synthetic=False,
        sources=[provenance, *sources],
        body=body,
        review_after=review_after,
        okf_exchange=exchange,
    )
    diagnostics.append(
        OkfImportDiagnostic(
            path=rel,
            kind="page",
            severity="accepted",
            message="typed OKF concept proposed as a draft/internal Compiled Page",
        )
    )
    return OkfImportPage(relative_path=rel, title=title, markdown=markdown)


def _p3_read_frontmatter(raw: bytes, path: Path) -> tuple[dict[str, Any], str] | str:
    """Decode a bundle document: ``(frontmatter, body)``, or the reason it is unreadable.

    A document without frontmatter has an empty mapping; that is not unreadable.
    """
    try:
        text = raw.decode("utf-8")
        if not text.startswith("---"):
            return {}, ""
        data, body, _line = _parse_frontmatter(text, path, _p3_decode_yaml)
    except (FrontmatterError, UnicodeDecodeError) as exc:
        return str(exc).splitlines()[0][:200]
    return data, body


def _okf_root_frontmatter(
    root: Path, markdown_files: list[tuple[str, Path]]
) -> dict[str, Any] | str:
    """Return the bundle-root ``index.md`` frontmatter (``{}`` if absent), or why unreadable."""
    for rel, path in markdown_files:
        if rel.lower() == NAV_INDEX_BASENAME:
            decoded = _p3_read_frontmatter(path.read_bytes(), path)
            return decoded if isinstance(decoded, str) else decoded[0]
    return {}


def import_okf_profile3(
    bundle_path: str | Path,
    bundle_origin: str | None = None,
) -> OkfProfile3Import:
    """Parse an OKF v0.3 (or earlier, §12.1) bundle into reviewable proposals.

    Only non-reserved ``.md`` files with a non-empty string ``type`` are concepts.
    Every proposal is draft/internal/non-synthetic; foreign keys and typed values
    are retained in the page's ``okf_exchange.frontmatter`` and the root map in
    :attr:`OkfProfile3Import.bundle`. Nothing outside the bundle root is read and
    nothing is fetched or executed.
    """
    root = Path(bundle_path).resolve()
    if not root.exists():
        raise OkfImportError(f"bundle path does not exist: {bundle_path}")
    if not root.is_dir():
        raise OkfImportError(f"bundle path is not a directory: {bundle_path}")
    markdown_files, skipped = _scan_okf_bundle(root)
    texts = {rel: path.read_bytes() for rel, path in markdown_files}
    bundle_identity = _okf_bundle_identity(list(texts.items()))
    inventory = {rel for rel, _ in markdown_files} | set(skipped)
    diagnostics: list[OkfImportDiagnostic] = []
    root_front = _okf_root_frontmatter(root, markdown_files)
    if isinstance(root_front, str):
        diagnostics.append(
            OkfImportDiagnostic(
                path=NAV_INDEX_BASENAME,
                kind="frontmatter",
                severity="warning",
                message=f"root frontmatter cannot be decoded ({root_front}); root map not retained",
            )
        )
        root_front = {}
    fallback = _p3_allows_root_fallback(_p3_declared_version(root_front))

    proposed: list[OkfImportPage] = []
    nav_count = log_count = 0
    for rel, path in markdown_files:
        kind = _classify_okf_doc(rel)
        if kind == "hot-index":
            _record_reserved_artifact(
                rel,
                path,
                "hot.md",
                "a reserved Hot Index artifact path",
                "a conflicting path that is not proposed as a Compiled Page",
                diagnostics,
            )
            continue
        if kind in {"navigation-index", "log"} or any(
            part.startswith(".") for part in PurePosixPath(rel).parts
        ):
            nav_count += kind == "navigation-index"
            log_count += kind == "log"
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="reserved-artifact" if kind != "page" else "dot-path",
                    severity="ignored",
                    message="index, log or dot path; never a concept or an authority",
                )
            )
            continue
        decoded = _p3_read_frontmatter(texts[rel], path)
        if isinstance(decoded, str):
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="frontmatter",
                    severity="warning",
                    message=f"frontmatter cannot be decoded ({decoded}); not proposed",
                )
            )
            continue
        data, body = decoded
        okf_type = data.get("type")
        if not isinstance(okf_type, str) or not okf_type.strip():
            diagnostics.append(
                OkfImportDiagnostic(
                    path=rel,
                    kind="type",
                    severity="ignored",
                    message="Markdown without a non-empty string 'type' is not a concept",
                )
            )
            continue
        proposed.append(
            _parse_okf_page_profile3(
                rel, data, body, bundle_identity, bundle_origin, inventory, fallback, diagnostics
            )
        )
    for rel in skipped:
        diagnostics.append(
            OkfImportDiagnostic(
                path=rel,
                kind="skipped",
                severity="ignored",
                message="non-Markdown asset; available for path lookup, never a page",
            )
        )
    root_front = _p3_bounded(
        root_front,
        lambda key: diagnostics.append(
            OkfImportDiagnostic(
                path=NAV_INDEX_BASENAME,
                kind="exchange",
                severity="warning",
                message=_p3_bound_message(key),
            )
        ),
    )
    bundle = {
        key: value
        for key, value in root_front.items()
        if key not in _P3_RESERVED_ROOT_KEYS and _p3_present(value)
    }
    # Foreign children of the root extension block stay at their level.
    root_extension = {
        key: value
        for key, value in _p3_extras(
            root_front.get(OKF_PROFILE3_EXTENSION_KEY), _P3_EXTENSION_OWNED_KEYS
        ).items()
        if _p3_present(value)
    }
    if root_extension:
        bundle[OKF_PROFILE3_EXTENSION_KEY] = root_extension
    return OkfProfile3Import(
        profile=OKF_PROFILE3_NAME,
        profile_version=OKF_PROFILE3_VERSION,
        okf_version=OKF_V0_3_VERSION,
        okf_pin=OKF_V0_3_PIN,
        bundle_identity=bundle_identity,
        proposed_pages=sorted(proposed, key=lambda page: page.relative_path),
        diagnostics=sorted(diagnostics, key=lambda d: (d.path, d.kind, d.severity, d.message)),
        navigation_index_count=nav_count,
        log_count=log_count,
        skipped_files=sorted(skipped),
        bundle=bundle,
    )


def _okf_root_markers(front: Mapping[str, Any]) -> tuple[list[int], bool]:
    """Return the profile versions both root marker namespaces declare, and whether one is invalid.

    A namespace without ``profile_version`` is absent; a non-mapping block or a
    non-integer version is invalid, never absent.
    """
    versions: list[int] = []
    invalid = False
    for key in (OKF_PROFILE3_EXTENSION_KEY, "lumio"):
        if key not in front:
            continue
        block = front[key]
        if not isinstance(block, dict):
            invalid = True
            continue
        if "profile_version" not in block:
            continue
        version = block["profile_version"]
        if isinstance(version, int) and not isinstance(version, bool):
            versions.append(version)
        else:
            invalid = True
    return versions, invalid


def import_okf(
    bundle_path: str | Path,
    bundle_origin: str | None = None,
) -> OkfProfile1Import:
    """Select the import profile from the bundle-root declaration (ADR-0034 Identity).

    ``okf_version`` "0.3" -> Profile 3, "0.2" -> Profile 2, "0.1" -> Profile 1;
    absent -> the recognized root profile marker, else Profile 1. A conflicting
    or unknown declaration yields a generic Profile 3 preview (draft/internal,
    no trusted Lumio fields) with a blocking diagnostic.
    """
    root = Path(bundle_path).resolve()
    if not root.is_dir():
        raise OkfImportError(f"bundle path is not a directory: {bundle_path}")
    markdown_files, _skipped = _scan_okf_bundle(root)
    front = _okf_root_frontmatter(root, markdown_files)
    # An unreadable root is not an absent declaration: it gets the generic preview.
    unreadable = isinstance(front, str)
    front = {} if isinstance(front, str) else front
    declared = "<unreadable root>" if unreadable else _p3_declared_version(front)
    markers, invalid = _okf_root_markers(front)
    marker = markers[0] if markers else None
    by_version = {"0.1": 1, "0.2": 2, "0.3": 3}
    selected = by_version.get(declared) if declared is not None else marker or 1
    readers = {1: import_okf_profile1, 2: import_okf_profile2, 3: import_okf_profile3}
    agreed = not invalid and all(value == selected for value in markers)
    if selected in readers and agreed:
        return readers[selected](bundle_path, bundle_origin)
    preview = import_okf_profile3(bundle_path, bundle_origin)
    notice = OkfImportDiagnostic(
        path=NAV_INDEX_BASENAME,
        kind="profile",
        severity="blocking",
        message=(
            f"unknown or conflicting OKF declaration (okf_version={declared!r}, "
            f"profile markers={markers!r}, invalid marker={invalid}); generic preview only"
        ),
    )
    return msgspec.structs.replace(preview, diagnostics=[notice, *preview.diagnostics])


def import_external_compiled_markdown(
    source_path: str | Path,
    source_origin: str | None = None,
) -> OkfProfile1Import:
    """Parse any external compiled-Markdown directory through Profile 1 import.

    This is a source-shape adapter, not a producer-specific importer: it uses
    the same safe tree scan, reserved-artifact classification, canonical page
    rendering, diagnostics, and deterministic bundle identity as generic OKF
    import. It performs no Knowledge Base mutation.
    """
    return _import_markdown_tree(
        source_path,
        source_origin,
        _ImportParsingPolicy.EXTERNAL_COMPILED_MARKDOWN,
    )
