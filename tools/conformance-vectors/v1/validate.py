#!/usr/bin/env python3
"""Offline validator shared by vector authors and future conformance runners."""

from __future__ import annotations

import argparse
from functools import lru_cache
import json
import math
import re
import sys
import unicodedata
import zipfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

try:
    from jsonschema import Draft202012Validator, validators
except ImportError as exc:
    raise SystemExit("Install test tooling with: python3 -m pip install -r tools/conformance-vectors/v1/requirements.txt") from exc


SCHEMA_PATH = Path(__file__).with_name("schema.json")
SUPPORTED_FORMAT_VERSIONS = (1,)
EXTENSION_KEY = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?(?::[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)*")
EXTENSION_FORBIDDEN = re.compile(r"""[<>&'"\x00-\x08\x0b\x0c\x0e-\x1f]""")
# Other script, SQL and LDAP branches in Core require characters already rejected above.
EXTENSION_INJECTION = re.compile(r"(?ai:javascript)\s*:|(?ai:union)\s+(?ai:select)|--\s*\Z|\)\(|\|\(|\.\.[/\\]")
EXTENSION_EVENT_HANDLER = re.compile(r"(?ai:on)(?=([^\s=]+)\s*=)")
CURSOR_UNREPRESENTABLE = re.compile(r"[\x00\ud800-\udfff]")
# .NET \w matches combining marks and connector punctuation, but excludes
# other numbers and matches UTF-16 code units rather than supplementary letters.
DOTNET_WORD_CATEGORIES = frozenset(("Ll", "Lu", "Lt", "Lo", "Lm", "Mn", "Nd", "Pc"))
# Correct BMP word-category differences between Python Unicode 13–17 and .NET 11's Unicode 16.
DOTNET_WORD_ADDITIONS = re.compile(
    r"[\u0870-\u0887\u0889-\u088e\u0897-\u089f\u08b5\u08c8-\u08d2\u0c3c\u0c5d\u0cdd\u0ece"
    r"\u170d\u171f\u180f\u1ac1-\u1ace\u1b4c\u1c89-\u1c8a\u1dfa\u2c2f\u2c5f\u9ffd-\u9fff"
    r"\ua7c0-\ua7c1\ua7cb-\ua7cd\ua7d0-\ua7d1\ua7d3\ua7d5-\ua7dc\ua7f2-\ua7f4]"
)
DOTNET_WORD_REMOVALS = re.compile(r"[\u088f\u0c5c\u0cdc\u1734\u1acf-\u1add\u1ae0-\u1aeb\ua7ce-\ua7cf\ua7d2\ua7d4\ua7f1]")
# CLI integer arguments require integer JSON tokens, not integral floats or booleans.
VectorValidator = validators.extend(
    Draft202012Validator,
    type_checker=Draft202012Validator.TYPE_CHECKER.redefine("integer", lambda checker, value: type(value) is int),
)


@lru_cache(maxsize=4)
def _compiled_vector_validator(schema_bytes: bytes) -> Any:
    schema = _decode_json(schema_bytes.decode("utf-8"))
    Draft202012Validator.check_schema(schema)
    return VectorValidator(schema)


class VectorError(ValueError):
    """A located incompatibility in a conformance vector or its release artifact."""


def _pointer(parts: Any) -> str:
    return "".join("/" + str(part).replace("~", "~0").replace("/", "~1") for part in parts) or "/"


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise VectorError(f"/: duplicate JSON field {key!r}")
        value[key] = item
    return value


def _check_finite_json(value: Any, parts: tuple[str | int, ...] = ()) -> None:
    # Preserve the v1 overflow limit without converting retained numbers to floats.
    if isinstance(value, (float, Decimal)) and not math.isfinite(value):
        raise VectorError(f"{_pointer(parts)}: nonfinite JSON number {value!r} is not supported")
    if isinstance(value, dict):
        for key, item in value.items():
            _check_finite_json(item, (*parts, key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _check_finite_json(item, (*parts, index))


def _json_equal(actual: Any, expected: Any) -> bool:
    if isinstance(actual, float):
        actual = Decimal(str(actual))
    if isinstance(expected, float):
        expected = Decimal(str(expected))
    if type(actual) in (int, Decimal) and type(expected) in (int, Decimal):
        return actual == expected
    if type(actual) is not type(expected):
        return False
    if isinstance(actual, dict):
        return actual.keys() == expected.keys() and all(
            _json_equal(actual[key], expected[key]) for key in actual)
    if isinstance(actual, list):
        return len(actual) == len(expected) and all(
            _json_equal(actual_item, expected_item) for actual_item, expected_item in zip(actual, expected))
    return actual == expected


def _parse_decimal(token: str) -> Decimal:
    try:
        return Decimal(token)
    except InvalidOperation as exc:
        coefficient = token.lower().split("e", 1)[0]
        if not coefficient.strip("-.0"):
            return Decimal(coefficient)
        raise VectorError("/: nonzero JSON decimal exceeds the supported exponent range") from exc


def _decode_json(source: str | bytes) -> Any:
    try:
        document = json.loads(source, parse_float=_parse_decimal, object_pairs_hook=_no_duplicate_keys)
    except RecursionError as exc:
        raise VectorError("/: JSON nesting exceeds the decoder limit") from exc
    _check_finite_json(document)
    return document


def _encode_json(value: Any, *, sort_keys: bool = False, ensure_ascii: bool = True,
                 indent: int | None = None) -> str:
    """Encode parsed JSON values without rounding decimals or quoting them as strings."""
    def scalar(item: Any) -> str:
        if isinstance(item, Decimal):
            if not item.is_finite():
                raise ValueError("Cannot encode a nonfinite JSON number")
            number = str(item)
            return number if "." in number or "E" in number else number + ".0"
        return json.dumps(item, ensure_ascii=ensure_ascii, allow_nan=False)

    def collection(opening: str, closing: str, entries: list[str], depth: int) -> str:
        if not entries or indent is None:
            return opening + ",".join(entries) + closing
        padding = " " * (indent * (depth + 1))
        return opening + "\n" + padding + (",\n" + padding).join(entries) + "\n" + " " * (indent * depth) + closing

    def encode(item: Any, depth: int) -> str:
        if isinstance(item, dict):
            keys = sorted(item) if sort_keys else item
            separator = ": " if indent is not None else ":"
            return collection("{", "}", [scalar(key) + separator + encode(item[key], depth + 1) for key in keys], depth)
        if isinstance(item, list):
            return collection("[", "]", [encode(child, depth + 1) for child in item], depth)
        return scalar(item)

    return encode(value, 0)


def _load_json(path: Path, *, data: bytes | None = None) -> Any:
    try:
        return _decode_json(path.read_text(encoding="utf-8") if data is None else data.decode("utf-8"))
    except VectorError as exc:
        raise VectorError(f"{path}:{exc}") from exc
    except (OSError, ValueError, RecursionError) as exc:
        raise VectorError(f"{path}:/: {exc}") from exc


def package_identity(artifact: Path) -> tuple[str, str]:
    """Read identity from the immutable nupkg, never from a project file."""
    try:
        with zipfile.ZipFile(artifact) as archive:
            nuspecs = [name for name in archive.namelist() if name.endswith(".nuspec") and "/" not in name]
            if len(nuspecs) != 1:
                raise VectorError(f"{artifact}:/: expected exactly one root .nuspec, found {len(nuspecs)}")
            root = ElementTree.fromstring(archive.read(nuspecs[0]))
    except (OSError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
        raise VectorError(f"{artifact}:/: cannot read NuGet release artifact: {exc}") from exc
    metadata = next((node for node in root if node.tag.rsplit("}", 1)[-1] == "metadata"), None)
    if metadata is None:
        raise VectorError(f"{artifact}:/metadata: .nuspec /metadata is missing")
    fields = {node.tag.rsplit("}", 1)[-1]: (node.text or "").strip() for node in metadata}
    if not fields.get("id") or not fields.get("version"):
        raise VectorError(f"{artifact}:/metadata: .nuspec /metadata/id and /metadata/version are required")
    return fields["id"], fields["version"]


def _schema_errors(document: Any, source: Path, validator: Draft202012Validator) -> list[str]:
    findings: list[str] = []
    for error in sorted(validator.iter_errors(document), key=lambda item: (list(map(str, item.absolute_path)), item.message)):
        path = list(error.absolute_path)
        if error.validator == "additionalProperties" and isinstance(error.instance, dict):
            properties = error.schema.get("properties", {})
            patterns = error.schema.get("patternProperties", {})
            unexpected = sorted(
                key for key in error.instance
                if key not in properties and not any(re.search(pattern, key) for pattern in patterns))
            if unexpected:
                findings.extend(
                    f"{source}:{_pointer([*path, key])}: additional property {key!r} is not allowed"
                    for key in unexpected)
                continue
        if error.validator == "required":
            match = re.search(r"'([^']+)' is a required property", error.message)
            if match:
                path.append(match.group(1))
        findings.append(f"{source}:{_pointer(path)}: {error.message}")
    return findings


def _payload_depth(value: Any, depth: int = 0) -> int:
    if not isinstance(value, (dict, list)):
        return depth
    depth += 1
    if depth > 64:
        return depth
    children = value.values() if isinstance(value, dict) else value
    deepest = depth
    for item in children:
        deepest = max(deepest, _payload_depth(item, depth))
        if deepest > 64:
            break
    return deepest


def _utf16_length(value: str) -> int:
    return len(value.encode("utf-16-le", errors="surrogatepass")) // 2


def _is_dotnet_word(character: str) -> bool:
    return (ord(character) <= 0xFFFF
            and not DOTNET_WORD_REMOVALS.fullmatch(character)
            and (unicodedata.category(character) in DOTNET_WORD_CATEGORIES
                 or DOTNET_WORD_ADDITIONS.fullmatch(character) is not None))


def _has_extension_injection(value: str) -> bool:
    return EXTENSION_INJECTION.search(value) is not None or any(
        all(_is_dotnet_word(character) for character in match[1])
        for match in EXTENSION_EVENT_HANDLER.finditer(value)
    )


def _check_extensions(extensions: dict[str, str], pointer: str, findings: list[str]) -> None:
    if len(extensions) > 32:
        findings.append(f"{pointer}: at most 32 extensions are allowed")

    seen_keys: set[str] = set()
    total_size = 0
    for key, value in extensions.items():
        escaped_key = "".join(character if character.isprintable() else json.dumps(character)[1:-1]
                              for character in _pointer((key,)))
        location = pointer + escaped_key
        canonical_key = key.lower()
        if canonical_key in seen_keys:
            findings.append(f"{location}: extension keys must be unique regardless of case")
        seen_keys.add(canonical_key)
        if canonical_key == "actor:globaladmin" or canonical_key.startswith("identity:"):
            findings.append(f"{location}: extension key is reserved")
        elif len(key) > 100 or not EXTENSION_KEY.fullmatch(key) or _has_extension_injection(key):
            findings.append(f"{location}: extension key is invalid")

        if _utf16_length(value) > 1000 or EXTENSION_FORBIDDEN.search(value) or _has_extension_injection(value):
            findings.append(f"{location}: extension value is invalid")
            continue
        try:
            total_size += len(key.encode("utf-8")) + len(value.encode("utf-8"))
        except UnicodeEncodeError:
            findings.append(f"{location}: extension key and value must be valid UTF-8")

    if total_size > 4096:
        findings.append(f"{pointer}: combined extension size exceeds 4096 UTF-8 bytes")


def _check_step(step: dict[str, Any], pointer: str, findings: list[str]) -> None:
    if _payload_depth(step["payload"]) > 64:
        findings.append(f"{pointer}/payload: exceeds Core JSON maximum depth 64")
    kind = step["kind"]
    envelope = step["envelope"]
    gateway = step["expectedGateway"]
    body = gateway["body"]
    path = "/api/v1/commands" if kind == "command" else "/api/v1/queries"
    if gateway["path"] != path:
        findings.append(f"{pointer}/expectedGateway/path: {kind} must use {path}")
    if kind == "command":
        for field in ("entityId", "pageSize", "offset", "cursor"):
            if field in envelope:
                findings.append(f"{pointer}/envelope/{field}: query-only input is invalid for a command")
        if "extensions" in envelope:
            _check_extensions(envelope["extensions"], f"{pointer}/envelope/extensions", findings)
        wrong_kind_fields = ("queryType", "projectionType", "projectionActorType", "entityId", "paging")
    else:
        for field in ("correlationId", "idempotencyKey", "extensions"):
            if field in envelope:
                findings.append(f"{pointer}/envelope/{field}: command-only input is invalid for a query")
        if (cursor := envelope.get("cursor")) is not None:
            location = f"{pointer}/envelope/cursor"
            if "offset" in envelope:
                findings.append(f"{location}: cursor cannot be combined with offset")
            if CURSOR_UNREPRESENTABLE.search(cursor):
                findings.append(f"{location}: must be valid Unicode text without NUL")
            elif _utf16_length(cursor) > 4096:
                findings.append(f"{location}: exceeds 4096 UTF-16 code units")
        wrong_kind_fields = ("commandType", "messageId", "correlationId", "idempotencyKey", "extensions")
    for field in wrong_kind_fields:
        if field in body:
            findings.append(f"{pointer}/expectedGateway/body/{field}: request field is invalid for a {kind}")
    if body.get("tenant") != envelope["tenant"]:
        findings.append(f"{pointer}/expectedGateway/body/tenant: must equal envelope tenant")
    routing_fields = ("domain", "aggregateId", "commandType") if kind == "command" else (
        "domain", "aggregateId", "queryType")
    if kind == "query" and ("projectionType" in body or "projectionActorType" in body):
        routing_fields += ("projectionType",)
    for field in routing_fields:
        if not isinstance(body.get(field), str) or not body[field].strip():
            findings.append(f"{pointer}/expectedGateway/body/{field}: required nonblank Gateway routing value")
    if kind == "command" and not isinstance(body.get("payload"), dict):
        findings.append(f"{pointer}/expectedGateway/body/payload: expected submitted Payload object is required")
    elif kind == "query" and step["payload"] is None and "payload" in body:
        findings.append(f"{pointer}/expectedGateway/body/payload: JSON null Query payload must be omitted")
    elif kind == "query" and step["payload"] is not None and "payload" not in body:
        findings.append(f"{pointer}/expectedGateway/body/payload: non-null Query payload must be emitted")
    elif kind == "query" and step["payload"] is not None and not isinstance(step["payload"], dict) \
            and not _json_equal(body["payload"], step["payload"]):
        findings.append(f"{pointer}/expectedGateway/body/payload: non-object Query payload must equal the input Payload")
    for field in ("aggregateId", "entityId", "idempotencyKey", "extensions"):
        if field in envelope and body.get(field) != envelope[field]:
            findings.append(f"{pointer}/expectedGateway/body/{field}: must equal supplied envelope value")
    masks = gateway["maskGenerated"]
    if kind == "command" and "/messageId" not in masks:
        findings.append(f"{pointer}/expectedGateway/maskGenerated: command messageId must be marked generated")
    if "/correlationId" in masks and "correlationId" in envelope:
        findings.append(f"{pointer}/expectedGateway/maskGenerated: caller-supplied correlationId cannot be masked")
    if "/correlationId" not in masks and kind == "command" and "correlationId" not in envelope:
        findings.append(f"{pointer}/expectedGateway/maskGenerated: generated correlationId must be masked")
    if kind == "query" and masks:
        findings.append(f"{pointer}/expectedGateway/maskGenerated: query request has no generated identifiers")
    for field in masks:
        if body.get(field[1:]) != "<generated>":
            findings.append(f"{pointer}/expectedGateway/body{field}: generated identifier must use <generated> placeholder")
    if kind == "command" and "correlationId" in envelope and body.get("correlationId") != envelope["correlationId"]:
        findings.append(f"{pointer}/expectedGateway/body/correlationId: caller-supplied identifier must match exactly")
    if kind == "command" and "idempotencyKey" not in envelope and "idempotencyKey" in body:
        findings.append(f"{pointer}/expectedGateway/body/idempotencyKey: absent caller key must remain absent")
    if kind == "command" and "extensions" not in envelope and "extensions" in body:
        findings.append(f"{pointer}/expectedGateway/body/extensions: absent envelope extensions must remain absent")
    if kind == "command" and "correlationId" not in step["scriptedResponse"]["echoRequestFields"]:
        findings.append(f"{pointer}/scriptedResponse/echoRequestFields: command response must echo request correlationId")
    if kind == "query" and step["scriptedResponse"]["echoRequestFields"]:
        findings.append(f"{pointer}/scriptedResponse/echoRequestFields: query request has no identifiers to echo")
    if kind == "query":
        if "entityId" not in envelope and "entityId" in body:
            findings.append(f"{pointer}/expectedGateway/body/entityId: absent envelope entityId must remain absent")
        paging = {field: envelope[field] for field in ("pageSize", "offset", "cursor") if field in envelope}
        expected_paging = body.get("paging")
        if not paging and "paging" in body:
            findings.append(f"{pointer}/expectedGateway/body/paging: absent envelope paging must remain absent")
        elif paging and (not isinstance(expected_paging, dict) or expected_paging.keys() != paging.keys()
                         or any(type(expected_paging[field]) is not type(value) or expected_paging[field] != value
                                for field, value in paging.items())):
            findings.append(f"{pointer}/expectedGateway/body/paging: must equal supplied envelope paging")


def shape_coverage(declared: Any, expected_shapes: dict[str, str]) -> list[dict[str, Any]]:
    """Group restored Catalog operations by module-scoped, opaque Operation Shape key with the vectors that cover each.

    The C# Core.Tests ``OperationShape`` is the only shape derivation; the key is compared here only as a string.
    """
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for operation, shape in sorted(expected_shapes.items()):
        module = operation.split(".", 1)[0]
        group = groups.setdefault((module, shape), {"module": module, "shape": shape, "operations": [], "vectors": []})
        group["operations"].append(operation)
        if operation in declared:
            group["vectors"].append(operation)
    return [groups[key] for key in sorted(groups)]


def _shape_map_error(expected_shapes: Any) -> str | None:
    if not isinstance(expected_shapes, dict) or not all(
            isinstance(name, str) and isinstance(shape, str) and shape.strip() for name, shape in expected_shapes.items()):
        return ("/operations: expected an object mapping each canonical restored Catalog operation name "
                "to its nonblank Operation Shape key")
    return None


def validate_vectors(
    paths: list[Path], artifact: Path, expected_package: tuple[str, str] | None = None,
    expected_shapes: dict[str, str] | None = None, reports: list[str] | None = None,
    *, snapshots: dict[Path, bytes] | None = None,
) -> list[str]:
    """Apply identical schema, semantic, artifact and optional Operation Shape coverage checks.

    A package version that differs while the package ID matches is appended to ``reports`` and never fails.
    """
    if not paths:
        return ["/: at least one vector path is required"]
    try:
        artifact_id, artifact_version = package_identity(artifact)
    except VectorError as exc:
        return [str(exc)]
    findings: list[str] = []
    reported: list[str] = []
    if expected_package is not None:
        expected_id, expected_version = expected_package
        if artifact_id.casefold() != expected_id.casefold():
            findings.append(f"{artifact}:/metadata: artifact {artifact_id}@{artifact_version} does not match restored package {expected_id}@{expected_version}")
        elif artifact_version != expected_version:
            reported.append(f"{artifact}:/metadata/version: artifact {artifact_id}@{artifact_version} differs from restored package version {expected_version}; reported, not failed")
    validator = _compiled_vector_validator(SCHEMA_PATH.read_bytes())
    seen: dict[str, Path] = {}
    for source in paths:
        try:
            document = _load_json(source) if snapshots is None else _load_json(source, data=snapshots[source])
        except VectorError as exc:
            findings.append(str(exc))
            continue
        if isinstance(document, dict) and "formatVersion" in document and document["formatVersion"] not in SUPPORTED_FORMAT_VERSIONS:
            findings.append(f"{source}:/formatVersion: unsupported format version {document['formatVersion']!r}; supported: {SUPPORTED_FORMAT_VERSIONS}")
        errors = _schema_errors(document, source, validator)
        findings.extend(errors)
        if errors or not isinstance(document, dict):
            continue
        package = document["package"]
        if package["id"].casefold() != artifact_id.casefold():
            findings.append(f"{source}:/package: vector {package['id']}@{package['version']} does not match release artifact {artifact_id}@{artifact_version}")
        elif package["version"] != artifact_version:
            reported.append(f"{source}:/package/version: vector {package['id']}@{package['version']} differs from release artifact version {artifact_version}; reported, not failed")
        operation = document["operation"]
        if operation in seen:
            findings.append(f"{source}:/operation: duplicate {operation!r}; first declared in {seen[operation]}")
        seen[operation] = source
        invocation = document["invocation"]
        if invocation["operation"] != operation or invocation["kind"] != document["kind"]:
            findings.append(f"{source}:/invocation: operation and kind must match the vector header")
        for group in ("prerequisites", "postconditions"):
            for index, step in enumerate(document[group]):
                _check_step(step, f"{source}:/{group}/{index}", findings)
        _check_step(invocation, f"{source}:/invocation", findings)
    if expected_shapes is not None:
        error = _shape_map_error(expected_shapes)
        if error is not None:
            findings.append(error)
        else:
            for group in shape_coverage(seen, expected_shapes):
                if not group["vectors"]:
                    findings.append(f"{group['module']}: Operation Shape '{group['shape']}' has no approved vector "
                                    f"(operations: {', '.join(group['operations'])}).")
            for operation in sorted(set(seen) - set(expected_shapes)):
                findings.append(f"{seen[operation]}:/operation: {operation!r} is absent from the restored Catalog")
    if reports is not None:
        reports.extend(item for item in reported if item not in reports)
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, required=True, help="immutable owning Contracts .nupkg")
    parser.add_argument("--expected-package-id", help="runner's restored flagged package ID")
    parser.add_argument("--expected-package-version", help="runner's restored flagged exact package version")
    parser.add_argument("--operations-file", type=Path,
                        help="JSON object mapping canonical restored Catalog operation names to Operation Shape keys")
    parser.add_argument("vectors", nargs="+", type=Path)
    args = parser.parse_args(argv)
    if (args.expected_package_id is None) != (args.expected_package_version is None):
        parser.error("--expected-package-id and --expected-package-version must be supplied together")
    shapes = None
    if args.operations_file is not None:
        try:
            shapes = _load_json(args.operations_file)
        except VectorError as exc:
            print(exc, file=sys.stderr)
            return 1
        if isinstance(shapes, list):
            print(f"{args.operations_file}:/: the array form is refused; expected an object mapping each canonical "
                  "restored Catalog operation name to its Operation Shape key", file=sys.stderr)
            return 1
        if _shape_map_error(shapes) is not None:
            print(f"{args.operations_file}:/: expected an object mapping each canonical restored Catalog operation name "
                  "to its nonblank Operation Shape key", file=sys.stderr)
            return 1
    expected = (args.expected_package_id, args.expected_package_version) if args.expected_package_id is not None else None
    reports: list[str] = []
    findings = validate_vectors(args.vectors, args.artifact, expected, shapes, reports)
    # Reports never change the exit code.
    for report in reports:
        print(f"reported: {report}", file=sys.stderr)
    if findings:
        print("\n".join(findings), file=sys.stderr)
        return 1
    print(f"Validated {len(args.vectors)} vector(s) against {args.artifact}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
