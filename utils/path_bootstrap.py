import importlib.util
import os
import sys
from pathlib import Path


def _candidate_src_paths(root: Path) -> list[Path]:
    return [root, root / "src", root / "03_code" / "app" / "src"]


def ensure_dependency_src_on_path(
    module_name: str,
    candidate_roots: list[Path] | None = None,
    env_var_names: list[str] | None = None,
    fallback_src_paths: list[Path] | None = None,
) -> Path | None:
    if importlib.util.find_spec(module_name) is not None:
        return None

    checked_paths: list[Path] = []

    for env_var_name in env_var_names or []:
        env_value = os.getenv(env_var_name, "").strip()
        if env_value:
            checked_paths.extend(_candidate_src_paths(Path(env_value).expanduser()))

    for root in candidate_roots or []:
        checked_paths.extend(_candidate_src_paths(root.expanduser()))

    checked_paths.extend((fallback_src_paths or []))

    seen: set[Path] = set()
    for candidate in checked_paths:
        candidate = candidate.resolve()
        if candidate in seen:
            continue
        seen.add(candidate)

        if not (candidate / module_name).exists():
            continue

        candidate_str = str(candidate)
        if candidate_str not in sys.path:
            sys.path.insert(0, candidate_str)
        return candidate

    return None
