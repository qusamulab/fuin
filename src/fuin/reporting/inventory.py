"""Read-only ZIP inventory for APKs and app bundles. No extraction to disk."""

import re
import zipfile
from collections import Counter
from pathlib import Path

from defusedxml import ElementTree

_CATEGORIES = ("Native libraries", "Assets", "DEX", "Resources", "Other")
_MAVEN = re.compile(r"(?:^|/)META-INF/maven/([^/]+)/([^/]+)/pom\.(xml|properties)$")
_LICENSE = re.compile(r"^(?:licen[cs]es?|notice|copying)(?:[._-].*)?$", re.I)


def category(name: str, bundle: bool) -> str:
    path = name.partition("/")[2] if bundle else name
    if path.startswith("lib/") and path.endswith(".so"):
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


def inventory(path: str, info: dict) -> dict:
    """Account for compressed bytes, plus headers, signing block and padding.

    Identify components from explicit metadata only. Bound optional metadata reads
    so an oversized POM cannot exhaust memory or break a pack job.
    """
    bundle = path.lower().endswith(".aab")
    totals = dict.fromkeys(_CATEGORIES, 0)
    files: Counter[str] = Counter()
    components: dict[str, dict] = {}
    notices = []
    budget = 4 * 1024 * 1024
    with zipfile.ZipFile(path) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            name = entry.filename
            kind = category(name, bundle)
            files[name] += entry.compress_size
            totals[kind] += entry.compress_size
            leaf = name.rsplit("/", 1)[-1]
            if _LICENSE.match(leaf):
                notices.append({"name": "fuin:license-file", "value": name})
            if kind == "Native libraries" or leaf.endswith((".aar", ".jar")):
                components[name] = {
                    "type": "library",
                    "name": leaf,
                    "properties": [{"name": "fuin:path", "value": name}],
                }
            match = _MAVEN.search(name)
            marker = bool(re.search(r"(?:^|/)META-INF/[^/]+\.version$", name))
            if not (match or marker) or entry.file_size > min(65536, budget):
                continue
            budget -= entry.file_size
            try:
                content = archive.read(entry).decode("utf-8", "replace")
            except OSError, RuntimeError, zipfile.BadZipFile:
                continue
            if match:
                group, artifact, ext = match.groups()
                component = components.setdefault(
                    name.rsplit("/", 1)[0], {"type": "library", "group": group, "name": artifact}
                )
                _pom(component, content, ext)
            elif content.strip() and len(content.strip()) < 256:
                components[name] = {
                    "type": "library",
                    "name": leaf.removesuffix(".version"),
                    "version": content.strip(),
                }
    size = Path(path).stat().st_size
    totals["ZIP & signing"] = size - sum(totals.values())
    app = {"type": "application", "name": info.get("package_name") or "unknown"}
    if info.get("version_name"):
        app["version"] = info["version_name"]
    bom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {"component": app},
        "components": [components[k] for k in sorted(components)],
        "properties": notices,
    }
    return {"size_bytes": size, "categories": totals, "files": dict(files), "sbom": bom}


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
