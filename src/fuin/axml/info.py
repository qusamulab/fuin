"""Manifest inspection: package name, version, permissions, component counts.

Byte-level only, like the rest of :mod:`fuin.axml`. The APK-level wrapper that
pulls the manifest out of a ZIP lives in :mod:`fuin.apk.info`.
"""

from fuin.axml.constants import (
    RES_DEBUGGABLE,
    RES_MIN_SDK,
    RES_NAME,
    RES_TARGET_SDK,
    RES_VERSION_CODE,
    RES_VERSION_NAME,
    STRING_POOL_OFFSET,
    TYPE_INT_BOOLEAN,
    TYPE_STRING,
)
from fuin.axml.reader import (
    Attribute,
    StartElement,
    StringPool,
    body_offset,
    iter_start_elements,
    read_string_pool,
)

PERMISSION_TAGS = frozenset({"uses-permission", "uses-permission-sdk-23", "uses-permission-sdk-m"})

# Component element → the count it contributes to in the manifest info.
COMPONENT_FIELDS = {
    "activity": "activities",
    "service": "services",
    "receiver": "receivers",
    "provider": "providers",
}


def empty_manifest_info() -> dict:
    """The shape :func:`parse_manifest` always returns.

    Callers index these keys unconditionally, so the failure paths have to
    return them too rather than a differently-shaped error dict.
    """
    return {
        "package_name": "",
        "version_code": None,
        "version_name": None,
        "min_sdk": None,
        "target_sdk": None,
        "debuggable": None,
        "permissions": [],
        "activities": 0,
        "services": 0,
        "receivers": 0,
        "providers": 0,
    }


class _ElementAttributes:
    """One element's attributes, looked up by resource ID or by literal name.

    ``android:*`` attributes carry a resource ID. Everything else — ``package``
    on ``<manifest>``, most notably — does not, so the string pool is the only
    way to find it. When an attribute is repeated, the last one wins.
    """

    def __init__(self, element: StartElement, pool: StringPool) -> None:
        self._pool = pool
        self._by_res_id = {pool.res_id(a.name_index): a for a in element.attributes}
        self._by_name_index = {a.name_index: a for a in element.attributes}

    def _raw_string(self, attr: Attribute) -> str:
        return self._pool.get(attr.raw_value_index) if attr.value_type == TYPE_STRING else ""

    def string(self, res_id: int) -> str:
        attr = self._by_res_id.get(res_id)
        if attr is None:
            return ""
        return self._raw_string(attr) or self._pool.get(attr.value_data)

    def integer(self, res_id: int) -> int | None:
        attr = self._by_res_id.get(res_id)
        return attr.value_data if attr else None

    def boolean(self, res_id: int, *, default: bool) -> bool | None:
        """None when the value is a reference that cannot be resolved here."""
        attr = self._by_res_id.get(res_id)
        if attr is None:
            return default
        return bool(attr.value_data) if attr.value_type == TYPE_INT_BOOLEAN else None

    def named(self, name: str) -> str:
        index = self._pool.index_of(name)
        attr = self._by_name_index.get(index) if index is not None else None
        return self._raw_string(attr) if attr else ""


def parse_manifest(axml: bytes) -> dict:
    """Extract metadata from a binary AndroidManifest.xml.

    Never raises on malformed input: an unparseable manifest yields the empty
    shape rather than an exception, because the input is untrusted.
    """
    result: dict = empty_manifest_info()

    pos = body_offset(axml)
    if pos is None:
        return result
    pool = read_string_pool(axml, STRING_POOL_OFFSET)
    if pool is None or not pool.strings:
        return result

    for element in iter_start_elements(axml, pos):
        tag = pool.get(element.name_index)
        attrs = _ElementAttributes(element, pool)

        if tag == "manifest":
            result["package_name"] = attrs.named("package") or attrs.string(0)
            result["version_code"] = attrs.integer(RES_VERSION_CODE)
            result["version_name"] = attrs.string(RES_VERSION_NAME)
        elif tag == "uses-sdk":
            result["min_sdk"] = attrs.integer(RES_MIN_SDK)
            result["target_sdk"] = attrs.integer(RES_TARGET_SDK)
        elif tag == "application":
            # Android defaults to false. An unresolved resource is unknown.
            result["debuggable"] = attrs.boolean(RES_DEBUGGABLE, default=False)
        elif tag in PERMISSION_TAGS:
            if permission := attrs.string(RES_NAME) or attrs.named("name"):
                result["permissions"].append(permission)
        elif tag in COMPONENT_FIELDS:
            result[COMPONENT_FIELDS[tag]] += 1

    return result
