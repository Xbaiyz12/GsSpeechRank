"""头像资源：头像 URL 推导、下载、磁盘缓存与内存缓存。

渲染在线程里执行，这里全部使用同步接口；下载失败 / 无网络时返回 None，
由渲染层用「名字首字」占位头像兜底。
"""

from __future__ import annotations

import io
import time
import hashlib
import urllib.request
from pathlib import Path
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor

from ..speechrank_config import get_avatar_fetch

try:
    from PIL import Image

    _HAS_PIL = True
except Exception:  # pragma: no cover - 取决于运行环境
    Image = None  # type: ignore[assignment]
    _HAS_PIL = False

_QQ_AVATAR_URL = "http://q1.qlogo.cn/g?b=qq&nk={account}&s=140"
_REQUEST_TIMEOUT = 4.0
_MAX_BYTES = 4 * 1024 * 1024
_CACHE_TTL = 7 * 86400
_MEM_LIMIT = 256
_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) GsSpeechRank/1.0",
    "Accept": "image/*,*/*;q=0.8",
}

# url -> 解码后的头像（仅缓存成功结果，失败下次重试）
_mem_cache: "dict[str, Image.Image]" = {}


def is_account_id(value: str) -> bool:
    """是否为纯数字账号（QQ 号这类可按号码拼出头像地址的 ID）。"""
    return bool(value) and value.isdigit()


def qq_avatar_url(account: str) -> str:
    return _QQ_AVATAR_URL.format(account=account)


def user_avatar_url(user_id: str, known_url: str = "") -> str:
    """用户头像地址：优先用 CoreUser 里已有的头像链接，其次按 QQ 号推导。"""
    known = (known_url or "").strip()
    if known.startswith(("http://", "https://")):
        return known
    uid = (user_id or "").strip()
    return qq_avatar_url(uid) if is_account_id(uid) else ""


def bot_avatar_url(bot_self_id: str) -> str:
    """Bot 头像地址：账号为纯数字（QQ 系）时按号码推导，否则无地址（用占位头像）。"""
    sid = (bot_self_id or "").strip()
    return qq_avatar_url(sid) if is_account_id(sid) else ""


def clear_cache() -> None:
    """清空内存缓存（测试 / 热更新时用）。"""
    _mem_cache.clear()


def _cache_dir() -> Path | None:
    try:
        from gsuid_core.data_store import get_res_path

        return get_res_path(["GsSpeechRank", "avatar_cache"])
    except Exception:
        return None


def _cache_file(url: str) -> Path | None:
    folder = _cache_dir()
    if folder is None:
        return None
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
    return folder / f"{digest}.img"


def _read_cached(path: Path) -> bytes | None:
    try:
        if not path.exists():
            return None
        if time.time() - path.stat().st_mtime > _CACHE_TTL:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    return data or None


def _write_cached(path: Path, data: bytes) -> None:
    try:
        path.write_bytes(data)
    except OSError:
        pass


def _download(url: str) -> bytes | None:
    """下载头像原始字节；网络错误或异常响应返回 None。"""
    try:
        request = urllib.request.Request(url, headers=_HEADERS)
        with urllib.request.urlopen(request, timeout=_REQUEST_TIMEOUT) as response:
            if getattr(response, "status", 200) != 200:
                return None
            data = response.read(_MAX_BYTES + 1)
    except Exception:
        return None
    if not data or len(data) > _MAX_BYTES:
        return None
    return data


def _decode(data: bytes) -> "Image.Image | None":
    if not _HAS_PIL:
        return None
    try:
        with Image.open(io.BytesIO(data)) as raw:
            return raw.convert("RGBA")
    except Exception:
        return None


def _load_one(url: str, allow_fetch: bool) -> "Image.Image | None":
    cached = _mem_cache.get(url)
    if cached is not None:
        return cached

    path = _cache_file(url)
    data = _read_cached(path) if path is not None else None
    if data is None and allow_fetch:
        data = _download(url)
        if data and path is not None:
            _write_cached(path, data)
    image = _decode(data) if data else None
    if image is not None:
        if len(_mem_cache) >= _MEM_LIMIT:
            _mem_cache.clear()
        _mem_cache[url] = image
    return image


def load_avatars(
    urls: Iterable[str],
    allow_fetch: bool | None = None,
) -> "dict[str, Image.Image]":
    """并发加载一批头像，返回 url → RGBA 图像（失败的 url 不在结果里）。"""
    if not _HAS_PIL:
        return {}
    unique = [str(url) for url in dict.fromkeys(urls) if url]
    if not unique:
        return {}
    if allow_fetch is None:
        allow_fetch = get_avatar_fetch()

    found: "dict[str, Image.Image]" = {}
    pending: list[str] = []
    for url in unique:
        cached = _mem_cache.get(url)
        if cached is not None:
            found[url] = cached
        else:
            pending.append(url)
    if not pending:
        return found

    workers = min(8, len(pending))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda item: _load_one(item, allow_fetch), pending))
    for url, image in zip(pending, results):
        if image is not None:
            found[url] = image
    return found
