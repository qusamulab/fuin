"""
Patch AndroidManifest.xml (Android Binary XML / AXML format).

This is a proper structural AXML parser that rewrites the string pool in-place.
It handles the common production case reliably without external dependencies.

AXML format (chunk-based):
  0x00080003  — XML document header
  0x001C0001  — String pool chunk
  0x00080180  — Resource map chunk
  0x00100102  — Start element
  0x00100103  — End element
  ...
"""

import logging
import re
import struct
from itertools import accumulate

from fuin.axml.constants import (
    ANDROID_NS,
    AXML_FILE_MAGIC,
    CHUNK_STRING_POOL,
    STRING_POOL_OFFSET,
    TYPE_STRING,
)
from fuin.axml.reader import (
    POOL_HEADER_SIZE,
    StringPool,
    encode_pool_string_utf16,
    iter_start_elements,
    raw_pool_entry,
    read_string_pool,
    read_u32,
)
from fuin.contract import STUB_CLASS

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Main patcher
# ---------------------------------------------------------------------------


def patch_axml(data: bytes, original_app_class: str | None) -> tuple[bytes, str]:
    """
    Parse AXML binary, find the Application android:name string in the pool,
    replace it with STUB_CLASS.

    Returns (patched_bytes, original_class_name).
    """
    if len(data) < 8:
        return data, ""

    # Verify AXML magic
    magic = read_u32(data, 0)
    if magic != AXML_FILE_MAGIC:
        log.warning("unexpected AXML magic 0x%08x — trying fallback patcher", magic)
        return _patch_fallback(data, original_app_class)

    pool = read_string_pool(data, STRING_POOL_OFFSET)
    if pool is None:
        # Do not read the chunk type back for the message: a truncated manifest
        # is exactly the case that lands here, and there may be nothing to read.
        log.warning("no usable string pool at offset %d — fallback", STRING_POOL_OFFSET)
        return _patch_fallback(data, original_app_class)

    # Prefer the class the caller named; otherwise look at what <application>
    # itself points to.
    target_idx, found_class = _find_class_in_pool(pool, original_app_class)
    if target_idx is None:
        target_idx, found_class = _find_application_name_attr(
            data, pool, STRING_POOL_OFFSET + pool.chunk_size
        )
    if target_idx is None:
        log.info("no Application android:name found — manifest left unchanged")
        return data, ""

    log.info("replacing pool[%d] %r with stub class", target_idx, found_class)

    if pool.is_utf8:
        return _patch_fallback(data, found_class or original_app_class)

    new_chunk = _rebuild_string_pool(data, pool, target_idx, STUB_CLASS)
    old_end = STRING_POOL_OFFSET + pool.chunk_size
    result = bytearray(data)
    result[STRING_POOL_OFFSET:old_end] = new_chunk
    # The document header records the total file size.
    struct.pack_into("<I", result, 4, read_u32(data, 4) + len(new_chunk) - pool.chunk_size)
    return bytes(result), found_class


def _rebuild_string_pool(data: bytes, pool: StringPool, index: int, replacement: str) -> bytes:
    """Lay out the string-pool chunk again with one UTF-16 entry replaced."""
    # Every other entry is copied verbatim to preserve its exact byte layout —
    # the length decoding lives in the reader, not here.
    strings = [
        encode_pool_string_utf16(replacement)
        if i == index
        else raw_pool_entry(
            data, pool.strings_abs, read_u32(data, pool.offsets_start + i * 4), pool.is_utf8
        )
        for i in range(pool.string_count)
    ]
    # Each entry starts where the previous ones end.
    offsets = [0, *accumulate(len(entry) for entry in strings)][: pool.string_count]

    style_offsets = b""
    styles = b""
    if pool.style_count > 0:
        style_offsets_start = pool.offsets_start + pool.string_count * 4
        style_offsets = data[style_offsets_start : style_offsets_start + pool.style_count * 4]
        styles_start = read_u32(data, STRING_POOL_OFFSET + 24)
        if styles_start:
            # Style data runs from there to the end of the chunk.
            styles = data[STRING_POOL_OFFSET + styles_start : STRING_POOL_OFFSET + pool.chunk_size]

    strings_start = POOL_HEADER_SIZE + (pool.string_count + pool.style_count) * 4
    strings_blob = b"".join(strings)
    # Chunks are 4-byte aligned.
    strings_blob += b"\x00" * (-(strings_start + len(strings_blob) + len(styles)) % 4)

    header = struct.pack(
        "<IIIIIII",
        CHUNK_STRING_POOL,
        strings_start + len(strings_blob) + len(styles),
        pool.string_count,
        pool.style_count,
        pool.flags,
        strings_start,
        strings_start + len(strings_blob) if pool.style_count else 0,
    )
    offsets_blob = struct.pack(f"<{pool.string_count}I", *offsets)
    return header + offsets_blob + style_offsets + strings_blob + styles


def _find_class_in_pool(pool: StringPool, class_name: str | None) -> tuple[int | None, str]:
    """Find the pool entry naming ``class_name``, as ``(index, stored_string)``."""
    if class_name:
        for i, stored in enumerate(pool.strings):
            # AXML sometimes stores class names with leading dot or slash
            normalized = stored.lstrip("./").replace("/", ".")
            if class_name in (normalized, stored):
                return i, stored
    return None, ""


def _find_application_name_attr(
    data: bytes, pool: StringPool, chunks_start: int
) -> tuple[int | None, str]:
    """
    Walk XML element chunks to find the android:name attribute on <application>.
    Returns (pool_index, string_value) or (None, "").
    """
    ns_idx = pool.index_of(ANDROID_NS)
    name_attr_idx = pool.index_of("name")
    app_tag_idx = pool.index_of("application")

    for elem in iter_start_elements(data, chunks_start):
        if elem.name_index != app_tag_idx:
            continue

        for attr in elem.attributes:
            if attr.ns_index != ns_idx or attr.name_index != name_attr_idx:
                continue
            if attr.value_type == TYPE_STRING:
                val_idx = attr.value_data
            elif 0 <= attr.raw_value_index < len(pool.strings):
                val_idx = attr.raw_value_index
            else:
                continue
            s = pool.get(val_idx)
            if s and s != STUB_CLASS:
                return val_idx, s

    return None, ""


# A run of 4+ ASCII characters encoded as UTF-16LE.
_UTF16_ASCII_RUN = re.compile(rb"(?:[a-zA-Z0-9_./$]\x00){4,}")


def _patch_fallback(data: bytes, original_app_class: str | None) -> tuple[bytes, str]:
    """Byte-level fallback for manifests the structural parser cannot lay out.

    This can only ever do a *same-length* substitution. AXML string offsets are
    absolute, so changing the byte length of any pool entry shifts every
    following chunk and leaves a manifest Android will not parse. When the
    replacement does not fit, the manifest is returned untouched with an empty
    class name — which is what ``strict_manifest_patch`` checks, so the pack
    fails loudly instead of shipping a broken APK.
    """
    stub_utf16 = STUB_CLASS.encode("utf-16-le")

    if original_app_class:
        target_utf16 = original_app_class.encode("utf-16-le")
        if target_utf16 in data:
            if len(target_utf16) != len(stub_utf16):
                log.warning(
                    "fallback patcher cannot replace %r with %s: %d bytes vs %d",
                    original_app_class,
                    STUB_CLASS,
                    len(target_utf16),
                    len(stub_utf16),
                )
                return data, ""
            return data.replace(target_utf16, stub_utf16, 1), original_app_class

    for match in _UTF16_ASCII_RUN.finditer(data):
        try:
            found = match.group(0).decode("utf-16-le")
        except UnicodeDecodeError:
            continue
        if "." not in found or len(found) <= 4 or found.startswith("http"):
            continue
        if "Application" not in found and "App" not in found:
            continue

        original = found.encode("utf-16-le")
        if len(original) != len(stub_utf16):
            log.warning(
                "fallback patcher found %r but it is %d bytes, not %d — leaving the manifest alone",
                found,
                len(original),
                len(stub_utf16),
            )
            return data, ""
        return data[: match.start()] + stub_utf16 + data[match.end() :], found

    return data, ""
