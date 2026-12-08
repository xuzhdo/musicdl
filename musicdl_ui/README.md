# MusicDL Studio (Desktop & Web UI)

图形化桌面音乐搜索与下载界面，无需使用终端命令行即可直接打开操作。

## 主要功能

- **多平台实时流式搜索**：支持 `musicdl` 全部 57 个音源（华语主流、聚合音源、国际平台、有声电台、第三方站点），搜索结果逐条实时展示，单源超时自动跳过不卡顿。
- **歌单链接一键解析**：粘贴网易云、QQ 音乐、酷我、咪咕、酷狗、Spotify、Apple Music 等公开歌单链接即可批量提取并下载。
- **单曲与批量下载**：调用 `musicdl` 原生下载引擎（支持 HTTP / HLS 及多平台音频流），实时显示进度与速度，自动嵌入封面与歌曲元数据并保存 `.lrc` 歌词。
- **内置试听与同步歌词**：支持搜索结果与本地曲库在线试听、进度拖动及同步滚动歌词面板。
- **可视化下载设置**：直接选择保存目录、在访达中定位文件、调整每源搜索数量、超时时间与网络代理。

## 快速启动（macOS 免终端双击打开）

1. 安装依赖（首次使用）：
   ```bash
   uv venv --python 3.12 .venv
   uv pip install --python .venv/bin/python -e . -r requirements-ui.txt
   ```
2. 生成桌面应用 `MusicDL.app`：
   ```bash
   bash scripts/build_mac_app.sh
   ```
3. 之后直接在访达中**双击 `MusicDL.app`** 即可启动原生桌面窗口，无需再打开终端（也可以将其拖入“应用程序”文件夹或程序坞）。

## 其他启动方式

- 启动原生桌面窗口：`musicdl-ui` 或 `python -m musicdl_ui.app`
- 在浏览器中打开：`musicdl-ui --browser`
