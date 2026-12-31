"""Local manifest cache management and update diffing (new operators / new skins)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from core.models import OperatorInfo, SkinInfo, UpdateDiff
from core.paths import get_manifest_path

MANIFEST_SCHEMA_VERSION = 1


class ManifestManager:
    """Persists the latest operator catalog and compares against previous snapshots."""

    def __init__(self, manifest_path: Path | None = None) -> None:
        self.manifest_path = manifest_path or get_manifest_path()

    def load(self) -> list[OperatorInfo] | None:
        """Load cached operators from disk, or return None if no valid cache exists."""
        if not self.manifest_path.is_file():
            return None
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            raw_ops = data.get("operators", [])
            return [OperatorInfo.from_dict(item) for item in raw_ops]
        except Exception:
            return None

    def save(self, operators: list[OperatorInfo]) -> None:
        """Atomically save the latest operator catalog to manifest.json."""
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": MANIFEST_SCHEMA_VERSION,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "operator_count": len(operators),
            "operators": [op.to_dict() for op in operators],
        }
        tmp_path = self.manifest_path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp_path.replace(self.manifest_path)

    @staticmethod
    def diff(
        previous: list[OperatorInfo] | None,
        current: list[OperatorInfo],
    ) -> UpdateDiff:
        """Compare previous cached catalog against freshly fetched catalog."""
        if previous is None:
            return UpdateDiff(is_first_run=True)

        prev_by_key = {op.key: op for op in previous}
        new_operators: list[OperatorInfo] = []
        new_skins: list[tuple[OperatorInfo, SkinInfo]] = []

        for op in current:
            old_op = prev_by_key.get(op.key)
            if old_op is None:
                new_operators.append(op)
                # Also record any skins that shipped with the brand-new operator
                for sk in op.skins:
                    new_skins.append((op, sk))
                continue

            old_skin_keys = {sk.key for sk in old_op.skins}
            for sk in op.skins:
                if sk.key not in old_skin_keys:
                    new_skins.append((op, sk))

        return UpdateDiff(
            is_first_run=False,
            new_operators=new_operators,
            new_skins=new_skins,
        )
