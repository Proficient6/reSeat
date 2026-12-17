"""Resolve canonical documents offline and validate cross-entity references."""
import json
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry
from referencing.jsonschema import DRAFT202012

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "schemas"
OPENAPI = yaml.safe_load((SCHEMAS / "openapi.yaml").read_text(encoding="utf-8"))


def read_json(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def _documents():
    yield "openapi.yaml", OPENAPI
    for name in ("input.schema.json", "output.schema.json"):
        yield name, read_json(SCHEMAS / name)


REGISTRY = Registry().with_resources(
    ((SCHEMAS / name).as_uri(), DRAFT202012.create_resource(document))
    for name, document in _documents()
)


class ApiError(Exception):
    def __init__(self, status, code, message, path=None):
        super().__init__(message)
        self.status = status
        self.body = {"code": code, "message": message}
        if path is not None:
            self.body["path"] = path


def validate(component, instance):
    uri = (SCHEMAS / "openapi.yaml").as_uri()
    validator = Draft202012Validator(
        {"$ref": f"{uri}#/components/schemas/{component}"}, registry=REGISTRY
    )
    error = next(validator.iter_errors(instance), None)
    if error:
        path = "".join("/" + str(part).replace("~", "~0").replace("/", "~1")
                       for part in error.absolute_path)
        raise ApiError(422, "INVALID_INPUT", error.message, path)


def validate_references(scenario):
    """Call after schema validation. Paths are relative to the scenario."""
    indexes = {}
    for kind in ("groups", "guests", "tables", "constraints"):
        seen = set()
        for index, entity in enumerate(scenario[kind]):
            if entity["id"] in seen:
                raise ApiError(422, "INVALID_INPUT", "Duplicate ID", f"/{kind}/{index}/id")
            seen.add(entity["id"])
        indexes[kind] = seen

    def require(kind, value, path):
        if value not in indexes[kind]:
            raise ApiError(422, "INVALID_INPUT", f"Unknown {kind} reference", path)

    for index, table in enumerate(scenario["tables"]):
        if table["accessibleSlots"] > table["capacity"]:
            raise ApiError(422, "INVALID_INPUT", "Accessible slots exceed capacity",
                           f"/tables/{index}/accessibleSlots")

    for index, guest in enumerate(scenario["guests"]):
        for field, kind in (("groupId", "groups"), ("lockedTableId", "tables")):
            if field in guest:
                require(kind, guest[field], f"/guests/{index}/{field}")

    for index, rule in enumerate(scenario["constraints"]):
        if "groupId" in rule:
            require("groups", rule["groupId"], f"/constraints/{index}/groupId")
        for offset, guest_id in enumerate(rule.get("guestIds", [])):
            require("guests", guest_id, f"/constraints/{index}/guestIds/{offset}")
