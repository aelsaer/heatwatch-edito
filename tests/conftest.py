from __future__ import annotations

from pathlib import Path

import pytest

from heatwatch.pipeline import run_pipeline


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def demo_output(repo_root: Path) -> Path:
    output_dir = repo_root / "demo_output"
    if output_dir.exists():
        for child in output_dir.iterdir():
            if child.is_file():
                child.unlink()
            elif child.is_dir():
                for nested in child.rglob("*"):
                    if nested.is_file():
                        nested.unlink()
                for nested in sorted(child.rglob("*"), reverse=True):
                    if nested.is_dir():
                        nested.rmdir()
                child.rmdir()
    run_pipeline(repo_root / "config" / "pipeline.demo.yaml")
    return output_dir
