<div align="center">

<img src="docs/logo.png" alt="fuin logo" width="360">

**Android APK Packer — protect bytecode, block cheating, resist reverse engineering**

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.15%2B-blue?logo=python&logoColor=white)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)](https://hub.docker.com/)
[![CI](https://github.com/qusamulab/fuin/actions/workflows/ci.yml/badge.svg)](https://github.com/qusamulab/fuin/actions/workflows/ci.yml)

**[📖 Documentation](https://qusamulab.github.io/fuin)** ·
[Quickstart](https://qusamulab.github.io/fuin/getting-started/quickstart/) ·
[日本語ガイド](docs/guide/ja.md) ·
[Configuration](https://qusamulab.github.io/fuin/reference/configuration/) ·
[Threat model](https://qusamulab.github.io/fuin/security/threat-model/)

</div>

---

fuin takes a finished APK and produces a new, protected one. DEX bytecode, native
libraries (`.so`) and assets are encrypted with AES-256-GCM; a small stub decrypts
them in memory at launch. Anti-tamper, root detection and emulator blocking raise the
bar against runtime instrumentation tools like Frida and Xposed.

Works with Unity, Flutter and standard Android apps. The packaged app needs no
network connection to fuin. The optional server keeps a searchable build history.

![Build history with QA, Production and a failed device test](docs/images/dashboard.png)

| Task | Where to start |
|---|---|
| Manage QA, Staging and Production, or share a QR link | [Review a release](docs/guide/web-ui.md#review-a-release) |
| Check an AAB, export a CycloneDX SBOM or test on a device | [CLI guide](docs/guide/cli.md#android-app-bundles) |
| Review changes in permissions, SDK levels and size | [Compare two builds](docs/guide/web-ui.md#compare-two-builds) |
| Check the signed artifact before publishing | [CLI checks](docs/guide/cli.md#check) · [GitHub Action](docs/guide/github-actions.md) |
| Restore a crash report with the matching mapping | [R8 Retrace](docs/guide/web-ui.md#restore-a-stack-trace) |
| Send a completion notice to Slack or Discord | [Webhooks](docs/guide/rest-api.md#webhooks) |

## Quick start

```bash
git clone https://github.com/qusamulab/fuin.git && cd fuin
cp .env.example .env          # set FUIN_API_KEY to any secret string
docker compose up --build
```

Open <http://localhost:8000>, save the same API key, choose an APK, review the
checks and click **Pack APK**. Without release credentials the server signs with
a temporary debug key.

For a local CLI run from the checkout with [uv](https://docs.astral.sh/uv/):

```bash
uv run fuin-pack pack MyApp.apk MyApp-protected.apk --report
```

→ **[Full quickstart](https://qusamulab.github.io/fuin/getting-started/quickstart/)**

## Documentation

| | |
|---|---|
| [Installation](https://qusamulab.github.io/fuin/getting-started/installation/) | Docker, pip, local development setup |
| [CLI](https://qusamulab.github.io/fuin/guide/cli/) · [REST API](https://qusamulab.github.io/fuin/guide/rest-api/) · [Web UI](https://qusamulab.github.io/fuin/guide/web-ui/) | Everyday usage |
| [Gradle plugin](https://qusamulab.github.io/fuin/guide/gradle-plugin/) · [GitHub Action](https://qusamulab.github.io/fuin/guide/github-actions/) | Build integration |
| [Configuration](https://qusamulab.github.io/fuin/reference/configuration/) | Every environment variable |
| [Architecture](https://qusamulab.github.io/fuin/reference/architecture/) | Pack-time and runtime pipelines |
| [Protection layers](https://qusamulab.github.io/fuin/security/protection-layers/) · [Threat model](https://qusamulab.github.io/fuin/security/threat-model/) | What it does and does not protect against |
| [Development](https://qusamulab.github.io/fuin/development/) | Tests, linting, migrations, contributing |
| [Changelog](https://qusamulab.github.io/fuin/changelog/) | Release history and migration notes |

> [!WARNING]
> The AES key is bundled inside the APK by design. That defeats static analysis, not
> an attacker who controls the device. Read the
> [threat model](https://qusamulab.github.io/fuin/security/threat-model/) before shipping.

## License

[MIT](LICENSE) © 2026 yotti
