"""App bundle metadata, read with Google's bundletool.

The counterpart of :mod:`fuin.apk.info`, and it returns the same manifest keys.
"""

import os
import shutil
import zipfile
from pathlib import Path

from defusedxml import ElementTree

from fuin.apk.tools import run_tool
from fuin.axml.constants import ANDROID_NS
from fuin.axml.info import COMPONENT_FIELDS, PERMISSION_TAGS, empty_manifest_info

_ANDROID = f"{{{ANDROID_NS}}}"


def _number(value: str | None) -> int | None:
    return int(value) if value and value.isdecimal() else None


def _manifest(xml: str) -> dict:
    if "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        raise ValueError("Invalid bundle manifest.")
    root = ElementTree.fromstring(xml)
    app = root.find("application")
    sdk = root.find("uses-sdk")
    info = empty_manifest_info()
    info.update(
        package_name=root.get("package"),
        version_name=root.get(_ANDROID + "versionName"),
        version_code=_number(root.get(_ANDROID + "versionCode")),
    )
    if sdk is not None:
        info.update(
            min_sdk=_number(sdk.get(_ANDROID + "minSdkVersion")),
            target_sdk=_number(sdk.get(_ANDROID + "targetSdkVersion")),
        )
    if app is not None:
        info["debuggable"] = {"true": True, "false": False}.get(
            app.get(_ANDROID + "debuggable", "false")
        )
        for tag, field in COMPONENT_FIELDS.items():
            info[field] = len(app.findall(tag))
    info["permissions"] = [
        p.attrib[_ANDROID + "name"]
        for p in root
        if p.tag in PERMISSION_TAGS and _ANDROID + "name" in p.attrib
    ]
    return info


def _bundletool() -> list[str]:
    """The command that runs bundletool, preferring an explicitly configured JAR."""
    jar = os.getenv("FUIN_BUNDLETOOL_JAR", "")
    if jar and Path(jar).is_file() and shutil.which("java"):
        return ["java", "-jar", jar]
    if tool := shutil.which("bundletool"):
        return [tool]
    raise FileNotFoundError("Install bundletool or set FUIN_BUNDLETOOL_JAR and install Java.")


def bundle_info(path: str) -> dict:
    cmd = _bundletool()
    arg = f"--bundle={Path(path).resolve()}"
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if not {"BundleConfig.pb", "base/manifest/AndroidManifest.xml"}.issubset(names):
                raise ValueError("Missing base manifest or BundleConfig.pb.")
            modules = sorted(
                {n.split("/")[0] for n in names if n.endswith("/manifest/AndroidManifest.xml")}
            )
        run_tool([*cmd, "validate", arg], timeout=90)
        xml = run_tool([*cmd, "dump", "manifest", "--module=base", arg], timeout=45).stdout
        info = _manifest(xml)
    except (zipfile.BadZipFile, RuntimeError, ElementTree.ParseError, UnicodeError) as exc:
        raise ValueError(
            "Bundle validation or manifest read failed. Check with bundletool validate."
        ) from exc
    if not info["package_name"]:
        raise ValueError("Missing bundle package name.")
    dex = sorted(n for n in names if "/dex/" in n and n.endswith(".dex"))
    return {
        **info,
        "modules": modules,
        "dex_files": dex,
        "dex_count": len(dex),
        "file_size_bytes": Path(path).stat().st_size,
        "entry_count": len(names),
    }
