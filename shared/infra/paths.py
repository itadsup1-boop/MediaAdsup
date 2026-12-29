"""Canonical path registry for the entire TiktokNews workspace.

Provides one single source of truth for every SQLite DB, JSONL telemetry log,
JSON state file, auth store, config directory, and asset directory without
duplicating relative path math across layers.

Organized ``data/`` layout:
- ``data/auth/``            — Hub auth secret & user accounts
- ``data/chrome_profiles/`` — Persistent Chrome login profiles
- ``data/db/``              — SQLite databases
- ``data/learning/``        — AI / Hermes playbooks, directives, analytics snapshots
- ``data/logs/``            — JSONL telemetry/ledger logs & gzip archives
- ``data/state/``           — Operational dedup stores, histories, runtime locks

``shared/database/paths.py`` re-exports all symbols from this module for
backward compatibility.
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DATA_AUTH_DIR = DATA_DIR / "auth"
DATA_DB_DIR = DATA_DIR / "db"
DATA_LEARNING_DIR = DATA_DIR / "learning"
DATA_LOGS_DIR = DATA_DIR / "logs"
DATA_STATE_DIR = DATA_DIR / "state"
ARCHIVES_DIR = DATA_LOGS_DIR / "archives"
CONFIG_DIR = PROJECT_ROOT / "config"
ASSETS_DIR = PROJECT_ROOT / "assets"
CHANNELS_ASSETS_DIR = ASSETS_DIR / "channels"
SHARED_DATA_DIR = PROJECT_ROOT / "shared" / "data"
SHARED_ASSETS_DIR = PROJECT_ROOT / "shared" / "assets"
SHARED_LOGS_DIR = PROJECT_ROOT / "shared" / "logs"
VNEGO_DATA_DIR = PROJECT_ROOT / "apps" / "creator_vnego" / "data"
FACEBOOK_DATA_DIR = PROJECT_ROOT / "apps" / "creator_facebook" / "data"
PRODUCTION_JOBS_DIR = DATA_DIR / "production_jobs"


def resolve_data_file(
    subdir: str,
    filename: str,
    *,
    project_root: str | Path | None = None,
    data_dir: str | Path | None = None,
) -> Path:
    """Resolve organized ``data/<subdir>/<filename>`` with legacy ``data/<filename>`` fallback.

    Returns the organized path in live production and when creating new files,
    while seamlessly falling back to legacy ``data/<filename>`` if an isolated
    test fixture or pre-migration directory only populated the flat path.
    """
    if data_dir is not None:
        base = Path(data_dir)
    elif project_root is not None:
        base = Path(project_root) / "data"
    else:
        base = DATA_DIR
    organized = base / subdir / filename
    legacy = base / filename
    if organized.exists() or not legacy.exists():
        return organized
    return legacy


# Auth & Hub accounts
HUB_USERS_JSON = DATA_AUTH_DIR / "hub_users.json"
HUB_AUTH_SECRET_FILE = DATA_AUTH_DIR / ".hub_auth_secret"

# SQLite databases
SEMANTIC_VECTORS_DB = DATA_DB_DIR / "semantic_vectors.db"
KNOWLEDGE_VAULT_DB = DATA_DB_DIR / "knowledge_vault.db"
VIDEO_DECISION_LOG_DB = DATA_DB_DIR / "video_decision_logs.db"
PERFORMANCE_SQLITE_DB = Path(
    os.getenv("PERFORMANCE_DB_PATH") or str(DATA_DB_DIR / "performance.sqlite3")
)

# JSONL append-only telemetry / ledger logs
PIPELINE_EVENTS_LOG = DATA_LOGS_DIR / "pipeline_events.jsonl"
QUALITY_LOG = Path(
    os.getenv("QUALITY_LOG_PATH") or str(DATA_LOGS_DIR / "quality_log.jsonl")
)
PRODUCTION_LEDGER_LOG = DATA_LOGS_DIR / "production_ledger.jsonl"
CHROME_PROFILE_AUDIT_LOG = DATA_LOGS_DIR / "chrome_profile_audit.jsonl"

# AI learning & analytics stores
AI_LEARNING_PLAYBOOKS_JSON = DATA_LEARNING_DIR / "ai_learning_playbooks.json"
AI_PROMPT_DIRECTIVES_JSON = DATA_LEARNING_DIR / "ai_prompt_directives.json"
CHANNEL_LEARNING_JSON = DATA_LEARNING_DIR / "channel_learning.json"
ANALYTICS_SNAPSHOTS_JSON = DATA_LEARNING_DIR / "analytics_synced_snapshots.json"
TOPIC_CLASSIFICATION_CACHE_JSON = DATA_LEARNING_DIR / "topic_classification_cache.json"
KNOWLEDGE_HARVEST_LAST_RUN_TXT = DATA_LEARNING_DIR / "knowledge_harvest_last_run.txt"

# Operational state, dedup & runtime stores
STORY_FINGERPRINTS_JSON = DATA_STATE_DIR / "story_fingerprints.json"
VIDEO_VECTORS_JSON = DATA_STATE_DIR / "video_vectors.json"
ARTICLE_PROCESSED_LINKS_JSON = DATA_STATE_DIR / "article_processed_links.json"
GEMINI_KEY_POOL_STATE_JSON = DATA_STATE_DIR / "gemini_key_pool_state.json"
IMAGE_HISTORY_JSON = DATA_STATE_DIR / "image_history.json"
MUSIC_HISTORY_JSON = DATA_STATE_DIR / "music_history.json"

VNEGO_CONFIG_JSON = VNEGO_DATA_DIR / "vnego_config.json"
VNEGO_HISTORY_JSON = VNEGO_DATA_DIR / "vnego_history.json"
CHANNEL_EDITORIAL_PROFILES_JSON = CONFIG_DIR / "channel_editorial_profiles.json"
ROUTING_RULES_JSON = CONFIG_DIR / "channel_routing_rules.json"
CHANNEL_HASHTAGS_JSON = CONFIG_DIR / "channel_hashtags.json"
AI_PROVIDER_CONFIG_JSON = CONFIG_DIR / "ai_provider.json"

ALL_MANAGED_STORAGE_KEYS: tuple[str, ...] = (
    "semantic_vectors_db",
    "performance_db",
    "pipeline_events_log",
    "quality_log",
    "production_ledger",
    "ai_learning_playbooks",
    "channel_learning",
    "analytics_snapshots",
    "story_fingerprints",
    "video_vectors",
    "article_processed_links",
    "vnego_history",
)


def channel_state_path(channel_id: str) -> Path:
    clean = str(channel_id or "").replace("@", "").strip()
    return SHARED_DATA_DIR / clean / "state.json"


def channel_config_path(channel_id: str) -> Path:
    clean = str(channel_id or "").replace("@", "").strip()
    return CHANNELS_ASSETS_DIR / clean / "config.json"


def all_managed_storage_paths() -> dict[str, Path]:
    return {
        "semantic_vectors_db": SEMANTIC_VECTORS_DB,
        "performance_db": PERFORMANCE_SQLITE_DB,
        "pipeline_events_log": PIPELINE_EVENTS_LOG,
        "quality_log": QUALITY_LOG,
        "production_ledger": PRODUCTION_LEDGER_LOG,
        "ai_learning_playbooks": AI_LEARNING_PLAYBOOKS_JSON,
        "channel_learning": CHANNEL_LEARNING_JSON,
        "analytics_snapshots": ANALYTICS_SNAPSHOTS_JSON,
        "story_fingerprints": STORY_FINGERPRINTS_JSON,
        "video_vectors": VIDEO_VECTORS_JSON,
        "article_processed_links": ARTICLE_PROCESSED_LINKS_JSON,
        "vnego_history": VNEGO_HISTORY_JSON,
    }
