from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

POLICY_VERSION = "w3.2-default-deny-v1"

RiskLevel = Literal["read_only", "unknown"]
DecisionType = Literal["allow", "deny_policy", "deny_scope"]


@dataclass(frozen=True, slots=True)
class ToolPolicy:
    """Immutable allowlist policy entry for a single registered tool."""

    name: str
    risk_level: RiskLevel
    allowed_roles: frozenset[str]
    description: str
    read_only: bool


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    """Immutable result of evaluating a tool invocation against default-deny policy."""

    allowed: bool
    policy_version: str
    reason_code: str
    decision: DecisionType
    risk_level: RiskLevel
    creates_approval: bool = False


_READ_ONLY_ROLES: frozenset[str] = frozenset({"owner", "member", "reader"})

ALLOWED_TOOL_POLICIES: dict[str, ToolPolicy] = {
    "public_release_lookup": ToolPolicy(
        name="public_release_lookup",
        risk_level="read_only",
        allowed_roles=_READ_ONLY_ROLES,
        description="Read-only lookup against the integrity-verified public FastAPI releases snapshot.",
        read_only=True,
    ),
    "artifact_read_text": ToolPolicy(
        name="artifact_read_text",
        risk_level="read_only",
        allowed_roles=_READ_ONLY_ROLES,
        description="Read-only UTF-8 text retrieval for an immutable workspace-scoped artifact.",
        read_only=True,
    ),
}


def evaluate_tool_policy(
    tool_name: str,
    role: str,
    policy_version: str = POLICY_VERSION,
) -> PolicyDecision:
    """Evaluate a tool call strictly under default-deny policy.

    Any tool not explicitly registered in ``ALLOWED_TOOL_POLICIES`` is denied
    immediately without creating approval requests.
    """
    policy = ALLOWED_TOOL_POLICIES.get(tool_name)
    if policy is None or policy_version != POLICY_VERSION:
        return PolicyDecision(
            allowed=False,
            policy_version=policy_version,
            reason_code="TOOL_NOT_ALLOWED",
            decision="deny_policy",
            risk_level="unknown",
            creates_approval=False,
        )

    if role not in policy.allowed_roles:
        return PolicyDecision(
            allowed=False,
            policy_version=policy_version,
            reason_code="ROLE_NOT_ALLOWED",
            decision="deny_scope",
            risk_level=policy.risk_level,
            creates_approval=False,
        )

    return PolicyDecision(
        allowed=True,
        policy_version=policy_version,
        reason_code="ALLOWED_READ_ONLY",
        decision="allow",
        risk_level=policy.risk_level,
        creates_approval=False,
    )
