"""
SetuAI v2 — Ingestion Step 1: Download Dataset
Downloads real structured myScheme dataset (4,693 schemes) from HuggingFace
(smartduketech/indian-government-schemes-2025) and saves raw JSON.
"""

import json
import os
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from loguru import logger

RAW_OUTPUT_PATH = Path(__file__).parent.parent / "data" / "raw" / "schemes_raw.json"


def download_huggingface_dataset() -> list[dict]:
    """Download from HuggingFace: smartduketech/indian-government-schemes-2025 (4,693 schemes)."""
    logger.info("Downloading dataset from HuggingFace: smartduketech/indian-government-schemes-2025 ...")
    hf_repos = [
        "smartduketech/indian-government-schemes-2025",
        "siva0072/indian-government-schemes-2025",
    ]

    for repo in hf_repos:
        try:
            from datasets import load_dataset
            from backend.config import settings

            load_kwargs = {"path": repo}
            if settings.HF_TOKEN:
                load_kwargs["token"] = settings.HF_TOKEN

            ds = load_dataset(**load_kwargs)
            split = "train" if "train" in ds else list(ds.keys())[0]
            df = ds[split].to_pandas()
            logger.info("Successfully downloaded {} schemes from {}", len(df), repo)
            return df.to_dict(orient="records")
        except Exception as e:
            logger.warning("Failed downloading from {}: {}", repo, e)

    return []


def download_or_load() -> list[dict]:
    """
    Main entry point.
    If raw file already exists on disk, load from cache.
    Otherwise download from HuggingFace and save.
    """
    os.makedirs(RAW_OUTPUT_PATH.parent, exist_ok=True)

    if RAW_OUTPUT_PATH.exists():
        logger.info("Raw dataset cache found at {}. Loading...", RAW_OUTPUT_PATH)
        with open(RAW_OUTPUT_PATH, "r", encoding="utf-8") as f:
            records = json.load(f)
        if len(records) > 10:
            logger.info("Loaded {} cached schemes", len(records))
            return records

    records = download_huggingface_dataset()

    if not records:
        logger.error(
            "All download sources failed. "
            "Manually place a schemes_raw.json in backend/data/raw/ and retry."
        )
        sys.exit(1)

    with open(RAW_OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)
    logger.info("Saved {} schemes to {}", len(records), RAW_OUTPUT_PATH)
    return records


if __name__ == "__main__":
    records = download_or_load()
    print(f"✅ Dataset ready: {len(records)} schemes")
