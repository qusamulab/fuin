# CLI

`fuin-pack` packs an APK locally. It needs no server and no database.

```bash
fuin-pack pack <input.apk> <output.apk> [options]
fuin-pack analyze <input.apk> [--json] [options]
fuin-pack check <input.apk> [--baseline previous.apk] [--strict] [--json]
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
uses the certificate common name. Confirm the release signer separately.

With `--baseline`, both APKs must have the same package. New permissions, a
lower target API, a higher minimum API and size growth above `--max-growth`
(integer percent, default 10) generate warnings. An unknown minimum API also
raises a warning. Without a baseline, comparisons are skipped.

The command exits with 1 for errors or, with `--strict`, warnings too. Invalid
arguments or unreadable inputs exit with 2. A successful check exits with 0.

## Exit behaviour

`pack` and `analyze` exit non-zero and print a traceback on failure. Common causes:

| Message | Cause |
|---|---|
| `APK does not contain classes.dex` | The input is not an Android APK, or it is an app bundle (`.aab`) |
| `AndroidManifest.xml could not be patched with StubApplication` | No `android:name` on `<application>` to rewrite. Pass `--app-class`, or `--no-strict-manifest-patch` to pack anyway |
| `verify_signature is enabled but apksigner was not found` | `--verify-signature` without Android build-tools on `PATH` or `$ANDROID_HOME` |
