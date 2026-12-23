"""Turns a plain Python function into something the AI can call."""
import inspect
import re

from pydantic import TypeAdapter, ValidationError, validate_call


class Tool:
    """The function's name, type hints and docstring (with an "Args:" section) become its description."""

    def __init__(self, function):
        self.name = function.__name__
        self.run = validate_call(function)
        text, _, args = inspect.getdoc(function).partition("Args:")
        notes = dict(re.findall(r"^\s+(\w+): (.+?)(?=\n\s+\w+: |\Z)", args, re.S | re.M))
        schema = TypeAdapter(function).json_schema()
        properties = {}
        for name, spec in schema.get("properties", {}).items():
            kind = spec.get("type") or next(o["type"] for o in spec["anyOf"] if o["type"] != "null")
            properties[name] = {"type": kind, "description": " ".join(notes[name].split())}
        self.spec = {
            "type": "function", "name": self.name, "description": " ".join(text.split()),
            "parameters": {"type": "object", "properties": properties, "required": schema.get("required", [])},
        }

    def call(self, arguments: dict) -> str:
        try:
            return self.run(**arguments)
        except (ValidationError, TypeError) as e:
            return f"FAILED: wrong arguments: {e}"


tool = Tool
