# REST API

Use your API key for the app, job, analysis and packing endpoints. The Web UI,
static files, API documentation, `GET /health` and the share landing page are public. Shared downloads require the separate link token.

```bash
export FUIN_API_KEY=your-secret
```

Send it as the `X-API-Key` header. The SSE stream also accepts `?api_key=` in the
query string, because the browser `EventSource` API cannot set headers.

Interactive docs are served at `/docs` (Swagger) and `/redoc`.

---

## Pack an APK

```bash
curl -sX POST http://localhost:8000/pack \
  -H "X-API-Key: $FUIN_API_KEY" \
  -F "file=@MyApp.apk"
```

```json
{ "job_id": "9f0c1d3e-..." }
```

Packing runs in the background; the response returns immediately.

### Form fields

| Field | Type | Default | Description |
|---|---|---|---|
| `file` | file | — | The `.apk` to pack (required) |
| `app_class` | string | auto-detect | Original `Application` class |
| `webhook_url` | string | — | Comma-separated URLs to POST to on completion |
| `exclude_files` | string | — | Comma-separated exact native library or asset entry names to leave unencrypted; DEX is always encrypted |
| `encrypt_native` | bool | `true` | Encrypt `.so` libraries |
| `encrypt_assets` | bool | `true` | Encrypt user assets |
| `encrypt_strings` | bool | env | XOR-obfuscate DEX strings |
| `root_detection` | bool | env | Block rooted devices |
| `emulator_detection` | bool | env | Block emulators |

Omitting `encrypt_strings`, `root_detection` or `emulator_detection` defers to the
corresponding [environment variable](../reference/configuration.md); sending an
explicit value always wins.

---

## Stream progress

```bash
curl -N "http://localhost:8000/jobs/$JOB/stream?api_key=$FUIN_API_KEY"
```

`text/event-stream`, one JSON object per event:

```json
{"status": "running", "step": "encrypting_dex", "pct": 40}
{"status": "done",    "step": "done",  "pct": 100, "result": {"app_id": "...", "...": "..."}}
{"status": "error",   "step": "error", "pct": 0,   "error": "APK does not contain classes.dex"}
```

Each connection receives the current job state immediately, then subsequent
updates. Multiple clients can watch the same job independently. Reconnecting to a
completed job replays its terminal state, including the result or error, and closes
the stream. The stream also closes after a live `done` or `error` event.

Each subscriber buffers at most 32 updates. A slow connection may skip intermediate
progress events; the latest state and terminal event are retained. Disconnected
subscribers are removed. The response disables caching and Nginx response buffering.

## Poll status

```bash
curl -s "http://localhost:8000/jobs/$JOB" -H "X-API-Key: $FUIN_API_KEY"
```

```json
{
  "job_id": "9f0c1d3e-...",
  "status": "done",
  "step": "done",
  "pct": 100,
  "result": { "app_id": "...", "package_name": "com.example.app", "apk_signature": "...", "analysis": {} },
  "error": null
}
```

Polling is the durable path: job state is mirrored to the database, so it survives a
server restart and in-memory eviction. Use it rather than SSE for automation.

---

## Download the packed APK

```bash
curl -OJ "http://localhost:8000/apps/$APP_ID/download" -H "X-API-Key: $FUIN_API_KEY"
```

`$APP_ID` comes from `result.app_id` on a completed job.

## List packed apps

```bash
curl -s http://localhost:8000/apps -H "X-API-Key: $FUIN_API_KEY"
```

```json
[
  {
    "app_id": "...",
    "package_name": "com.example.app",
    "apk_signature": "3f2a...",
    "analysis": {},
    "has_mapping": true,
    "created_at": "2026-08-01T09:12:44"
  }
]
```

To find the second page of builds matching `com.example`, request ten results
and skip the first ten. The `-i` flag shows the response headers.

```bash
curl -siG http://localhost:8000/apps \
  -H "X-API-Key: $FUIN_API_KEY" \
  --data-urlencode "q=com.example" --data "limit=10" --data "offset=10"
```

The response body is always an array, newest first. The `X-Total-Count` header
gives the number of matches across all pages, even if this page is empty.

| Parameter | Meaning | Default |
|---|---|---|
| `q` | Case-insensitive substring of the package name, app ID, tag, note or packed APK SHA-256. Up to 256 characters. `%` and `_` match literally. | All builds |
| `favorites` | Set to `true` to return only starred builds. | `false` |
| `limit` | Maximum number of results, from 1 to 100 | All matches |
| `offset` | Number of matching rows to skip, from 0 to 2,147,483,647 | 0 |

## Build history

```bash
curl -X PATCH "http://localhost:8000/apps/$APP_ID" \
  -H "X-API-Key: $FUIN_API_KEY" -H 'Content-Type: application/json' \
  -d '{"tags":["release","QA"],"note":"Store candidate","favorite":true}'

curl "http://localhost:8000/apps/$APP_ID/compare?base_id=$OLD_ID" -H "X-API-Key: $FUIN_API_KEY"
curl http://localhost:8000/apps/storage -H "X-API-Key: $FUIN_API_KEY"
```

PATCH returns the updated build. Omitted fields are preserved. Tags are trimmed
and deduplicated. Submit up to 20 tags of 1–40 characters each without commas
or newlines, and a note of up to 2,000 characters. Use `[]` or `""` to clear.

Comparison accepts two distinct builds of one known package. It returns
`fields` with `before` and `after` values from the original inputs,
`size_delta_bytes`, `size_delta_percent`, and `permissions.added` and
`permissions.removed`. Unavailable comparisons are null.

Storage returns `builds`, `cleanup_days`, `total_bytes` and an object for each
of `apks` and `mappings` with `files`, `bytes` and `missing`. Paths are deduplicated.

## ProGuard mapping

Keep the `mapping.txt` for a packed build alongside it, so crash reports stay
deobfuscatable.

```bash
# Upload
curl -X POST "http://localhost:8000/apps/$APP_ID/mapping/upload" \
  -H "X-API-Key: $FUIN_API_KEY" -F "file=@mapping.txt"

# Download
curl -OJ "http://localhost:8000/apps/$APP_ID/mapping" -H "X-API-Key: $FUIN_API_KEY"
```

Uploading a new mapping replaces the previous one after the database write succeeds.
If another request changes the mapping or deletes the app during an upload or
deletion, the server returns `409`. Refresh the list before retrying.

Send up to 65,536 characters for local R8 Retrace. The result contains
`stack_trace` and is served with `Cache-Control: no-store`.

```bash
curl -X POST "http://localhost:8000/apps/$APP_ID/retrace" \
  -H "X-API-Key: $FUIN_API_KEY" -H 'Content-Type: application/json' \
  -d '{"stack_trace":"    at a.b(SourceFile:2)"}'
```

## Delete

```bash
curl -X DELETE "http://localhost:8000/apps/$APP_ID" -H "X-API-Key: $FUIN_API_KEY"
```

Removes the app and its mapping. If other apps reference the same packed APK,
the server keeps that file until the last reference is removed.

---

## Analyze without packing

```bash
curl -sX POST http://localhost:8000/analyze \
  -H "X-API-Key: $FUIN_API_KEY" \
  -F "file=@MyApp.apk" | jq .summary
```

Same data as [`fuin-pack analyze`](cli.md#analyze). Nothing is stored.

Add `-F check_release=true` to include a `release` object with `checks`,
`warnings` and `errors` counts and the Production `base_id`, falling back to the latest matching build. This also includes `sizes` and `sbom` for the input. Uploading an AAB returns `bundle`, `sizes`, `sbom` and optional release checks without storing the bundle.
The Web UI requests this automatically. Each check has a name, message and
status of `pass`, `warning`, `error` or `skipped`.

The optional form fields `encrypt_native`, `encrypt_assets` and `exclude_files`
have the same defaults and selection rules as `POST /pack`:

```bash
curl -sX POST http://localhost:8000/analyze \
  -H "X-API-Key: $FUIN_API_KEY" \
  -F "file=@MyApp.apk" \
  -F "encrypt_native=false" \
  -F "exclude_files=assets/config.json,assets/public.txt" | jq .summary
```

`summary.coverage_percent` measures selected bytes against the total uncompressed
APK content (`summary.content_size`). `summary.apk_size` reports the archive size
on disk.

---

## Webhooks

Pass `webhook_url` on `POST /pack`, or set
[`FUIN_WEBHOOK_URL`](../reference/configuration.md) globally, and fuin POSTs on
completion:

```json
{ "event": "pack.done", "result": { "app_id": "...", "package_name": "..." } }
```

Slack incoming webhook URLs and Discord webhook URLs receive their native
message format with the package name and build ID. Use HTTPS for these
destinations. Their URLs contain credentials and are excluded from new database
records. Other URLs receive the JSON event above. Delivery failures are logged
without retrying.

---

## Full endpoint list

See **[API reference](../reference/api.md)** for status codes and error shapes.

## Release workflow

Use `X-API-Key` on the management endpoints. The `stage` filter on `GET /apps`
accepts `development`, `qa`, `staging`, `production` and `archived`. Each build
includes `stage`, `published_at` and `launch_passed` (null when untested).

| Method and path | Result |
|---|---|
| `GET /apps/{id}/checks` | Signed output checks, certificate and Production `base_id` |
| `PUT /apps/{id}/smoke-test` | Store the latest JSON report from `fuin-pack smoke-test`. A different APK digest returns 409. |
| `PUT /apps/{id}/release` | Set `channel` to `qa`, `staging` or `production`. Send the reviewed `base_id` for Production. |
| `GET /apps/{id}/history?limit=30` | Latest 1–200 input snapshots, oldest first, for the matching package |
| `GET /apps/{id}/size` | Compressed sizes and top file deltas against Production |
| `GET /apps/{id}/sbom` | CycloneDX 1.6 JSON for the original input |
| `GET /presets/{package}` | Saved options or null |
| `PUT /presets/{package}` | Replace package options, including `app_class`, boolean switches and an array of `exclude_files`. Credentials and webhook fields are rejected. |
| `DELETE /presets/{package}` | Remove the preset |
| `POST /apps/{id}/share` | Send `{"minutes":60}` (1–10080). Returns `url`, `expires_at` and a PNG data URI in `qr`. Replaces any previous link. |
| `DELETE /apps/{id}/share` | Revoke the active link |

For the first Production release send `{"channel":"production","base_id":null}`.
Subsequent promotions require the current Production ID. A stale baseline returns
409. Failed checks return 422. The server rechecks the output during promotion and
emits `release.production` to server webhooks only after commit. Deleting the
current Production build returns 409. Historical inputs without a saved inventory
return 404 for size and SBOM. Comparison still returns aggregate metadata.

`GET /share` serves the landing page. Its fragment carries the download token,
which the page submits as a form field named `token` to `POST /share/download`.
Treat the complete link as sensitive. Expired and revoked links return 404.
