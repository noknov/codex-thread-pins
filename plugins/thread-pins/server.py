"""Thread Pins MCP server, using the local newline-delimited stdio transport."""

import json
import os
import sqlite3
import sys
import uuid
from pathlib import Path

from store import PinError, PinStore

VERSION = "0.1.0"
PROTOCOL_VERSIONS = {"2025-03-26", "2025-06-18", "2025-11-25"}
PANEL_URI = "ui://thread-pins/panel"
PANEL_TYPE = "text/html;profile=mcp-app"
PANEL_PATH = Path(__file__).with_name("panel.html")
MAX_OFFSET = 1_000_000

STRING_LIMITS = {
    "title": 160,
    "conclusion": 6000,
    "source_excerpt": 2000,
    "change_note": 600,
}


def text_field(name, description):
    return {
        "type": "string", "minLength": 1, "maxLength": STRING_LIMITS[name],
        "description": description,
    }


def tool(name, title, description, properties, required=(), read_only=False, meta=None):
    return {
        "name": name,
        "title": title,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": {
                **properties,
                "thread_id": {
                    "type": "string", "format": "uuid",
                    "description": "Fallback only when Codex omits the current thread ID.",
                },
            },
            "required": list(required),
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": read_only, "destructiveHint": False,
            "idempotentHint": True, "openWorldHint": False,
        },
        **({"_meta": meta} if meta else {}),
    }


TOOLS = {
    item["name"]: item for item in [
        tool(
            "create_pin", "Create a pin",
            "Save a finding or decision worth revisiting in this Codex thread.",
            {
                "title": text_field("title", "Short, specific name for the finding."),
                "conclusion": text_field("conclusion", "Current finding with enough context to reuse."),
                "source_excerpt": text_field("source_excerpt", "Short verbatim quote from this thread."),
            },
            required=("title", "conclusion", "source_excerpt"),
        ),
        tool(
            "update_pin", "Revise a pin",
            "Revise a pin in this thread while preserving its original excerpt and revision history.",
            {
                "pin_id": {"type": "string", "format": "uuid"},
                "expected_revision": {
                    "type": "integer", "minimum": 1, "maximum": 2_147_483_647,
                    "description": "Current revision returned by list_pins.",
                },
                "title": text_field("title", "Replacement title, if needed."),
                "conclusion": text_field("conclusion", "New self-contained conclusion."),
                "change_note": text_field("change_note", "What changed and why."),
            },
            required=("pin_id", "expected_revision", "conclusion", "change_note"),
        ),
        tool(
            "list_pins", "Pins",
            "Open or list pins in this Codex thread. Supply a pin ID to read its revision history.",
            {
                "pin_id": {"type": "string", "format": "uuid"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5},
                "offset": {"type": "integer", "minimum": 0, "maximum": MAX_OFFSET, "default": 0},
            },
            read_only=True,
            meta={
                "ui": {"resourceUri": PANEL_URI},
                "openai/ui": {"entrypoints": [{"type": "thread"}]},
            },
        ),
    ]
}


class RpcError(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message


def uuid_string(value, label):
    try:
        return str(uuid.UUID(value))
    except (ValueError, AttributeError):
        raise PinError(f"{label} must be a UUID.") from None


def thread_scope(arguments, metadata):
    host_id = metadata.get("threadId")
    fallback_id = arguments.pop("thread_id", None)
    if host_id is not None:
        thread_id = uuid_string(host_id, "Host thread ID")
        if fallback_id is not None and fallback_id != thread_id:
            raise PinError("The supplied thread ID does not match the active Codex thread.")
        return thread_id
    if fallback_id is not None:
        return fallback_id
    raise PinError(
        "The host did not supply a thread ID. Reopen Pins from the Codex conversation "
        "or call this tool with the conversation's exact thread_id."
    )


def validate_arguments(name, arguments):
    schema = TOOLS[name]["inputSchema"]
    result = {}
    for key, value in arguments.items():
        field = schema["properties"].get(key)
        if field is None:
            raise PinError(f"Unknown argument: {key}.")
        if field["type"] == "integer":
            if type(value) is not int or not field["minimum"] <= value <= field["maximum"]:
                raise PinError(f"{key} must be an integer from {field['minimum']} to {field['maximum']}.")
        elif field.get("format") == "uuid":
            if not isinstance(value, str):
                raise PinError(f"{key} must be a UUID.")
            value = uuid_string(value, key)
        else:
            if not isinstance(value, str) or not value.strip() or len(value) > field["maxLength"]:
                raise PinError(f"{key} must contain 1 to {field['maxLength']} characters.")
            if key != "source_excerpt":
                value = value.strip()
        result[key] = value
    for key in schema["required"]:
        if key not in result:
            raise PinError(f"{key} is required.")
    return result


def data_path():
    if override := os.environ.get("THREAD_PINS_DB"):
        return Path(override).expanduser()
    codex_dir = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    return codex_dir / "thread-pins" / "pins.sqlite3"


def call_tool(params):
    name = params.get("name")
    if not isinstance(name, str) or name not in TOOLS:
        raise RpcError(-32602, "Unknown tool.")
    arguments = params.get("arguments", {})
    metadata = params.get("_meta", {})
    if not isinstance(arguments, dict) or not isinstance(metadata, dict):
        raise RpcError(-32602, "Tool arguments and metadata must be objects.")

    try:
        arguments = validate_arguments(name, arguments)
        thread_id = thread_scope(arguments, metadata)
        store = PinStore(data_path())
        try:
            result = run_tool(store, name, thread_id, arguments)
        finally:
            store.close()
    except PinError as error:
        return tool_error(str(error))
    except (OSError, sqlite3.Error) as error:
        print(f"Thread Pins storage error: {type(error).__name__}", file=sys.stderr)
        return tool_error("Could not access the local pin database.")

    return {
        "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
        "structuredContent": result,
    }


def run_tool(store, name, thread_id, arguments):
    source_url = f"codex://threads/{thread_id}"
    if name == "create_pin":
        pin, created = store.create(thread_id, **arguments)
        return {"pin": pin, "created": created, "source_url": source_url}
    if name == "update_pin":
        arguments.setdefault("title", None)
        pin, updated = store.update(thread_id, **arguments)
        return {"pin": pin, "updated": updated, "source_url": source_url}

    limit = arguments.get("limit", 5)
    offset = arguments.get("offset", 0)
    if pin_id := arguments.get("pin_id"):
        pin = store.get(thread_id, pin_id)
        # Anchor history to the version read above, even if another process revises the pin.
        history = store.history(pin_id, limit + 1, offset, pin["revision"])
        return {
            "pin": pin, "revisions": history[:limit],
            "thread_id": thread_id, "source_url": source_url,
            "next_offset": next_offset(history, limit, offset),
        }
    pins = store.list(thread_id, limit + 1, offset)
    return {
        "pins": pins[:limit], "thread_id": thread_id, "source_url": source_url,
        "next_offset": next_offset(pins, limit, offset),
    }


def next_offset(rows, limit, offset):
    if len(rows) > limit and offset + limit <= MAX_OFFSET:
        return offset + limit
    return None


def tool_error(message):
    return {"content": [{"type": "text", "text": message}], "isError": True}


def dispatch(method, params):
    if method == "initialize":
        requested = params.get("protocolVersion")
        if not isinstance(requested, str):
            raise RpcError(-32602, "A protocol version is required.")
        return {
            "protocolVersion": requested if requested in PROTOCOL_VERSIONS else "2025-11-25",
            "serverInfo": {"name": "thread-pins", "version": VERSION},
            "capabilities": {"tools": {}, "resources": {}},
            "instructions": (
                "Use Thread Pins to preserve substantial findings and decisions for later turns. "
                "Read the existing pin before revising a conclusion. Use the current Codex thread."
            ),
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": list(TOOLS.values())}
    if method == "tools/call":
        return call_tool(params)
    if method == "resources/list":
        return {"resources": [{"uri": PANEL_URI, "name": "Pins", "mimeType": PANEL_TYPE}]}
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "resources/read":
        if params.get("uri") != PANEL_URI:
            raise RpcError(-32002, "Resource not found.")
        return {"contents": [{
            "uri": PANEL_URI, "mimeType": PANEL_TYPE,
            "text": PANEL_PATH.read_text(encoding="utf-8"),
        }]}
    raise RpcError(-32601, "Method not found.")


def respond(line):
    request_id = None
    try:
        try:
            request = json.loads(line)
        except (UnicodeDecodeError, ValueError):
            raise RpcError(-32700, "Invalid JSON.") from None
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
            raise RpcError(-32600, "Invalid JSON-RPC request.")
        if not isinstance(method := request.get("method"), str):
            raise RpcError(-32600, "Invalid JSON-RPC method.")
        if "id" not in request:
            return None
        if type(request["id"]) not in (str, int):
            raise RpcError(-32600, "Invalid JSON-RPC request ID.")
        request_id = request["id"]
        params = request.get("params", {})
        if not isinstance(params, dict):
            raise RpcError(-32602, "Parameters must be an object.")
        return {"jsonrpc": "2.0", "id": request_id, "result": dispatch(method, params)}
    except RpcError as error:
        return {
            "jsonrpc": "2.0", "id": request_id,
            "error": {"code": error.code, "message": error.message},
        }
    except Exception as error:
        print(f"Thread Pins request error: {type(error).__name__}", file=sys.stderr)
        return {
            "jsonrpc": "2.0", "id": request_id,
            "error": {"code": -32603, "message": "Internal server error."},
        }


if __name__ == "__main__":
    for line in sys.stdin.buffer:
        if line.strip() and (response := respond(line)) is not None:
            print(json.dumps(response), flush=True)
