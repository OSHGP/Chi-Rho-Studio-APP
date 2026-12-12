"""Bounded data-only Controller v2 contract. V1 stays in its original normalizer."""

import json
import re

ID = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")
MAX_BYTES = 65536
MAX_NODES = 1024
MAX_DEPTH = 16
ICONS = frozenset(
    (
        "map",
        "media",
        "scripture",
        "play",
        "scene",
        "camera",
        "announcements",
        "person",
        "baptism",
        "choir",
        "piano",
        "standby",
        "ending",
        "transparent",
        "idle",
        "pin",
    )
)
MISSING = object()


def normalize_controller(value):
    # Check wire bounds before walking a package-controlled hierarchy.
    try:
        if (
            len(
                json.dumps(
                    value, ensure_ascii=False, allow_nan=False, separators=(",", ":")
                ).encode()
            )
            > MAX_BYTES
        ):
            raise ValueError("Controller is too large")
    except (TypeError, RecursionError, OverflowError) as exc:
        raise ValueError("Invalid Controller data") from exc
    seen = set()
    nodes = 0

    def fields(obj, allowed):
        if type(obj) is not dict or set(obj) - set(allowed):
            raise ValueError("Unknown Controller fields")

    def label(text):
        if (
            not isinstance(text, str)
            or not text.strip()
            or len(text) > 160
            or any(ord(c) < 32 for c in text)
        ):
            raise ValueError("Invalid Controller label")
        return text

    def ident(text):
        if not isinstance(text, str) or not ID.fullmatch(text):
            raise ValueError("Invalid Controller ID")
        return text

    def common(obj):
        name = ident(obj.get("id"))
        if name in seen:
            raise ValueError("Duplicate Controller ID")
        seen.add(name)
        enabled = obj.get("enabled", True)
        if type(enabled) is not bool:
            raise ValueError("Invalid enabled state")
        result = dict(id=name, label=label(obj.get("label")), enabled=enabled)
        if "icon" in obj:
            if not isinstance(obj["icon"], str) or obj["icon"] not in ICONS:
                raise ValueError("Unsupported Controller icon")
            result["icon"] = obj["icon"]
        return result

    def branch(obj, depth):
        nonlocal nodes
        nodes += 1
        if depth > MAX_DEPTH or nodes > MAX_NODES:
            raise ValueError("Controller tree exceeds limits")
        fields(obj, ("id", "label", "enabled", "icon", "children"))
        result = common(obj)
        if "children" in obj:
            children = obj["children"]
            if type(children) is not list or not children:
                raise ValueError("Branches need children")
            result["children"] = [branch(child, depth + 1) for child in children]
        return result

    fields(value, ("version", "title", "revision", "controls"))
    if type(value.get("version")) is not int or value["version"] != 2:
        raise ValueError("Unsupported Controller version")
    result = dict(
        version=2,
        title=label(value.get("title")),
        revision=ident(value.get("revision")),
    )
    controls = value.get("controls")
    if type(controls) is not list or not 1 <= len(controls) <= 64:
        raise ValueError("Invalid Controller controls")
    normalized = []
    for control in controls:
        kind = control.get("type") if type(control) is dict else None
        if not isinstance(kind, str):
            raise ValueError("Invalid Controller type")
        allowed = {
            "button": (),
            "tree": ("nodes", "current"),
            "checkbox": ("value",),
            "select": ("options", "value"),
        }.get(kind)
        if allowed is None:
            raise ValueError("Unsupported Controller control")
        fields(
            control,
            (
                "type",
                "id",
                "label",
                "enabled",
                *(("icon",) if kind == "button" else ()),
                *allowed,
            ),
        )
        item = dict(type=kind, **common(control))
        if kind == "tree":
            roots = control.get("nodes")
            if type(roots) is not list or not roots:
                raise ValueError("Empty Controller tree")
            item["nodes"] = [branch(root, 1) for root in roots]
            leaves = {
                node["id"]
                for node, _ in walk_tree(item["nodes"])
                if "children" not in node
            }
            current = control.get("current")
            if current is not None and (
                not isinstance(current, str) or current not in leaves
            ):
                raise ValueError("Invalid live tree destination")
            item["current"] = current
        elif kind == "checkbox":
            if type(control.get("value")) is not bool:
                raise ValueError("Invalid checkbox value")
            item["value"] = control["value"]
        elif kind == "select":
            options = control.get("options")
            if type(options) is not list or not 1 <= len(options) <= 128:
                raise ValueError("Invalid Controller choices")
            choices = []
            option_ids = set()
            for option in options:
                fields(option, ("id", "label", "enabled"))
                name = ident(option.get("id"))
                enabled = option.get("enabled", True)
                if name in option_ids or type(enabled) is not bool:
                    raise ValueError("Invalid Controller choice")
                option_ids.add(name)
                choices.append(
                    dict(id=name, label=label(option.get("label")), enabled=enabled)
                )
            if (
                type(control.get("value")) is not str
                or control["value"] not in option_ids
            ):
                raise ValueError("Invalid selected choice")
            item.update(options=choices, value=control["value"])
        normalized.append(item)
    result["controls"] = normalized
    return result


def walk_tree(nodes, enabled=True):
    for node in nodes:
        available = enabled and node["enabled"]
        yield node, available
        yield from walk_tree(node.get("children", ()), available)


def action_allowed(menu, action, value=MISSING):
    if menu["version"] == 1:
        return value is MISSING and any(
            item["id"] == action and item["enabled"] for item in menu["items"]
        )
    for control in menu["controls"]:
        if not control["enabled"]:
            continue
        kind = control["type"]
        if kind == "tree":
            if value is MISSING and any(
                node["id"] == action and enabled and "children" not in node
                for node, enabled in walk_tree(control["nodes"])
            ):
                return True
        elif control["id"] == action:
            if kind == "button":
                return value is MISSING
            if kind == "checkbox":
                return type(value) is bool
            return type(value) is str and any(
                option["id"] == value and option["enabled"]
                for option in control["options"]
            )
    return False
