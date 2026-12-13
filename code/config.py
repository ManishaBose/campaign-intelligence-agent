"""Central configuration: paths, model names, limits. No secrets live here (see .env)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent
REPO_ROOT = CODE_DIR.parent
DATASET_DIR = Path(os.environ.get("ORCH_DATASET_DIR", REPO_ROOT / "dataset"))

REQUESTS_CSV = DATASET_DIR / "marketing_requests.csv"
SAMPLE_REQUESTS_CSV = DATASET_DIR / "sample_marketing_requests.csv"
BRIEFS_DIR = DATASET_DIR / "campaign_briefs"
MEDIA_DIR = DATASET_DIR / "media"

DB_FILES = {
    "ads": "ads.sqlite",
    "case_scopes": "case_scopes.sqlite",
    "delivery_report": "delivery_report.sqlite",
    "outcome_reports": "outcome_reports.sqlite",
    "secondary_reports": "secondary_reports.sqlite",
    "ad_limits": "ad_limits.sqlite",
    "ab_tests": "ab_tests.sqlite",
    "video_segment_metrics": "video_segment_metrics.sqlite",
}

OUTPUT_CSV = REPO_ROOT / "output.csv"
CACHE_DIR = CODE_DIR / ".cache"
CHECKPOINT_DIR = CODE_DIR / ".checkpoints"
TRACE_DIR = CODE_DIR / "traces"


@dataclass(frozen=True)
class ModelConfig:
    # Deployments verified by probe_models.py on the gateway.
    reasoning_model: str = "gpt-4.1"
    cheap_model: str = "gpt-4.1-mini"
    vision_model: str = "gpt-4.1-mini"


@dataclass(frozen=True)
class AgentLimits:
    max_steps: int = 12
    max_tool_calls: int = 20
    max_tokens_per_case: int = 120_000
    request_timeout_s: float = 90.0
    max_retries: int = 5


@dataclass(frozen=True)
class PriceRates:
    """USD per 1M tokens. Gateway rates are unknown: fill via env before the full run."""

    input_per_m: float = float(os.environ.get("PRICE_INPUT_PER_M", "0"))
    output_per_m: float = float(os.environ.get("PRICE_OUTPUT_PER_M", "0"))


@dataclass(frozen=True)
class Settings:
    models: ModelConfig = field(default_factory=ModelConfig)
    limits: AgentLimits = field(default_factory=AgentLimits)
    prices: PriceRates = field(default_factory=PriceRates)


SETTINGS = Settings()
