"""Flask backend powering the musicdl desktop & web UI."""

from __future__ import annotations

import copy
import json
import mimetypes
import os
import queue
import re
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

import requests
import urllib3
from flask import Flask, Response, jsonify, request, send_file, send_from_directory, stream_with_context
from pathvalidate import sanitize_filename

from musicdl.modules import BuildMusicClient, LoggerHandle, MusicClientBuilder, SongInfo

from .sources import (
    DEFAULT_ENABLED_SOURCES,
    PLAYLIST_CAPABLE_SOURCES,
    SOURCE_GROUPS,
    SOURCE_META_BY_ID,
    get_registered_sources,
)

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

HERE = Path(__file__).resolve().parent
STATIC_DIR = HERE / "static"
CONFIG_DIR = Path.home() / ".config" / "musicdl_ui"
SETTINGS_PATH = CONFIG_DIR / "settings.json"
DEFAULT_DOWNLOAD_DIR = Path.home() / "Music" / "MusicDL"

LOSSLESS_EXTS = {"flac", "wav", "alac", "ape", "wv", "tta", "dsf", "dff"}
AUDIO_EXTS = {
    ".mp3", ".flac", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".ape",
    ".wma", ".alac", ".aiff", ".mp4", ".webm",
}
EXT_TO_MIME = {
    "mp3": "audio/mpeg",
    "flac": "audio/flac",
    "wav": "audio/wav",
    "m4a": "audio/mp4",
    "mp4": "audio/mp4",
    "aac": "audio/aac",
    "ogg": "audio/ogg",
    "opus": "audio/opus",
    "ape": "audio/x-ape",
    "wma": "audio/x-ms-wma",
    "webm": "audio/webm",
}

PLAYLIST_URL_HINTS: list[tuple[str, str]] = [
    ("music.163.com", "NeteaseMusicClient"),
    ("163cn.tv", "NeteaseMusicClient"),
    ("y.qq.com", "QQMusicClient"),
    ("qq.com", "QQMusicClient"),
    ("kuwo.cn", "KuwoMusicClient"),
    ("migu.cn", "MiguMusicClient"),
    ("kugou.com", "KugouMusicClient"),
    ("taihe.com", "QianqianMusicClient"),
    ("qianqian.com", "QianqianMusicClient"),
    ("bodian", "BodianMusicClient"),
    ("qishui", "SodaMusicClient"),
    ("douyin.com", "SodaMusicClient"),
    ("5sing.kugou.com", "FiveSingMusicClient"),
    ("streetvoice.com", "StreetVoiceMusicClient"),
    ("moov.hk", "MOOVMusicClient"),
    ("joox.com", "JooxMusicClient"),
    ("spotify.com", "SpotifyMusicClient"),
    ("music.apple.com", "AppleMusicClient"),
    ("soundcloud.com", "SoundCloudMusicClient"),
    ("deezer.com", "DeezerMusicClient"),
    ("tidal.com", "TIDALMusicClient"),
    ("qobuz.com", "QobuzMusicClient"),
    ("jamendo.com", "JamendoMusicClient"),
    ("audius.co", "AudiusMusicClient"),
    ("freemusicarchive.org", "FMAMusicClient"),
    ("ccmixter.org", "CCMixterMusicClient"),
    ("jiosaavn.com", "JioSaavnMusicClient"),
    ("suno.com", "SunoMusicClient"),
]


# ---------------------------------------------------------------------------
# Settings store
# ---------------------------------------------------------------------------
class SettingsStore:
    DEFAULTS: dict[str, Any] = {
        "download_dir": str(DEFAULT_DOWNLOAD_DIR),
        "search_size_per_source": 6,
        "search_timeout": 30,
        "write_tags_and_lyrics": True,
        "organize_by_source": False,
        "proxy": "",
        "selected_sources": list(DEFAULT_ENABLED_SOURCES),
    }

    def __init__(self, path: Path = SETTINGS_PATH):
        self._path = path
        self._lock = threading.Lock()
        self._data = dict(self.DEFAULTS)
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key, default_val in self.DEFAULTS.items():
                    if key in raw:
                        self._data[key] = raw[key]
        except Exception:
            pass
        self._normalize()

    def _normalize(self) -> None:
        dl = str(self._data.get("download_dir") or DEFAULT_DOWNLOAD_DIR).strip()
        self._data["download_dir"] = str(Path(dl).expanduser())
        try:
            size = int(self._data.get("search_size_per_source", 6))
        except Exception:
            size = 6
        self._data["search_size_per_source"] = max(1, min(30, size))
        try:
            timeout = int(self._data.get("search_timeout", 30))
        except Exception:
            timeout = 30
        self._data["search_timeout"] = max(8, min(120, timeout))
        self._data["write_tags_and_lyrics"] = bool(self._data.get("write_tags_and_lyrics", True))
        self._data["organize_by_source"] = bool(self._data.get("organize_by_source", False))
        self._data["proxy"] = str(self._data.get("proxy") or "").strip()
        valid_sources = [
            s for s in (self._data.get("selected_sources") or [])
            if s in SOURCE_META_BY_ID
        ]
        self._data["selected_sources"] = valid_sources or list(DEFAULT_ENABLED_SOURCES)

    def get(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for key in self.DEFAULTS:
                if key in patch:
                    self._data[key] = patch[key]
            self._normalize()
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return copy.deepcopy(self._data)

    def request_overrides(self) -> dict[str, Any]:
        proxy = self.get().get("proxy", "")
        if proxy:
            return {"proxies": {"http": proxy, "https": proxy}}
        return {}


# ---------------------------------------------------------------------------
# Lazy musicdl client manager
# ---------------------------------------------------------------------------
class ClientPool:
    def __init__(self, settings: SettingsStore):
        self._settings = settings
        self._lock = threading.Lock()
        self._logger = LoggerHandle()
        self._clients: dict[str, tuple[tuple[str, int], Any]] = {}

    def get_client(self, source: str):
        if source not in MusicClientBuilder.REGISTERED_MODULES:
            raise ValueError(f"Unsupported music source: {source}")
        cfg = self._settings.get()
        work_dir = cfg["download_dir"]
        search_size = cfg["search_size_per_source"]
        if source in {"GDStudioMusicClient", "XimalayaMusicClient", "LizhiMusicClient", "QingtingMusicClient", "LRTSMusicClient"}:
            search_size = min(search_size, 5)
        sig = (work_dir, search_size)
        with self._lock:
            cached = self._clients.get(source)
            if cached and cached[0] == sig:
                return cached[1]
            Path(work_dir).mkdir(parents=True, exist_ok=True)
            module_cfg = {
                "type": source,
                "search_size_per_source": search_size,
                "search_size_per_page": min(max(search_size, 10), 20),
                "strict_limit_search_size_per_page": True,
                "auto_set_proxies": False,
                "random_update_ua": False,
                "max_retries": 3,
                "maintain_session": False,
                "logger_handle": self._logger,
                "disable_print": True,
                "work_dir": work_dir,
                "default_search_cookies": {},
                "default_download_cookies": {},
                "default_parse_cookies": {},
                "quark_parser_config": {},
                "freeproxy_settings": None,
                "enable_download_curl_cffi": False,
                "enable_parse_curl_cffi": False,
                "enable_search_curl_cffi": False,
            }
            client = BuildMusicClient(module_cfg=module_cfg)
            self._clients[source] = (sig, client)
            return client


# ---------------------------------------------------------------------------
# Track registry (in-memory resolved SongInfo store)
# ---------------------------------------------------------------------------
class TrackRegistry:
    MAX_ITEMS = 2500

    def __init__(self, pool: ClientPool):
        self._pool = pool
        self._lock = threading.Lock()
        self._tracks: dict[str, dict[str, Any]] = {}
        self._order: list[str] = []

    def add(self, song_info: SongInfo, source: str) -> str:
        token = uuid.uuid4().hex[:16]
        client = self._pool.get_client(source)
        headers = dict(getattr(client, "default_download_headers", {}) or {})
        headers.update(dict(getattr(song_info, "default_download_headers", {}) or {}))
        cookies = dict(getattr(client, "default_download_cookies", {}) or {})
        cookies.update(dict(getattr(song_info, "default_download_cookies", {}) or {}))

        episode_tokens: list[str] = []
        raw_episodes = getattr(song_info, "episodes", None)
        if isinstance(raw_episodes, list) and raw_episodes:
            for ep in raw_episodes:
                if isinstance(ep, SongInfo):
                    episode_tokens.append(self.add(ep, ep.source or source))

        with self._lock:
            self._tracks[token] = {
                "song_info": song_info,
                "source": source,
                "headers": headers,
                "cookies": cookies,
                "episode_tokens": episode_tokens,
            }
            self._order.append(token)
            while len(self._order) > self.MAX_ITEMS:
                old = self._order.pop(0)
                self._tracks.pop(old, None)
        return token

    def get(self, token: str) -> dict[str, Any] | None:
        with self._lock:
            return self._tracks.get(token)


class _NullProgress:
    """No-op replacement for rich.Progress when invoking musicdl's _search."""

    def add_task(self, *args, **kwargs):
        return 0

    def update(self, *args, **kwargs):
        return None

    def advance(self, *args, **kwargs):
        return None

    def __getattr__(self, _name):
        return lambda *args, **kwargs: None


def _clean_text(val: Any) -> str:
    if val is None:
        return ""
    text = str(val).strip()
    if text in {"None", "NULL", "null", "N/A"}:
        return ""
    return text


def _serialize_track(song_info: SongInfo, token: str, episode_tokens: list[str] | None = None) -> dict[str, Any]:
    source_id = _clean_text(song_info.source)
    meta = SOURCE_META_BY_ID.get(source_id, {})
    ext = _clean_text(song_info.ext).lower().lstrip(".")
    root_source = _clean_text(song_info.root_source)
    source_short = meta.get("short") or source_id.removesuffix("MusicClient")
    source_label = meta.get("label") or source_short
    if root_source:
        source_short = f"{source_short}·{root_source}"
    bitrate = getattr(song_info, "bitrate", None)
    download_url = getattr(song_info, "download_url", None)
    can_stream = bool(
        (isinstance(download_url, str) and download_url.startswith("http") and (_clean_text(song_info.protocol).upper() != "HLS"))
        or getattr(song_info, "downloaded_contents", None)
    )
    return {
        "token": token,
        "source_id": source_id,
        "source_short": source_short,
        "source_label": source_label,
        "song_name": _clean_text(song_info.song_name) or "未知曲目",
        "singers": _clean_text(song_info.singers) or "未知艺人",
        "album": _clean_text(song_info.album),
        "ext": ext or "mp3",
        "file_size": _clean_text(song_info.file_size),
        "file_size_bytes": int(getattr(song_info, "file_size_bytes", 0) or 0),
        "duration": _clean_text(song_info.duration),
        "duration_s": int(getattr(song_info, "duration_s", 0) or 0),
        "bitrate": int(bitrate) if isinstance(bitrate, (int, float)) and bitrate > 0 else 0,
        "cover_url": _clean_text(song_info.cover_url),
        "has_cover": bool(_clean_text(song_info.cover_url).startswith("http")),
        "has_lyric": bool(_clean_text(getattr(song_info, "lyric", ""))),
        "lossless": ext in LOSSLESS_EXTS,
        "protocol": _clean_text(song_info.protocol).upper() or "HTTP",
        "can_stream": can_stream,
        "episodes_count": len(episode_tokens or []),
        "episode_tokens": episode_tokens or [],
    }


# ---------------------------------------------------------------------------
# Download manager (uses real musicdl BaseMusicClient._download with progress hook)
# ---------------------------------------------------------------------------
class _DownloadProgressBridge:
    """Adapter compatible with rich.Progress calls inside BaseMusicClient._download."""

    def __init__(self, on_update: Callable[[int, int, float, str], None]):
        self._on_update = on_update
        self._total = 0
        self._completed = 0
        self._last_time = time.time()
        self._last_bytes = 0
        self._speed = 0.0
        self._desc = ""

    def add_task(self, description="", total=None, **_kwargs):
        if total:
            self._total = int(total)
        self._desc = str(description or "")
        return 0

    def update(self, _task_id, total=None, completed=None, description=None, **_kwargs):
        if total is not None:
            try:
                self._total = max(self._total, int(total))
            except Exception:
                pass
        if completed is not None:
            try:
                self._completed = int(completed)
            except Exception:
                pass
        if description is not None:
            self._desc = str(description)
        self._emit(force=False)

    def advance(self, _task_id, advance=1):
        try:
            self._completed += int(advance)
        except Exception:
            pass
        self._emit(force=False)

    def _emit(self, force: bool = False):
        now = time.time()
        elapsed = now - self._last_time
        if force or elapsed >= 0.2:
            if elapsed > 0:
                self._speed = max(0.0, (self._completed - self._last_bytes) / elapsed)
            self._last_time = now
            self._last_bytes = self._completed
            self._on_update(self._completed, self._total, self._speed, self._desc)


def _safe_filename_piece(text: str, fallback: str = "track") -> str:
    cleaned = sanitize_filename(text or "").strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:90] or fallback


def _build_unique_save_path(base_dir: Path, song_name: str, singers: str, ext: str) -> Path:
    base_dir.mkdir(parents=True, exist_ok=True)
    clean_ext = (ext or "mp3").lower().lstrip(".")
    title = _safe_filename_piece(song_name, "track")
    artist = _safe_filename_piece(singers, "")
    stem = f"{title} - {artist}" if artist and artist != "未知艺人" else title
    candidate = base_dir / f"{stem}.{clean_ext}"
    idx = 1
    while candidate.exists():
        candidate = base_dir / f"{stem} ({idx}).{clean_ext}"
        idx += 1
    return candidate


class DownloadManager:
    def __init__(self, settings: SettingsStore, pool: ClientPool, registry: TrackRegistry):
        self._settings = settings
        self._pool = pool
        self._registry = registry
        self._lock = threading.Lock()
        self._tasks: dict[str, dict[str, Any]] = {}
        self._order: list[str] = []
        self._executor = ThreadPoolExecutor(max_workers=3)

    def enqueue(self, token: str) -> dict[str, Any]:
        entry = self._registry.get(token)
        if not entry:
            raise KeyError("曲目缓存已失效，请重新搜索后再试")
        song: SongInfo = entry["song_info"]
        source = entry["source"]
        meta = SOURCE_META_BY_ID.get(source, {})
        task_id = uuid.uuid4().hex[:14]
        now = time.time()
        rec = {
            "id": task_id,
            "token": token,
            "song_name": _clean_text(song.song_name) or "未知曲目",
            "singers": _clean_text(song.singers) or "未知艺人",
            "album": _clean_text(song.album),
            "source_id": source,
            "source_short": meta.get("short") or source.removesuffix("MusicClient"),
            "ext": (_clean_text(song.ext) or "mp3").lower().lstrip("."),
            "status": "queued",
            "downloaded": 0,
            "total": int(getattr(song, "file_size_bytes", 0) or 0),
            "percent": 0,
            "speed": 0.0,
            "save_path": "",
            "file_name": "",
            "message": "等待下载",
            "created_at": now,
            "updated_at": now,
        }
        with self._lock:
            self._tasks[task_id] = rec
            self._order.insert(0, task_id)
        self._executor.submit(self._run_task, task_id)
        return copy.deepcopy(rec)

    def retry(self, task_id: str) -> dict[str, Any]:
        with self._lock:
            rec = self._tasks.get(task_id)
            if not rec:
                raise KeyError("下载任务不存在")
            token = rec["token"]
            rec.update(
                {
                    "status": "queued",
                    "downloaded": 0,
                    "percent": 0,
                    "speed": 0.0,
                    "message": "等待重试",
                    "updated_at": time.time(),
                }
            )
            snapshot = copy.deepcopy(rec)
        if not self._registry.get(token):
            self._update(task_id, status="error", message="曲目链接已过期，请重新搜索")
            return self.get(task_id) or snapshot
        self._executor.submit(self._run_task, task_id)
        return snapshot

    def remove(self, task_id: str) -> bool:
        with self._lock:
            if task_id in self._tasks:
                self._tasks.pop(task_id, None)
                if task_id in self._order:
                    self._order.remove(task_id)
                return True
        return False

    def clear_finished(self) -> int:
        removed = 0
        with self._lock:
            keep = []
            for tid in self._order:
                rec = self._tasks.get(tid)
                if rec and rec["status"] in {"done", "error"}:
                    self._tasks.pop(tid, None)
                    removed += 1
                elif rec:
                    keep.append(tid)
            self._order = keep
        return removed

    def list_all(self) -> list[dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(self._tasks[tid]) for tid in self._order if tid in self._tasks]

    def get(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self._tasks.get(task_id)
            return copy.deepcopy(rec) if rec else None

    def find_path(self, target_path: str) -> bool:
        with self._lock:
            return any(rec.get("save_path") == target_path for rec in self._tasks.values())

    def _update(self, task_id: str, **fields: Any) -> None:
        with self._lock:
            rec = self._tasks.get(task_id)
            if not rec:
                return
            rec.update(fields)
            rec["updated_at"] = time.time()

    def _run_task(self, task_id: str) -> None:
        rec = self.get(task_id)
        if not rec:
            return
        entry = self._registry.get(rec["token"])
        if not entry:
            self._update(task_id, status="error", message="曲目缓存已失效，请重新搜索")
            return

        cfg = self._settings.get()
        song_orig: SongInfo = entry["song_info"]
        source = entry["source"]
        client = self._pool.get_client(source)

        download_root = Path(cfg["download_dir"])
        if cfg.get("organize_by_source"):
            meta = SOURCE_META_BY_ID.get(source, {})
            folder_name = _safe_filename_piece(meta.get("label") or source, source)
            target_dir = download_root / folder_name
        else:
            target_dir = download_root

        ext = (_clean_text(song_orig.ext) or "mp3").lower().lstrip(".")
        save_path = _build_unique_save_path(
            target_dir,
            _clean_text(song_orig.song_name) or "track",
            _clean_text(song_orig.singers),
            ext,
        )

        song_copy = copy.deepcopy(song_orig)
        song_copy.work_dir = str(save_path.parent)
        song_copy._save_path = str(save_path)

        self._update(
            task_id,
            status="downloading",
            save_path=str(save_path),
            file_name=save_path.name,
            message="正在连接音源...",
        )

        def on_progress(downloaded: int, total: int, speed: float, desc: str) -> None:
            pct = 0
            if total > 0:
                pct = min(99, int((downloaded / total) * 100))
            msg = "正在下载"
            if "Error" in desc:
                msg = desc
            self._update(
                task_id,
                downloaded=downloaded,
                total=total,
                percent=pct,
                speed=speed,
                message=msg,
            )

        bridge = _DownloadProgressBridge(on_progress)
        downloaded_list: list[SongInfo] = []
        overrides = self._settings.request_overrides()

        try:
            client._download(
                song_info=song_copy,
                request_overrides=overrides,
                downloaded_song_infos=downloaded_list,
                progress=bridge,
                song_progress_id=0,
                auto_supplement_song=bool(cfg.get("write_tags_and_lyrics", True)),
            )
            final_path = Path(downloaded_list[0].save_path) if downloaded_list else save_path
            if downloaded_list and final_path.exists() and final_path.stat().st_size > 0:
                size = final_path.stat().st_size
                self._update(
                    task_id,
                    status="done",
                    downloaded=size,
                    total=size,
                    percent=100,
                    speed=0.0,
                    save_path=str(final_path),
                    file_name=final_path.name,
                    message="下载完成",
                )
            else:
                if save_path.exists() and save_path.stat().st_size == 0:
                    save_path.unlink(missing_ok=True)
                err_hint = bridge._desc if "Error" in bridge._desc else "音源下载失败，请尝试切换其他平台音源"
                self._update(task_id, status="error", speed=0.0, message=err_hint)
        except Exception as err:
            if save_path.exists() and save_path.stat().st_size == 0:
                save_path.unlink(missing_ok=True)
            self._update(task_id, status="error", speed=0.0, message=f"下载出错：{err}")


# ---------------------------------------------------------------------------
# Streaming search helper
# ---------------------------------------------------------------------------
def _safe_client_search(client, keyword: str, url: Any, bucket: list, progress: _NullProgress, overrides: dict):
    try:
        client._search(
            keyword=keyword,
            search_url=url,
            request_overrides=copy.deepcopy(overrides),
            song_infos=bucket,
            progress=progress,
        )
    except Exception:
        pass


def _is_valid_track(song_info: Any) -> bool:
    if not isinstance(song_info, SongInfo):
        return False
    if song_info.episodes:
        return True
    try:
        return bool(song_info.with_valid_download_url)
    except Exception:
        url = getattr(song_info, "download_url", None)
        return bool((isinstance(url, str) and url.startswith("http")) or getattr(song_info, "downloaded_contents", None))


def _stream_search_events(
    keyword: str,
    sources: list[str],
    settings: SettingsStore,
    pool: ClientPool,
    registry: TrackRegistry,
):
    cfg = settings.get()
    per_source_timeout = int(cfg.get("search_timeout", 30))
    overrides = settings.request_overrides()

    out: queue.Queue[str | None] = queue.Queue()
    seen: set[tuple[str, str]] = set()
    lock = threading.Lock()
    active = {"n": len(sources)}
    stop_event = threading.Event()

    def emit(event: str, payload: dict[str, Any]) -> None:
        out.put(f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n")

    def drain_buckets(buckets: list[list], cursors: list[int], source: str) -> int:
        emitted = 0
        for idx, bucket in enumerate(buckets):
            while cursors[idx] < len(bucket):
                song_info = bucket[cursors[idx]]
                cursors[idx] += 1
                if not _is_valid_track(song_info):
                    continue
                ident = _clean_text(getattr(song_info, "identifier", None)) or f"{_clean_text(song_info.song_name)}-{_clean_text(song_info.singers)}-{cursors[idx]}"
                dedup_key = (source, ident)
                with lock:
                    if dedup_key in seen:
                        continue
                    seen.add(dedup_key)
                try:
                    token = registry.add(song_info, source)
                    entry = registry.get(token)
                    ep_tokens = entry["episode_tokens"] if entry else []
                    emit("result", _serialize_track(song_info, token, ep_tokens))
                    emitted += 1
                except Exception:
                    continue
        return emitted

    def run_source(source: str) -> None:
        try:
            client = pool.get_client(source)
            progress = _NullProgress()
            search_urls = client._constructsearchurls(
                keyword=keyword,
                rule={},
                request_overrides=copy.deepcopy(overrides),
            )
            if not search_urls:
                emit("source_done", {"source": source, "count": 0, "timed_out": False})
                return

            buckets: list[list] = [[] for _ in search_urls]
            threads: list[threading.Thread] = []
            for idx, url in enumerate(search_urls):
                t = threading.Thread(
                    target=_safe_client_search,
                    args=(client, keyword, url, buckets[idx], progress, overrides),
                    daemon=True,
                )
                t.start()
                threads.append(t)

            deadline = time.time() + per_source_timeout
            cursors = [0] * len(buckets)
            count = 0
            while not stop_event.is_set():
                count += drain_buckets(buckets, cursors, source)
                alive = any(t.is_alive() for t in threads)
                if not alive or time.time() > deadline:
                    break
                time.sleep(0.12)
            count += drain_buckets(buckets, cursors, source)
            timed_out = any(t.is_alive() for t in threads) and not stop_event.is_set()
            emit("source_done", {"source": source, "count": count, "timed_out": timed_out})
        except Exception as err:
            emit("source_error", {"source": source, "message": str(err)})
        finally:
            with lock:
                active["n"] -= 1
                if active["n"] <= 0:
                    out.put(None)

    if not sources:
        yield 'event: done\ndata: {"count": 0}\n\n'
        return

    for src in sources:
        meta = SOURCE_META_BY_ID.get(src, {})
        emit("source_start", {"source": src, "label": meta.get("label", src), "short": meta.get("short", src)})
        threading.Thread(target=run_source, args=(src,), daemon=True).start()

    total = 0
    try:
        while True:
            msg = out.get()
            if msg is None:
                break
            if msg.startswith("event: result"):
                total += 1
            yield msg
        yield f'event: done\ndata: {{"count": {total}}}\n\n'
    finally:
        stop_event.set()


# ---------------------------------------------------------------------------
# OS integration helpers (macOS Finder & folder picker)
# ---------------------------------------------------------------------------
def _pick_folder_via_os(initial_dir: str, folder_picker_cb: Callable[[str], str | None] | None) -> str | None:
    if folder_picker_cb is not None:
        picked = folder_picker_cb(initial_dir)
        if picked:
            return picked
    if sys.platform == "darwin":
        safe_init = initial_dir.replace('"', '\\"')
        script = (
            f'try\n'
            f'  set defaultFolder to POSIX file "{safe_init}"\n'
            f'  set chosen to choose folder with prompt "选择音乐下载保存目录" default location defaultFolder\n'
            f'  return POSIX path of chosen\n'
            f'on error\n'
            f'  set chosen to choose folder with prompt "选择音乐下载保存目录"\n'
            f'  return POSIX path of chosen\n'
            f'end try'
        )
        proc = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip().rstrip("/") or "/"
    return None


def _open_in_file_manager(path: Path, reveal: bool = False) -> bool:
    if not path.exists():
        return False
    if sys.platform == "darwin":
        cmd = ["open", "-R", str(path)] if reveal else ["open", str(path)]
        subprocess.Popen(cmd)
        return True
    if sys.platform.startswith("linux"):
        target = path.parent if reveal else path
        subprocess.Popen(["xdg-open", str(target)])
        return True
    if os.name == "nt":
        if reveal:
            subprocess.Popen(["explorer", "/select,", str(path)])
        else:
            os.startfile(str(path))  # type: ignore[attr-defined]
        return True
    return False


def _is_within_dir(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except Exception:
        return False


def _format_bytes(num_bytes: int) -> str:
    if num_bytes <= 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB"]
    val = float(num_bytes)
    for unit in units:
        if val < 1024 or unit == units[-1]:
            return f"{val:.1f} {unit}" if unit != "B" else f"{int(val)} B"
        val /= 1024.0
    return f"{num_bytes} B"


# ---------------------------------------------------------------------------
# Flask application factory
# ---------------------------------------------------------------------------
def create_app(folder_picker_cb: Callable[[str], str | None] | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    settings = SettingsStore()
    pool = ClientPool(settings)
    registry = TrackRegistry(pool)
    downloads = DownloadManager(settings, pool, registry)

    @app.route("/")
    def index():
        return send_from_directory(str(STATIC_DIR), "index.html")

    @app.route("/static/<path:filename>")
    def static_files(filename: str):
        return send_from_directory(str(STATIC_DIR), filename)

    @app.route("/api/bootstrap")
    def api_bootstrap():
        cfg = settings.get()
        Path(cfg["download_dir"]).mkdir(parents=True, exist_ok=True)
        return jsonify(
            {
                "groups": SOURCE_GROUPS,
                "sources": get_registered_sources(),
                "settings": cfg,
                "downloads": downloads.list_all(),
            }
        )

    @app.route("/api/settings", methods=["GET", "POST"])
    def api_settings():
        if request.method == "GET":
            return jsonify(settings.get())
        patch = request.get_json(force=True, silent=True) or {}
        updated = settings.update(patch)
        Path(updated["download_dir"]).mkdir(parents=True, exist_ok=True)
        return jsonify(updated)

    @app.route("/api/search")
    def api_search():
        keyword = (request.args.get("q") or "").strip()
        if not keyword:
            return jsonify({"error": "请输入搜索关键词"}), 400
        raw_sources = (request.args.get("sources") or "").strip()
        selected = [s for s in raw_sources.split(",") if s in SOURCE_META_BY_ID]
        if not selected:
            selected = settings.get().get("selected_sources", list(DEFAULT_ENABLED_SOURCES))

        @stream_with_context
        def generate():
            yield "retry: 10000\n\n"
            yield from _stream_search_events(keyword, selected, settings, pool, registry)

        return Response(
            generate(),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @app.route("/api/episodes/<token>")
    def api_episodes(token: str):
        entry = registry.get(token)
        if not entry:
            return jsonify({"error": "专辑缓存已过期，请重新搜索"}), 404
        items = []
        for ep_token in entry.get("episode_tokens", []):
            ep_entry = registry.get(ep_token)
            if ep_entry:
                items.append(_serialize_track(ep_entry["song_info"], ep_token, []))
        return jsonify({"episodes": items})

    @app.route("/api/playlist", methods=["POST"])
    def api_playlist():
        data = request.get_json(force=True, silent=True) or {}
        url = (data.get("url") or "").strip()
        preferred_source = (data.get("source") or "auto").strip()
        if not url or not url.startswith(("http://", "https://")):
            return jsonify({"error": "请输入完整的歌单链接（以 http:// 或 https:// 开头）"}), 400

        candidates: list[str] = []
        if preferred_source != "auto" and preferred_source in PLAYLIST_CAPABLE_SOURCES:
            candidates.append(preferred_source)
        else:
            lower_url = url.lower()
            for hint, src_id in PLAYLIST_URL_HINTS:
                if hint in lower_url and src_id in PLAYLIST_CAPABLE_SOURCES and src_id not in candidates:
                    candidates.append(src_id)
            for src_id in ["NeteaseMusicClient", "QQMusicClient", "KuwoMusicClient", "MiguMusicClient", "KugouMusicClient"]:
                if src_id not in candidates:
                    candidates.append(src_id)

        overrides = settings.request_overrides()
        last_error = ""
        for src in candidates:
            try:
                client = pool.get_client(src)
                songs = client.parseplaylist(url, request_overrides=copy.deepcopy(overrides))
                valid_songs = [s for s in (songs or []) if _is_valid_track(s)]
                if valid_songs:
                    serialized = []
                    for song in valid_songs:
                        tok = registry.add(song, song.source or src)
                        ent = registry.get(tok)
                        serialized.append(_serialize_track(song, tok, ent["episode_tokens"] if ent else []))
                    return jsonify(
                        {
                            "source_id": src,
                            "source_label": SOURCE_META_BY_ID.get(src, {}).get("label", src),
                            "tracks": serialized,
                        }
                    )
            except Exception as err:
                last_error = str(err)
                continue

        return jsonify({"error": f"未能解析该歌单链接，请确认链接公开有效或指定对应平台。{f'（{last_error}）' if last_error else ''}"}), 400

    @app.route("/api/stream/<token>")
    def api_stream(token: str):
        entry = registry.get(token)
        if not entry:
            return "expired", 404
        song: SongInfo = entry["song_info"]
        ext = (_clean_text(song.ext) or "mp3").lower().lstrip(".")
        mime = EXT_TO_MIME.get(ext, "audio/mpeg")

        # Handle in-memory pre-downloaded bytes
        raw_bytes = getattr(song, "downloaded_contents", None)
        if isinstance(raw_bytes, (bytes, bytearray)) and raw_bytes:
            return Response(bytes(raw_bytes), status=200, headers={"Content-Type": mime, "Accept-Ranges": "bytes"})

        url = getattr(song, "download_url", None)
        if not isinstance(url, str) or not url.startswith("http"):
            return "no audio url", 404

        upstream_headers = dict(entry["headers"])
        range_header = request.headers.get("Range")
        if range_header:
            upstream_headers["Range"] = range_header
        overrides = settings.request_overrides()

        try:
            up = requests.get(
                url,
                headers=upstream_headers,
                cookies=entry["cookies"],
                stream=True,
                timeout=(10, 30),
                verify=False,
                **overrides,
            )
        except Exception as err:
            return f"upstream error: {err}", 502

        resp_headers = {
            "Content-Type": mime,
            "Accept-Ranges": "bytes",
            "Cache-Control": "no-cache",
        }
        for header in ("Content-Length", "Content-Range"):
            if header in up.headers:
                resp_headers[header] = up.headers[header]

        def generate():
            try:
                for chunk in up.iter_content(chunk_size=64 * 1024):
                    if chunk:
                        yield chunk
            finally:
                up.close()

        return Response(stream_with_context(generate()), status=up.status_code, headers=resp_headers)

    @app.route("/api/cover/<token>")
    def api_cover(token: str):
        entry = registry.get(token)
        if not entry:
            return "", 404
        url = _clean_text(getattr(entry["song_info"], "cover_url", None))
        if not url.startswith("http"):
            return "", 404
        overrides = settings.request_overrides()
        try:
            up = requests.get(
                url,
                headers={"User-Agent": entry["headers"].get("User-Agent", "Mozilla/5.0")},
                timeout=(8, 15),
                verify=False,
                **overrides,
            )
            return Response(
                up.content,
                status=up.status_code,
                headers={
                    "Content-Type": up.headers.get("Content-Type", "image/jpeg"),
                    "Cache-Control": "public, max-age=86400",
                },
            )
        except Exception:
            return "", 502

    @app.route("/api/lyric/<token>")
    def api_lyric(token: str):
        entry = registry.get(token)
        if not entry:
            return jsonify({"lyric": ""})
        return jsonify({"lyric": _clean_text(getattr(entry["song_info"], "lyric", ""))})

    @app.route("/api/download", methods=["POST"])
    def api_download():
        data = request.get_json(force=True, silent=True) or {}
        token = data.get("token")
        if not token:
            return jsonify({"error": "缺少曲目标识"}), 400
        try:
            task = downloads.enqueue(token)
            return jsonify({"task": task})
        except KeyError as err:
            return jsonify({"error": str(err)}), 404

    @app.route("/api/download/batch", methods=["POST"])
    def api_download_batch():
        data = request.get_json(force=True, silent=True) or {}
        tokens = data.get("tokens") or []
        if not isinstance(tokens, list) or not tokens:
            return jsonify({"error": "请先勾选需要下载的歌曲"}), 400
        tasks = []
        skipped = 0
        for tok in tokens:
            try:
                tasks.append(downloads.enqueue(tok))
            except KeyError:
                skipped += 1
        return jsonify({"tasks": tasks, "skipped": skipped})

    @app.route("/api/downloads", methods=["GET"])
    def api_downloads():
        return jsonify({"tasks": downloads.list_all()})

    @app.route("/api/downloads/<task_id>/retry", methods=["POST"])
    def api_download_retry(task_id: str):
        try:
            return jsonify({"task": downloads.retry(task_id)})
        except KeyError as err:
            return jsonify({"error": str(err)}), 404

    @app.route("/api/downloads/<task_id>", methods=["DELETE"])
    def api_download_remove(task_id: str):
        downloads.remove(task_id)
        return jsonify({"ok": True})

    @app.route("/api/downloads/clear", methods=["POST"])
    def api_downloads_clear():
        removed = downloads.clear_finished()
        return jsonify({"removed": removed})

    @app.route("/api/library")
    def api_library():
        root = Path(settings.get()["download_dir"])
        root.mkdir(parents=True, exist_ok=True)
        items = []
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in AUDIO_EXTS:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            rel = str(path.relative_to(root))
            lrc_path = path.with_suffix(".lrc")
            ext = path.suffix.lower().lstrip(".")
            items.append(
                {
                    "name": path.stem,
                    "file_name": path.name,
                    "rel_path": rel,
                    "abs_path": str(path),
                    "ext": ext,
                    "lossless": ext in LOSSLESS_EXTS,
                    "size_bytes": stat.st_size,
                    "size_text": _format_bytes(stat.st_size),
                    "mtime": stat.st_mtime,
                    "has_lyric": lrc_path.exists(),
                }
            )
        items.sort(key=lambda x: x["mtime"], reverse=True)
        return jsonify({"download_dir": str(root), "items": items})

    @app.route("/api/library/audio")
    def api_library_audio():
        rel = request.args.get("rel") or ""
        root = Path(settings.get()["download_dir"]).resolve()
        target = (root / rel).resolve()
        if not target.is_file() or not _is_within_dir(target, root):
            return "not found", 404
        mime = EXT_TO_MIME.get(target.suffix.lower().lstrip(".")) or mimetypes.guess_type(str(target))[0] or "audio/mpeg"
        return send_file(str(target), mimetype=mime, conditional=True)

    @app.route("/api/library/lyric")
    def api_library_lyric():
        rel = request.args.get("rel") or ""
        root = Path(settings.get()["download_dir"]).resolve()
        target = (root / rel).resolve()
        if not target.is_file() or not _is_within_dir(target, root):
            return jsonify({"lyric": ""})
        lrc_path = target.with_suffix(".lrc")
        if lrc_path.exists():
            try:
                return jsonify({"lyric": lrc_path.read_text(encoding="utf-8", errors="ignore")})
            except Exception:
                pass
        return jsonify({"lyric": ""})

    @app.route("/api/library/file", methods=["DELETE"])
    def api_library_delete():
        data = request.get_json(force=True, silent=True) or {}
        rel = data.get("rel") or ""
        root = Path(settings.get()["download_dir"]).resolve()
        target = (root / rel).resolve()
        if not target.is_file() or not _is_within_dir(target, root):
            return jsonify({"error": "文件不存在"}), 404
        target.unlink(missing_ok=True)
        lrc = target.with_suffix(".lrc")
        if lrc.exists() and _is_within_dir(lrc, root):
            lrc.unlink(missing_ok=True)
        return jsonify({"ok": True})

    @app.route("/api/system/pick-folder", methods=["POST"])
    def api_pick_folder():
        current = settings.get()["download_dir"]
        chosen = _pick_folder_via_os(current, folder_picker_cb)
        if not chosen:
            return jsonify({"cancelled": True, "download_dir": current})
        updated = settings.update({"download_dir": chosen})
        Path(updated["download_dir"]).mkdir(parents=True, exist_ok=True)
        return jsonify({"cancelled": False, "download_dir": updated["download_dir"]})

    @app.route("/api/system/open-folder", methods=["POST"])
    def api_open_folder():
        root = Path(settings.get()["download_dir"])
        root.mkdir(parents=True, exist_ok=True)
        ok = _open_in_file_manager(root, reveal=False)
        return jsonify({"ok": ok, "path": str(root)})

    @app.route("/api/system/reveal-file", methods=["POST"])
    def api_reveal_file():
        data = request.get_json(force=True, silent=True) or {}
        root = Path(settings.get()["download_dir"]).resolve()
        rel = data.get("rel")
        abs_path = data.get("path")
        target: Path | None = None
        if rel:
            cand = (root / rel).resolve()
            if _is_within_dir(cand, root) and cand.exists():
                target = cand
        elif abs_path:
            cand = Path(abs_path).resolve()
            if (downloads.find_path(abs_path) or _is_within_dir(cand, root)) and cand.exists():
                target = cand
        if not target:
            return jsonify({"error": "文件不存在或已被移动"}), 404
        ok = _open_in_file_manager(target, reveal=True)
        return jsonify({"ok": ok})

    return app
