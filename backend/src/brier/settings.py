"""Runtime settings read from the environment (see docs/tasks.md P02 test wiring)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from brier.calendar import REPO_ROOT

SYNTHETIC = "synthetic"
FSC = "fsc"


@dataclass(frozen=True)
class Settings:
    dataset: str
    data_dir: Path
    artifact_dir: Path
    public_demo: bool

    @property
    def is_synthetic(self) -> bool:
        return is_synthetic_dataset(self.dataset)


def is_synthetic_dataset(dataset: str) -> bool:
    return dataset == SYNTHETIC or dataset.startswith("synthetic-fixture-")


def load_settings() -> Settings:
    return Settings(
        dataset=os.environ.get("DATASET", SYNTHETIC).strip() or SYNTHETIC,
        data_dir=Path(os.environ.get("BRIER_DATA_DIR", REPO_ROOT / "data")),
        artifact_dir=Path(os.environ.get("BRIER_ARTIFACT_DIR", REPO_ROOT / "artifacts")),
        public_demo=os.environ.get("PUBLIC_DEMO", "0").strip() == "1",
    )
