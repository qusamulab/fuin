"""End-to-end packing orchestration shared by the CLI and the server pipeline.

Stages: load_stub → patch_manifest → encrypt_dex → encrypt_libs/assets →
inject → zipalign → sign → (verify) → done.
"""

import io
import json
import logging
import os
import shutil
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field

from fuin import config
from fuin.apk import (
    InjectedAssets,
    get_stub_dex,
    inject_encrypted_dex,
    keystore,
    patch_manifest,
    sha256_file,
    sign_apk,
    verify_apk_signature,
    zipalign,
)
from fuin.contract import EXTRA_DEX_RE, PRIMARY_DEX
from fuin.encryption import (
    encrypt_blob,
    encrypt_dex_strings,
    encrypt_native_libs,
    encrypt_resources,
    generate_key,
)

log = logging.getLogger(__name__)

ProgressCallback = Callable[[str, int], None]


@dataclass(frozen=True)
class PackOptions:
    """User-controllable options for a single pack invocation."""

    app_class: str | None = None
    encrypt_native: bool = True
    encrypt_assets: bool = True

    # Tri-state: ``None`` defers to the corresponding environment setting,
    # an explicit ``True``/``False`` always wins over it.
    encrypt_strings: bool | None = None
    root_detection: bool | None = None
    emulator_detection: bool | None = None
    strict_manifest_patch: bool | None = None
    verify_signature: bool | None = None

    exclude_files: tuple[str, ...] = field(default_factory=tuple)

    # Optional keystore overrides (CLI uses these; server inherits from config)
    keystore_path: str | None = None
    keystore_alias: str | None = None
    keystore_store_pass: str | None = None
    keystore_key_pass: str | None = None


@dataclass(frozen=True)
class PackResult:
    output_path: str
    sha256: str
    original_app_class: str


@dataclass(frozen=True, slots=True)
class _EncryptedDex:
    primary: bytes
    extra: bytes | None
    string_key: bytes | None


def _require_primary_dex(apk_path: str) -> None:
    with zipfile.ZipFile(apk_path, "r") as z:
        if PRIMARY_DEX not in z.namelist():
            raise ValueError(f"APK does not contain {PRIMARY_DEX}")


def _encrypt_dex_files(apk_path: str, key: bytes, *, encrypt_strings: bool) -> _EncryptedDex:
    with zipfile.ZipFile(apk_path, "r") as z:
        primary = z.read(PRIMARY_DEX)
        extra = {name: z.read(name) for name in sorted(z.namelist()) if EXTRA_DEX_RE.match(name)}

    string_key = None
    if encrypt_strings:
        primary, string_key = encrypt_dex_strings(primary, key)
        log.info("applied string encryption to classes.dex")

    return _EncryptedDex(
        primary=encrypt_blob(primary, key),
        extra=_bundle_extra_dex(extra, key) if extra else None,
        string_key=string_key,
    )


def _bundle_extra_dex(dex_files: dict[str, bytes], key: bytes) -> bytes:
    """Bundle classes2.dex, classes3.dex, ... into a ZIP, then encrypt as one blob."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as bundle:
        for name, data in dex_files.items():
            bundle.writestr(name, data)
    encrypted = encrypt_blob(buf.getvalue(), key)
    log.info("multidex: packed extra DEX bundle (%d bytes)", len(encrypted))
    return encrypted


def _resolve(explicit: bool | None, fallback: bool) -> bool:
    """Return ``explicit`` unless it was left unset, in which case ``fallback``."""
    return fallback if explicit is None else explicit


def _cert_fingerprint(ks: keystore.Keystore, *, configured: bool) -> bytes | None:
    """Digest of the signing certificate, for the stub's anti-repackaging check.

    A failure here silently disables that check, so it is only tolerated for
    the throwaway debug keystore. If the user pointed fuin at a real keystore
    and it cannot be read, that is a wrong password or a wrong path — failing
    the pack is better than shipping unprotected.
    """
    try:
        return keystore.extract_cert_fingerprint(ks.path, ks.store_pass)
    except (ValueError, OSError) as exc:
        if configured:
            raise ValueError(
                f"could not read the signing certificate from {ks.path}: {exc}"
            ) from exc
        log.warning("could not extract cert fingerprint: %s", exc)
        return None


def _build_security_policy(options: PackOptions, settings: config.Settings) -> bytes | None:
    root = _resolve(options.root_detection, settings.root_detection)
    emu = _resolve(options.emulator_detection, settings.emulator_detection)
    if not root and not emu:
        return None
    return json.dumps({"root_detection": root, "emulator_detection": emu}).encode()


def _build_assets(
    apk_path: str,
    key: bytes,
    dex: _EncryptedDex,
    ks: keystore.Keystore,
    options: PackOptions,
    settings: config.Settings,
    stub_dex: bytes,
) -> InjectedAssets:
    """Encrypt the selected entries of ``apk_path`` and gather all the stub needs."""
    cert_fingerprint = _cert_fingerprint(
        ks, configured=bool(options.keystore_path or settings.keystore_path)
    )
    excluded = set(options.exclude_files)
    native = (
        encrypt_native_libs(apk_path, key, exclude_files=excluded)
        if options.encrypt_native
        else None
    )
    resources = (
        encrypt_resources(apk_path, key, exclude_files=excluded) if options.encrypt_assets else None
    )
    return InjectedAssets(
        stub_dex=stub_dex,
        encrypted_extra_dex=dex.extra,
        cert_fingerprint=cert_fingerprint,
        security_policy=_build_security_policy(options, settings),
        string_key=dex.string_key,
        encrypted_libs=native.blobs if native else {},
        native_lib_manifest=native.index if native else None,
        encrypted_resources=resources.blobs if resources else {},
        res_map=resources.index if resources else None,
        strip_names=frozenset().union(*(e.strip_names for e in (native, resources) if e)),
    )


def _require_valid_signature(apk_path: str) -> None:
    if not verify_apk_signature(apk_path):
        raise RuntimeError(
            "verify_signature is enabled but apksigner was not found. "
            "Install Android build-tools or disable verification."
        )
    log.info("verified APK signature with apksigner")


def pack_apk(
    input_apk: str,
    output_apk: str,
    options: PackOptions | None = None,
    progress: ProgressCallback | None = None,
) -> PackResult:
    """Pack an APK end-to-end.

    The output is written to ``output_apk``. Progress is reported as
    ``(step_name, percent)`` if a callback is provided.
    """
    options = options or PackOptions()
    settings = config.get_settings()

    def _progress(step: str, pct: int) -> None:
        log.info("%s (%d%%)", step, pct)
        if progress:
            progress(step, pct)

    _progress("loading_stub", 5)
    stub_dex = get_stub_dex()
    log.debug("stub.dex size: %d bytes", len(stub_dex))

    _require_primary_dex(input_apk)

    with tempfile.TemporaryDirectory() as tmpdir:
        patched = os.path.join(tmpdir, "step1_manifest.apk")
        injected = os.path.join(tmpdir, "step2_injected.apk")
        aligned = os.path.join(tmpdir, "step3_aligned.apk")

        _progress("patching_manifest", 20)
        found_class = patch_manifest(input_apk, patched, options.app_class)
        strict = _resolve(options.strict_manifest_patch, settings.strict_manifest_patch)
        if strict and not found_class:
            raise ValueError(
                "AndroidManifest.xml could not be patched with StubApplication. "
                "Provide app_class explicitly or disable strict_manifest_patch."
            )

        ks = keystore.resolve(options, settings, tmpdir)

        _progress("encrypting_dex", 40)
        key = generate_key()
        dex = _encrypt_dex_files(
            input_apk,
            key,
            encrypt_strings=_resolve(options.encrypt_strings, settings.encrypt_strings),
        )

        _progress("injecting", 60)
        assets = _build_assets(patched, key, dex, ks, options, settings, stub_dex)
        inject_encrypted_dex(patched, dex.primary, key, found_class, injected, assets)

        _progress("aligning", 75)
        zipalign(injected, aligned)

        _progress("signing", 85)
        sign_apk(aligned, ks.path, ks.alias, ks.store_pass, ks.key_pass)
        if _resolve(options.verify_signature, settings.verify_signature):
            _require_valid_signature(aligned)

        shutil.copy(aligned, output_apk)

    log.info("done: %s", output_apk)
    return PackResult(
        output_path=output_apk, sha256=sha256_file(output_apk), original_app_class=found_class
    )
