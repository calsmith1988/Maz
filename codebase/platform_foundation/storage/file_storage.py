"""
Native scoped file storage.
Provides async file read/write/list with path-safety enforcement.
Replaces legacy backend.integrations.file_storage adapter.
"""

import os
from pathlib import Path
from typing import Any


_DEFAULT_BASE_DIR = os.environ.get("MAZ_STORAGE_DIR", "./data/storage")


class ScopedFileStorage:
    """
    Local-filesystem storage with directory sandboxing.
    All paths are resolved relative to base_dir; traversal is blocked.
    Replace with S3/GCS adapter for production blob storage.
    """

    def __init__(
        self,
        *,
        base_dir: str | None = None,
        legacy_storage: Any | None = None,
    ) -> None:
        if legacy_storage is not None:
            self._delegate = legacy_storage
            self._base_dir: Path | None = None
        else:
            self._delegate = None
            self._base_dir = Path(base_dir or _DEFAULT_BASE_DIR).resolve()
            self._base_dir.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, rel: str) -> Path:
        """Resolve a relative path and ensure it stays within base_dir."""
        assert self._base_dir is not None
        target = (self._base_dir / rel).resolve()
        if not str(target).startswith(str(self._base_dir)):
            raise PermissionError(f"Path escapes storage root: {rel}")
        return target

    async def read_file(self, path: str) -> str:
        if self._delegate:
            return await self._delegate.read_file(path)
        target = self._safe_path(path)
        if not target.is_file():
            raise FileNotFoundError(f"Not found: {path}")
        return target.read_text(encoding="utf-8")

    async def write_file(self, path: str, content: str) -> None:
        if self._delegate:
            return await self._delegate.write_file(path, content)
        target = self._safe_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    async def list_files(self, path: str = "") -> list[str]:
        if self._delegate:
            return await self._delegate.list_files(path)
        base = self._safe_path(path) if path else self._base_dir
        if not base.is_dir():
            return []
        return sorted(
            str(p.relative_to(self._base_dir))
            for p in base.rglob("*")
            if p.is_file()
        )

    async def exists(self, path: str) -> bool:
        if self._delegate:
            return hasattr(self._delegate, "exists") and await self._delegate.exists(path)
        return self._safe_path(path).exists()

    async def delete_file(self, path: str) -> bool:
        if self._delegate:
            if hasattr(self._delegate, "delete_file"):
                return await self._delegate.delete_file(path)
            return False
        target = self._safe_path(path)
        if target.is_file():
            target.unlink()
            return True
        return False
