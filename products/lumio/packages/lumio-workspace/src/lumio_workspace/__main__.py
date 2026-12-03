"""Run the service or explicitly manage identities, credentials, and membership."""

from __future__ import annotations

import argparse
import json
import os
import sys

import msgspec
import uvicorn
from lumio_wiki.cli import _add_communities_commands, _communities_command
from lumio_wiki.composition import OptionalCapabilityError
from lumio_wiki.entity_resolution import _prepare_local_entity_vectors
from lumio_wiki.knowledge_base import KnowledgeBaseError
from lumio_wiki.location import PublishedFilesystemLocation
from lumio_wiki.mutation import mutation_lock

from .app import (
    WorkspaceConfig,
    WorkspaceError,
    _analytics_configured,
    _authorized_pages,
    _env_flag,
    _optional_path,
    _shared_audience_identity,
    _verify_admitted_version,
    create_app,
)
from .state import CAPABILITIES, Actor, WorkspaceState, local_actor


def _state(*, entra: bool = False) -> tuple[str, WorkspaceState, str]:
    workspace_id = os.environ.get("LUMIO_WORKSPACE_ID", "")
    tenant_id = os.environ.get("LUMIO_WORKSPACE_TENANT_ID", "")
    state_path = os.environ.get("LUMIO_WORKSPACE_STATE_PATH", "")
    if not workspace_id or not state_path or (entra and not tenant_id):
        raise ValueError(
            "membership commands require LUMIO_WORKSPACE_ID and "
            "LUMIO_WORKSPACE_STATE_PATH; Entra commands also require "
            "LUMIO_WORKSPACE_TENANT_ID"
        )
    return (
        workspace_id,
        WorkspaceState(
            state_path, db_wait_budget_enabled=_env_flag("LUMIO_WORKSPACE_DB_WAIT_BUDGET_ENABLED")
        ),
        tenant_id,
    )


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if (
        len(arguments) == 4
        and arguments[:3] == ["local-token", "revoke", "--credential-id"]
        and arguments[3].startswith("-")
        and arguments[3] not in {"-h", "--help"}
    ):
        # Argparse otherwise treats an issued leading-minus ID as another option.
        arguments[2:] = [f"--credential-id={arguments[3]}"]

    parser = argparse.ArgumentParser(prog="lumio-workspace")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve", help="run behind the configured private HTTPS boundary")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    commands.add_parser(
        "prepare-retrieval",
        help="build the optional authorized BM25 retrieval cache for the configured publication",
    )
    commands.add_parser(
        "prepare-entity-vectors", help="prepare Entity vectors for the admitted shared audience"
    )
    communities = commands.add_parser("communities", help="manage retained Community Reports")
    _add_communities_commands(communities, managed=True)
    for name in ("grant", "revoke"):
        command = commands.add_parser(name, help=f"{name} an explicit workspace capability")
        command.add_argument("--object-id", required=True, help="Entra object ID, never an email")
        command.add_argument(
            "--capability",
            choices=tuple(sorted(CAPABILITIES)),
            default="read",
        )

    local_user = commands.add_parser("local-user", help="create or disable a stable local user")
    local_user_commands = local_user.add_subparsers(dest="local_user_command", required=True)
    for name in ("create", "disable"):
        command = local_user_commands.add_parser(name)
        command.add_argument("--user-id", required=True)

    local_membership = commands.add_parser(
        "local-membership", help="manage membership independently of credentials"
    )
    local_membership_commands = local_membership.add_subparsers(
        dest="local_membership_command", required=True
    )
    for name in ("grant", "revoke"):
        command = local_membership_commands.add_parser(name)
        command.add_argument("--user-id", required=True)
        command.add_argument(
            "--capability",
            choices=tuple(sorted(CAPABILITIES)),
            default="read",
        )

    local_token = commands.add_parser(
        "local-token", help="issue or revoke a purpose-bound local credential"
    )
    local_token_commands = local_token.add_subparsers(dest="local_token_command", required=True)
    issue = local_token_commands.add_parser("issue")
    issue.add_argument("--user-id", required=True)
    issue.add_argument("--purpose", choices=("api", "browser"), required=True)
    issue.add_argument("--expires-at", type=int, required=True, help="Unix expiry in seconds")
    revoke_credential = local_token_commands.add_parser("revoke")
    revoke_credential.add_argument("--credential-id", required=True)

    args = parser.parse_args(arguments)
    if args.command == "serve":
        uvicorn.run(create_app(WorkspaceConfig.from_env()), host=args.host, port=args.port)
        return 0
    if args.command == "prepare-retrieval":
        # Operator-only: builds the derived BM25 cache from the configured
        # admitted publication into the private operational cache. Readers
        # never build indexes; a missing cache falls back to lexical truthfully.
        from .app import prepare_retrieval_cache

        print(prepare_retrieval_cache(WorkspaceConfig.from_env()))
        return 0
    if args.command == "prepare-entity-vectors":
        config = WorkspaceConfig.from_env()
        if _analytics_configured(config):
            parser.error("standalone Entity preparation is unavailable in an integrated workspace")
        if config.entity_policy_path is None:
            parser.error("prepare-entity-vectors needs LUMIO_WORKSPACE_ENTITY_POLICY_PATH")
        try:
            location = PublishedFilesystemLocation(
                config.published_path, version=config.published_version
            )
            version = location.version or location.read_pointer()
            if version is None:
                raise KnowledgeBaseError("no admitted Published Version")
            _verify_admitted_version(config, version)
            snapshot = PublishedFilesystemLocation(location.path, version=version).resolve()
            view = snapshot._authorized_view(
                _authorized_pages(snapshot), _shared_audience_identity()
            )
            manifest = _prepare_local_entity_vectors(
                view, store=config.entity_store, policy_path=config.entity_policy_path
            )
        except (
            ValueError,
            KnowledgeBaseError,
            OSError,
            OptionalCapabilityError,
            WorkspaceError,
        ) as exc:
            parser.error(str(exc))
        print(msgspec.json.encode(manifest).decode())
        return 0
    if args.command == "communities":
        config = WorkspaceConfig.from_env()
        if _analytics_configured(config):
            parser.error("standalone communities are unavailable in an integrated workspace")

        def resolve():
            snapshot = PublishedFilesystemLocation(
                config.published_path, version=config.published_version
            ).resolve()
            return snapshot._authorized_view(
                _authorized_pages(snapshot), _shared_audience_identity()
            )

        try:
            with mutation_lock(config.published_path, config.report_store):
                result = _communities_command(
                    args,
                    config.report_store,
                    resolve,
                    _optional_path("LUMIO_WORKSPACE_COMMUNITIES_BUDGET_PATH"),
                )
        except (ValueError, KnowledgeBaseError, OSError) as exc:
            parser.error(str(exc))
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if args.command in {"grant", "revoke"}:
        workspace_id, state, tenant_id = _state(entra=True)
        actor = Actor(tenant_id=tenant_id, object_id=args.object_id)
        if args.command == "grant":
            state.grant(workspace_id, actor, args.capability)
        else:
            state.revoke(workspace_id, actor, args.capability)
        return 0

    workspace_id, state, _ = _state()
    if args.command == "local-user":
        if args.local_user_command == "create":
            state.create_local_user(args.user_id)
        else:
            state.disable_local_user(args.user_id)
    elif args.command == "local-membership":
        actor = local_actor(args.user_id)
        if args.local_membership_command == "grant":
            state.grant(workspace_id, actor, args.capability)
        else:
            state.revoke(workspace_id, actor, args.capability)
    elif args.local_token_command == "issue":
        credential_id, token = state.issue_local_credential(
            args.user_id, args.purpose, expires_at=args.expires_at
        )
        # One intentional operator handoff; never log this value elsewhere.
        print(f"credential_id={credential_id}")
        print(f"token={token}")
    else:
        state.revoke_local_credential(args.credential_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
