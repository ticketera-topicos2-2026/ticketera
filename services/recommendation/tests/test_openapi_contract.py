"""Contract test: the committed openapi.yaml against the schema FastAPI generates (change
e2-semantic-recommendations, task 1.14; D-24).

Like the contract test of sales, it reads the agreed openapi.yaml and the schema of the app that `create_app`
builds. Like that of catalog, it compares both directions: every operation exists on both sides with the same
path, method, operationId, success status, success response schema and query parameter names. Every schema of
the agreed document has a generated schema of the same name with the same required fields and property names,
followed through references, array items and inline objects, so the venue that FastAPI generates as its own
component is compared with the inline venue of the contract.

Left unchecked: types, formats, enum values, `maxItems` and `maxLength` (the API tests check the 200-character
limit), nullability, `security` (FastAPI generates no security scheme from api/auth.py), header parameters
(FastAPI lists the Authorization header that api/auth.py reads), and every response other than the success
one, including the validation schemas FastAPI adds for 422.
"""

from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

from recommendation.api.app import create_app
from tests.adapters import fake_adapters

CONTRACT = Path(__file__).resolve().parent.parent / "openapi.yaml"
METHODS = {"get", "head", "post", "put", "patch", "delete"}
SCHEMA_REFERENCE = "#/components/schemas/"


def agreed_document() -> dict[str, Any]:
    document: dict[str, Any] = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    return document


def generated_document() -> dict[str, Any]:
    return create_app(fake_adapters()).openapi()


def operations(document: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (path, method): operation
        for path, item in document["paths"].items()
        for method, operation in item.items()
        if method in METHODS
    }


def success_status(operation: dict[str, Any]) -> str:
    codes: list[str] = [str(code) for code in operation["responses"] if str(code).startswith("2")]
    return min(codes)


def success_schema(operation: dict[str, Any]) -> str | None:
    """The name of the schema the success response references, or None when it references none."""
    response = operation["responses"][success_status(operation)]
    reference = response.get("content", {}).get("application/json", {}).get("schema", {}).get("$ref")
    return reference.removeprefix(SCHEMA_REFERENCE) if isinstance(reference, str) else None


def query_parameters(operation: dict[str, Any]) -> set[str]:
    return {parameter["name"] for parameter in operation.get("parameters", []) if parameter["in"] == "query"}


def schemas(document: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = document.get("components", {}).get("schemas", {})
    return found


def shape(schema: dict[str, Any], document: dict[str, Any]) -> Any:
    """The required fields and property names of a schema, followed through references, array items and
    nested objects; None for any other schema, such as a string."""
    reference = schema.get("$ref")
    if isinstance(reference, str):
        return shape(schemas(document)[reference.removeprefix(SCHEMA_REFERENCE)], document)
    if "items" in schema:
        return {"items": shape(schema["items"], document)}
    if "properties" in schema:
        return {
            "required": sorted(schema.get("required", [])),
            "properties": {name: shape(value, document) for name, value in schema["properties"].items()},
        }
    return None


def test_every_operation_matches_the_agreed_contract() -> None:
    """D-24: the contract test fails when the implementation drifts from the agreed openapi.yaml."""
    agreed = operations(agreed_document())
    generated = operations(generated_document())

    assert sorted(generated) == sorted(agreed)
    for key, operation in agreed.items():
        actual = generated[key]
        assert actual.get("operationId") == operation["operationId"], key
        assert success_status(actual) == success_status(operation), key
        assert success_schema(actual) == success_schema(operation), key
        assert query_parameters(actual) == query_parameters(operation), key


def test_every_agreed_schema_matches_the_generated_one() -> None:
    """D-24: each schema of the agreed openapi.yaml has the same required fields and property names in the
    generated document (design, API Contracts: RecommendationList and Recommendation)."""
    agreed = agreed_document()
    generated = generated_document()

    for name, schema in schemas(agreed).items():
        assert name in schemas(generated), name
        assert shape(schemas(generated)[name], generated) == shape(schema, agreed), name
