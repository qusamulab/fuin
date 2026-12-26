# Architecture

fuin has two halves: a **pack-time** pipeline that rewrites an APK, and a **runtime**
stub that undoes the encryption on device. They meet at a set of asset paths that
form the contract between the Python packer and the Kotlin stub.

---

## Pack time

The original APK is never modified in place; a brand-new protected APK is produced.

```text
┌─────────────────────────────────────────────────────────────────┐
│  PACK TIME  (server or CLI)                                     │
│                                                                 │
│  your.apk                                                       │
│      │                                                          │
│      ├─ 1. Patch AndroidManifest.xml  (binary AXML)             │
│      │       android:name → com.fuin.stub.StubApplication       │
│      │                                                          │
│      ├─ 2. Encrypt classes.dex  (AES-256-GCM)                   │
│      │       key   = os.urandom(32)   ← 256-bit, fresh each run │
│      │       nonce = os.urandom(12)   ← 96-bit                  │
│      │       output = nonce ‖ ciphertext ‖ GCM tag (16B)        │
│      │                                                          │
│      ├─ 3. Additional protections                               │
│      │       native libs (.so)  → encrypted                     │
│      │       user assets        → encrypted                     │
│      │       DEX strings        → XOR obfuscated (opt-in)       │
│      │       cert fingerprint   → embedded (anti-tamper)        │
│      │       security policy    → root/emulator detection       │
│      │                                                          │
│      ├─ 4. Rebuild the APK                                      │
│      │       classes.dex                  ← stub DEX only       │
│      │       assets/encrypted.dex         ← ciphertext          │
│      │       assets/key.bin               ← AES key             │
│      │       assets/cert_fingerprint.bin  ← anti-tamper         │
│      │       assets/encrypted_libs/*      ← native libs         │
│      │       assets/encrypted_res/*       ← user assets         │
│      │       assets/security_policy.json  ← runtime policy      │
│      │                                                          │
│      └─ 5. zipalign → apksigner → report                        │
│                                                                 │
│  protected.apk  (no plaintext bytecode — only ciphertext)       │
└─────────────────────────────────────────────────────────────────┘
```

Stages map to the progress events reported over
[SSE](../guide/rest-api.md#stream-progress).

---

## Runtime

At launch the stub decrypts in memory — no network call, no visible delay.

```text
┌─────────────────────────────────────────────────────────────────┐
│  RUNTIME  (on-device, no network required)                      │
│                                                                 │
│  StubApplication.attachBaseContext()                            │
│      │                                                          │
│      ├─ IntegrityCheck  — verify the APK signing certificate    │
│      │                                                          │
│      ├─ SecurityCheck   — root / emulator detection             │
│      │                                                          │
│      ├─ Read assets/key.bin + assets/encrypted.dex              │
│      │                                                          │
│      ├─ NativeLibDecryptor       — decrypt .so files            │
│      │                                                          │
│      ├─ DecryptingAssetManager   — decrypt user assets          │
│      │                                                          │
│      ├─ AES-256-GCM decrypt → plaintext DEX                     │
│      │       written to codeCacheDir (chmod 0600)               │
│      │                                                          │
│      ├─ StringDecryptor  — de-obfuscate DEX strings             │
│      │                                                          │
│      ├─ DexClassLoader loads the original classes               │
│      │                                                          │
│      └─ ApplicationSwap  (reflection-based hot-swap)            │
│              stub Application → original Application            │
│                                                                 │
│  original Application.onCreate()  →  normal app launch          │
└─────────────────────────────────────────────────────────────────┘
```

---

## Asset contract

These paths are the interface between the packer and the stub. Changing one means
changing both.

| Asset | Contents |
|---|---|
| `assets/encrypted.dex` | The original `classes.dex`, AES-256-GCM |
| `assets/encrypted_extra.dex` | Multidex `classes2.dex`… bundled into one encrypted ZIP |
| `assets/key.bin` | The 256-bit AES key |
| `assets/original_app_class.txt` | The `Application` class to hot-swap back in |
| `assets/cert_fingerprint.bin` | SHA-256 of the signing certificate (anti-tamper) |
| `assets/security_policy.json` | Whether root and emulator detection are on |
| `assets/native_lib_manifest.json` | Which `.so` files were encrypted |
| `assets/encrypted_libs/*` | The encrypted `.so` files |
| `assets/res_map.json` | Which user assets were encrypted |
| `assets/encrypted_res/*` | The encrypted user assets |
| `assets/string_key.bin` | XOR key for DEX string de-obfuscation |

They are declared once in `src/fuin/contract.py`.

---

## Repository layout

```text
fuin/
├── src/fuin/                  # Python package (src layout)
│   ├── cli/                   # fuin-pack entry point
│   │   ├── parser.py          #   commands and options
│   │   ├── commands.py        #   one handler per command
│   │   └── output.py          #   human-readable output
│   ├── config.py              # packer settings
│   ├── packer.py              # end-to-end pack orchestration
│   ├── contract.py            # asset paths shared with the stub
│   ├── axml/                  # Android Binary XML — byte level only
│   │   ├── constants.py       #   chunk types, resource IDs
│   │   ├── reader.py          #   parsing primitives
│   │   ├── patcher.py         #   string-pool rewriting
│   │   └── info.py            #   read-only manifest inspection
│   ├── apk/                   # APK files — owns ZIP I/O and the SDK
│   │   ├── constants.py       #   ZIP and signing-block magics
│   │   ├── repack.py          #   inject stub + assets, patch manifest
│   │   ├── signing.py         #   apksigner + pure-Python v1/v2 fallback
│   │   ├── keystore.py        #   PKCS12 load, debug keystore, resolution
│   │   ├── zipalign.py        #   zipalign + pure-Python fallback
│   │   ├── stub_dex.py        #   locate or build the stub DEX
│   │   ├── tools.py           #   locate and run SDK build-tools
│   │   └── zip_tools.py       #   shared ZIP helpers
│   ├── aab/                   # Android App Bundles
│   │   ├── info.py            #   metadata, through bundletool
│   │   ├── signers.py         #   signing certificates, through the JDK
│   │   └── BundleSigners.java #   run by signers.py
│   ├── encryption/            # what gets encrypted
│   │   ├── aes.py             #   AES-256-GCM
│   │   ├── dex_strings.py     #   DEX string obfuscation
│   │   ├── native_libs.py     #   .so encryption
│   │   └── resources.py       #   asset encryption
│   ├── reporting/             # read-only views
│   │   ├── analyze.py         #   encryptable-target preview
│   │   ├── inventory.py       #   size breakdown and CycloneDX SBOM
│   │   └── report.py          #   pack diff report
│   ├── release/               # is a build fit to release?
│   │   ├── checks.py          #   release policy
│   │   ├── comparison.py      #   build-to-build comparison
│   │   ├── signers.py         #   signer verification and pinning
│   │   └── device.py          #   ADB launch test
│   ├── assets/stub.dex        # pre-built stub, ships in the wheel
│   └── server/                # FastAPI service — `fuin[server]`
│       ├── main.py            # app assembly
│       ├── config.py          # server-only settings
│       ├── deps.py            # engine, session, repositories, auth
│       ├── database/          # storage
│       │   ├── models.py      #   SQLAlchemy models
│       │   ├── engine.py      #   engine setup
│       │   ├── repositories.py #  all ORM queries
│       │   └── timestamps.py  #   naive-UTC timestamps as stored
│       ├── schemas.py         # Pydantic request/response models
│       ├── pipeline.py        # the only boundary into the core packer
│       ├── jobs.py            # in-memory job store
│       ├── background.py      # detached-task helper
│       ├── errors.py          # failed writes → HTTP 409
│       ├── files.py           # temporary files and file cleanup
│       ├── uploads.py         # HTTP upload validation and size limits
│       ├── routers/           # HTTP routes by resource
│       │   ├── apps.py        # history, metadata, comparison and storage
│       │   ├── app_files.py   # downloads, mappings and Retrace
│       │   ├── pack.py        # upload, preview and job submission
│       │   ├── jobs.py        # job status and streaming
│       │   ├── releases.py    # output checks, device reports and promotion
│       │   ├── insights.py    # package history, size and SBOM
│       │   ├── presets.py     # packing options per package
│       │   ├── sharing.py     # expiring download links
│       │   └── ui.py          # web UI entry point
│       ├── services/          # storage, pack jobs, cleanup, notifications and Retrace
│       └── static/            # web UI, served without a frontend build step
│           ├── index.html     # page structure
│           ├── css/           # base.css, pack.css, history.css, releases.css
│           └── js/
│               ├── app.js     # initialization and page events
│               ├── api.js     # API key, authenticated requests, downloads
│               ├── ui.js      # shared formatting and accessible markup
│               ├── checks.js  # release check results
│               ├── insights.js # size breakdown and trends
│               ├── share.js   # the page a shared link opens
│               ├── pack/      # selection, presets, progress and results
│               └── history/   # list, cards, review tabs, promotion, sharing, storage and mapping
├── jvm/
│   ├── stub/                  # Android stub (Kotlin, minSdk 24)
│   │   └── app/src/main/java/com/fuin/stub/
│   │       ├── StubApplication.kt        # entry point
│   │       ├── Crypto.kt                 # AES-256-GCM decryption
│   │       ├── ApplicationSwap.kt        # reflection hot-swap
│   │       ├── IntegrityCheck.kt         # cert verification
│   │       ├── SecurityCheck.kt          # root/emulator detection
│   │       ├── NativeLibDecryptor.kt     # .so decryption
│   │       ├── DecryptingAssetManager.kt # asset decryption
│   │       └── StringDecryptor.kt        # string de-obfuscation
│   └── gradle-plugin/         # Gradle plugin
├── migrations/                # Alembic
├── tests/
│   ├── fixtures/              # AXML and APK builders
│   └── server/                # isolated service and HTTP tests
├── docs/                      # this site
├── action.yml                 # GitHub composite action
├── Dockerfile
└── docker-compose.yml
```

---

## Layering

**Core packer** (`src/fuin/`) knows nothing about HTTP or databases. It depends only
on `cryptography`, `defusedxml` and `python-dotenv`. Its packages layer strictly downward:

```text
packer.py  →  apk/  →  axml/
           ↘  encryption/

release/   →  aab/  →  apk/

cli/       →  packer.py, reporting/, release/, aab/
```

`axml/` is purely byte-level — it never opens a ZIP or touches the filesystem, so it
can be tested against buffers alone. `apk/` owns all ZIP I/O and the Android SDK
toolchain; the manifest patch is an APK-level operation there
(`apk.patch_manifest`) wrapping the byte-level `axml.patch_axml`.

**Server** (`src/fuin/server/`) is layered:

```text
routers/  →  services/  →  database/repositories.py  →  database/models.py
                    ↘
                     pipeline.py  →  core packer
```

`pipeline.py` is the single boundary into the packer: nothing under `server/` imports
`fuin.packer` directly outside that module. Routes construct a `PackOptions` value
and pass it unchanged to the background job, which keeps omitted protection
options distinct from explicit `false` values. Upload validation lives outside
`routers/`, and analysis and packing share scoped temporary-file cleanup.

`services/app_service.py` coordinates database updates and file storage. Mapping
uploads write a separate file and publish its path on commit. Both the delete
route and retention cleanup commit the database changes before removing files.
The repository checks for other references to each packed APK.

**Web UI** (`server/static/`) uses native ES modules, with `app.js` as its entry
point. Feature modules depend on `api.js` for authenticated requests and `ui.js`
for shared presentation helpers. DOM events use listeners rather than global
functions in inline handlers, including buttons created when results are rendered.
All frontend assets ship in the Python wheel; no Node.js build is required.

**Stub** (`jvm/stub/`) is compiled to `stub.dex` and committed, so packing needs no
Android SDK. Rebuild it with `cd jvm/stub && ./gradlew :app:assembleRelease`, or point
[`FUIN_STUB_DEX`](configuration.md) at your own build.

---

## Fallbacks

fuin works without an Android SDK by reimplementing the two tools it needs:

| Tool | Fallback |
|---|---|
| `zipalign` | Pure-Python aligner for STORED entries |
| `apksigner` | Pure-Python v1 (JAR) and v2 (APK Signing Block) signing |

The SDK binaries are preferred whenever `find_build_tool` locates them on `PATH` or
under `$ANDROID_HOME/build-tools`. The fallbacks are meant for local smoke tests —
release pipelines should have real build-tools and set
[`FUIN_VERIFY_SIGNATURE=true`](configuration.md).
