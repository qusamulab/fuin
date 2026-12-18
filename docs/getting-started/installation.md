# Installation

fuin ships as two things: a **packer** (`fuin-pack`, a CLI) and a **server**
(`fuin-server`, a FastAPI service with a web UI). The server is an optional extra, so
CLI users are not made to install FastAPI, SQLAlchemy and friends.

=== "Docker (recommended)"

    The image includes Java, apksigner, R8 Retrace and the prebuilt stub DEX.

    ```bash
    git clone https://github.com/qusamulab/fuin.git && cd fuin
    cp .env.example .env          # set FUIN_API_KEY to any secret string
    docker compose up --build
    ```

    Open <http://localhost:8000>.

    !!! note "First build is slow"

        The first build downloads the runtime dependencies. The named Docker
        volume stores builds and mappings across restarts. The container runs
        database migrations on startup.

=== "pip / uv (packer only)"

    From the root of the cloned repository, run

    ```bash
    uv tool install .
    fuin-pack pack in.apk out.apk
    ```

    This installs the packer alone — `cryptography` and `python-dotenv`, nothing else.
    The pre-built stub DEX ships inside the wheel, so packing works without an
    Android SDK.

=== "pip / uv (with the server)"

    From the root of the cloned repository, run

    ```bash
    uv tool install '.[server]'
    mkdir -p data
    FUIN_API_KEY=your-private-key fuin-server
    ```

    The `server` extra adds FastAPI, uvicorn, SQLAlchemy, Alembic, pydantic,
    httpx and python-multipart.

---

## Requirements

| | |
|---|---|
| **Python** | 3.15 or newer |
| **Android build-tools** | Optional. Used for `zipalign` and `apksigner` when present; fuin falls back to a pure-Python implementation of both. |
| **Java 17 or later** | Runs apksigner and R8 Retrace. A JDK is needed to rebuild the stub. |
| **Android SDK Command-line Tools** | Provides `retrace`. Alternatively set `FUIN_R8_JAR` to a standalone R8 jar. |

fuin discovers build-tools from `PATH`, then from `$ANDROID_HOME/build-tools/<latest>`.
No `PATH` changes are needed if you install the SDK in the usual place.

!!! tip "The pure-Python fallback is for smoke tests"

    Release pipelines should have real `apksigner` available and set
    [`FUIN_VERIFY_SIGNATURE=true`](../reference/configuration.md) so the packed APK is
    verified after signing.

---

## Local development setup

For working on fuin itself, or running the server without Docker.

=== "macOS"

    ```bash
    # Toolchain
    curl -LsSf https://astral.sh/uv/install.sh | sh
    brew install openjdk@17

    # Android build-tools 34 (zipalign + apksigner)
    mkdir -p ~/android-sdk/build-tools
    curl -L "https://dl.google.com/android/repository/build-tools_r34-macosx.zip" -o /tmp/bt.zip
    unzip -q /tmp/bt.zip -d /tmp/bt
    mv /tmp/bt/android-14 ~/android-sdk/build-tools/34.0.0

    export ANDROID_HOME="$HOME/android-sdk"
    mkdir -p data

    # Install everything, including the server extra
    uv sync --all-extras
    cp .env.example .env          # set FUIN_API_KEY
    uv run fuin-server
    ```

=== "Linux"

    ```bash
    curl -LsSf https://astral.sh/uv/install.sh | sh
    sudo apt-get install -y openjdk-17-jdk

    mkdir -p ~/android-sdk/build-tools
    curl -L "https://dl.google.com/android/repository/build-tools_r34-linux.zip" -o /tmp/bt.zip
    unzip -q /tmp/bt.zip -d /tmp/bt
    mv /tmp/bt/android-14 ~/android-sdk/build-tools/34.0.0

    export ANDROID_HOME="$HOME/android-sdk"
    mkdir -p data

    uv sync --all-extras
    cp .env.example .env
    uv run fuin-server
    ```

`uv sync --all-extras` is what you want for development — plain `uv sync` installs the
packer only, and the tests need the server dependencies.

The repository's `.python-version` selects Python 3.15 for local development.

See **[Development](../development/index.md)** for the test, lint and type-check
workflow.

---

## Next steps

- **[Quickstart](quickstart.md)** — pack your first APK
- **[Configuration](../reference/configuration.md)** — every environment variable
