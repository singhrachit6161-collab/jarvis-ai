"""Tool registry: every action JARVIS can take is a registered, validated tool.

The AI can only call tools listed here; it can never run arbitrary commands.
Arguments are validated against each tool's JSON schema before anything runs,
and every call passes through the PermissionManager.
"""

from __future__ import annotations

import enum
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

log = logging.getLogger(__name__)


class Risk(str, enum.Enum):
    SAFE = "safe"            # read-only info (time, weather, search, system stats)
    LOW = "low"              # visible but harmless actions (open app/website/folder)
    CONFIRM = "confirm"      # needs a yes from the user every time (typing, clicking, browser control)
    DANGEROUS = "dangerous"  # destructive / security-relevant (delete, shutdown) – confirm + warning


class ToolError(Exception):
    """Raised for invalid arguments or refused actions; message is shown to the AI and user."""


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Any]
    risk: Risk = Risk.SAFE
    category: str = "general"          # used by automation toggles: automation / keyboard / browser / files
    describe_action: Callable[[dict[str, Any]], str] | None = None
    enabled: Callable[[], bool] = field(default=lambda: True)

    def schema(self) -> dict[str, Any]:
        """OpenAI/Ollama-style function definition."""
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }

    def summary(self, args: dict[str, Any]) -> str:
        if self.describe_action:
            try:
                return self.describe_action(args)
            except Exception:
                pass
        return f"{self.name}({json.dumps(args, ensure_ascii=False)})"


_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


def validate_args(schema: dict[str, Any], args: Any) -> dict[str, Any]:
    """Minimal JSON-schema validation for flat tool arguments."""
    if args is None:
        args = {}
    if isinstance(args, str):
        try:
            args = json.loads(args) if args.strip() else {}
        except json.JSONDecodeError as exc:
            raise ToolError(f"Arguments are not valid JSON: {exc}") from None
    if not isinstance(args, dict):
        raise ToolError("Arguments must be an object.")
    props: dict[str, Any] = schema.get("properties", {})
    unknown = set(args) - set(props)
    if unknown:
        raise ToolError(f"Unknown argument(s): {', '.join(sorted(unknown))}")
    for req in schema.get("required", []):
        if req not in args or args[req] in (None, ""):
            raise ToolError(f"Missing required argument: {req}")
    clean: dict[str, Any] = {}
    for name, value in args.items():
        spec = props[name]
        typ = spec.get("type")
        if typ == "integer" and isinstance(value, str) and value.strip().lstrip("-").isdigit():
            value = int(value)
        if typ == "number" and isinstance(value, str):
            try:
                value = float(value)
            except ValueError:
                pass
        if typ == "boolean" and isinstance(value, str) and value.lower() in ("true", "false"):
            value = value.lower() == "true"
        if typ in _TYPES and (not isinstance(value, _TYPES[typ]) or (typ in ("integer", "number") and isinstance(value, bool))):
            raise ToolError(f"Argument '{name}' must be of type {typ}.")
        if "enum" in spec and value not in spec["enum"]:
            raise ToolError(f"Argument '{name}' must be one of: {', '.join(map(str, spec['enum']))}")
        if isinstance(value, str):
            if len(value) > spec.get("maxLength", 4000):
                raise ToolError(f"Argument '{name}' is too long.")
            if "\x00" in value:
                raise ToolError(f"Argument '{name}' contains invalid characters.")
        if isinstance(value, (int, float)):
            if "minimum" in spec and value < spec["minimum"]:
                raise ToolError(f"Argument '{name}' must be ≥ {spec['minimum']}.")
            if "maximum" in spec and value > spec["maximum"]:
                raise ToolError(f"Argument '{name}' must be ≤ {spec['maximum']}.")
        clean[name] = value
    return clean


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def all(self) -> list[Tool]:
        return list(self._tools.values())

    def schemas(self) -> list[dict[str, Any]]:
        return [t.schema() for t in self._tools.values() if t.enabled()]
