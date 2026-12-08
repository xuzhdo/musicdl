"""Catalog of musicdl sources with display metadata, grouping, and defaults."""

from __future__ import annotations

from musicdl.modules import MusicClientBuilder

SOURCE_GROUPS = [
    {"id": "cn", "label": "华语主流"},
    {"id": "aggregator", "label": "聚合音源"},
    {"id": "global", "label": "国际平台"},
    {"id": "radio", "label": "有声电台"},
    {"id": "thirdparty", "label": "第三方站点"},
]

PLAYLIST_CAPABLE_SOURCES = {
    "NeteaseMusicClient",
    "QQMusicClient",
    "KuwoMusicClient",
    "MiguMusicClient",
    "KugouMusicClient",
    "QianqianMusicClient",
    "BodianMusicClient",
    "SodaMusicClient",
    "FiveSingMusicClient",
    "StreetVoiceMusicClient",
    "MOOVMusicClient",
    "JooxMusicClient",
    "SpotifyMusicClient",
    "AppleMusicClient",
    "SoundCloudMusicClient",
    "DeezerMusicClient",
    "QobuzMusicClient",
    "TIDALMusicClient",
    "JamendoMusicClient",
    "AudiusMusicClient",
    "FMAMusicClient",
    "CCMixterMusicClient",
    "JioSaavnMusicClient",
    "SunoMusicClient",
}

DEFAULT_ENABLED_SOURCES = [
    "MiguMusicClient",
    "NeteaseMusicClient",
    "KuwoMusicClient",
    "QQMusicClient",
]

SOURCE_CATALOG: list[dict] = [
    # 华语主流
    {"id": "MiguMusicClient", "label": "咪咕音乐", "short": "咪咕", "group": "cn"},
    {"id": "NeteaseMusicClient", "label": "网易云音乐", "short": "网易云", "group": "cn"},
    {"id": "KuwoMusicClient", "label": "酷我音乐", "short": "酷我", "group": "cn"},
    {"id": "QQMusicClient", "label": "QQ 音乐", "short": "QQ", "group": "cn"},
    {"id": "KugouMusicClient", "label": "酷狗音乐", "short": "酷狗", "group": "cn"},
    {"id": "QianqianMusicClient", "label": "千千音乐", "short": "千千", "group": "cn"},
    {"id": "BodianMusicClient", "label": "波点音乐", "short": "波点", "group": "cn"},
    {"id": "SodaMusicClient", "label": "汽水音乐", "short": "汽水", "group": "cn"},
    {"id": "BilibiliMusicClient", "label": "Bilibili", "short": "B站", "group": "cn"},
    {"id": "FiveSingMusicClient", "label": "5sing 原创", "short": "5sing", "group": "cn"},
    {"id": "StreetVoiceMusicClient", "label": "街声 StreetVoice", "short": "街声", "group": "cn"},
    {"id": "MOOVMusicClient", "label": "MOOV", "short": "MOOV", "group": "cn"},
    # 聚合音源
    {"id": "GDStudioMusicClient", "label": "GDStudio 聚合", "short": "GDStudio", "group": "aggregator"},
    {"id": "TuneHubMusicClient", "label": "TuneHub 聚合", "short": "TuneHub", "group": "aggregator"},
    {"id": "MyFreeMP3MusicClient", "label": "MyFreeMP3", "short": "MyFreeMP3", "group": "aggregator"},
    {"id": "MP3JuiceMusicClient", "label": "MP3Juice", "short": "MP3Juice", "group": "aggregator"},
    {"id": "JBSouMusicClient", "label": "JBSou 聚合", "short": "JBSou", "group": "aggregator"},
    {"id": "XiaoBaiMusicClient", "label": "小白聚合", "short": "小白", "group": "aggregator"},
    # 国际平台
    {"id": "YouTubeMusicClient", "label": "YouTube Music", "short": "YouTube", "group": "global"},
    {"id": "SpotifyMusicClient", "label": "Spotify", "short": "Spotify", "group": "global"},
    {"id": "AppleMusicClient", "label": "Apple Music", "short": "Apple", "group": "global"},
    {"id": "SoundCloudMusicClient", "label": "SoundCloud", "short": "SoundCloud", "group": "global"},
    {"id": "DeezerMusicClient", "label": "Deezer", "short": "Deezer", "group": "global"},
    {"id": "TIDALMusicClient", "label": "TIDAL", "short": "TIDAL", "group": "global"},
    {"id": "QobuzMusicClient", "label": "Qobuz", "short": "Qobuz", "group": "global"},
    {"id": "JooxMusicClient", "label": "JOOX", "short": "JOOX", "group": "global"},
    {"id": "JioSaavnMusicClient", "label": "JioSaavn", "short": "JioSaavn", "group": "global"},
    {"id": "JamendoMusicClient", "label": "Jamendo", "short": "Jamendo", "group": "global"},
    {"id": "AudiusMusicClient", "label": "Audius", "short": "Audius", "group": "global"},
    {"id": "FMAMusicClient", "label": "Free Music Archive", "short": "FMA", "group": "global"},
    {"id": "SunoMusicClient", "label": "Suno AI", "short": "Suno", "group": "global"},
    {"id": "CCMixterMusicClient", "label": "ccMixter", "short": "ccMixter", "group": "global"},
    {"id": "OpenGameArtMusicClient", "label": "OpenGameArt", "short": "OpenGameArt", "group": "global"},
    {"id": "WikimediaCommonsMusicClient", "label": "Wikimedia Commons", "short": "Wikimedia", "group": "global"},
    # 有声电台
    {"id": "XimalayaMusicClient", "label": "喜马拉雅", "short": "喜马拉雅", "group": "radio"},
    {"id": "LizhiMusicClient", "label": "荔枝 FM", "short": "荔枝", "group": "radio"},
    {"id": "QingtingMusicClient", "label": "蜻蜓 FM", "short": "蜻蜓", "group": "radio"},
    {"id": "LRTSMusicClient", "label": "懒人听书", "short": "懒人听书", "group": "radio"},
    {"id": "ITunesMusicClient", "label": "Apple Podcasts", "short": "播客", "group": "radio"},
    # 第三方站点
    {"id": "GequbaoMusicClient", "label": "歌曲宝", "short": "歌曲宝", "group": "thirdparty"},
    {"id": "FangpiMusicClient", "label": "放屁网", "short": "放屁网", "group": "thirdparty"},
    {"id": "GequhaiMusicClient", "label": "歌曲海", "short": "歌曲海", "group": "thirdparty"},
    {"id": "MituMusicClient", "label": "米兔音乐", "short": "米兔", "group": "thirdparty"},
    {"id": "BuguyyMusicClient", "label": "布谷音乐", "short": "布谷", "group": "thirdparty"},
    {"id": "YinyuedaoMusicClient", "label": "音乐岛", "short": "音乐岛", "group": "thirdparty"},
    {"id": "YinyuekuMusicClient", "label": "音乐库", "short": "音乐库", "group": "thirdparty"},
    {"id": "FiveSongMusicClient", "label": "FiveSong", "short": "FiveSong", "group": "thirdparty"},
    {"id": "HTQYYMusicClient", "label": "好听轻音乐", "short": "轻音乐", "group": "thirdparty"},
    {"id": "XiagebaMusicClient", "label": "下歌吧", "short": "下歌吧", "group": "thirdparty"},
    {"id": "KKWSMusicClient", "label": "KKWS", "short": "KKWS", "group": "thirdparty"},
    {"id": "HeishanMusicClient", "label": "黑山音乐", "short": "黑山", "group": "thirdparty"},
    {"id": "GequkeMusicClient", "label": "歌曲客", "short": "歌曲客", "group": "thirdparty"},
    {"id": "TwoT58MusicClient", "label": "2T58", "short": "2T58", "group": "thirdparty"},
    {"id": "MGMP3MusicClient", "label": "MGMP3", "short": "MGMP3", "group": "thirdparty"},
    {"id": "LeedodoMusicClient", "label": "Leedodo", "short": "Leedodo", "group": "thirdparty"},
    {"id": "SgogoMusicClient", "label": "Sgogo", "short": "Sgogo", "group": "thirdparty"},
    {"id": "XMFWAVMusicClient", "label": "XMFWAV", "short": "XMFWAV", "group": "thirdparty"},
]


def get_registered_sources() -> list[dict]:
    """Return catalog entries filtered to currently registered musicdl modules."""
    registered = set(MusicClientBuilder.REGISTERED_MODULES.keys())
    known_ids = set()
    items = []
    for item in SOURCE_CATALOG:
        sid = item["id"]
        if sid in registered:
            known_ids.add(sid)
            items.append(
                {
                    **item,
                    "default": sid in DEFAULT_ENABLED_SOURCES,
                    "supports_playlist": sid in PLAYLIST_CAPABLE_SOURCES,
                }
            )
    # Include any newly added upstream modules automatically
    for sid in sorted(registered - known_ids):
        short = sid.removesuffix("MusicClient")
        items.append(
            {
                "id": sid,
                "label": short,
                "short": short,
                "group": "thirdparty",
                "default": False,
                "supports_playlist": sid in PLAYLIST_CAPABLE_SOURCES,
            }
        )
    return items


SOURCE_META_BY_ID: dict[str, dict] = {item["id"]: item for item in get_registered_sources()}
