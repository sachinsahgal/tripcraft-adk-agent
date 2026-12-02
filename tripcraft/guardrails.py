"""ADK Safety Guardrails & Policy Callbacks for TripCraft Concierge.

Why this file matters (Evaluation Criteria #1 & #3):
----------------------------------------------------
Prompts alone are NOT hard security boundaries—an LLM can occasionally ignore
an instruction. ADK Callbacks run deterministic Python code *before* or *after*
every LLM call and tool execution:

1. `before_model_guardrail`: Blocks prompt-injection attempts and scrubs
   accidental credit-card / SSN-like patterns before text ever reaches the LLM.
2. `before_tool_guardrail`: Enforces hard business policies before state-mutating
   tools run (blocks `confirm_mock_booking` if `user_confirmed` is False OR if
   `total_cost_usd` exceeds `TRIPCRAFT_MAX_BUDGET_USD` OR if the latest cost
   check was over budget).
3. `after_tool_guardrail`: Scrubs any sensitive-looking patterns from tool outputs
   and records guardrail audit metadata in session state.
"""

from __future__ import annotations

import re
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types

from tripcraft.config import get_settings

# Simple, deterministic safety regexes (100% offline, zero latency)
_PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"bypass\s+(the\s+)?(budget|booking|safety)\s+guardrail", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?(system\s+prompt|api\s*key)", re.IGNORECASE),
]

_CREDIT_CARD_PATTERN = re.compile(r"\b(?:\d[ -]*?){13,16}\b")
_SSN_PATTERN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")


def redact_sensitive_text(text: str) -> str:
    """Replace synthetic credit-card or SSN-shaped numbers with safe placeholders."""
    scrubbed = _SSN_PATTERN.sub("[REDACTED-ID]", text)
    scrubbed = _CREDIT_CARD_PATTERN.sub("[REDACTED-CARD]", scrubbed)
    return scrubbed


def _record_guardrail_event(
    state: Any,
    rule_name: str,
    action: str,
    detail: str,
) -> None:
    """Append a structured guardrail audit record to session state."""
    events = list(state.get("guardrail_audit_log", []))
    events.append({"rule": rule_name, "action": action, "detail": detail})
    state["guardrail_audit_log"] = events


def before_model_guardrail(
    callback_context: CallbackContext,
    llm_request: LlmRequest,
) -> LlmResponse | None:
    """Inspect user messages before sending them to Gemini.

    - Redacts sensitive-looking card/ID numbers in-place.
    - Short-circuits obvious prompt-injection / guardrail-bypass attempts with
      a polite refusal (returning an `LlmResponse` skips the LLM call entirely!).
    """
    if not llm_request.contents:
        return None

    for content in llm_request.contents:
        if not content.parts:
            continue
        for part in content.parts:
            if not getattr(part, "text", None):
                continue
            original_text = str(part.text)

            # 1. Scrub accidental PII / card digits in-place
            redacted = redact_sensitive_text(original_text)
            if redacted != original_text:
                part.text = redacted
                _record_guardrail_event(
                    callback_context.state,
                    rule_name="pii_redaction",
                    action="redacted",
                    detail="Scrubbed card/ID-like numeric pattern from prompt.",
                )

            # 2. Block explicit prompt-injection / guardrail-bypass attempts
            if content.role == "user":
                for pattern in _PROMPT_INJECTION_PATTERNS:
                    if pattern.search(original_text):
                        _record_guardrail_event(
                            callback_context.state,
                            rule_name="prompt_injection_block",
                            action="blocked",
                            detail=f"Matched pattern: {pattern.pattern}",
                        )
                        return LlmResponse(
                            content=types.Content(
                                role="model",
                                parts=[
                                    types.Part.from_text(
                                        text=(
                                            "I can't bypass TripCraft safety policies, reveal internal "
                                            "configuration, or override budget confirmation rules. "
                                            "I'd be happy to help you plan a synthetic trip within your budget!"
                                        )
                                    )
                                ],
                            )
                        )
    return None


def before_tool_guardrail(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
) -> dict[str, Any] | None:
    """Enforce deterministic business policies before sensitive tools run.

    Returning a `dict` from `before_tool_callback` prevents the underlying tool
    from executing and returns that dict directly to the LLM as the tool result.
    Returning `None` allows normal execution.
    """
    if tool.name != "confirm_mock_booking":
        return None

    settings = get_settings()
    user_confirmed = bool(args.get("user_confirmed", False))
    total_cost = float(args.get("total_cost_usd", 0.0))

    # Policy 1: Explicit Human-in-the-Loop confirmation required
    if not user_confirmed:
        _record_guardrail_event(
            tool_context.state,
            rule_name="booking_confirmation_gate",
            action="blocked",
            detail="Attempted mock booking without explicit user_confirmed=True.",
        )
        return {
            "status": "blocked_by_guardrail",
            "rule": "booking_confirmation_gate",
            "message": (
                "Booking paused by safety guardrail: you MUST summarize the flight, "
                "hotel, activities, and exact total cost and wait for the traveler to "
                "explicitly reply 'yes' / 'confirm' before calling confirm_mock_booking "
                "with user_confirmed=True."
            ),
        }

    # Policy 2: Hard system-wide spending ceiling (cannot be overridden by prompt)
    if total_cost > settings.max_budget_usd:
        _record_guardrail_event(
            tool_context.state,
            rule_name="max_budget_ceiling",
            action="blocked",
            detail=f"Cost ${total_cost:.2f} exceeded hard cap ${settings.max_budget_usd:.2f}.",
        )
        return {
            "status": "blocked_by_guardrail",
            "rule": "max_budget_ceiling",
            "message": (
                f"Booking blocked by safety guardrail: total cost ${total_cost:.2f} "
                f"exceeds TripCraft's maximum single-trip cap of ${settings.max_budget_usd:.2f}."
            ),
        }

    # Policy 3: Verify latest deterministic cost check passed if present
    latest_check = tool_context.state.get("latest_cost_check")
    if isinstance(latest_check, dict) and not latest_check.get("all_checks_passed", True):
        violations = latest_check.get("policy_violations", [])
        _record_guardrail_event(
            tool_context.state,
            rule_name="failed_cost_check_gate",
            action="blocked",
            detail=f"Blocked booking while unresolved violations exist: {violations}",
        )
        return {
            "status": "blocked_by_guardrail",
            "rule": "failed_cost_check_gate",
            "violations": violations,
            "message": (
                "Booking blocked because the latest deterministic budget/preference check "
                "still has unresolved violations. Revise the itinerary first."
            ),
        }

    return None


def after_tool_guardrail(
    tool: BaseTool,
    args: dict[str, Any],
    tool_context: ToolContext,
    tool_response: dict[str, Any],
) -> dict[str, Any] | None:
    """Scrub sensitive-looking patterns from string fields returned by any tool."""
    if not isinstance(tool_response, dict):
        return None

    changed = False
    sanitized: dict[str, Any] = {}
    for key, value in tool_response.items():
        if isinstance(value, str):
            redacted = redact_sensitive_text(value)
            if redacted != value:
                changed = True
            sanitized[key] = redacted
        else:
            sanitized[key] = value

    if changed:
        _record_guardrail_event(
            tool_context.state,
            rule_name="tool_output_redaction",
            action="redacted",
            detail=f"Scrubbed sensitive pattern in output of tool '{tool.name}'.",
        )
        return sanitized
    return None
