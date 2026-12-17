# Web UI

The server bundles a single-page UI at `/`. You can open the page without an
API key. Save a valid key to access your apps and start jobs.

Start it with Docker (see **[Installation](../getting-started/installation.md)**) and
open <http://localhost:8000>.

## Using it

1. **Enter your API key** — the value of `FUIN_API_KEY` — and press **Save**. It is
   kept in browser storage and sent as `X-API-Key` on every request.
2. **Drop an `.apk`** onto the upload area, or click to browse.
3. **Select encryption targets.** DEX files are always encrypted. Toggle individual
   native libraries and assets, then choose the runtime protection options.
4. **Press Pack APK and watch progress.** The UI subscribes to
   [`GET /jobs/{id}/stream`](rest-api.md#stream-progress) and shows each stage as it
   happens: `patching_manifest` → `encrypting_dex` → `injecting` → `aligning` →
   `signing` → `done`.
5. **Download** the packed APK when the job finishes.

![Web UI recording: select encryption targets, pack an APK, download it and upload a mapping](../demo.gif)

## Packed app list

**Packed Apps** shows the ten newest builds. Type part of a package name, app
ID or SHA-256 digest to search the entire history. Use **Previous** and **Next**
to page through the results. Clear the search field to see all builds again.

Open **Details** to see a build’s full ID and checksum. After a mapping upload,
**Download mapping.txt** becomes available immediately. The list uses
[`GET /apps`](rest-api.md#list-packed-apps) and supports the following actions.

- Download the protected APK
- Upload a ProGuard `mapping.txt` to keep alongside it, and download it later
- Delete the app, which removes both the database row and the files on disk

Old entries are cleaned up automatically after
[`FUIN_CLEANUP_DAYS`](../reference/configuration.md) days.

## Limits

Uploads larger than [`FUIN_MAX_UPLOAD_MB`](../reference/configuration.md) (500 MB by
default) are rejected with `413`. Mapping files are capped separately by
`FUIN_MAX_MAPPING_MB` (50 MB).

!!! note "The UI is a client of the REST API"

    Nothing in the UI is privileged. Anything it does, you can do with `curl` — see
    **[REST API](rest-api.md)**.
