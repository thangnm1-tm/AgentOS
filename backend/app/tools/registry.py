from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.artifact_service import WRITE_ROLES, store_artifact_bytes
from app.core.errors import (
    ArtifactIntegrityError,
    ResourceNotFoundError,
    ToolPolicyDeniedError,
    ToolSchemaValidationError,
)
from app.db.models import Membership, ToolAuditLog, Turn
from app.db.session import scoped_transaction
from app.policy.engine import (
    ALLOWED_TOOL_POLICIES,
    POLICY_VERSION,
    evaluate_tool_policy,
)
from app.tools.builtin.read_tools import (
    ArtifactReadTextInput,
    PublicReleaseLookupInput,
    handle_artifact_read_text,
    handle_public_release_lookup,
)

TRUNCATION_MARKER = "\n...[TRUNCATED]"


class AuditedToolPolicyDeniedError(ToolPolicyDeniedError):
    """ToolPolicyDeniedError carrying persisted audit log metadata."""

    def __init__(
        self,
        message: str,
        *,
        audit_id: int,
        policy_version: str,
        decision: str,
        reason_code: str,
    ) -> None:
        super().__init__(message)
        self.audit_id = audit_id
        self.policy_version = policy_version
        self.decision = decision
        self.reason_code = reason_code
        self.handler_invoked = False
        self.creates_approval = False


class AuditedToolSchemaValidationError(ToolSchemaValidationError):
    """ToolSchemaValidationError carrying persisted audit log metadata."""

    def __init__(
        self,
        message: str,
        *,
        audit_id: int,
        policy_version: str,
        reason_code: str,
        error_count: int,
        error_types: list[str],
    ) -> None:
        super().__init__(message)
        self.audit_id = audit_id
        self.policy_version = policy_version
        self.decision = "deny_schema"
        self.reason_code = reason_code
        self.handler_invoked = False
        self.creates_approval = False
        self.error_count = error_count
        self.error_types = error_types


@dataclass(frozen=True, slots=True)
class RegisteredTool:
    """Internal registry binding a tool name to its strict schema and handler."""

    name: str
    input_model: type[BaseModel]
    invoke: Callable[[Session, UUID, UUID, BaseModel, Settings], dict[str, Any]]


def _invoke_public_release_lookup(
    db: Session,
    workspace_id: UUID,
    identity_id: UUID,
    args: BaseModel,
    settings: Settings,
) -> dict[str, Any]:
    assert isinstance(args, PublicReleaseLookupInput)
    return handle_public_release_lookup(
        db,
        workspace_id,
        identity_id,
        args,
        settings=settings,
    )


def _invoke_artifact_read_text(
    db: Session,
    workspace_id: UUID,
    identity_id: UUID,
    args: BaseModel,
    settings: Settings,
) -> dict[str, Any]:
    assert isinstance(args, ArtifactReadTextInput)
    return handle_artifact_read_text(
        db,
        workspace_id,
        identity_id,
        args,
        storage_dir=settings.resolve_artifact_storage_dir(),
    )


TOOL_HANDLERS: dict[str, RegisteredTool] = {
    "public_release_lookup": RegisteredTool(
        name="public_release_lookup",
        input_model=PublicReleaseLookupInput,
        invoke=_invoke_public_release_lookup,
    ),
    "artifact_read_text": RegisteredTool(
        name="artifact_read_text",
        input_model=ArtifactReadTextInput,
        invoke=_invoke_artifact_read_text,
    ),
}


def truncate_utf8_bytes(
    text: str,
    max_bytes: int,
    marker: str = TRUNCATION_MARKER,
) -> dict[str, Any]:
    """Truncate UTF-8 text to at most ``max_bytes`` without splitting a codepoint.

    When ``max_bytes`` is smaller than the marker byte length itself, returns a
    valid UTF-8 prefix of the marker capped to ``max_bytes`` with ``truncated=True``.
    """
    if max_bytes < 0:
        raise ValueError("max_bytes must be non-negative")

    raw = text.encode("utf-8")
    original_bytes = len(raw)
    if original_bytes <= max_bytes:
        return {
            "text": text,
            "truncated": False,
            "original_bytes": original_bytes,
            "returned_bytes": original_bytes,
            "truncated_bytes": 0,
            "crossed_multibyte_boundary": False,
            "marker": "",
        }

    marker_bytes = marker.encode("utf-8")
    if max_bytes < len(marker_bytes):
        cut = max_bytes
        while cut > 0 and 0x80 <= marker_bytes[cut] < 0xC0:
            cut -= 1
        truncated_marker = marker_bytes[:cut].decode("utf-8")
        return {
            "text": truncated_marker,
            "truncated": True,
            "original_bytes": original_bytes,
            "returned_bytes": len(truncated_marker.encode("utf-8")),
            "truncated_bytes": original_bytes,
            "crossed_multibyte_boundary": False,
            "marker": truncated_marker,
        }

    budget = max_bytes - len(marker_bytes)
    crossed = budget < original_bytes and 0x80 <= raw[budget] < 0xC0
    cut = budget
    while cut > 0 and 0x80 <= raw[cut] < 0xC0:
        cut -= 1

    truncated_text = raw[:cut].decode("utf-8") + marker
    returned_bytes = len(truncated_text.encode("utf-8"))
    return {
        "text": truncated_text,
        "truncated": True,
        "original_bytes": original_bytes,
        "returned_bytes": returned_bytes,
        "truncated_bytes": original_bytes - cut,
        "crossed_multibyte_boundary": crossed,
        "marker": marker,
    }


def _canonical_json_bytes(value: Any) -> bytes:
    try:
        serialized = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            default=str,
        )
    except (TypeError, ValueError):
        serialized = json.dumps({"unserializable_type": type(value).__name__}, separators=(",", ":"))
    return serialized.encode("utf-8")


def compute_request_sha256(tool_name: str, arguments: Any) -> str:
    """Compute a deterministic SHA-256 digest over canonical tool request fields."""
    payload = {"tool_name": tool_name, "arguments": arguments}
    return hashlib.sha256(_canonical_json_bytes(payload)).hexdigest()


def _verify_membership_role(
    db: Session,
    *,
    workspace_id: UUID,
    identity_id: UUID,
) -> str:
    membership = db.scalar(
        select(Membership).where(
            Membership.workspace_id == workspace_id,
            Membership.identity_id == identity_id,
            Membership.revoked_at.is_(None),
        )
    )
    if membership is None:
        raise ResourceNotFoundError("Resource not found")
    return membership.role


def _verify_turn_in_workspace(
    db: Session,
    *,
    workspace_id: UUID,
    turn_id: UUID | None,
) -> None:
    if turn_id is None:
        return
    found = db.scalar(
        select(Turn.id).where(
            Turn.workspace_id == workspace_id,
            Turn.id == turn_id,
        )
    )
    if found is None:
        raise ResourceNotFoundError("Resource not found")


def _insert_audit_log(
    db: Session,
    *,
    workspace_id: UUID,
    identity_id: UUID,
    turn_id: UUID | None,
    tool_name: str,
    decision: str,
    policy_version: str,
    reason_code: str,
    request_sha256: str,
    response_sha256: str | None,
    handler_invoked: bool,
    output_truncated: bool,
    truncated_bytes: int,
    spillover_artifact_id: UUID | None,
    metadata_json: dict[str, Any],
) -> int:
    entry = ToolAuditLog(
        workspace_id=workspace_id,
        identity_id=identity_id,
        turn_id=turn_id,
        tool_name=tool_name,
        decision=decision,
        policy_version=policy_version,
        reason_code=reason_code,
        request_sha256=request_sha256,
        response_sha256=response_sha256,
        handler_invoked=handler_invoked,
        output_truncated=output_truncated,
        truncated_bytes=truncated_bytes,
        spillover_artifact_id=spillover_artifact_id,
        metadata_json=metadata_json,
    )
    db.add(entry)
    db.flush()
    return int(entry.id)


def _serialize_audit_log(entry: ToolAuditLog) -> dict[str, Any]:
    return {
        "id": int(entry.id),
        "workspace_id": str(entry.workspace_id),
        "identity_id": str(entry.identity_id),
        "turn_id": str(entry.turn_id) if entry.turn_id is not None else None,
        "tool_name": entry.tool_name,
        "decision": entry.decision,
        "policy_version": entry.policy_version,
        "reason_code": entry.reason_code,
        "request_sha256": entry.request_sha256.strip().lower(),
        "response_sha256": entry.response_sha256.strip().lower() if entry.response_sha256 else None,
        "handler_invoked": entry.handler_invoked,
        "output_truncated": entry.output_truncated,
        "truncated_bytes": int(entry.truncated_bytes),
        "spillover_artifact_id": str(entry.spillover_artifact_id) if entry.spillover_artifact_id else None,
        "metadata_json": entry.metadata_json,
        "created_at": entry.created_at.isoformat(),
    }


def list_workspace_tools(
    db: Session,
    workspace_id: UUID,
    identity_id: UUID,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """Return allowed read-only tool metadata and JSON schemas for a workspace member."""
    cfg = settings if settings is not None else get_settings()
    policy_version = cfg.policy_version or POLICY_VERSION

    with scoped_transaction(db, identity_id, workspace_id):
        role = _verify_membership_role(db, workspace_id=workspace_id, identity_id=identity_id)

    items: list[dict[str, Any]] = []
    for name in sorted(ALLOWED_TOOL_POLICIES.keys()):
        policy = ALLOWED_TOOL_POLICIES[name]
        if role not in policy.allowed_roles:
            continue
        registered = TOOL_HANDLERS.get(name)
        if registered is None:
            continue
        items.append(
            {
                "name": policy.name,
                "risk_level": policy.risk_level,
                "allowed_roles": sorted(policy.allowed_roles),
                "description": policy.description,
                "read_only": policy.read_only,
                "policy_version": policy_version,
                "input_schema": registered.input_model.model_json_schema(),
            }
        )
    return items


def invoke_workspace_tool(
    db: Session,
    workspace_id: UUID,
    identity_id: UUID,
    tool_name: str,
    arguments: Any,
    turn_id: UUID | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Enforce default-deny policy, strict schema validation, spillover truncation, and audit."""
    cfg = settings if settings is not None else get_settings()
    policy_version = cfg.policy_version or POLICY_VERSION
    request_sha256 = compute_request_sha256(tool_name, arguments)

    denied_policy: AuditedToolPolicyDeniedError | None = None
    denied_schema: AuditedToolSchemaValidationError | None = None
    parsed_args: BaseModel | None = None
    registered: RegisteredTool | None = None
    role = ""
    decision_risk_level = "unknown"
    decision_reason_code = ""

    # Step 1: Verify workspace scope, optional turn scope, policy, and strict schema.
    # Any policy/schema denial audit log is persisted when this transaction exits,
    # before raising the corresponding domain error.
    with scoped_transaction(db, identity_id, workspace_id):
        role = _verify_membership_role(db, workspace_id=workspace_id, identity_id=identity_id)
        _verify_turn_in_workspace(db, workspace_id=workspace_id, turn_id=turn_id)

        policy_decision = evaluate_tool_policy(tool_name, role, policy_version=policy_version)
        decision_risk_level = policy_decision.risk_level
        decision_reason_code = policy_decision.reason_code

        if not policy_decision.allowed:
            audit_id = _insert_audit_log(
                db,
                workspace_id=workspace_id,
                identity_id=identity_id,
                turn_id=turn_id,
                tool_name=tool_name,
                decision=policy_decision.decision,
                policy_version=policy_decision.policy_version,
                reason_code=policy_decision.reason_code,
                request_sha256=request_sha256,
                response_sha256=None,
                handler_invoked=False,
                output_truncated=False,
                truncated_bytes=0,
                spillover_artifact_id=None,
                metadata_json={
                    "creates_approval": False,
                    "role": role,
                    "risk_level": policy_decision.risk_level,
                },
            )
            denied_policy = AuditedToolPolicyDeniedError(
                f"Tool '{tool_name}' denied by policy ({policy_decision.reason_code})",
                audit_id=audit_id,
                policy_version=policy_decision.policy_version,
                decision=policy_decision.decision,
                reason_code=policy_decision.reason_code,
            )
        else:
            registered = TOOL_HANDLERS.get(tool_name)
            if registered is None:
                audit_id = _insert_audit_log(
                    db,
                    workspace_id=workspace_id,
                    identity_id=identity_id,
                    turn_id=turn_id,
                    tool_name=tool_name,
                    decision="deny_policy",
                    policy_version=policy_version,
                    reason_code="TOOL_NOT_ALLOWED",
                    request_sha256=request_sha256,
                    response_sha256=None,
                    handler_invoked=False,
                    output_truncated=False,
                    truncated_bytes=0,
                    spillover_artifact_id=None,
                    metadata_json={
                        "creates_approval": False,
                        "role": role,
                        "risk_level": "unknown",
                    },
                )
                denied_policy = AuditedToolPolicyDeniedError(
                    f"Tool '{tool_name}' is not registered",
                    audit_id=audit_id,
                    policy_version=policy_version,
                    decision="deny_policy",
                    reason_code="TOOL_NOT_ALLOWED",
                )
            elif not isinstance(arguments, dict):
                audit_id = _insert_audit_log(
                    db,
                    workspace_id=workspace_id,
                    identity_id=identity_id,
                    turn_id=turn_id,
                    tool_name=tool_name,
                    decision="deny_schema",
                    policy_version=policy_version,
                    reason_code="SCHEMA_VALIDATION_FAILED",
                    request_sha256=request_sha256,
                    response_sha256=None,
                    handler_invoked=False,
                    output_truncated=False,
                    truncated_bytes=0,
                    spillover_artifact_id=None,
                    metadata_json={
                        "creates_approval": False,
                        "error_count": 1,
                        "error_types": ["dict_type"],
                    },
                )
                denied_schema = AuditedToolSchemaValidationError(
                    "Tool arguments must be a JSON object",
                    audit_id=audit_id,
                    policy_version=policy_version,
                    reason_code="SCHEMA_VALIDATION_FAILED",
                    error_count=1,
                    error_types=["dict_type"],
                )
            else:
                try:
                    parsed_args = registered.input_model.model_validate(arguments)
                except ValidationError as exc:
                    error_types = sorted({str(err.get("type", "invalid")) for err in exc.errors()})
                    error_count = len(exc.errors())
                    audit_id = _insert_audit_log(
                        db,
                        workspace_id=workspace_id,
                        identity_id=identity_id,
                        turn_id=turn_id,
                        tool_name=tool_name,
                        decision="deny_schema",
                        policy_version=policy_version,
                        reason_code="SCHEMA_VALIDATION_FAILED",
                        request_sha256=request_sha256,
                        response_sha256=None,
                        handler_invoked=False,
                        output_truncated=False,
                        truncated_bytes=0,
                        spillover_artifact_id=None,
                        metadata_json={
                            "creates_approval": False,
                            "error_count": error_count,
                            "error_types": error_types,
                        },
                    )
                    denied_schema = AuditedToolSchemaValidationError(
                        f"Invalid arguments for tool '{tool_name}'",
                        audit_id=audit_id,
                        policy_version=policy_version,
                        reason_code="SCHEMA_VALIDATION_FAILED",
                        error_count=error_count,
                        error_types=error_types,
                    )

    if denied_policy is not None:
        raise denied_policy
    if denied_schema is not None:
        raise denied_schema

    assert registered is not None
    assert parsed_args is not None

    # Step 2: Invoke the allowlisted read-only handler only after policy + schema pass.
    try:
        result = registered.invoke(db, workspace_id, identity_id, parsed_args, cfg)
        # Publish the spillover and the successful audit in the same outer transaction.
        with scoped_transaction(db, identity_id, workspace_id):
            if _verify_membership_role(db, workspace_id=workspace_id, identity_id=identity_id) != role:
                raise ResourceNotFoundError("Resource not found")
            # Step 3: Enforce UTF-8 safe truncation + immutable artifact spillover.
            output_truncated = False
            truncated_bytes = 0
            crossed_multibyte_boundary = False
            truncation_marker = ""
            spillover_artifact_id: UUID | None = None
            spillover_skipped_reason: str | None = None
            original_output_bytes: int
            returned_output_bytes: int
            read_budget = parsed_args.max_bytes if isinstance(parsed_args, ArtifactReadTextInput) else None
            max_output_bytes = min(cfg.tool_max_output_bytes, read_budget or cfg.tool_max_output_bytes)
            storage_dir = cfg.resolve_artifact_storage_dir()

            if tool_name == "artifact_read_text" and isinstance(result.get("content"), str):
                full_text = str(result["content"])
                full_bytes = full_text.encode("utf-8")
                original_output_bytes = len(full_bytes)
                returned_output_bytes = original_output_bytes
                if original_output_bytes > max_output_bytes:
                    if role in WRITE_ROLES:
                        spillover_artifact = store_artifact_bytes(
                            db,
                            identity_id=identity_id,
                            workspace_id=workspace_id,
                            filename=f"spillover-{uuid.uuid4().hex[:8]}.txt",
                            content_type="text/plain",
                            data=full_bytes,
                            storage_dir=storage_dir,
                            source_kind="tool_spillover",
                            max_bytes=cfg.artifact_max_bytes,
                        )
                        spillover_artifact_id = spillover_artifact.id
                    else:
                        spillover_skipped_reason = "INSUFFICIENT_ROLE_FOR_SPILLOVER"

                    trunc_info = truncate_utf8_bytes(full_text, max_output_bytes)
                    result = {**result, "content": trunc_info["text"]}
                    output_truncated = bool(trunc_info["truncated"])
                    truncated_bytes = int(trunc_info["truncated_bytes"])
                    crossed_multibyte_boundary = bool(trunc_info["crossed_multibyte_boundary"])
                    truncation_marker = str(trunc_info["marker"])
                    returned_output_bytes = int(trunc_info["returned_bytes"])
            else:
                canonical_bytes = _canonical_json_bytes(result)
                original_output_bytes = len(canonical_bytes)
                returned_output_bytes = original_output_bytes
                if original_output_bytes > max_output_bytes:
                    if role in WRITE_ROLES:
                        spillover_artifact = store_artifact_bytes(
                            db,
                            identity_id=identity_id,
                            workspace_id=workspace_id,
                            filename=f"spillover-{uuid.uuid4().hex[:8]}.json",
                            content_type="application/json",
                            data=canonical_bytes,
                            storage_dir=storage_dir,
                            source_kind="tool_spillover",
                            max_bytes=cfg.artifact_max_bytes,
                        )
                        spillover_artifact_id = spillover_artifact.id
                    else:
                        spillover_skipped_reason = "INSUFFICIENT_ROLE_FOR_SPILLOVER"

                    trunc_info = truncate_utf8_bytes(canonical_bytes.decode("utf-8"), max_output_bytes)
                    result = {
                        "tool_name": tool_name,
                        "truncated": True,
                        "preview": trunc_info["text"],
                        "spillover_artifact_id": (
                            str(spillover_artifact_id) if spillover_artifact_id is not None else None
                        ),
                    }
                    output_truncated = bool(trunc_info["truncated"])
                    truncated_bytes = int(trunc_info["truncated_bytes"])
                    crossed_multibyte_boundary = bool(trunc_info["crossed_multibyte_boundary"])
                    truncation_marker = str(trunc_info["marker"])
                    returned_output_bytes = int(trunc_info["returned_bytes"])

            response_sha256 = hashlib.sha256(_canonical_json_bytes(result)).hexdigest()
            audit_metadata: dict[str, Any] = {
                "creates_approval": False,
                "role": role,
                "risk_level": decision_risk_level,
                "crossed_multibyte_boundary": crossed_multibyte_boundary,
                "source_limit_bytes": read_budget,
                "server_limit_bytes": cfg.tool_max_output_bytes,
                "original_output_bytes": original_output_bytes,
                "returned_output_bytes": returned_output_bytes,
            }
            if spillover_skipped_reason is not None:
                audit_metadata["spillover_skipped_reason"] = spillover_skipped_reason

            audit_id = _insert_audit_log(
                db,
                workspace_id=workspace_id,
                identity_id=identity_id,
                turn_id=turn_id,
                tool_name=tool_name,
                decision="allow",
                policy_version=policy_version,
                reason_code=decision_reason_code,
                request_sha256=request_sha256,
                response_sha256=response_sha256,
                handler_invoked=True,
                output_truncated=output_truncated,
                truncated_bytes=truncated_bytes,
                spillover_artifact_id=spillover_artifact_id,
                metadata_json=audit_metadata,
            )

            return {
                "audit_id": audit_id,
                "tool_name": tool_name,
                "decision": "allow",
                "policy_version": policy_version,
                "reason_code": decision_reason_code,
                "handler_invoked": True,
                "creates_approval": False,
                "request_sha256": request_sha256,
                "response_sha256": response_sha256,
                "output_truncated": output_truncated,
                "truncated_bytes": truncated_bytes,
                "crossed_multibyte_boundary": crossed_multibyte_boundary,
                "spillover_artifact_id": str(spillover_artifact_id)
                if spillover_artifact_id is not None
                else None,
                "original_output_bytes": original_output_bytes,
                "returned_output_bytes": returned_output_bytes,
                "source_limit_bytes": read_budget,
                "server_limit_bytes": cfg.tool_max_output_bytes,
                "truncation_marker": truncation_marker,
                "result": result,
            }

    except Exception as exc:
        reason = "TOOL_EXECUTION_ERROR"
        if isinstance(exc, ResourceNotFoundError):
            reason = "RESOURCE_NOT_FOUND"
        elif isinstance(exc, UnicodeDecodeError):
            reason = "INVALID_UTF8_TEXT"
        elif isinstance(exc, ArtifactIntegrityError):
            reason = "ARTIFACT_INTEGRITY_ERROR"
        # A revoked membership may no longer append to the workspace log.
        with scoped_transaction(db, identity_id, workspace_id):
            _verify_membership_role(db, workspace_id=workspace_id, identity_id=identity_id)
            _insert_audit_log(
                db,
                workspace_id=workspace_id,
                identity_id=identity_id,
                turn_id=turn_id,
                tool_name=tool_name,
                decision="deny_scope" if isinstance(exc, ResourceNotFoundError) else "error",
                policy_version=policy_version,
                reason_code=reason,
                request_sha256=request_sha256,
                response_sha256=None,
                handler_invoked=True,
                output_truncated=False,
                truncated_bytes=0,
                spillover_artifact_id=None,
                metadata_json={"creates_approval": False, "role": role},
            )
        if isinstance(exc, UnicodeDecodeError):
            raise ArtifactIntegrityError("Artifact content is not valid UTF-8") from exc
        raise


def list_tool_audit_logs(
    db: Session,
    workspace_id: UUID,
    identity_id: UUID,
    limit: int = 50,
    turn_id: UUID | None = None,
) -> list[dict[str, Any]]:
    """Return recent workspace-scoped tool audit log entries ordered newest first."""
    safe_limit = max(1, min(limit, 200))
    with scoped_transaction(db, identity_id, workspace_id):
        _verify_membership_role(db, workspace_id=workspace_id, identity_id=identity_id)
        _verify_turn_in_workspace(db, workspace_id=workspace_id, turn_id=turn_id)

        stmt = select(ToolAuditLog).where(ToolAuditLog.workspace_id == workspace_id)
        if turn_id is not None:
            stmt = stmt.where(ToolAuditLog.turn_id == turn_id)
        rows = db.scalars(stmt.order_by(ToolAuditLog.id.desc()).limit(safe_limit)).all()
        return [_serialize_audit_log(row) for row in rows]
