# CLI

`fuin-pack` packs an APK locally. It needs no server and no database.

```bash
fuin-pack pack <input.apk> <output.apk> [options]
fuin-pack analyze <input.apk|input.aab> [--json] [options]
fuin-pack check <input.apk|input.aab> [--baseline previous.apk] [--cert-sha256 HEX] [--strict] [--json]
fuin-pack size <input.apk|input.aab> [--baseline previous.apk] [--limit 10] [--json]
fuin-pack sbom <input.apk|input.aab>
fuin-pack smoke-test <input.apk> [--serial DEVICE] [--seconds 5] [--replace]
```

---

## `pack`

```bash
fuin-pack pack MyApp.apk MyApp-protected.apk --report
```

### Options

| Flag | Description |
|---|---|
| `--app-class` | Original `Application` class name. Usually auto-detected from the manifest; pass it when detection fails. |
| `--report` | Print a human-readable pack diff report |
| `--report-json` | Print the same report as JSON |
| `--root-detection` | Refuse to run on rooted devices |
| `--emulator-detection` | Refuse to run on emulators |
| `--encrypt-strings` | XOR-obfuscate DEX string constants |
| `--no-native-encrypt` | Do **not** encrypt native `.so` libraries |
| `--no-resource-encrypt` | Do **not** encrypt user assets |
| `--exclude ENTRY` | Leave an exact native library or asset entry unencrypted; repeat for multiple entries |
| `--no-strict-manifest-patch` | Pack anyway when `StubApplication` cannot be verified as inserted |
| `--verify-signature` | Run `apksigner verify` after signing |
| `--keystore` | Signing keystore path (PKCS12) |
| `--key-alias` | Key alias |
| `--store-pass` | Keystore password |
| `--key-pass` | Key password |
| `-v`, `--verbose` | Debug logging |

### Flags and environment variables

The protection flags are **tri-state**. Omitting one defers to the matching
environment variable; passing it always wins.

```bash
# env decides
FUIN_ROOT_DETECTION=true fuin-pack pack in.apk out.apk     # root detection ON

# the flag decides
FUIN_ROOT_DETECTION=true fuin-pack pack in.apk out.apk --root-detection   # ON
```

This applies to `--root-detection`, `--emulator-detection`, `--encrypt-strings`,
`--verify-signature` and `--no-strict-manifest-patch`. See
**[Configuration](../reference/configuration.md)**.

### Signing

Without `--keystore`, fuin generates a throwaway debug keystore and warns:

```text
WARNING no keystore configured — using temporary debug keystore
```

That is fine for smoke tests. **Release builds must pass a real keystore** — a debug
key makes anti-tamper meaningless, since anyone can re-sign with the same well-known
key.

```bash
fuin-pack pack in.apk out.apk \
  --keystore release.keystore \
  --key-alias release \
  --store-pass "$STORE_PASS" \
  --key-pass "$KEY_PASS" \
  --verify-signature
```

Credentials can also come from `FUIN_KEYSTORE_*` environment variables, which keeps
them out of your shell history and process list.

---

## `analyze`

Reports what a pack *would* encrypt, without packing.

```bash
fuin-pack analyze MyApp.apk
```

```text
=== Fuin Encryption Analysis ===

DEX files (1 total, 4.2 MB):
  ✓ classes.dex  (4.2 MB)

Native libraries (3 total, 18.1 MB):
  ✓ lib/arm64-v8a/libunity.so  (12.0 MB)
  ...

--- Summary ---
  Total encryptable files: 12
  Total encryptable size:  24.6 MB
  APK total size:          31.0 MB
  Uncompressed content:    40.0 MB
  Protection coverage:     61.5% of uncompressed content
```

`--json` emits the same data as JSON for scripting:

```bash
fuin-pack analyze MyApp.apk --json | jq '.summary.coverage_percent'
```

Preview and pack with the same selection flags:

```bash
fuin-pack analyze MyApp.apk --no-native-encrypt --exclude assets/config.json
fuin-pack pack MyApp.apk MyApp-protected.apk --no-native-encrypt --exclude assets/config.json
```

Both commands accept `--no-native-encrypt`, `--no-resource-encrypt` and repeatable
`--exclude ENTRY`. Exclusions match exact ZIP entry names, including their directory
prefix, rather than glob patterns. DEX files are always encrypted, even if listed in
`--exclude`.

Coverage is selected uncompressed bytes divided by all uncompressed file bytes in
the APK. JSON exposes the denominator as `summary.content_size`; `summary.apk_size`
remains the archive's size on disk. This keeps coverage between 0 and 100% even for
highly compressed APKs.

---

## Check

Run this on the signed artifact you intend to distribute. Install Android
build-tools and Java so that `apksigner verify --print-certs` can run.

```bash
fuin-pack check release.apk --baseline previous-release.apk \
  --min-target-sdk 35 --max-growth 10 --strict --json
```

Verification failure, missing verification tools, recognized Android or fuin
debug certificates, enabled or unreadable `android:debuggable`, invalid SDK
settings and targets below `--min-target-sdk` are errors. The debug key check
uses the certificate common name. Supply `--cert-sha256` to require one matching signing
certificate. Use the certificate's SHA-256 fingerprint (64 hex digits, optionally
colon-separated). The file checksum is a separate value.

With `--baseline`, both artifacts must have the same format and package. A version code that fails to increase, new permissions, a
lower target API, a higher minimum API and size growth above `--max-growth`
(integer percent, default 10) generate warnings. An unknown minimum API also
raises a warning. Without a baseline, comparisons are skipped.

The command exits with 1 for errors or, with `--strict`, warnings too. Invalid
arguments or unreadable inputs exit with 2. A successful check exits with 0.

## Android App Bundles

Install JDK 17+ and [bundletool](https://github.com/google/bundletool/releases).
Set `FUIN_BUNDLETOOL_JAR` to the standalone jar or put `bundletool` on PATH.
`analyze app.aab` reports modules, DEX files, the base manifest and archive sizes.
`check app.aab` also verifies the JAR signature on every payload entry. Use the
upload certificate when checking a Play App Signing upload. Feature manifests
are outside the base SDK and permission check. Packing accepts APKs only.

## Size and SBOM

```bash
fuin-pack size release.apk --baseline last.apk --limit 20 --json
fuin-pack sbom release.apk > release.cdx.json
```

Sizes use compressed bytes plus ZIP and signing overhead. AAB sizes represent the
whole bundle, not an individual device download. File changes include removals.
`sbom` produces CycloneDX 1.6 JSON from native libraries, embedded JARs and AARs,
Maven POMs and version markers. It lists license names from POMs and paths to
license notices. Stripped metadata and dependencies merged into DEX can be missing.
Use build-system records for a complete dependency inventory.

## Device smoke test

```bash
adb devices
fuin-pack smoke-test release.apk --serial DEVICE --seconds 5 > test.json
```

Run locally with Android platform-tools and an authorized test device. A single
device is selected automatically. The test refuses to update an installed app
unless you pass `--replace`. It installs the APK, launches the default activity,
checks the default package process for 1–120 seconds and looks for matching crash
records. The app remains installed. Custom process names can require manual testing.
Success prints a JSON report and exits 0. A failed launch prints a failure report
and exits 1. Setup and installation errors exit 1 without a report.
Import this file under **Review → Release → Record a device test**.
The SHA-256 associates the report with the downloaded binary. These operator-provided
reports are not signed attestations.

## Exit behaviour

`pack` and `analyze` exit non-zero and print a traceback on failure. Common causes:

| Message | Cause |
|---|---|
| `APK does not contain classes.dex` | The input is not an Android APK, or it is an app bundle (`.aab`) |
| `AndroidManifest.xml could not be patched with StubApplication` | No `android:name` on `<application>` to rewrite. Pass `--app-class`, or `--no-strict-manifest-patch` to pack anyway |
| `verify_signature is enabled but apksigner was not found` | `--verify-signature` without Android build-tools on `PATH` or `$ANDROID_HOME` |
