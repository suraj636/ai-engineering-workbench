"""Gatekeeper for A2UI cards: validates model UI JSON before the browser ever sees it."""
from __future__ import annotations

import json
import math
import re
from typing import Any

A2UI_VERSION = "1.0"
CATALOG_ID_DEFAULT = "https://chat-bot.local/a2ui/catalog/v1"
ALLOWED_ACTIONS = (
    "show_itinerary",
    "compare_options",
    "select_option",
    "continue_chat",
)
ALLOWED_COMPONENTS = (
    "Column",
    "Row",
    "Card",
    "Text",
    "Button",
    "ChoiceCards",
    "Divider",
)
MESSAGE_KEYS = (
    "createSurface",
    "updateComponents",
    "updateDataModel",
    "deleteSurface",
)

ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
PATH_RE = re.compile(r"^/(?:[A-Za-z0-9_\-]+(?:/[A-Za-z0-9_\-]+)*)?$")
MAX_SURFACES = 10
MAX_CHILDREN = 40

CATALOG_DESCRIPTION = """Catalog id: {catalog_id}
Allowed components (all component objects need `id` and `component`):
- Column: `children` (array of component ids), optional `gap` (sm|md|lg), optional `align` (start|center|stretch)
- Row: `children` (array of component ids), optional `gap` (sm|md|lg), optional `align` (start|center|stretch), optional `wrap` (boolean)
- Card: `child` (component id), optional `tone` (plain|tinted|accent)
- Text: `text` (string or {{"@path": "/some/value"}}), optional `variant` (h1|h2|h3|body|caption)
- Button: `label` (short string), optional `variant` (primary|secondary|ghost), required `action`: {{"event": {{"name": "<allowed action>", "context": {{...}}}}}}
- ChoiceCards: `options` (2-6 objects with `id`, `title`, optional `subtitle`, `description`, `meta`, `accent` (emerald|amber|blue|violet|rose|slate), `art` (river|ridge|lake|peak|city|dunes)), optional `value` (string or {{"@path": "/selected"}})
- Divider: no extra properties
Allowed action event names: {actions}
Bindings use JSON Pointer objects like {{"@path": "/selectedDestination"}}. The root component id must be `root`.
""".format(catalog_id=CATALOG_ID_DEFAULT, actions=", ".join(ALLOWED_ACTIONS))


class A2UIValidationError(ValueError):
    """Raised when a card payload breaks the rules."""
    pass


def _fail(message: str) -> None:
    """Raise a validation error with a readable reason."""
    raise A2UIValidationError(message)


def _json_size(value: Any) -> int:
    """Byte size of a value as JSON, for payload limits."""
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _require_keys(
    obj: Any,
    *,
    allowed: set[str],
    required: set[str],
    where: str,
) -> None:
    """Reject objects with missing or unsupported properties."""
    if not isinstance(obj, dict):
        _fail(f"{where} must be an object")
    keys = set(obj.keys())
    unknown = keys - allowed
    missing = required - keys
    if unknown:
        _fail(f"{where} has unsupported properties: {', '.join(sorted(unknown))}")
    if missing:
        _fail(f"{where} is missing properties: {', '.join(sorted(missing))}")


def _validate_id(value: Any, where: str) -> str:
    """Check an id/surface id follows the safe naming rules."""
    if not isinstance(value, str) or not ID_RE.match(value):
        _fail(f"{where} must be a valid identifier")
    return value


def _validate_binding(value: Any, where: str) -> str:
    """Check a {"@path": ...} data binding is well-formed."""
    _require_keys(value, allowed={"@path"}, required={"@path"}, where=where)
    path = value["@path"]
    if not isinstance(path, str) or len(path) > 200 or not PATH_RE.match(path):
        _fail(f"{where} has an invalid @path binding")
    return path


def _validate_dynamic_string(value: Any, where: str, max_len: int = 2000) -> None:
    """Allow a literal string or a @path binding, nothing else."""
    if isinstance(value, dict):
        _validate_binding(value, where)
        return
    if not isinstance(value, str) or len(value) > max_len:
        _fail(f"{where} must be a string up to {max_len} characters or a @path binding")


def _validate_json_value(
    value: Any,
    *,
    where: str,
    max_depth: int,
    allow_bindings: bool,
    current_depth: int = 0,
) -> None:
    """Recursively check plain JSON values stay small and safe."""
    if current_depth > max_depth:
        _fail(f"{where} exceeds maximum nesting depth")
    if value is None or isinstance(value, (bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            _fail(f"{where} contains a non-finite number")
        return
    if isinstance(value, str):
        if len(value) > 500:
            _fail(f"{where} contains a string longer than 500 characters")
        return
    if isinstance(value, list):
        if len(value) > 30:
            _fail(f"{where} contains too many array items")
        for index, item in enumerate(value):
            _validate_json_value(
                item,
                where=f"{where}[{index}]",
                max_depth=max_depth,
                allow_bindings=allow_bindings,
                current_depth=current_depth + 1,
            )
        return
    if isinstance(value, dict):
        if allow_bindings and set(value.keys()) == {"@path"}:
            _validate_binding(value, where)
            return
        if len(value) > 30:
            _fail(f"{where} contains too many object keys")
        for key, item in value.items():
            if not isinstance(key, str) or not key or len(key) > 64:
                _fail(f"{where} has an invalid key")
            if key.startswith("@"):
                _fail(f"{where} contains an unresolved binding or unsupported @ property")
            _validate_json_value(
                item,
                where=f"{where}.{key}",
                max_depth=max_depth,
                allow_bindings=allow_bindings,
                current_depth=current_depth + 1,
            )
        return
    _fail(f"{where} contains an unsupported value")


def _validate_action(
    action: Any,
    *,
    where: str,
    allow_bindings: bool = True,
    max_bytes: int = 2000,
) -> None:
    """Check a button action uses an allowlisted event + context."""
    _require_keys(action, allowed={"event"}, required={"event"}, where=where)
    event = action["event"]
    _require_keys(
        event,
        allowed={"name", "context"},
        required={"name"},
        where=f"{where}.event",
    )
    if event["name"] not in ALLOWED_ACTIONS:
        _fail(f"{where}.event.name is not an allowed action")
    if "context" in event:
        context = event["context"]
        if not isinstance(context, dict):
            _fail(f"{where}.event.context must be an object")
        _validate_json_value(
            context,
            where=f"{where}.event.context",
            max_depth=3,
            allow_bindings=allow_bindings,
        )
        if _json_size(context) > max_bytes:
            _fail(f"{where}.event.context is too large")


def validate_action_request(action: Any, max_bytes: int = 2000) -> dict[str, Any]:
    """Validate an incoming action from the browser (bindings must already be resolved)."""
    _require_keys(
        action,
        allowed={"name", "context"},
        required={"name"},
        where="action",
    )
    name = action["name"]
    if name not in ALLOWED_ACTIONS:
        _fail("This action is not allowed")
    context = action.get("context", {})
    if context is None:
        context = {}
    if not isinstance(context, dict):
        _fail("Action context must be an object")
    for key in context:
        if key.startswith("@"):
            _fail("Action context contains an unresolved binding")
    _validate_json_value(
        context,
        where="action.context",
        max_depth=2,
        allow_bindings=False,
    )
    if _json_size(context) > max_bytes:
        _fail("Action context is too large")
    return {"name": name, "context": context}


def _validate_component(
    component: Any,
    *,
    where: str,
    max_bytes: int,
) -> dict[str, Any]:
    """Check one component against the allowlisted catalog."""
    if not isinstance(component, dict):
        _fail(f"{where} must be an object")
    component_type = component.get("component")
    if component_type not in ALLOWED_COMPONENTS:
        _fail(f"{where} uses an unsupported component type")
    _validate_id(component.get("id"), f"{where}.id")
    base = {"id", "component"}

    if component_type in {"Column", "Row"}:
        allowed = base | {"children", "gap", "align"}
        if component_type == "Row":
            allowed |= {"wrap"}
        _require_keys(
            component, allowed=allowed, required=base | {"children"}, where=where
        )
        children = component["children"]
        if not isinstance(children, list) or not children or len(children) > MAX_CHILDREN:
            _fail(f"{where}.children must be a non-empty array of component ids")
        for index, child in enumerate(children):
            _validate_id(child, f"{where}.children[{index}]")
        if "gap" in component and component["gap"] not in {"sm", "md", "lg"}:
            _fail(f"{where}.gap must be sm, md, or lg")
        if "align" in component and component["align"] not in {"start", "center", "stretch"}:
            _fail(f"{where}.align must be start, center, or stretch")
        if "wrap" in component and not isinstance(component["wrap"], bool):
            _fail(f"{where}.wrap must be a boolean")
    elif component_type == "Card":
        _require_keys(
            component,
            allowed=base | {"child", "tone"},
            required=base | {"child"},
            where=where,
        )
        _validate_id(component["child"], f"{where}.child")
        if "tone" in component and component["tone"] not in {"plain", "tinted", "accent"}:
            _fail(f"{where}.tone must be plain, tinted, or accent")
    elif component_type == "Text":
        _require_keys(
            component,
            allowed=base | {"text", "variant"},
            required=base | {"text"},
            where=where,
        )
        _validate_dynamic_string(component["text"], f"{where}.text")
        if "variant" in component and component["variant"] not in {
            "h1",
            "h2",
            "h3",
            "body",
            "caption",
        }:
            _fail(f"{where}.variant is not supported")
    elif component_type == "Button":
        _require_keys(
            component,
            allowed=base | {"label", "variant", "action"},
            required=base | {"label", "action"},
            where=where,
        )
        label = component["label"]
        if not isinstance(label, str) or not label.strip() or len(label) > 80:
            _fail(f"{where}.label must be a non-empty string up to 80 characters")
        if "variant" in component and component["variant"] not in {
            "primary",
            "secondary",
            "ghost",
        }:
            _fail(f"{where}.variant is not supported")
        _validate_action(component["action"], where=f"{where}.action", max_bytes=max_bytes)
    elif component_type == "ChoiceCards":
        _require_keys(
            component,
            allowed=base | {"options", "value"},
            required=base | {"options"},
            where=where,
        )
        options = component["options"]
        if not isinstance(options, list) or not (2 <= len(options) <= 6):
            _fail(f"{where}.options must contain 2 to 6 options")
        seen: set[str] = set()
        for index, option in enumerate(options):
            option_where = f"{where}.options[{index}]"
            _require_keys(
                option,
                allowed={
                    "id",
                    "title",
                    "subtitle",
                    "description",
                    "meta",
                    "accent",
                    "art",
                },
                required={"id", "title"},
                where=option_where,
            )
            option_id = _validate_id(option["id"], f"{option_where}.id")
            if option_id in seen:
                _fail(f"{where}.options contains duplicate ids")
            seen.add(option_id)
            if not isinstance(option["title"], str) or not option["title"].strip() or len(option["title"]) > 80:
                _fail(f"{option_where}.title must be a non-empty string up to 80 characters")
            for field, max_len in (("subtitle", 120), ("description", 240), ("meta", 60)):
                if field in option and (
                    not isinstance(option[field], str) or len(option[field]) > max_len
                ):
                    _fail(f"{option_where}.{field} is invalid")
            if "accent" in option and option["accent"] not in {
                "emerald",
                "amber",
                "blue",
                "violet",
                "rose",
                "slate",
            }:
                _fail(f"{option_where}.accent is not supported")
            if "art" in option and option["art"] not in {
                "river",
                "ridge",
                "lake",
                "peak",
                "city",
                "dunes",
            }:
                _fail(f"{option_where}.art is not supported")
        if "value" in component:
            value = component["value"]
            if isinstance(value, dict):
                _validate_binding(value, f"{where}.value")
            elif not isinstance(value, str) or len(value) > 64:
                _fail(f"{where}.value must be a string or an @path binding")
    elif component_type == "Divider":
        _require_keys(component, allowed=base, required=base, where=where)

    if _json_size(component) > max_bytes:
        _fail(f"{where} is too large")
    return dict(component)


def _validate_components_list(
    components: Any,
    *,
    where: str,
    max_components: int,
    max_bytes: int,
) -> list[dict[str, Any]]:
    """Check a whole component list and reject duplicate ids."""
    if not isinstance(components, list) or not components:
        _fail(f"{where} must be a non-empty array")
    if len(components) > max_components:
        _fail(f"{where} exceeds the maximum component count")
    seen: set[str] = set()
    cleaned: list[dict[str, Any]] = []
    for index, component in enumerate(components):
        item = _validate_component(
            component, where=f"{where}[{index}]", max_bytes=max_bytes
        )
        if item["id"] in seen:
            _fail(f"{where} contains duplicate component id {item['id']}")
        seen.add(item["id"])
        cleaned.append(item)
    return cleaned


def _component_children(component: dict[str, Any]) -> list[str]:
    """List the child ids a component points to (for tree checks)."""
    component_type = component["component"]
    if component_type in {"Column", "Row"}:
        return list(component["children"])
    if component_type == "Card":
        return [component["child"]]
    return []


def _validate_tree(
    components: dict[str, dict[str, Any]], *, max_depth: int, max_components: int
) -> None:
    """Walk from root and reject missing ids, cycles, orphans, deep trees."""
    if "root" not in components:
        _fail("Surface needs a component with id 'root'")
    if len(components) > max_components:
        _fail("Surface exceeds the maximum component count")
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(component_id: str, depth: int) -> None:
        """Recursive walk helper used by _validate_tree."""
        if depth > max_depth:
            _fail("Surface component tree exceeds maximum depth")
        if component_id in visiting:
            _fail("Surface component tree contains a cycle")
        if component_id in visited:
            return
        component = components.get(component_id)
        if component is None:
            _fail(f"Component references missing id {component_id}")
        visiting.add(component_id)
        for child_id in _component_children(component):
            if child_id not in components:
                _fail(f"Component references missing id {child_id}")
            visit(child_id, depth + 1)
        visiting.remove(component_id)
        visited.add(component_id)

    visit("root", 0)
    if len(visited) != len(components):
        _fail("Surface contains components that are not reachable from root")


def _set_data_pointer(data: Any, path: str, value: Any) -> Any:
    """Set a value inside a surface data model by JSON Pointer path."""
    if not path or path == "/":
        return value
    parts = [part.replace("~1", "/").replace("~0", "~") for part in path.split("/")[1:]]
    root = data if isinstance(data, (dict, list)) else {}
    current: Any = root
    for index, part in enumerate(parts[:-1]):
        next_part = parts[index + 1]
        if isinstance(current, dict):
            if part not in current or not isinstance(current[part], (dict, list)):
                current[part] = [] if next_part.isdigit() else {}
            current = current[part]
        elif isinstance(current, list):
            try:
                position = int(part)
            except ValueError:
                _fail("Invalid data model path")
            while len(current) <= position:
                current.append({})
            if not isinstance(current[position], (dict, list)):
                current[position] = [] if next_part.isdigit() else {}
            current = current[position]
        else:
            _fail("Invalid data model path")
    last = parts[-1]
    if isinstance(current, dict):
        current[last] = value
    elif isinstance(current, list):
        try:
            position = int(last)
        except ValueError:
            _fail("Invalid data model path")
        while len(current) <= position:
            current.append(None)
        current[position] = value
    return root


class A2UIValidator:
    """Stateful validator for a stream of A2UI v1.0 agent-to-renderer messages."""

    def __init__(
        self,
        *,
        catalog_id: str = CATALOG_ID_DEFAULT,
        max_payload_bytes: int = 65536,
        max_components: int = 60,
        max_depth: int = 8,
    ) -> None:
        """Start empty, remembering the catalog and size/depth limits."""
        self.catalog_id = catalog_id
        self.max_payload_bytes = max_payload_bytes
        self.max_components = max_components
        self.max_depth = max_depth
        self.surfaces: dict[str, dict[str, Any]] = {}

    def validate_block(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Validate a batch of messages in order, updating surface state."""
        if not isinstance(messages, list) or not messages:
            _fail("A2UI block must contain a non-empty array of messages")
        if len(messages) > 20:
            _fail("A2UI block contains too many messages")
        if _json_size(messages) > self.max_payload_bytes:
            _fail("A2UI payload exceeds the maximum size")
        validated: list[dict[str, Any]] = []
        for index, message in enumerate(messages):
            validated.append(self._validate_message(message, index))
        return validated

    def _validate_message(self, message: Any, index: int) -> dict[str, Any]:
        """Validate one envelope message and apply it to surface state."""
        where = f"message[{index}]"
        if not isinstance(message, dict):
            _fail(f"{where} must be an object")
        if message.get("version") != A2UI_VERSION:
            _fail(f"{where}.version must be {A2UI_VERSION}")
        payload_keys = [key for key in message.keys() if key != "version"]
        if len(payload_keys) != 1 or payload_keys[0] not in MESSAGE_KEYS:
            _fail(
                f"{where} must contain version and exactly one of: {', '.join(MESSAGE_KEYS)}"
            )
        if len(message.keys()) != 2:
            _fail(f"{where} has unsupported envelope properties")
        kind = payload_keys[0]
        payload = message[kind]
        if not isinstance(payload, dict):
            _fail(f"{where}.{kind} must be an object")

        if kind == "createSurface":
            _require_keys(
                payload,
                allowed={
                    "surfaceId",
                    "catalogId",
                    "sendDataModel",
                    "components",
                    "dataModel",
                },
                required={"surfaceId"},
                where=f"{where}.createSurface",
            )
            surface_id = _validate_id(payload["surfaceId"], f"{where}.createSurface.surfaceId")
            if surface_id in self.surfaces:
                _fail(f"Surface {surface_id} already exists")
            if len(self.surfaces) >= MAX_SURFACES:
                _fail("Too many active surfaces")
            if "catalogId" in payload and payload["catalogId"] != self.catalog_id:
                _fail("Surface uses an unsupported catalogId")
            if "sendDataModel" in payload and not isinstance(payload["sendDataModel"], bool):
                _fail("sendDataModel must be a boolean")
            components_map: dict[str, dict[str, Any]] = {}
            if "components" in payload:
                components = _validate_components_list(
                    payload["components"],
                    where=f"{where}.createSurface.components",
                    max_components=self.max_components,
                    max_bytes=self.max_payload_bytes,
                )
                components_map = {component["id"]: component for component in components}
                _validate_tree(
                    components_map,
                    max_depth=self.max_depth,
                    max_components=self.max_components,
                )
            data_model: Any = {}
            if "dataModel" in payload:
                if not isinstance(payload["dataModel"], dict):
                    _fail("createSurface.dataModel must be an object")
                if _json_size(payload["dataModel"]) > self.max_payload_bytes:
                    _fail("createSurface.dataModel is too large")
                _validate_json_value(
                    payload["dataModel"],
                    where=f"{where}.createSurface.dataModel",
                    max_depth=6,
                    allow_bindings=False,
                )
                data_model = json.loads(json.dumps(payload["dataModel"], ensure_ascii=False))
            self.surfaces[surface_id] = {
                "components": components_map,
                "dataModel": data_model,
            }
        elif kind == "updateComponents":
            _require_keys(
                payload,
                allowed={"surfaceId", "components"},
                required={"surfaceId", "components"},
                where=f"{where}.updateComponents",
            )
            surface_id = _validate_id(payload["surfaceId"], f"{where}.updateComponents.surfaceId")
            surface = self.surfaces.get(surface_id)
            if surface is None:
                _fail(f"updateComponents references unknown surface {surface_id}")
            components = _validate_components_list(
                payload["components"],
                where=f"{where}.updateComponents.components",
                max_components=self.max_components,
                max_bytes=self.max_payload_bytes,
            )
            merged = dict(surface["components"])
            for component in components:
                merged[component["id"]] = component
            _validate_tree(
                merged,
                max_depth=self.max_depth,
                max_components=self.max_components,
            )
            surface["components"] = merged
        elif kind == "updateDataModel":
            _require_keys(
                payload,
                allowed={"surfaceId", "path", "value"},
                required={"surfaceId", "value"},
                where=f"{where}.updateDataModel",
            )
            surface_id = _validate_id(payload["surfaceId"], f"{where}.updateDataModel.surfaceId")
            surface = self.surfaces.get(surface_id)
            if surface is None:
                _fail(f"updateDataModel references unknown surface {surface_id}")
            path = payload.get("path", "/")
            if not isinstance(path, str) or len(path) > 200 or not PATH_RE.match(path):
                _fail("updateDataModel.path is not a valid JSON pointer")
            value = payload["value"]
            _validate_json_value(
                value,
                where=f"{where}.updateDataModel.value",
                max_depth=6,
                allow_bindings=False,
            )
            if _json_size(value) > self.max_payload_bytes:
                _fail("updateDataModel.value is too large")
            copied = json.loads(json.dumps(value, ensure_ascii=False))
            try:
                surface["dataModel"] = _set_data_pointer(surface["dataModel"], path, copied)
            except A2UIValidationError:
                raise
        elif kind == "deleteSurface":
            _require_keys(
                payload,
                allowed={"surfaceId"},
                required={"surfaceId"},
                where=f"{where}.deleteSurface",
            )
            surface_id = _validate_id(payload["surfaceId"], f"{where}.deleteSurface.surfaceId")
            self.surfaces.pop(surface_id, None)

        return json.loads(json.dumps(message, ensure_ascii=False))


def validate_a2ui_messages(
    messages: list[dict[str, Any]],
    *,
    catalog_id: str = CATALOG_ID_DEFAULT,
    max_payload_bytes: int = 65536,
    max_components: int = 60,
    max_depth: int = 8,
) -> list[dict[str, Any]]:
    """One-shot validation for a fresh message list."""
    validator = A2UIValidator(
        catalog_id=catalog_id,
        max_payload_bytes=max_payload_bytes,
        max_components=max_components,
        max_depth=max_depth,
    )
    return validator.validate_block(messages)
