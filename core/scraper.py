"""Dynamic scraper for Arknights: Endfield official website operator metadata.

Strategy (zero headless browser required):
1. Fetch homepage HTML (https://endfield.hypergryph.com/) and discover all Next.js
   JS chunk URLs dynamically from <script src="..."> tags (no hardcoded chunk hashes).
2. Identify the three target chunks by content signature:
   - Metadata & image chunk: contains operator JSON array and image URL maps.
   - 3D video chunk: contains enter/idle video variable assignments and operator/skin maps.
   - i18n layout chunk: contains zh-cn JSON dictionary with operator/skin Chinese names.
3. Parse and assemble a complete list[OperatorInfo].
"""

from __future__ import annotations

import ast
import json
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import requests

from core.models import OperatorInfo, SkinInfo

HOMEPAGE_URL = "https://endfield.hypergryph.com/"
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}

ProgressCallback = Callable[[str], None]


class ScraperError(RuntimeError):
    """Raised when website structure cannot be parsed or network fails."""


class EndfieldScraper:
    """Stateless-friendly scraper with reusable requests.Session."""

    def __init__(self, timeout: float = 20.0) -> None:
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)

    def fetch_operators(self, on_status: ProgressCallback | None = None) -> list[OperatorInfo]:
        """Fetch and parse all operators and skins from the official website."""
        self._emit(on_status, "正在请求官网首页...")
        html = self._get_text(HOMEPAGE_URL)

        script_urls = self._extract_script_urls(html)
        if not script_urls:
            raise ScraperError("未能从官网首页提取到任何 JS Chunk 地址，官网结构可能已变更。")

        cdn_next_prefix = self._detect_cdn_next_prefix(script_urls)
        self._emit(on_status, f"发现 {len(script_urls)} 个前端资源包，正在定位干员数据...")

        # Candidate chunks: exclude obvious vendor/polyfill/error scripts
        candidates = [
            u for u in script_urls
            if not any(skip in u for skip in ("polyfills", "global-error", "main-app", "webpack"))
        ]

        # Fetch candidate chunks concurrently (requests auto-decompresses gzip)
        chunks: dict[str, str] = {}
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = {pool.submit(self._get_text, url): url for url in candidates}
            for fut, url in futures.items():
                try:
                    chunks[url] = fut.result()
                except Exception:
                    continue

        meta_js = self._find_chunk(chunks, lambda s: 'I18nProvider' in s and '"codename":' in s)
        video_js = self._find_chunk(chunks, lambda s: 'static/media/video/enter.' in s and 'static/media/video/idle.' in s)
        i18n_js = self._find_chunk(chunks, lambda s: '"operator.content.' in s and '佩丽卡' in s)

        if not meta_js:
            raise ScraperError("未找到干员基础元数据 Chunk，官网前端结构可能已更新。")
        if not video_js:
            raise ScraperError("未找到 3D 视频映射 Chunk，官网前端结构可能已更新。")
        if not i18n_js:
            raise ScraperError("未找到中文国际化文案 Chunk，官网前端结构可能已更新。")

        self._emit(on_status, "正在解析干员、时装、立绘与 3D 视频数据...")

        ops_raw = self._parse_operator_array(meta_js)
        map_avatar, map_illust, map_illust_webp, map_portrait = self._parse_image_maps(meta_js)
        base_videos, skin_videos = self._parse_video_maps(video_js, cdn_next_prefix)
        zh_i18n = self._parse_zh_i18n(i18n_js)

        operators: list[OperatorInfo] = []
        for op in ops_raw:
            key = op["key"]
            skins: list[SkinInfo] = []
            for skin_id in op.get("skins", []):
                skin_key = f"{key}-{skin_id}"
                sk_vids = skin_videos.get(skin_key, {})
                skins.append(
                    SkinInfo(
                        skin_id=skin_id,
                        key=skin_key,
                        name=zh_i18n.get(f"operator.content.{key}.skin.{skin_id}.name", skin_id),
                        illust_url=map_illust.get(skin_key),
                        illust_webp_url=map_illust_webp.get(skin_key),
                        video_enter_url=sk_vids.get("enter"),
                        video_idle_url=sk_vids.get("idle"),
                    )
                )

            base_vids = base_videos.get(key, {})
            operators.append(
                OperatorInfo(
                    key=key,
                    name=zh_i18n.get(f"operator.content.{key}.name", op.get("codename", key)),
                    codename=op.get("codename", ""),
                    rarity=int(op.get("rarity", 0)),
                    prof=op.get("prof", ""),
                    elem=op.get("elem", ""),
                    illust_url=map_illust.get(key),
                    illust_webp_url=map_illust_webp.get(key),
                    portrait_url=map_portrait.get(key),
                    avatar_url=map_avatar.get(key),
                    video_enter_url=base_vids.get("enter"),
                    video_idle_url=base_vids.get("idle"),
                    skins=skins,
                )
            )

        self._emit(on_status, f"解析完成：共获取 {len(operators)} 名干员。")
        return operators

    def _get_text(self, url: str) -> str:
        resp = self.session.get(url, timeout=self.timeout)
        resp.raise_for_status()
        resp.encoding = "utf-8"
        return resp.text

    @staticmethod
    def _emit(cb: ProgressCallback | None, message: str) -> None:
        if cb:
            cb(message)

    @staticmethod
    def _extract_script_urls(html: str) -> list[str]:
        urls = re.findall(r'<script[^>]*\bsrc=["\']([^"\']+\.js)["\']', html, re.IGNORECASE)
        seen: set[str] = set()
        ordered: list[str] = []
        for u in urls:
            if u.startswith("//"):
                u = "https:" + u
            elif u.startswith("/"):
                u = HOMEPAGE_URL.rstrip("/") + u
            if u not in seen:
                seen.add(u)
                ordered.append(u)
        return ordered

    @staticmethod
    def _detect_cdn_next_prefix(script_urls: list[str]) -> str:
        for u in script_urls:
            idx = u.find("/_next/")
            if idx != -1:
                return u[: idx + len("/_next/")]
        return "https://web.hycdn.cn/endfield/official-v4/_next/"

    @staticmethod
    def _find_chunk(chunks: dict[str, str], predicate: Callable[[str], bool]) -> str | None:
        for text in chunks.values():
            if predicate(text):
                return text
        return None

    @staticmethod
    def _parse_operator_array(meta_js: str) -> list[dict]:
        m = re.search(r"JSON\.parse\('(\[\{\"key\":.*?\}\])'\)", meta_js)
        if not m:
            raise ScraperError("无法解析干员 JSON 数组。")
        raw = ast.literal_eval("'" + m.group(1) + "'")
        return json.loads(raw)

    @staticmethod
    def _parse_image_maps(
        meta_js: str,
    ) -> tuple[dict[str, str], dict[str, str], dict[str, str], dict[str, str]]:
        # Map webpack module ID -> image src for statically imported PNGs
        # Example: 29269:(e,a,i)=>{i.d(a,{A:()=>t});let t={src:"https://...",...
        mod_src: dict[str, str] = {}
        for m in re.finditer(
            r'(\d+):\([^)]*\)=>\{.{0,120}?src:"([^"]+)"',
            meta_js,
        ):
            mod_src[m.group(1)] = m.group(2)

        # Slice inside the I18nProvider / operator module
        idx = meta_js.find("I18nProvider")
        mod_slice = meta_js[max(0, idx - 100):]

        var_to_src: dict[str, str] = {}
        for m in re.finditer(r'(?<![A-Za-z0-9_$])([A-Za-z_$][\w$]*)=[A-Za-z_$][\w$]*\((\d+)\)', mod_slice):
            if m.group(2) in mod_src:
                var_to_src[m.group(1)] = mod_src[m.group(2)]

        # Match the 4 consecutive image maps: W (avatar), D (illust), F (illustWebp), T (portrait)
        m_maps = re.search(
            r'let [A-Za-z_$][\w$]*=\{([^}]+)\},[A-Za-z_$][\w$]*=\{([^}]+)\},[A-Za-z_$][\w$]*=\{([^}]+)\},[A-Za-z_$][\w$]*=\{([^}]+)\}',
            mod_slice,
        )
        if not m_maps:
            raise ScraperError("无法解析干员图片资源映射表。")

        def parse_obj(body: str) -> dict[str, str]:
            res: dict[str, str] = {}
            for item in re.finditer(
                r'(?:"([^"]+)"|([A-Za-z0-9_]+))\s*:\s*(?:"([^"]+)"|([A-Za-z_$][\w$]*)\.[A-Za-z_$][\w$]*\.src)',
                body,
            ):
                k = item.group(1) or item.group(2)
                v = item.group(3) or var_to_src.get(item.group(4), "")
                if k and v:
                    res[k] = v
            return res

        return (
            parse_obj(m_maps.group(1)),
            parse_obj(m_maps.group(2)),
            parse_obj(m_maps.group(3)),
            parse_obj(m_maps.group(4)),
        )

    @staticmethod
    def _parse_video_maps(
        video_js: str,
        cdn_next_prefix: str,
    ) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
        # 1. Extract all variable assignments pointing to video files:
        #    e.g. K=a.p+"static/media/video/enter.a66d56.mp4", $=a.p+"static/media/video/enter.bb0080.mp4"
        # Note: use lookbehind instead of \b so identifiers starting with '$' (like '$') match!
        video_vars: dict[str, str] = {}
        for m in re.finditer(
            r'(?<![A-Za-z0-9_$])([A-Za-z_$][\w$]*)=[A-Za-z_$][\w$]*\.p\+"(static/media/video/[^"]+)"',
            video_js,
        ):
            video_vars[m.group(1)] = cdn_next_prefix + m.group(2)

        # 2. Locate the two nested object maps right after the video variable declarations:
        #    skin video map (keys with '-') and base operator video map (keys with enter & idle)
        anchor = video_js.find('static/media/video/enter.')
        section = video_js[anchor:]

        # Find all top-level {key:{enter:...,idle:...},...} objects in this region
        base_videos: dict[str, dict[str, str]] = {}
        skin_videos: dict[str, dict[str, str]] = {}

        # Extract balanced braces for objects immediately assigned like `t_={...},tm={...}`
        for m_obj in re.finditer(r'(?<![A-Za-z0-9_$])([A-Za-z_$][\w$]*)=\{(?:"?[A-Za-z0-9_-]+"?:\{(?:enter|idle):)', section):
            start_brace = m_obj.end() - len(m_obj.group(0)) + m_obj.group(0).index("{")
            body = EndfieldScraper._extract_balanced_braces(section, start_brace)
            if not body:
                continue
            parsed: dict[str, dict[str, str]] = {}
            for entry in re.finditer(r'(?:"([^"]+)"|([A-Za-z0-9_]+)):\{([^}]+)\}', body):
                k = entry.group(1) or entry.group(2)
                inner = entry.group(3)
                vids: dict[str, str] = {}
                for kv in re.finditer(
                    r'(enter|idle):(?:[A-Za-z_$][\w$]*\.p\+"([^"]+)"|([A-Za-z_$][\w$]*))',
                    inner,
                ):
                    vtype = kv.group(1)
                    if kv.group(2):
                        vids[vtype] = cdn_next_prefix + kv.group(2)
                    elif kv.group(3) in video_vars:
                        vids[vtype] = video_vars[kv.group(3)]
                if vids:
                    parsed[k] = vids

            if any("-" in k for k in parsed):
                skin_videos.update(parsed)
            elif len(parsed) >= 5:
                base_videos.update(parsed)

        if not base_videos:
            raise ScraperError("未能解析出干员 3D 视频映射表。")
        return base_videos, skin_videos

    @staticmethod
    def _extract_balanced_braces(text: str, open_pos: int) -> str | None:
        if open_pos < 0 or open_pos >= len(text) or text[open_pos] != "{":
            return None
        depth = 0
        for i in range(open_pos, min(len(text), open_pos + 100_000)):
            ch = text[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[open_pos + 1 : i]
        return None

    @staticmethod
    def _parse_zh_i18n(i18n_js: str) -> dict[str, str]:
        for m in re.finditer(r"JSON\.parse\('(\{.*?\})'\)", i18n_js):
            raw = m.group(1)
            if '"operator.content.' in raw and "佩丽卡" in raw:
                unescaped = ast.literal_eval("'" + raw + "'")
                return json.loads(unescaped)
        raise ScraperError("无法解析中文国际化字典。")
