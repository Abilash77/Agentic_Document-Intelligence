from __future__ import annotations

import os
from pathlib import Path


def get_project_root() -> Path:
    """
    Resolves the absolute path to the repository root using independent project markers
    ('backend' and 'requirements.txt') or an explicit ADI_PROJECT_ROOT override.
    """
    env_root = os.getenv("ADI_PROJECT_ROOT", "").strip()
    if env_root:
        p = Path(env_root).resolve()
        if p.exists():
            return p

    curr = Path(__file__).resolve().parent
    for candidate in [curr, *curr.parents]:
        if (candidate / "backend").exists() and (candidate / "requirements.txt").exists():
            return candidate

    cwd = Path.cwd().resolve()
    for candidate in [cwd, *cwd.parents]:
        if (candidate / "backend").exists() and (candidate / "requirements.txt").exists():
            return candidate

    return Path(__file__).resolve().parent.parent.parent


PROJECT_ROOT = get_project_root()
