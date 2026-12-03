"""The private profile pair of one project (spec 0040 §3.2.2, owner decision).

The Lumio-schema profile (``~/.config/ariadne/<uuid>.json``) stays exactly as the SDK
defines it. Ariadne's own settings live in the sibling ``<uuid>.ariadne.json``:
publication destination, default Visibility Scope and run-log defaults. Both files are
created atomically with mode 0600 (no chmod-after-write window); their paths are
recorded in ``.ariadne/profile.json`` so ``status`` and ``approve`` find them without
guessing. A missing or invalid sibling refuses, naming the file — never silent
defaults at approval time.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import uuid
from pathlib import Path

from ariadne import proposals

SIBLING_VERSION = 1
_KEYS = frozenset({"schema_version", "publication_destination", "visibility_scope", "run_log"})
_RUN_LOG_KEYS = frozenset({"enabled", "retention_days"})
RECORD_REL = proposals.ARIADNE_STATE_DIR / "profile.json"
TARGET_REL = proposals.ARIADNE_STATE_DIR / "target.json"
_TARGET_LOCK_REL = proposals.LOCKS_REL / "target.lock"
_TARGET_DECLARATION = (
    "checkout",
    "knowledge_base",
    "lumio_profile",
    "ariadne_settings",
    "profile",
    "publication_destination",
    "visibility_scope",
)


class ProfileError(ValueError):
    """A missing or invalid private profile pair."""


def config_dir() -> Path:
    return Path.home() / ".config" / "ariadne"


def write_private(path: Path, text: str) -> None:
    """Publish ``text`` at ``path`` so a crash can never leave a partial file: write a temp
    file in the same directory created ``O_CREAT|O_EXCL`` with mode 0600 from the first byte,
    fsync it, then ``link`` it into place — which refuses if the target already exists (an
    existing file is never replaced)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.link(tmp, path)  # FileExistsError when the target exists: never replaces
    finally:
        tmp.unlink(missing_ok=True)
    proposals._fsync_path(path.parent)


def sibling_path(lumio_profile: Path) -> Path:
    return lumio_profile.with_name(f"{lumio_profile.stem}.ariadne.json")


def default_sibling(identifier: str) -> dict:
    return {
        "schema_version": SIBLING_VERSION,
        "publication_destination": str(
            Path.home() / ".local" / "share" / "ariadne" / "published" / identifier
        ),
        "visibility_scope": ["public"],
        "run_log": {"enabled": True, "retention_days": 90},
    }


def new_identifier() -> str:
    return str(uuid.uuid4())


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict:
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ProfileError("duplicate key in private settings")
    return values


def load_sibling(path: Path) -> dict:
    """The strictly validated Ariadne-owned settings (unknown keys refuse)."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)
    except FileNotFoundError:
        raise ProfileError(
            f"{path}: the Ariadne private settings file is missing — re-run 'ariadne init' "
            "or restore it; approval never falls back to defaults"
        ) from None
    except (OSError, ValueError) as exc:
        raise ProfileError(f"{path}: unreadable Ariadne private settings ({exc})") from None
    if not isinstance(raw, dict) or set(raw) != _KEYS:
        raise ProfileError(
            f"{path}: the Ariadne private settings must have exactly the keys {sorted(_KEYS)}"
        )
    run_log = raw["run_log"]
    scope = raw["visibility_scope"]
    destination = raw["publication_destination"]
    if type(raw["schema_version"]) is not int or raw["schema_version"] != SIBLING_VERSION:
        raise ProfileError(f"{path}: schema_version must be {SIBLING_VERSION}")
    if not isinstance(destination, str) or not Path(destination).is_absolute():
        raise ProfileError(f"{path}: publication_destination must be an absolute path")
    if not (isinstance(scope, list) and scope and all(isinstance(s, str) and s for s in scope)):
        raise ProfileError(f"{path}: visibility_scope must be a non-empty list of strings")
    if (
        not isinstance(run_log, dict)
        or set(run_log) != _RUN_LOG_KEYS
        or not isinstance(run_log["enabled"], bool)
        or type(run_log["retention_days"]) is not int
        or run_log["retention_days"] < 1
    ):
        raise ProfileError(
            f"{path}: run_log must be {{enabled: bool, retention_days: positive int}}"
        )
    return raw


def record(project: Path, lumio_profile: Path, sibling: Path) -> None:
    """Record both paths in ``.ariadne/profile.json``: published no-replace (``O_EXCL`` temp,
    fsync, ``link``), so an existing record — even a dangling symlink, or one created after
    the preflight — is never replaced."""
    path = project / RECORD_REL
    if path.exists() or path.is_symlink():
        raise ValueError(f"{path}: a private profile record already exists — never replaced")
    text = (
        json.dumps({"lumio_profile": str(lumio_profile), "ariadne_settings": str(sibling)}) + "\n"
    )
    try:
        write_private(path, text)
    except FileExistsError:
        raise ValueError(
            f"{path}: a private profile record already exists — never replaced"
        ) from None


def load(project: Path) -> dict:
    """The validated settings of ``project`` plus both recorded paths."""
    path = project / RECORD_REL
    try:
        rec = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_pairs)
        if not isinstance(rec, dict) or set(rec) != {"lumio_profile", "ariadne_settings"}:
            raise ProfileError("expected exactly the two profile locators")
        lumio, sibling = Path(rec["lumio_profile"]), Path(rec["ariadne_settings"])
        if not lumio.is_absolute() or not sibling.is_absolute():
            raise ProfileError("both profile locators must be absolute")
    except FileNotFoundError:
        raise ProfileError(
            f"{path}: no private profile is recorded for this project — run 'ariadne init'"
        ) from None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ProfileError(f"{path}: unreadable profile record ({exc})") from None
    settings = load_sibling(sibling)
    if not lumio.is_file():
        raise ProfileError(f"{lumio}: the Lumio private profile is missing")
    return {**settings, "lumio_profile": str(lumio), "ariadne_settings": str(sibling)}


def _target_inventory(project: Path) -> dict:
    """Load the local declarations and sealed history without constructing a backend."""
    import msgspec
    from lumio_wiki.git_authoring import PRIVATE_OPERATIONS_DIR
    from lumio_wiki.location import PublishedFilesystemLocation
    from lumio_wiki.private_profile import load_private_profile
    from lumio_wiki.source_inspection import read_local_published_bindings

    from ariadne import admission, lumio_context

    proposals._require_repo(project)
    proposals.refuse_unsupported_project(project)
    proposals._refuse_symlinked_component(project, RECORD_REL)
    selector = lumio_context.selector(project)
    if selector is None:
        raise ProfileError("a retention target needs an adopted Knowledge Base selector")
    settings = load(project)
    kb = (project / selector["subtree"]).resolve(strict=True)
    lumio = Path(settings["lumio_profile"]).resolve(strict=True)
    sibling = Path(settings["ariadne_settings"]).resolve(strict=True)
    destination = Path(settings["publication_destination"]).resolve()
    profile = load_private_profile(lumio, kb_root=kb)
    if profile.retention != "required" or profile.namespace != selector["namespace"]:
        raise ProfileError("the target needs required retention for the selected namespace")

    registry = profile.source_registry / "sources.json"
    try:
        registry_digest = hashlib.sha256(registry.read_bytes()).hexdigest()
    except FileNotFoundError:
        registry_digest = None
    current_version = PublishedFilesystemLocation(destination).read_pointer()
    current = admission.load_current(project)
    served = (current or {}).get("bound_release") or {}
    history = []
    receipts = destination / PRIVATE_OPERATIONS_DIR / "receipts"
    for path in sorted(receipts.glob("*.json")):
        receipt, sealed = read_local_published_bindings(destination, path.stem)
        if sealed.namespace != profile.namespace:
            raise ProfileError("a publication receipt belongs to a different Knowledge Base")
        history.append({"receipt": msgspec.to_builtins(receipt), "bindings": sealed.bindings})
    return {
        "checkout": str(project),
        "knowledge_base": str(kb),
        "lumio_profile": str(lumio),
        "ariadne_settings": str(sibling),
        "profile": msgspec.to_builtins(profile, enc_hook=str),
        "publication_destination": str(destination),
        "visibility_scope": sorted(set(settings["visibility_scope"])),
        "registry_digest": registry_digest,
        "served_revision": current["commit"] if current else None,
        "served_version": (served.get("knowledge") or {}).get("published_version"),
        "active_version": current_version,
        "history": history,
    }


def _digest(document: dict) -> str:
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _declaration(inventory: dict) -> dict:
    return {key: inventory[key] for key in _TARGET_DECLARATION}


def _selection(project: Path) -> dict | None:
    proposals._refuse_symlinked_component(project, TARGET_REL)
    path = project / TARGET_REL
    entry = proposals._lstat(path)
    if entry is None:
        return None
    if not stat.S_ISREG(entry.st_mode) or stat.S_IMODE(entry.st_mode) != 0o600:
        raise ProfileError("the retention target selection is not a private regular file")
    try:
        selected = json.loads(path.read_bytes(), object_pairs_hook=_unique_pairs)
        pin = selected.pop("digest")
        if (
            set(selected) != {"schema_version", "generation", "mode", "declaration"}
            or type(selected["schema_version"]) is not int
            or selected["schema_version"] != 1
            or type(selected["generation"]) is not int
            or selected["generation"] < 1
            or selected["mode"] != "operator-only"
            or set(selected["declaration"]) != set(_TARGET_DECLARATION)
            or pin != _digest(selected)
        ):
            raise ValueError
    except (AttributeError, TypeError, ValueError, KeyError) as exc:
        raise ProfileError("the retention target selection requires operator resolution") from exc
    return {**selected, "digest": pin}


def inspect_target(project: Path) -> dict:
    selection = _selection(project)
    inventory = _target_inventory(project)
    if selection is not None and selection["declaration"] == _declaration(inventory):
        return {
            **inventory,
            "mode": selection["mode"],
            "confirmed": True,
            "previous_selection": selection,
        }
    return {**inventory, "mode": None, "confirmed": False, "previous_selection": selection}


def target_lock(project: Path):
    proposals._refuse_symlinked_component(project, _TARGET_LOCK_REL)
    return proposals._file_lock(project / _TARGET_LOCK_REL)


def configure_target(project: Path, stdin, display) -> dict:
    from lumio_wiki.mutation import mutation_lock

    from ariadne import approve, draft

    before = inspect_target(project)
    versions = {release["receipt"]["version"] for release in before["history"]}
    if (
        before["served_revision"]
        and before["served_version"] not in versions
        or before["active_version"]
        and before["active_version"] not in versions
    ):
        raise ProfileError("publication history cannot be verified; resolve it before confirming")
    display.write(json.dumps(before, indent=2) + "\n")
    display.write("Type operator-only to select offline local operation: ")
    display.flush()
    if stdin.readline().strip() != "operator-only":
        raise ProfileError("no operator-only target selected; nothing was changed")
    if not approve.ask(
        stdin,
        display,
        "Have you quiesced all writers and reviewed this exact target and its history?",
    ):
        raise ProfileError("retention target confirmation declined; nothing was changed")

    previous = before["previous_selection"]
    selected = {
        "schema_version": 1,
        "generation": previous["generation"] + 1 if previous else 1,
        "mode": "operator-only",
        "declaration": _declaration(before),
    }
    selected["digest"] = _digest(selected)
    with (
        target_lock(project),
        proposals._file_lock(project / proposals.LOCKS_REL / "project.lock"),
        mutation_lock(
            before["knowledge_base"],
            before["profile"]["source_registry"],
            before["publication_destination"],
        ),
    ):
        if inspect_target(project) != before:
            raise ProfileError("retention target or publication history changed during review")
        path = project / TARGET_REL
        if previous is None:
            write_private(path, json.dumps(selected, sort_keys=True) + "\n")
        else:
            draft._store_json(path, selected)
    return {"mode": selected["mode"], "confirmed": True, "digest": selected["digest"]}
