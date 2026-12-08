"""pytest 公共夹具：把 scripts/ 加入导入路径，提供数据源与产物目录。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import dictlib as dl  # noqa: E402


@pytest.fixture(scope="session")
def project_root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def scripts_dir(project_root: Path) -> Path:
    return project_root / "scripts"


@pytest.fixture()
def src() -> dict:
    return dl.load_source()


@pytest.fixture(scope="session")
def dist(project_root: Path) -> Path:
    return project_root / "artifacts"