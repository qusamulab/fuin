# Web UI

The server bundles a single-page UI at `/`. You can open the page without an
API key. Save a valid key to access your apps and start jobs.

Start it with Docker (see **[Installation](../getting-started/installation.md)**) and
open <http://localhost:8000>.

## Using it

1. **Enter your API key** — the value of `FUIN_API_KEY` — and press **Save**. It is
   kept in browser storage and sent as `X-API-Key` on every request.
2. **Drop an `.apk`** onto the upload area, or click to browse.
3. **Review release checks.** The server verifies the input signature and reads
   the manifest. It compares size, SDK levels and permissions with the Production input for this package, falling back to the most recent stored input. A missing baseline skips comparisons.
   If the server would use a temporary debug key, it flags output signing separately.
   Findings are advisory. Use [the CLI check](cli.md#check) on the final APK before shipping.
4. **Select encryption targets.** DEX files are always encrypted. Toggle individual
   native libraries and assets, then choose the runtime protection options.
5. **Set optional notifications.** Open **Application class & notifications** and
   paste a Slack or Discord incoming webhook URL. Separate multiple URLs with commas.
6. **Press Pack APK and watch progress.** The UI subscribes to
   [`GET /jobs/{id}/stream`](rest-api.md#stream-progress) and shows each stage as it
   happens: `patching_manifest` → `encrypting_dex` → `injecting` → `aligning` →
   `signing` → `done`.
7. **Download** the packed APK when the job finishes.

![The upload panel and build history with sample data](../images/dashboard.png)

## Packed app list

**Build history** shows the ten newest builds. Type part of a package name, app
ID, tag, note or SHA-256 digest to search the entire history. Use **Previous** and **Next**
to page through the results. Clear the search field to see all builds again.

The storage bar counts each tracked file once, including when multiple builds
share an APK. It covers all builds regardless of the search filter. It excludes
the database and untracked files. Refresh to pick up changes on disk.

Click the star beside a build, then select **Favorites** to narrow the list.
Open **Review → Details** to add comma-separated tags and a note, then **Save details**.
Favorites follow the same retention schedule as all other builds.

### Review a release

Open **Review build** after packing or **Review** on a history row. **Release**
verifies the signed APK and checks the version code against Production. View the
certificate, import a [device test](cli.md#device-smoke-test) and choose QA,
Staging or Production. Each channel holds one build per package. The previous
occupant moves to Archived. Production promotion is local to fuin and sends a
notification to configured server webhooks. No store upload takes place.

Release errors and recorded launch failures block Production. Missing device
results are skipped. A configured `FUIN_EXPECTED_CERT_SHA256` takes precedence.
Otherwise verify the first certificate manually. Subsequent promotions check
against the current Production signer. A build that has reached Production keeps
its APK and mapping across cleanup, even when archived. Promote a replacement
before deleting the current Production build.

**Insights** shows the biggest files, size changes against Production and the
last 30 inputs for this package. **Download input SBOM** exports a
[metadata-based CycloneDX report](cli.md#size-and-sbom). Older builds without
saved input inventories still contribute to the charts.

![Input size breakdown and build history charts](../images/insights.png)

**Share QR** issues an expiring link to one APK. Set `FUIN_PUBLIC_URL` to an
HTTPS origin your device can reach. Anyone with the link can download the file.
Revoke it at any time, or replace it by creating another. The phone user must
confirm installation.

### Reuse a configuration

Use **Package preset → Save current** after selecting an APK. **Apply** restores
that package's file selections, application class and options. Credentials and
webhooks are excluded. With more than eight files in a category, filter by path
to change only visible entries. AAB uploads use analysis mode and have no pack
settings or persistent history.

### Compare two builds

Click **Compare** on the older build, then **Compare to** on another build of the
same package. Search and pagination keep the baseline selected. The table compares
input APKs, including version, size, SDK, DEX and component counts. Permission
changes are listed below the table. **Clear** resets the baseline.

![Example of a camera permission addition and an 11.03% size increase](../images/comparison.png)

### Restore a stack trace

Open **Review → Details** to see a build’s full ID and checksum. After a mapping upload,
**Download mapping.txt** becomes available immediately. The list uses
[`GET /apps`](rest-api.md#list-packed-apps) and supports the following actions.

- Download the protected APK
- Upload a ProGuard `mapping.txt` to keep alongside it, and download it later
- Delete the app, which removes both the database row and the files on disk

Open **Retrace a crash**, paste the Java or Kotlin stack trace and click
**Retrace**. Use the mapping generated for that exact build. The server runs
Android R8 Retrace locally and does not store the crash report. Docker includes
the tool. For other installs put `retrace` on PATH or install the Android SDK
Command-line Tools under `$ANDROID_HOME/cmdline-tools/latest`.

![R8 Retrace restoring a method name and source line](../images/retrace.png)

Use **Copy result** to copy the restored trace. If the tool is unavailable
(HTTP 503), check `retrace --version` on the **server** or set
[`FUIN_R8_JAR`](../reference/configuration.md) and install Java. For a timeout
or a response larger than 2 MiB, retry with a shorter trace.

Entries never promoted to Production are cleaned up automatically after
[`FUIN_CLEANUP_DAYS`](../reference/configuration.md) days.

## Limits

Uploads larger than [`FUIN_MAX_UPLOAD_MB`](../reference/configuration.md) (500 MB by
default) are rejected with `413`. Mapping files are capped separately by
`FUIN_MAX_MAPPING_MB` (50 MB).

!!! note "The UI is a client of the REST API"

    Nothing in the UI is privileged. Anything it does, you can do with `curl` — see
    **[REST API](rest-api.md)**.
