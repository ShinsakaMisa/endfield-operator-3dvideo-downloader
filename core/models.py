"""Domain data models for Endfield operators, skins, downloadable assets, and update diffs."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class AssetType(str, Enum):
    ILLUST = "illust"          # Static full illustration (PNG)
    VIDEO_ENTER = "video_enter"  # 3D side-by-side enter animation (MP4)
    VIDEO_IDLE = "video_idle"    # 3D side-by-side idle animation (MP4)
    PORTRAIT = "portrait"      # Half-body portrait (PNG)
    AVATAR = "avatar"          # 120x120 avatar icon (PNG)


@dataclass(slots=True)
class SkinInfo:
    skin_id: str        # e.g. "anniversary"
    key: str            # e.g. "perlica-anniversary"
    name: str           # e.g. "光的回归点"
    illust_url: str | None = None
    illust_webp_url: str | None = None
    video_enter_url: str | None = None
    video_idle_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "skin_id": self.skin_id,
            "key": self.key,
            "name": self.name,
            "illust_url": self.illust_url,
            "illust_webp_url": self.illust_webp_url,
            "video_enter_url": self.video_enter_url,
            "video_idle_url": self.video_idle_url,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SkinInfo:
        return cls(
            skin_id=data["skin_id"],
            key=data["key"],
            name=data.get("name", ""),
            illust_url=data.get("illust_url"),
            illust_webp_url=data.get("illust_webp_url"),
            video_enter_url=data.get("video_enter_url"),
            video_idle_url=data.get("video_idle_url"),
        )


@dataclass(slots=True)
class OperatorInfo:
    key: str            # Unique ID, e.g. "perlica", "endministrator1"
    name: str           # Chinese name, e.g. "佩丽卡"
    codename: str       # English codename, e.g. "Perlica"
    rarity: int = 0
    prof: str = ""
    elem: str = ""
    illust_url: str | None = None
    illust_webp_url: str | None = None
    portrait_url: str | None = None
    avatar_url: str | None = None
    video_enter_url: str | None = None
    video_idle_url: str | None = None
    skins: list[SkinInfo] = field(default_factory=list)

    @property
    def display_label(self) -> str:
        """Human-friendly label distinguishing duplicate names (e.g. endministrator1/2)."""
        if self.name and self.codename:
            return f"{self.name} ({self.codename} / {self.key})"
        return self.name or self.key

    @property
    def folder_name(self) -> str:
        """Folder name under output/, e.g. '佩丽卡_perlica' or '管理员_endministrator1'."""
        from core.paths import sanitize_filename

        base = self.name or self.codename or self.key
        return sanitize_filename(f"{base}_{self.key}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "name": self.name,
            "codename": self.codename,
            "rarity": self.rarity,
            "prof": self.prof,
            "elem": self.elem,
            "illust_url": self.illust_url,
            "illust_webp_url": self.illust_webp_url,
            "portrait_url": self.portrait_url,
            "avatar_url": self.avatar_url,
            "video_enter_url": self.video_enter_url,
            "video_idle_url": self.video_idle_url,
            "skins": [s.to_dict() for s in self.skins],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OperatorInfo:
        return cls(
            key=data["key"],
            name=data.get("name", ""),
            codename=data.get("codename", ""),
            rarity=int(data.get("rarity", 0)),
            prof=data.get("prof", ""),
            elem=data.get("elem", ""),
            illust_url=data.get("illust_url"),
            illust_webp_url=data.get("illust_webp_url"),
            portrait_url=data.get("portrait_url"),
            avatar_url=data.get("avatar_url"),
            video_enter_url=data.get("video_enter_url"),
            video_idle_url=data.get("video_idle_url"),
            skins=[SkinInfo.from_dict(s) for s in data.get("skins", [])],
        )


@dataclass(slots=True)
class DownloadTask:
    """A single downloadable asset with resolved local target path."""

    operator_key: str
    operator_name: str
    appearance_label: str  # "默认外观" or skin name
    asset_type: AssetType
    url: str
    relative_path: str     # Relative to output/


@dataclass(slots=True)
class UpdateDiff:
    """Difference between previously cached manifest and newly fetched catalog."""

    is_first_run: bool
    new_operators: list[OperatorInfo] = field(default_factory=list)
    new_skins: list[tuple[OperatorInfo, SkinInfo]] = field(default_factory=list)

    @property
    def has_updates(self) -> bool:
        return bool(self.new_operators or self.new_skins)

    def summary_text(self) -> str:
        if self.is_first_run:
            return "首次扫描完成，已建立本地干员清单缓存。"
        if not self.has_updates:
            return "官网数据已是最新，未发现新增干员或时装。"
        parts: list[str] = []
        if self.new_operators:
            names = "、".join(op.name or op.key for op in self.new_operators)
            parts.append(f"新增干员 {len(self.new_operators)} 名：{names}")
        if self.new_skins:
            skins = "、".join(f"{op.name}-{sk.name}" for op, sk in self.new_skins)
            parts.append(f"新增时装 {len(self.new_skins)} 套：{skins}")
        return "发现更新 — " + "；".join(parts)
