"""Loads the JSON files in pipeline/config."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # the pipeline/ folder
CONFIG_DIR = ROOT / "config"
SAMPLES_DIR = ROOT / "samples"


def load_json(name: str) -> dict:
    with open(CONFIG_DIR / name, encoding="utf-8") as f:
        return json.load(f)


def load_all() -> tuple[dict, dict, dict]:
    """settings, codebook, cost model"""
    return load_json("settings.json"), load_json("codebook.json"), load_json("cost_model.json")
