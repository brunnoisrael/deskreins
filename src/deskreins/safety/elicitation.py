"""Risk-scored approvals and MCP elicitation helpers.

Follows MCP spec 2025-11-25: form-mode elicitation is NEVER used for secrets/passwords
(those stay on the native overlay). Plan elicitation at session start captures the
declared task and expected apps, which also feeds the cross-app provenance policy.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RiskAssessment:
    level: str  # "low" | "medium" | "high"
    reason: str
    consequence_line: str


def assess_risk(
    *,
    action: str,
    exe: str,
    element_name: str = "",
    is_password: bool = False,
    is_consequential: bool = False,
    provenance_warning: str | None = None,
) -> RiskAssessment:
    """Score an action's risk and produce a concrete human-readable consequence line."""
    if is_password:
        return RiskAssessment(
            "high",
            "password_field",
            f"Type secret text into password field in {exe or 'app'}",
        )
    if provenance_warning:
        return RiskAssessment(
            "high",
            "provenance_mismatch",
            f"{action} in {exe or 'app'}: {provenance_warning}",
        )
    if is_consequential:
        what = f'"{element_name}"' if element_name else action
        return RiskAssessment(
            "high",
            "consequential",
            f'Click {what} in {exe or "app"}',
        )
    return RiskAssessment("low", "routine", "")


async def try_elicit_confirm(ctx: Any, message: str) -> str | None:
    """Attempt MCP form-mode confirmation if the client supports `ctx.elicit`.

    Returns "once", "always", "deny", or None when elicitation is unsupported by the client
    (caller should fall back to the native overlay). Never call this for passwords/secrets.
    """
    elicit_fn = getattr(ctx, "elicit", None)
    if elicit_fn is None:
        return None
    try:
        from pydantic import BaseModel, Field

        class _Confirm(BaseModel):
            allow: bool = Field(default=False, description="Allow this action")
            always: bool = Field(default=False, description="Allow similar actions this session")

        res = await elicit_fn(message=message, schema=_Confirm)
        action = getattr(res, "action", None)
        data = getattr(res, "data", None)
        if action != "accept" or data is None or not getattr(data, "allow", False):
            return "deny"
        return "always" if getattr(data, "always", False) else "once"
    except Exception:
        return None
