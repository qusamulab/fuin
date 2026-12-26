"""Read-only ZIP inventory for APKs and app bundles. No extraction to disk."""

import re
import zipfile
from collections import Counter
from pathlib import Path

from defusedxml import ElementTree

from fuin.axml.constants import UNKNOWN_PACKAGE
from fuin.contract import is_native_lib

_CATEGORIES = ("Native libraries", "Assets", "DEX", "Resources", "Other")
_MAVEN = re.compile(r"(?:^|/)META-INF/maven/([^/]+)/([^/]+)/pom\.(xml|properties)$")
_VERSION_MARKER = re.compile(r"(?:^|/)META-INF/[^/]+\.version$")
_LICENSE = re.compile(r"^(?:licen[cs]es?|notice|copying)(?:[._-].*)?$", re.I)

# Bounds on optional metadata reads, per entry and per archive, so an oversized
# POM cannot exhaust memory or break a pack job.
_MAX_METADATA_ENTRY = 64 * 1024
_MAX_METADATA_TOTAL = 4 * 1024 * 1024


def category(name: str, bundle: bool) -> str:
    path = name.partition("/")[2] if bundle else name
    if is_native_lib(path):
        return "Native libraries"
    if path.startswith("assets/"):
        return "Assets"
    if re.fullmatch(r"(?:dex/)?classes\d*\.dex", path):
        return "DEX"
    if path.startswith("res/") or path in ("resources.arsc", "resources.pb"):
        return "Resources"
    return "Other"


def _pom(component: dict, content: str, extension: str) -> None:
    if extension == "properties":
        fields = dict(re.findall(r"(?m)^([A-Za-z]+)\s*=\s*(.+)$", content))
        version = fields.get("version")
    else:
        if "<!DOCTYPE" in content or "<!ENTITY" in content:
            return
        try:
            pom = ElementTree.fromstring(content)
        except ElementTree.ParseError, ValueError:
            return
        version = pom.findtext("{*}version")
        names = [
            el.text.strip()
            for el in pom.findall("{*}licenses/{*}license/{*}name")
            if el.text and el.text.strip()
        ]
        if names:
            component["licenses"] = [{"license": {"name": n}} for n in dict.fromkeys(names)]
    if version and version.strip() and "$" not in version:
        component["version"] = version.strip()


class _Components:
    """Libraries identified from explicit metadata, keyed by where they were found."""

    def __init__(self, archive: zipfile.ZipFile) -> None:
        self._archive = archive
        self._budget = _MAX_METADATA_TOTAL
        self._found: dict[str, dict] = {}

    def add_library(self, name: str) -> None:
        self._found[name] = {
            "type": "library",
            "name": _leaf(name),
            "properties": [{"name": "fuin:path", "value": name}],
        }

    def read_metadata(self, entry: zipfile.ZipInfo) -> None:
        """Pick up Maven coordinates or an AndroidX version marker, if this is one."""
        name = entry.filename
        maven = _MAVEN.search(name)
        if not maven and not _VERSION_MARKER.search(name):
            return
        content = self._read(entry)
        if content is None:
            return
        if maven:
            group, artifact, extension = maven.groups()
            # pom.xml and pom.properties describe the same component.
            component = self._found.setdefault(
                name.rsplit("/", 1)[0], {"type": "library", "group": group, "name": artifact}
            )
            _pom(component, content, extension)
        elif (version := content.strip()) and len(version) < 256:
            self._found[name] = {
                "type": "library",
                "name": _leaf(name).removesuffix(".version"),
                "version": version,
            }

    def _read(self, entry: zipfile.ZipInfo) -> str | None:
        if entry.file_size > min(_MAX_METADATA_ENTRY, self._budget):
            return None
        self._budget -= entry.file_size
        try:
            return self._archive.read(entry).decode("utf-8", "replace")
        except OSError, RuntimeError, zipfile.BadZipFile:
            return None

    def sorted(self) -> list[dict]:
        return [self._found[key] for key in sorted(self._found)]


def _leaf(name: str) -> str:
    return name.rsplit("/", 1)[-1]


def _sbom(info: dict, components: list[dict], notices: list[dict]) -> dict:
    app = {"type": "application", "name": info.get("package_name") or UNKNOWN_PACKAGE}
    if info.get("version_name"):
        app["version"] = info["version_name"]
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {"component": app},
        "components": components,
        "properties": notices,
    }


def inventory(path: str, info: dict) -> dict:
    """Account for compressed bytes, plus headers, signing block and padding.

    Components are identified from explicit metadata only.
    """
    bundle = path.lower().endswith(".aab")
    totals = dict.fromkeys(_CATEGORIES, 0)
    files: Counter[str] = Counter()
    notices: list[dict] = []
    with zipfile.ZipFile(path) as archive:
        components = _Components(archive)
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            name = entry.filename
            kind = category(name, bundle)
            files[name] += entry.compress_size
            totals[kind] += entry.compress_size
            if _LICENSE.match(_leaf(name)):
                notices.append({"name": "fuin:license-file", "value": name})
            if kind == "Native libraries" or name.endswith((".aar", ".jar")):
                components.add_library(name)
            components.read_metadata(entry)
    size = Path(path).stat().st_size
    totals["ZIP & signing"] = size - sum(totals.values())
    return {
        "size_bytes": size,
        "categories": totals,
        "files": dict(files),
        "sbom": _sbom(info, components.sorted(), notices),
    }


def size_report(current: dict, baseline: dict | None = None, limit: int = 10) -> dict:
    """Rank both additions and removals, preserving the direction of each delta."""
    files = current["files"]
    largest = sorted(files, key=lambda n: (-files[n], n))[:limit]
    changes = None
    if baseline is not None:
        prior = baseline["files"]
        delta = {
            name: files.get(name, 0) - prior.get(name, 0) for name in files.keys() | prior.keys()
        }
        ranked = sorted((n for n in delta if delta[n]), key=lambda n: (-abs(delta[n]), n))
        changes = [{"name": n, "delta_bytes": delta[n]} for n in ranked[:limit]]
    return {
        "size_bytes": current["size_bytes"],
        "categories": current["categories"],
        "largest": [{"name": n, "bytes": files[n]} for n in largest],
        "changes": changes,
    }
