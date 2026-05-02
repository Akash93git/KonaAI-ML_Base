# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**KonaAI Intelligence Base** (`intelligence_base` v4.0.0) is a multi-tenant ML platform providing:
- Scalable feature engineering pipelines (Dask-based)
- Anomaly detection (Benford's law, statistical, outlier methods)
- LLM/agent integration (Claude, OpenAI, Azure OpenAI, Google Gemini)
- Distributed task processing (Celery + RabbitMQ)
- FastAPI REST layer with per-tenant JWT authentication

Requires **Python 3.12.7 exactly** (enforced by `.python-version`). Uses `uv` as the package manager.

## Commands

### Install dependencies
```bash
uv sync
```

### Run tests
```bash
pytest tests/ -s -rf --cov=intelligence_base --cov-report=html:./build/coverage
```

### Run a single test file
```bash
pytest tests/path/to/test_file.py -s
```

### Lint / format (pre-commit)
```bash
pre-commit run --all-files
```

### Build Windows executable
```bash
python build_exe.py
# or
powershell -ExecutionPolicy Bypass -File windows_build.ps1
```

## Architecture

### Multi-Tenant Model
The platform is instance-based. `GlobalSettings` (in `utils/global_config.py`) holds a list of `Instance` objects, each representing a client+project pair. Every API request must include `clientId` and `projectId` headers alongside a JWT token — the API layer in `butler/api_setup.py` validates all three and resolves the correct `Instance`.

Each `Instance` encapsulates its own JWT config, master/project databases, API callback endpoints, and notification settings via `InstanceSettings` (`utils/instance.py`).

### Feature Engineering Pipeline
`BaseFeature` (`utils/feature_base.py`) is the abstract base class for all ML feature transformers. It:
- Extends scikit-learn's `TransformerMixin` for pipeline compatibility
- Processes data via Dask DataFrames for scalability
- Validates inputs/outputs and fires event hooks (`calculation_started`, `validation_success/failure`)
- Reads enabled/disabled feature config from the instance's database
- Sends email notifications and status callbacks on completion

### Task Orchestration
`butler/celery_app.py` configures Celery with:
- RabbitMQ as the broker (SSL-capable)
- SQL database as the result backend (custom schema)
- Beat scheduler for periodic model monitoring (every 15 days)
- Auto-discovery of tasks from the `automl` package

### LLM / Agent Layer
`utils/llm_factory.py` provides a unified factory for Claude, OpenAI, Azure OpenAI, and Google Gemini. `utils/context_builder.py` dynamically generates questions using `Metadata` to select modules/submodules for agentic SQL and data-query workflows.

### Security
- JWT tokens: HS256 (secret key) or RS256 (public key from Azure Key Vault)
- Settings encrypted at rest using Fernet symmetric encryption (`utils/conf.py`)
- `INTELLIGENCE_PATH` environment variable controls the root path for `db/`, `log/`, and `temp/` directories

### Key Utilities
| File | Purpose |
|------|---------|
| `utils/global_config.py` | GlobalSettings, BrokerModel, instance management |
| `utils/feature_base.py` | BaseFeature abstract class (31KB) |
| `utils/database_config.py` | SQLDatabaseManager, ODBC connections (33KB) |
| `utils/status.py` | StatusType enum + LoggerFactory-backed logging helpers |
| `utils/conf.py` | Path resolution, encryption/decryption, asset paths |
| `tools/dask_tools.py` | Dask column validation and distributed compute helpers |
| `butler/api_setup.py` | FastAPI app, CORS, JWT auth dependency |

## Testing Setup

`conftest.py` creates a session-scoped FastAPI `TestClient` with a test `GlobalSettings` instance. JWT is configured with `CertificateType="secretkey"`, Issuer/Audience=`"test"`. The `authorization` fixture returns a Bearer token for use in test requests.

Health check endpoint: `GET /api/health`

## Pre-commit Hooks

The pipeline runs in order: file checks → pyupgrade → reorder-python-imports (src layout) → ruff (with autofix) → black → pylint (`pylint.rc`) → bandit (skips B310, B608, B101) → license header insertion from `copyright.txt`.

Commits to `master`, `dit`, and `sit` branches are blocked by hook.
