import json
import os
from typing import Any, Dict, List

from dotenv import load_dotenv
from openai import OpenAI


load_dotenv()

OPENAI_MODEL = "gpt-4o"


class AiAnalyzerError(Exception):
    """Base exception for AI analysis errors."""


class MissingOpenAIKeyError(AiAnalyzerError):
    """Raised when OPENAI_API_KEY is not configured."""


class OpenAIRequestError(AiAnalyzerError):
    """Raised when the OpenAI API request fails."""


class OpenAIResponseError(AiAnalyzerError):
    """Raised when the OpenAI response cannot be parsed."""


def _build_system_prompt() -> str:
    return (
        "You are a senior Azure cloud cost optimization consultant. "
        "Analyze Azure resources for over-provisioning, unused or idle services, "
        "misconfigurations, wrong pricing tiers, and cost optimization opportunities. "
        "Be conservative and do not invent resources, pricing details, or savings. "
        "Use only the resources provided. If evidence is weak, say so clearly. "
        "When suggesting Azure CLI commands, prefer precise commands scoped to the "
        "named resources and avoid dangerous deletion commands unless absolutely necessary."
    )


def _build_user_prompt(resource_group: str, resources: List[Dict[str, Any]]) -> str:
    resource_snapshot = json.dumps(resources, indent=2)
    return (
        f"Analyze the following Azure resources from resource group '{resource_group}'.\n\n"
        "Return a structured cost analysis with:\n"
        "- a concise executive summary\n"
        "- issues found with severity high, medium, or low\n"
        "- an issue type for each finding such as over-provisioned, unused, misconfigured, wrong-pricing-tier, or optimization-opportunity\n"
        "- estimated monthly savings in USD\n"
        "- actionable Azure CLI fix commands\n\n"
        "Each issue should identify the affected resource when possible and explain why it may increase costs.\n"
        "Fix commands should be concrete and runnable, but still safe and reasonable.\n\n"
        f"Resources ({len(resources)} total):\n{resource_snapshot}"
    )


def _analysis_schema() -> Dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "azure_cost_analysis",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "summary": {"type": "string"},
                    "issues": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                "title": {"type": "string"},
                                "issue_type": {
                                    "type": "string",
                                    "enum": [
                                        "over-provisioned",
                                        "unused",
                                        "misconfigured",
                                        "wrong-pricing-tier",
                                        "optimization-opportunity",
                                    ],
                                },
                                "severity": {
                                    "type": "string",
                                    "enum": ["high", "medium", "low"],
                                },
                                "resource_name": {"type": "string"},
                                "resource_type": {"type": "string"},
                                "finding": {"type": "string"},
                                "recommendation": {"type": "string"},
                                "estimated_monthly_savings_usd": {
                                    "type": ["number", "null"]
                                },
                                "fix_command": {"type": ["string", "null"]},
                            },
                            "required": [
                                "title",
                                "issue_type",
                                "severity",
                                "resource_name",
                                "resource_type",
                                "finding",
                                "recommendation",
                                "estimated_monthly_savings_usd",
                                "fix_command",
                            ],
                        },
                    },
                    "estimated_savings": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "currency": {"type": "string"},
                            "estimated_monthly_savings_range_usd": {"type": "string"},
                            "confidence": {
                                "type": "string",
                                "enum": ["high", "medium", "low"],
                            },
                            "basis": {"type": "string"},
                        },
                        "required": [
                            "currency",
                            "estimated_monthly_savings_range_usd",
                            "confidence",
                            "basis",
                        ],
                    },
                    "actionable_fix_commands": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "properties": {
                                "title": {"type": "string"},
                                "command": {"type": "string"},
                                "reason": {"type": "string"},
                                "risk_level": {
                                    "type": "string",
                                    "enum": ["low", "medium", "high"],
                                },
                            },
                            "required": [
                                "title",
                                "command",
                                "reason",
                                "risk_level",
                            ],
                        },
                    },
                },
                "required": [
                    "summary",
                    "issues",
                    "estimated_savings",
                    "actionable_fix_commands",
                ],
            },
        },
    }


def analyze_resources(
    resources: List[Dict[str, Any]], *, resource_group: str
) -> Dict[str, Any]:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise MissingOpenAIKeyError(
            "OPENAI_API_KEY is not set. Add it to your environment before running analysis."
        )

    client = OpenAI(api_key=api_key)

    try:
        response = client.chat.completions.create(
            model=OPENAI_MODEL,
            temperature=0.2,
            response_format=_analysis_schema(),
            messages=[
                {"role": "system", "content": _build_system_prompt()},
                {
                    "role": "user",
                    "content": _build_user_prompt(resource_group, resources),
                },
            ],
        )
    except Exception as exc:
        raise OpenAIRequestError(
            "OpenAI cost analysis request failed. Check your API key, model access, and network connectivity."
        ) from exc

    if not response.choices:
        raise OpenAIResponseError("OpenAI returned no choices for the analysis request.")

    message = response.choices[0].message
    content = message.content
    if not content:
        raise OpenAIResponseError("OpenAI returned an empty analysis response.")

    try:
        parsed_analysis = json.loads(content)
    except json.JSONDecodeError as exc:
        raise OpenAIResponseError("OpenAI returned invalid JSON for the analysis.") from exc

    return {
        "model": OPENAI_MODEL,
        **parsed_analysis,
    }
