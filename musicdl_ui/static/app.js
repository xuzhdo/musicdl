(() => {
  'use strict';

  const state = {
    view: 'search',
    groups: [],
    sources: [],
    sourceById: {},
    settings: {},
    selectedSources: new Set(),
    activeSourceGroup: 'cn',

    // Search state
    searchResults: [],
    searchSelectedTokens: new Set(),
    searchEventSource: null,
    searchRunning: false,
    searchActiveSources: new Map(),
    filterLossless: false,
    filterSource: 'all',

    // Playlist state
    playlistResults: [],
    playlistSelectedTokens: new Set(),

    // Downloads state
    downloads: [],
    downloadByToken: new Map(),
    downloadPollTimer: null,

    // Library state
    libraryItems: [],
    libraryFilter: '',

    // Player state
    playQueue: [],
    playIndex: -1,
    currentTrackKey: null,
    parsedLyrics: [],
    lyricDrawerOpen: false,
  };

  const $ = (id) => document.getElementById(id);

  const audio = $('audioPlayer');

  // -------------------------------------------------------------------------
  // Utilities
  // -------------------------------------------------------------------------
  function esc(str) {
    return String(str ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function formatBytes(bytes) {
    const n = Number(bytes) || 0;
    if (n <= 0) return '0 B';
    const units = ['B', 'KB', 'MB', 'GB'];
    let v = n;
    for (const u of units) {
      if (v < 1024 || u === 'GB') {
        return u === 'B' ? `${Math.round(v)} B` : `${v.toFixed(1)} ${u}`;
      }
      v /= 1024;
    }
    return `${n} B`;
  }

  function formatTime(sec) {
    const s = Math.max(0, Math.floor(Number(sec) || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
  }

  function formatDate(ts) {
    if (!ts) return '';
    const d = new Date(ts * 1000);
    const y = d.getFullYear();
    const mo = String(d.getMonth() + 1).padStart(2, '0');
    const da = String(d.getDate()).padStart(2, '0');
    const h = String(d.getHours()).padStart(2, '0');
    const mi = String(d.getMinutes()).padStart(2, '0');
    return `${y}-${mo}-${da} ${h}:${mi}`;
  }

  function shortenPath(p) {
    if (!p) return '';
    return p.replace(/^\/Users\/[^/]+/, '~');
  }

  function toast(message, isError = false) {
    const region = $('toastRegion');
    const el = document.createElement('div');
    el.className = `toast${isError ? ' is-error' : ''}`;
    el.textContent = message;
    region.appendChild(el);
    setTimeout(() => {
      el.remove();
    }, 3200);
  }

  async function apiJson(url, options = {}) {
    const resp = await fetch(url, {
      headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
      ...options,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.error || `请求失败 (${resp.status})`);
    }
    return data;
  }

  // -------------------------------------------------------------------------
  // Navigation
  // -------------------------------------------------------------------------
  function switchView(viewName) {
    state.view = viewName;
    document.querySelectorAll('.nav-item').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.view === viewName);
    });
    document.querySelectorAll('.view').forEach((sec) => {
      sec.classList.toggle('active', sec.id === `view-${viewName}`);
    });
    if (viewName === 'library') {
      loadLibrary();
    } else if (viewName === 'downloads') {
      pollDownloads();
    }
  }

  // -------------------------------------------------------------------------
  // Bootstrap & Settings
  // -------------------------------------------------------------------------
  async function bootstrap() {
    try {
      const data = await apiJson('/api/bootstrap');
      state.groups = data.groups || [];
      state.sources = data.sources || [];
      state.sourceById = Object.fromEntries(state.sources.map((s) => [s.id, s]));
      state.settings = data.settings || {};
      state.selectedSources = new Set(state.settings.selected_sources || []);
      if (state.selectedSources.size === 0) {
        state.sources.filter((s) => s.default).forEach((s) => state.selectedSources.add(s.id));
      }

      renderSourcePanel();
      updateSourceSummary();
      populatePlaylistSourceSelect();
      applySettingsToUI();
      updateDownloadsState(data.downloads || []);
      loadLibrary();
      startDownloadPolling();
    } catch (err) {
      toast(`初始化失败：${err.message}`, true);
    }
  }

  function applySettingsToUI() {
    const cfg = state.settings;
    $('sidebarDirLabel').textContent = shortenPath(cfg.download_dir || '~/Music/MusicDL');
    $('settingDownloadDir').value = cfg.download_dir || '';
    $('settingSearchSize').value = String(cfg.search_size_per_source || 6);
    $('settingSearchTimeout').value = String(cfg.search_timeout || 30);
    $('settingWriteTags').checked = Boolean(cfg.write_tags_and_lyrics);
    $('settingOrganizeBySource').checked = Boolean(cfg.organize_by_source);
    $('settingProxy').value = cfg.proxy || '';
  }

  async function saveSettings(patch, showToast = false) {
    try {
      const updated = await apiJson('/api/settings', {
        method: 'POST',
        body: JSON.stringify(patch),
      });
      state.settings = updated;
      applySettingsToUI();
      if (showToast) toast('设置已保存');
    } catch (err) {
      toast(`保存设置失败：${err.message}`, true);
    }
  }

  // -------------------------------------------------------------------------
  // Source Picker
  // -------------------------------------------------------------------------
  function renderSourcePanel() {
    const tabsEl = $('sourceGroupTabs');
    tabsEl.innerHTML = state.groups
      .map((g) => {
        const count = state.sources.filter((s) => s.group === g.id && state.selectedSources.has(s.id)).length;
        const label = count > 0 ? `${g.label} (${count})` : g.label;
        const active = g.id === state.activeSourceGroup ? ' active' : '';
        return `<button type="button" class="group-tab${active}" data-group="${esc(g.id)}" role="tab">${esc(label)}</button>`;
      })
      .join('');

    const gridEl = $('sourceGrid');
    const groupSources = state.sources.filter((s) => s.group === state.activeSourceGroup);
    gridEl.innerHTML = groupSources
      .map((s) => {
        const checked = state.selectedSources.has(s.id) ? ' checked' : '';
        return `
          <label class="source-check">
            <input type="checkbox" value="${esc(s.id)}"${checked} />
            <span title="${esc(s.label)}">${esc(s.label)}</span>
          </label>
        `;
      })
      .join('');
  }

  function updateSourceSummary() {
    const ids = [...state.selectedSources];
    const el = $('activeSourcesSummary');
    if (ids.length === 0) {
      el.textContent = '未选择音源（请至少勾选 1 个平台）';
      return;
    }
    const labels = ids.map((id) => (state.sourceById[id] ? state.sourceById[id].label : id));
    if (labels.length <= 5) {
      el.textContent = labels.join('、');
    } else {
      el.textContent = `${labels.slice(0, 4).join('、')} 等 ${labels.length} 个平台`;
    }
  }

  function persistSelectedSources() {
    updateSourceSummary();
    renderSourcePanel();
    if (state.selectedSources.size > 0) {
      saveSettings({ selected_sources: [...state.selectedSources] }, false);
    }
  }

  function populatePlaylistSourceSelect() {
    const sel = $('playlistSourceSelect');
    const playlistSources = state.sources.filter((s) => s.supports_playlist);
    sel.innerHTML =
      '<option value="auto">自动识别平台</option>' +
      playlistSources.map((s) => `<option value="${esc(s.id)}">${esc(s.label)}</option>`).join('');
  }

  // -------------------------------------------------------------------------
  // Streaming Search
  // -------------------------------------------------------------------------
  function stopSearch() {
    if (state.searchEventSource) {
      state.searchEventSource.close();
      state.searchEventSource = null;
    }
    if (state.searchRunning) {
      state.searchRunning = false;
      $('stopSearchBtn').classList.add('hidden');
      $('searchSubmitBtn').disabled = false;
      updateSearchStatus();
    }
  }

  function startSearch(keyword) {
    const q = (keyword || '').trim();
    if (!q) {
      toast('请输入歌曲名或歌手名', true);
      return;
    }
    const sources = [...state.selectedSources];
    if (sources.length === 0) {
      toast('请先选择至少一个音乐源', true);
      $('sourcePanel').classList.remove('hidden');
      $('toggleSourcePanelBtn').setAttribute('aria-expanded', 'true');
      return;
    }

    stopSearch();
    state.searchResults = [];
    state.searchSelectedTokens.clear();
    state.searchActiveSources.clear();
    state.filterLossless = false;
    state.filterSource = 'all';
    $('filterLosslessOnly').checked = false;
    $('filterSourceSelect').innerHTML = '<option value="all">全部音源</option>';
    $('selectAllSearch').checked = false;

    state.searchRunning = true;
    $('stopSearchBtn').classList.remove('hidden');
    $('searchSubmitBtn').disabled = true;
    $('searchEmptyState').classList.add('hidden');
    $('searchToolbar').classList.remove('hidden');
    $('searchTrackList').classList.remove('hidden');
    $('searchRows').innerHTML = '';
    updateSearchBatchBar();
    updateSearchStatus('正在连接所选音乐源...');

    const params = new URLSearchParams({ q, sources: sources.join(',') });
    const es = new EventSource(`/api/search?${params.toString()}`);
    state.searchEventSource = es;

    es.addEventListener('source_start', (ev) => {
      const info = JSON.parse(ev.data);
      state.searchActiveSources.set(info.source, { label: info.short || info.label, status: 'loading', count: 0 });
      updateSearchStatus();
    });

    es.addEventListener('result', (ev) => {
      const track = JSON.parse(ev.data);
      state.searchResults.push(track);
      const srcRec = state.searchActiveSources.get(track.source_id);
      if (srcRec) srcRec.count += 1;
      refreshSearchSourceFilter();
      if (matchesSearchFilter(track)) {
        $('searchRows').insertAdjacentHTML('beforeend', renderTrackRow(track, 'search'));
      }
      updateSearchStatus();
    });

    es.addEventListener('source_done', (ev) => {
      const info = JSON.parse(ev.data);
      const srcRec = state.searchActiveSources.get(info.source);
      if (srcRec) {
        srcRec.status = info.timed_out ? 'timeout' : 'done';
        srcRec.count = info.count;
      }
      updateSearchStatus();
    });

    es.addEventListener('source_error', (ev) => {
      const info = JSON.parse(ev.data);
      const srcRec = state.searchActiveSources.get(info.source);
      if (srcRec) srcRec.status = 'error';
      updateSearchStatus();
    });

    es.addEventListener('done', () => {
      es.close();
      state.searchEventSource = null;
      state.searchRunning = false;
      $('stopSearchBtn').classList.add('hidden');
      $('searchSubmitBtn').disabled = false;
      updateSearchStatus();
      if (state.searchResults.length === 0) {
        $('searchTrackList').classList.add('hidden');
        $('searchEmptyState').classList.remove('hidden');
        $('searchEmptyState').querySelector('h2').textContent = '未找到可下载的匹配曲目';
        $('searchEmptyState').querySelector('p').textContent = '可以换一个关键词，或在上方“选择音乐源”中勾选更多平台后再试。';
      }
    });

    es.onerror = () => {
      if (state.searchRunning) {
        stopSearch();
      }
    };
  }

  function updateSearchStatus(overrideText) {
    const el = $('searchStatusText');
    if (overrideText) {
      el.textContent = overrideText;
      return;
    }
    const total = state.searchResults.length;
    const loading = [...state.searchActiveSources.values()]
      .filter((s) => s.status === 'loading')
      .map((s) => s.label);
    if (state.searchRunning && loading.length > 0) {
      el.textContent = `已找到 ${total} 首，正在检索：${loading.join('、')}`;
    } else {
      el.textContent = `共找到 ${total} 首可下载曲目`;
    }
  }

  function refreshSearchSourceFilter() {
    const sel = $('filterSourceSelect');
    const seen = new Map();
    for (const t of state.searchResults) {
      if (!seen.has(t.source_id)) {
        seen.set(t.source_id, t.source_label);
      }
    }
    const current = state.filterSource;
    sel.innerHTML =
      '<option value="all">全部音源</option>' +
      [...seen.entries()].map(([id, label]) => `<option value="${esc(id)}">${esc(label)}</option>`).join('');
    if ([...seen.keys()].includes(current)) {
      sel.value = current;
    }
  }

  function matchesSearchFilter(track) {
    if (state.filterLossless && !track.lossless) return false;
    if (state.filterSource !== 'all' && track.source_id !== state.filterSource) return false;
    return true;
  }

  function renderFilteredSearchRows() {
    const visible = state.searchResults.filter(matchesSearchFilter);
    $('searchRows').innerHTML = visible.map((t) => renderTrackRow(t, 'search')).join('');
    updateSearchBatchBar();
  }

  function renderTrackRow(track, context) {
    const selectedSet = context === 'search' ? state.searchSelectedTokens : state.playlistSelectedTokens;
    const isChecked = selectedSet.has(track.token) ? ' checked' : '';
    const isPlaying = state.currentTrackKey === `remote:${track.token}` ? ' is-playing' : '';
    const dlTask = state.downloadByToken.get(track.token);

    let qualityParts = [];
    if (track.ext) qualityParts.push(track.ext.toUpperCase());
    if (track.file_size) qualityParts.push(track.file_size);
    const qualityText = qualityParts.join(' · ') || '标准';
    const qualityClass = track.lossless ? 'col-quality tabular is-lossless' : 'col-quality tabular';

    let actionBtnHtml = '';
    if (track.episodes_count > 0) {
      actionBtnHtml = `<button type="button" class="row-action-btn" data-action="episodes" data-token="${esc(track.token)}">选集 (${track.episodes_count})</button>`;
    } else if (dlTask && dlTask.status === 'done') {
      actionBtnHtml = `<button type="button" class="row-action-btn is-done" data-action="reveal" data-path="${esc(dlTask.save_path)}">已下载</button>`;
    } else if (dlTask && (dlTask.status === 'downloading' || dlTask.status === 'queued')) {
      const label = dlTask.status === 'queued' ? '排队中' : `${dlTask.percent}%`;
      actionBtnHtml = `<button type="button" class="row-action-btn tabular" disabled>${label}</button>`;
    } else {
      actionBtnHtml = `<button type="button" class="row-action-btn" data-action="download" data-token="${esc(track.token)}">下载</button>`;
    }

    const coverHtml = track.has_cover
      ? `<img src="/api/cover/${esc(track.token)}" alt="" loading="lazy" onerror="this.remove()" />`
      : `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>`;

    const canPlay = track.can_stream && track.episodes_count === 0;
    const playOverlay = canPlay
      ? `<span class="row-play-overlay"><svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><path d="M8 5v14l11-7z"/></svg></span>`
      : '';

    return `
      <div class="track-row${isPlaying}" data-token="${esc(track.token)}" data-context="${context}" role="row">
        <div class="col-check">
          <input type="checkbox" class="row-checkbox" data-token="${esc(track.token)}" data-context="${context}"${isChecked}${track.episodes_count > 0 ? ' disabled' : ''} />
        </div>
        <div class="col-title">
          <button type="button" class="row-play-cover" data-action="${canPlay ? 'play' : 'episodes'}" data-token="${esc(track.token)}" data-context="${context}" title="${canPlay ? '试听' : '查看分集'}">
            ${coverHtml}
            ${playOverlay}
          </button>
          <div class="track-text">
            <div class="track-name" title="${esc(track.song_name)}">${esc(track.song_name)}</div>
            <div class="track-artist" title="${esc(track.singers)}">${esc(track.singers)}</div>
          </div>
        </div>
        <div class="col-album" title="${esc(track.album)}">${esc(track.album || '-')}</div>
        <div class="col-source" title="${esc(track.source_label)}">${esc(track.source_short)}</div>
        <div class="${qualityClass}">${esc(qualityText)}</div>
        <div class="col-duration tabular">${esc(track.duration || '-')}</div>
        <div class="col-actions">${actionBtnHtml}</div>
      </div>
    `;
  }

  function updateSearchBatchBar() {
    const count = state.searchSelectedTokens.size;
    $('selectedCountNum').textContent = String(count);
    $('batchDownloadBtn').classList.toggle('hidden', count === 0);
  }

  function updatePlaylistBatchBar() {
    const count = state.playlistSelectedTokens.size;
    $('playlistSelectedCount').textContent = String(count);
    $('batchDownloadPlaylistBtn').classList.toggle('hidden', count === 0);
  }

  // -------------------------------------------------------------------------
  // Playlist Parsing
  // -------------------------------------------------------------------------
  async function parsePlaylist(url, source) {
    const btn = $('playlistParseBtn');
    btn.disabled = true;
    btn.textContent = '解析中...';
    try {
      const data = await apiJson('/api/playlist', {
        method: 'POST',
        body: JSON.stringify({ url, source }),
      });
      state.playlistResults = data.tracks || [];
      state.playlistSelectedTokens.clear();
      $('selectAllPlaylist').checked = false;
      $('playlistEmptyState').classList.add('hidden');
      $('playlistToolbar').classList.remove('hidden');
      $('playlistTrackList').classList.remove('hidden');
      $('playlistStatusText').textContent = `已从 ${data.source_label} 解析出 ${state.playlistResults.length} 首曲目`;
      $('playlistRows').innerHTML = state.playlistResults.map((t) => renderTrackRow(t, 'playlist')).join('');
      updatePlaylistBatchBar();
      toast(`歌单解析成功，共 ${state.playlistResults.length} 首`);
    } catch (err) {
      toast(err.message, true);
    } finally {
      btn.disabled = false;
      btn.textContent = '解析歌单';
    }
  }

  // -------------------------------------------------------------------------
  // Episodes Modal
  // -------------------------------------------------------------------------
  async function openEpisodesModal(token) {
    const parent = state.searchResults.find((t) => t.token === token) || state.playlistResults.find((t) => t.token === token);
    $('episodesModalTitle').textContent = parent ? parent.song_name : '专辑分集';
    $('episodesModalSubtitle').textContent = parent ? parent.singers : '';
    $('episodesList').innerHTML = '<p class="muted-label">正在加载分集...</p>';
    $('episodesModal').classList.remove('hidden');

    try {
      const data = await apiJson(`/api/episodes/${encodeURIComponent(token)}`);
      const episodes = data.episodes || [];
      if (episodes.length === 0) {
        $('episodesList').innerHTML = '<p class="muted-label">暂无可用分集。</p>';
        return;
      }
      $('episodesList').innerHTML = episodes
        .map(
          (ep) => `
          <div class="episode-row">
            <div class="episode-meta">
              <div class="track-name">${esc(ep.song_name)}</div>
              <div class="track-artist tabular">${esc(ep.ext.toUpperCase())} ${ep.file_size ? '· ' + esc(ep.file_size) : ''} ${ep.duration ? '· ' + esc(ep.duration) : ''}</div>
            </div>
            <div class="col-actions">
              <button type="button" class="text-btn" data-ep-action="play" data-token="${esc(ep.token)}">试听</button>
              <button type="button" class="row-action-btn" data-ep-action="download" data-token="${esc(ep.token)}">下载</button>
            </div>
          </div>
        `
        )
        .join('');
      $('episodesList')._episodes = episodes;
    } catch (err) {
      $('episodesList').innerHTML = `<p class="dl-status-err">${esc(err.message)}</p>`;
    }
  }

  // -------------------------------------------------------------------------
  // Downloads Queue
  // -------------------------------------------------------------------------
  async function enqueueDownload(token) {
    try {
      const data = await apiJson('/api/download', {
        method: 'POST',
        body: JSON.stringify({ token }),
      });
      if (data.task) {
        state.downloadByToken.set(token, data.task);
        updateRowActionState(token);
      }
      toast(`已加入下载队列：${data.task?.song_name || ''}`);
      pollDownloads();
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function enqueueBatchDownloads(tokens) {
    if (!tokens.length) return;
    try {
      const data = await apiJson('/api/download/batch', {
        method: 'POST',
        body: JSON.stringify({ tokens }),
      });
      for (const task of data.tasks || []) {
        state.downloadByToken.set(task.token, task);
        updateRowActionState(task.token);
      }
      toast(`已添加 ${data.tasks.length} 首歌曲到下载队列`);
      pollDownloads();
    } catch (err) {
      toast(err.message, true);
    }
  }

  function updateRowActionState(token) {
    document.querySelectorAll(`.track-row[data-token="${CSS.escape(token)}"]`).forEach((row) => {
      const ctx = row.dataset.context;
      const list = ctx === 'playlist' ? state.playlistResults : state.searchResults;
      const track = list.find((t) => t.token === token);
      if (track) {
        row.outerHTML = renderTrackRow(track, ctx);
      }
    });
  }

  async function pollDownloads() {
    try {
      const data = await apiJson('/api/downloads');
      const prevDone = state.downloads.filter((t) => t.status === 'done').length;
      updateDownloadsState(data.tasks || []);
      const nowDone = state.downloads.filter((t) => t.status === 'done').length;
      if (nowDone > prevDone) {
        loadLibrary();
      }
    } catch {
      // ignore transient poll failures
    }
  }

  function startDownloadPolling() {
    if (state.downloadPollTimer) clearInterval(state.downloadPollTimer);
    state.downloadPollTimer = setInterval(() => {
      const hasActive = state.downloads.some((t) => t.status === 'queued' || t.status === 'downloading');
      if (hasActive || state.view === 'downloads') {
        pollDownloads();
      }
    }, 850);
  }

  function updateDownloadsState(tasks) {
    const prevByToken = new Map(state.downloadByToken);
    state.downloads = tasks;
    state.downloadByToken.clear();
    for (const t of tasks) {
      if (!state.downloadByToken.has(t.token)) {
        state.downloadByToken.set(t.token, t);
      }
      const prev = prevByToken.get(t.token);
      if (!prev || prev.status !== t.status || prev.percent !== t.percent) {
        updateRowActionState(t.token);
      }
    }

    const activeCount = tasks.filter((t) => t.status === 'queued' || t.status === 'downloading').length;
    $('navDownloadCount').textContent = activeCount > 0 ? String(activeCount) : tasks.length > 0 ? String(tasks.length) : '';

    renderDownloadsList();
  }

  function renderDownloadsList() {
    const listEl = $('downloadsList');
    const emptyEl = $('downloadsEmptyState');
    if (state.downloads.length === 0) {
      listEl.classList.add('hidden');
      emptyEl.classList.remove('hidden');
      return;
    }
    emptyEl.classList.add('hidden');
    listEl.classList.remove('hidden');

    listEl.innerHTML = state.downloads
      .map((t) => {
        const barClass = t.status === 'done' ? ' is-done' : t.status === 'error' ? ' is-error' : '';
        const pct = t.status === 'done' ? 100 : t.percent || 0;

        let leftStatus = t.message || '';
        let rightStatus = '';
        if (t.status === 'downloading') {
          const speedStr = t.speed > 0 ? `${formatBytes(t.speed)}/s` : '';
          const sizeStr = t.total > 0 ? `${formatBytes(t.downloaded)} / ${formatBytes(t.total)}` : formatBytes(t.downloaded);
          leftStatus = `${pct}% · ${sizeStr}`;
          rightStatus = speedStr;
        } else if (t.status === 'done') {
          leftStatus = `<span class="dl-status-ok">已完成</span> · ${formatBytes(t.total || t.downloaded)}`;
          rightStatus = t.ext ? t.ext.toUpperCase() : '';
        } else if (t.status === 'error') {
          leftStatus = `<span class="dl-status-err">${esc(t.message || '下载失败')}</span>`;
        }

        let actions = '';
        if (t.status === 'done') {
          actions = `<button type="button" class="text-btn accent-link" data-dl-action="reveal" data-path="${esc(t.save_path)}">定位文件</button>`;
        } else if (t.status === 'error') {
          actions = `<button type="button" class="text-btn accent-link" data-dl-action="retry" data-id="${esc(t.id)}">重试</button>`;
        }
        actions += `<button type="button" class="text-btn danger-link" data-dl-action="remove" data-id="${esc(t.id)}">移除</button>`;

        return `
          <div class="download-item">
            <div class="dl-meta">
              <div class="dl-name" title="${esc(t.song_name)}">${esc(t.song_name)}</div>
              <div class="dl-sub">${esc(t.singers)} · ${esc(t.source_short)}</div>
            </div>
            <div class="dl-progress-wrap">
              <div class="dl-bar-track"><div class="dl-bar-fill${barClass}" style="width: ${pct}%"></div></div>
              <div class="dl-progress-text tabular"><span>${leftStatus}</span><span>${esc(rightStatus)}</span></div>
            </div>
            <div class="dl-actions">${actions}</div>
          </div>
        `;
      })
      .join('');
  }

  // -------------------------------------------------------------------------
  // Local Library
  // -------------------------------------------------------------------------
  async function loadLibrary() {
    try {
      const data = await apiJson('/api/library');
      state.libraryItems = data.items || [];
      $('navLibraryCount').textContent = state.libraryItems.length > 0 ? String(state.libraryItems.length) : '';
      renderLibrary();
    } catch {
      // ignore
    }
  }

  function renderLibrary() {
    const q = state.libraryFilter.trim().toLowerCase();
    const items = q
      ? state.libraryItems.filter((it) => it.file_name.toLowerCase().includes(q) || it.rel_path.toLowerCase().includes(q))
      : state.libraryItems;

    const listEl = $('libraryList');
    const emptyEl = $('libraryEmptyState');
    if (state.libraryItems.length === 0) {
      listEl.classList.add('hidden');
      emptyEl.classList.remove('hidden');
      return;
    }
    emptyEl.classList.add('hidden');
    listEl.classList.remove('hidden');

    if (items.length === 0) {
      $('libraryRows').innerHTML = '<div style="padding: 24px 8px; color: var(--ink-secondary); font-size: var(--text-sm);">没有匹配的本地歌曲。</div>';
      return;
    }

    $('libraryRows').innerHTML = items
      .map((item) => {
        const isPlaying = state.currentTrackKey === `local:${item.rel_path}` ? ' is-playing' : '';
        const fmtClass = item.lossless ? 'lib-format tabular is-lossless' : 'lib-format tabular';
        return `
          <div class="library-row${isPlaying}" data-rel="${esc(item.rel_path)}">
            <div class="lib-title" title="${esc(item.rel_path)}">${esc(item.name)}</div>
            <div class="${fmtClass}">${esc(item.ext.toUpperCase())} · ${esc(item.size_text)}</div>
            <div class="lib-time tabular">${esc(formatDate(item.mtime))}</div>
            <div class="lib-actions">
              <button type="button" class="text-btn accent-link" data-lib-action="play" data-rel="${esc(item.rel_path)}">播放</button>
              <button type="button" class="text-btn" data-lib-action="reveal" data-rel="${esc(item.rel_path)}">访达</button>
              <button type="button" class="text-btn danger-link" data-lib-action="delete" data-rel="${esc(item.rel_path)}">删除</button>
            </div>
          </div>
        `;
      })
      .join('');
  }

  // -------------------------------------------------------------------------
  // Audio Player & Synced Lyrics
  // -------------------------------------------------------------------------
  function buildPlayerItemFromTrack(track) {
    return {
      key: `remote:${track.token}`,
      title: track.song_name,
      artist: `${track.singers} · ${track.source_short}`,
      streamUrl: `/api/stream/${encodeURIComponent(track.token)}`,
      coverUrl: track.has_cover ? `/api/cover/${encodeURIComponent(track.token)}` : '',
      lyricUrl: `/api/lyric/${encodeURIComponent(track.token)}`,
    };
  }

  function buildPlayerItemFromLocal(item) {
    return {
      key: `local:${item.rel_path}`,
      title: item.name,
      artist: `${item.ext.toUpperCase()} · 本地曲库`,
      streamUrl: `/api/library/audio?rel=${encodeURIComponent(item.rel_path)}`,
      coverUrl: '',
      lyricUrl: `/api/library/lyric?rel=${encodeURIComponent(item.rel_path)}`,
    };
  }

  function playFromQueue(queueItems, startIndex) {
    if (!queueItems.length || startIndex < 0 || startIndex >= queueItems.length) return;
    state.playQueue = queueItems;
    state.playIndex = startIndex;
    loadAndPlayCurrent();
  }

  async function loadAndPlayCurrent() {
    const item = state.playQueue[state.playIndex];
    if (!item) return;
    state.currentTrackKey = item.key;

    $('playerTitle').textContent = item.title;
    $('playerArtist').textContent = item.artist;
    $('playPauseBtn').disabled = false;
    $('prevBtn').disabled = state.playIndex <= 0;
    $('nextBtn').disabled = state.playIndex >= state.playQueue.length - 1;
    $('seekBar').disabled = false;
    $('toggleLyricDrawerBtn').disabled = false;

    const coverEl = $('playerCover');
    if (item.coverUrl) {
      coverEl.innerHTML = `<img src="${esc(item.coverUrl)}" alt="" onerror="this.parentElement.innerHTML='<svg viewBox=\\'0 0 24 24\\' width=\\'20\\' height=\\'20\\' fill=\\'none\\' stroke=\\'currentColor\\' stroke-width=\\'1.8\\'><path d=\\'M9 18V5l12-2v13\\'/><circle cx=\\'6\\' cy=\\'18\\' r=\\'3\\'/><circle cx=\\'18\\' cy=\\'16\\' r=\\'3\\'/></svg>'" />`;
    } else {
      coverEl.innerHTML = `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>`;
    }

    audio.src = item.streamUrl;
    audio.volume = Number($('volumeBar').value) || 0.85;
    try {
      await audio.play();
    } catch {
      toast('音频加载受限，可以直接点击下载保存到本地播放', true);
    }
    syncPlayingHighlight();
    loadLyricsForItem(item);
  }

  function syncPlayingHighlight() {
    document.querySelectorAll('.track-row').forEach((row) => {
      row.classList.toggle('is-playing', state.currentTrackKey === `remote:${row.dataset.token}`);
    });
    document.querySelectorAll('.library-row').forEach((row) => {
      row.classList.toggle('is-playing', state.currentTrackKey === `local:${row.dataset.rel}`);
    });
  }

  function parseLrc(text) {
    if (!text) return [];
    const lines = [];
    const regex = /\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]/g;
    for (const rawLine of text.split(/\r?\n/)) {
      const matches = [...rawLine.matchAll(regex)];
      const content = rawLine.replace(regex, '').trim();
      if (!content) continue;
      if (matches.length === 0) {
        lines.push({ time: null, text: content });
      } else {
        for (const m of matches) {
          const min = parseInt(m[1], 10);
          const sec = parseInt(m[2], 10);
          const ms = m[3] ? parseInt(m[3].padEnd(3, '0'), 10) : 0;
          lines.push({ time: min * 60 + sec + ms / 1000, text: content });
        }
      }
    }
    const timed = lines.filter((l) => l.time !== null);
    if (timed.length > 0) {
      timed.sort((a, b) => a.time - b.time);
      return timed;
    }
    return lines;
  }

  async function loadLyricsForItem(item) {
    $('lyricSongTitle').textContent = item.title;
    $('lyricSongArtist').textContent = item.artist;
    $('lyricBody').innerHTML = '<div class="lyric-line">正在加载歌词...</div>';
    state.parsedLyrics = [];
    try {
      const data = await apiJson(item.lyricUrl);
      const parsed = parseLrc(data.lyric || '');
      state.parsedLyrics = parsed;
      if (parsed.length === 0) {
        $('lyricBody').innerHTML = '<div class="lyric-line">该曲目暂无歌词</div>';
        return;
      }
      $('lyricBody').innerHTML = parsed
        .map((line, i) => `<div class="lyric-line" data-lyric-idx="${i}">${esc(line.text)}</div>`)
        .join('');
    } catch {
      $('lyricBody').innerHTML = '<div class="lyric-line">未能获取歌词</div>';
    }
  }

  function updateActiveLyricLine(currentSec) {
    if (!state.lyricDrawerOpen || state.parsedLyrics.length === 0) return;
    let activeIdx = -1;
    for (let i = 0; i < state.parsedLyrics.length; i += 1) {
      const t = state.parsedLyrics[i].time;
      if (t !== null && t <= currentSec + 0.15) {
        activeIdx = i;
      }
    }
    if (activeIdx < 0) return;
    const nodes = $('lyricBody').querySelectorAll('.lyric-line');
    nodes.forEach((el, idx) => {
      const isActive = idx === activeIdx;
      el.classList.toggle('active', isActive);
      if (isActive && el.scrollIntoView) {
        el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      }
    });
  }

  // -------------------------------------------------------------------------
  // System / OS Actions
  // -------------------------------------------------------------------------
  async function openDownloadFolder() {
    try {
      await apiJson('/api/system/open-folder', { method: 'POST' });
    } catch (err) {
      toast(`无法打开目录：${err.message}`, true);
    }
  }

  async function revealFile(payload) {
    try {
      await apiJson('/api/system/reveal-file', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function pickDownloadFolder() {
    try {
      const data = await apiJson('/api/system/pick-folder', { method: 'POST' });
      if (!data.cancelled && data.download_dir) {
        state.settings.download_dir = data.download_dir;
        applySettingsToUI();
        loadLibrary();
        toast('已更新下载保存目录');
      }
    } catch (err) {
      toast(`选择目录失败：${err.message}`, true);
    }
  }

  // -------------------------------------------------------------------------
  // Event Wiring
  // -------------------------------------------------------------------------
  function bindEvents() {
    // Sidebar navigation
    document.querySelectorAll('.nav-item').forEach((btn) => {
      btn.addEventListener('click', () => switchView(btn.dataset.view));
    });

    $('sidebarOpenFolderBtn').addEventListener('click', openDownloadFolder);
    $('openDownloadDirFromQueueBtn').addEventListener('click', openDownloadFolder);
    $('openLibraryFolderBtn').addEventListener('click', openDownloadFolder);
    $('openSettingFolderBtn').addEventListener('click', openDownloadFolder);

    // Search form
    $('searchForm').addEventListener('submit', (e) => {
      e.preventDefault();
      startSearch($('searchInput').value);
    });
    $('stopSearchBtn').addEventListener('click', stopSearch);

    document.querySelectorAll('.quick-link').forEach((btn) => {
      btn.addEventListener('click', () => {
        $('searchInput').value = btn.dataset.query;
        startSearch(btn.dataset.query);
      });
    });

    // Source panel toggle & controls
    $('toggleSourcePanelBtn').addEventListener('click', () => {
      const panel = $('sourcePanel');
      const open = panel.classList.toggle('hidden');
      $('toggleSourcePanelBtn').setAttribute('aria-expanded', String(!open));
    });

    $('sourceGroupTabs').addEventListener('click', (e) => {
      const tab = e.target.closest('.group-tab');
      if (!tab) return;
      state.activeSourceGroup = tab.dataset.group;
      renderSourcePanel();
    });

    $('sourceGrid').addEventListener('change', (e) => {
      const input = e.target.closest('input[type="checkbox"]');
      if (!input) return;
      if (input.checked) state.selectedSources.add(input.value);
      else state.selectedSources.delete(input.value);
      persistSelectedSources();
    });

    $('presetDefaultSourcesBtn').addEventListener('click', () => {
      state.selectedSources = new Set(state.sources.filter((s) => s.default).map((s) => s.id));
      persistSelectedSources();
    });

    $('selectGroupSourcesBtn').addEventListener('click', () => {
      state.sources
        .filter((s) => s.group === state.activeSourceGroup)
        .forEach((s) => state.selectedSources.add(s.id));
      persistSelectedSources();
    });

    $('clearSourcesBtn').addEventListener('click', () => {
      state.selectedSources.clear();
      updateSourceSummary();
      renderSourcePanel();
    });

    // Search filters & select all
    $('filterLosslessOnly').addEventListener('change', (e) => {
      state.filterLossless = e.target.checked;
      renderFilteredSearchRows();
    });

    $('filterSourceSelect').addEventListener('change', (e) => {
      state.filterSource = e.target.value;
      renderFilteredSearchRows();
    });

    $('selectAllSearch').addEventListener('change', (e) => {
      const checked = e.target.checked;
      const visible = state.searchResults.filter((t) => matchesSearchFilter(t) && t.episodes_count === 0);
      for (const t of visible) {
        if (checked) state.searchSelectedTokens.add(t.token);
        else state.searchSelectedTokens.delete(t.token);
      }
      renderFilteredSearchRows();
    });

    $('batchDownloadBtn').addEventListener('click', () => {
      enqueueBatchDownloads([...state.searchSelectedTokens]);
      state.searchSelectedTokens.clear();
      $('selectAllSearch').checked = false;
      renderFilteredSearchRows();
    });

    // Playlist form & batch download
    $('playlistForm').addEventListener('submit', (e) => {
      e.preventDefault();
      parsePlaylist($('playlistUrlInput').value, $('playlistSourceSelect').value);
    });

    $('selectAllPlaylist').addEventListener('change', (e) => {
      const checked = e.target.checked;
      for (const t of state.playlistResults) {
        if (t.episodes_count > 0) continue;
        if (checked) state.playlistSelectedTokens.add(t.token);
        else state.playlistSelectedTokens.delete(t.token);
      }
      $('playlistRows').innerHTML = state.playlistResults.map((t) => renderTrackRow(t, 'playlist')).join('');
      updatePlaylistBatchBar();
    });

    $('batchDownloadPlaylistBtn').addEventListener('click', () => {
      enqueueBatchDownloads([...state.playlistSelectedTokens]);
      state.playlistSelectedTokens.clear();
      $('selectAllPlaylist').checked = false;
      $('playlistRows').innerHTML = state.playlistResults.map((t) => renderTrackRow(t, 'playlist')).join('');
      updatePlaylistBatchBar();
    });

    // Delegated track row events (Search & Playlist)
    function handleTrackListClick(e, context) {
      const checkbox = e.target.closest('.row-checkbox');
      if (checkbox) {
        const tok = checkbox.dataset.token;
        const set = context === 'search' ? state.searchSelectedTokens : state.playlistSelectedTokens;
        if (checkbox.checked) set.add(tok);
        else set.delete(tok);
        if (context === 'search') updateSearchBatchBar();
        else updatePlaylistBatchBar();
        return;
      }

      const btn = e.target.closest('[data-action]');
      if (!btn) return;
      const action = btn.dataset.action;
      const tok = btn.dataset.token;
      if (action === 'download') {
        enqueueDownload(tok);
      } else if (action === 'reveal') {
        revealFile({ path: btn.dataset.path });
      } else if (action === 'episodes') {
        openEpisodesModal(tok);
      } else if (action === 'play') {
        const list =
          context === 'search'
            ? state.searchResults.filter((t) => matchesSearchFilter(t) && t.can_stream && t.episodes_count === 0)
            : state.playlistResults.filter((t) => t.can_stream && t.episodes_count === 0);
        const idx = list.findIndex((t) => t.token === tok);
        if (idx >= 0) {
          playFromQueue(list.map(buildPlayerItemFromTrack), idx);
        }
      }
    }

    $('searchRows').addEventListener('click', (e) => handleTrackListClick(e, 'search'));
    $('playlistRows').addEventListener('click', (e) => handleTrackListClick(e, 'playlist'));

    // Episodes modal events
    $('closeEpisodesModalBtn').addEventListener('click', () => $('episodesModal').classList.add('hidden'));
    $('episodesModal').addEventListener('click', (e) => {
      if (e.target === $('episodesModal')) $('episodesModal').classList.add('hidden');
    });
    $('episodesList').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-ep-action]');
      if (!btn) return;
      const tok = btn.dataset.token;
      if (btn.dataset.epAction === 'download') {
        enqueueDownload(tok);
      } else if (btn.dataset.epAction === 'play') {
        const eps = $('episodesList')._episodes || [];
        const idx = eps.findIndex((ep) => ep.token === tok);
        if (idx >= 0) playFromQueue(eps.map(buildPlayerItemFromTrack), idx);
      }
    });

    // Downloads list actions
    $('clearFinishedDownloadsBtn').addEventListener('click', async () => {
      await apiJson('/api/downloads/clear', { method: 'POST' });
      pollDownloads();
    });

    $('downloadsList').addEventListener('click', async (e) => {
      const btn = e.target.closest('[data-dl-action]');
      if (!btn) return;
      const act = btn.dataset.dlAction;
      if (act === 'reveal') {
        revealFile({ path: btn.dataset.path });
      } else if (act === 'retry') {
        try {
          await apiJson(`/api/downloads/${encodeURIComponent(btn.dataset.id)}/retry`, { method: 'POST' });
          pollDownloads();
        } catch (err) {
          toast(err.message, true);
        }
      } else if (act === 'remove') {
        await apiJson(`/api/downloads/${encodeURIComponent(btn.dataset.id)}`, { method: 'DELETE' });
        pollDownloads();
      }
    });

    // Library actions
    $('refreshLibraryBtn').addEventListener('click', loadLibrary);
    $('libraryFilterInput').addEventListener('input', (e) => {
      state.libraryFilter = e.target.value;
      renderLibrary();
    });

    $('libraryRows').addEventListener('click', async (e) => {
      const btn = e.target.closest('[data-lib-action]');
      if (!btn) return;
      const rel = btn.dataset.rel;
      const act = btn.dataset.libAction;
      if (act === 'play') {
        const idx = state.libraryItems.findIndex((it) => it.rel_path === rel);
        if (idx >= 0) playFromQueue(state.libraryItems.map(buildPlayerItemFromLocal), idx);
      } else if (act === 'reveal') {
        revealFile({ rel });
      } else if (act === 'delete') {
        if (!window.confirm('确认删除本地文件及对应歌词吗？')) return;
        try {
          await apiJson('/api/library/file', {
            method: 'DELETE',
            body: JSON.stringify({ rel }),
          });
          toast('已删除本地文件');
          loadLibrary();
        } catch (err) {
          toast(err.message, true);
        }
      }
    });

    // Settings controls
    $('pickFolderBtn').addEventListener('click', pickDownloadFolder);
    $('settingSearchSize').addEventListener('change', (e) =>
      saveSettings({ search_size_per_source: Number(e.target.value) }, true)
    );
    $('settingSearchTimeout').addEventListener('change', (e) =>
      saveSettings({ search_timeout: Number(e.target.value) }, true)
    );
    $('settingWriteTags').addEventListener('change', (e) =>
      saveSettings({ write_tags_and_lyrics: e.target.checked }, true)
    );
    $('settingOrganizeBySource').addEventListener('change', (e) =>
      saveSettings({ organize_by_source: e.target.checked }, true)
    );
    $('saveProxyBtn').addEventListener('click', () =>
      saveSettings({ proxy: $('settingProxy').value.trim() }, true)
    );

    // Audio player controls
    $('playPauseBtn').addEventListener('click', () => {
      if (audio.paused) audio.play().catch(() => {});
      else audio.pause();
    });
    $('prevBtn').addEventListener('click', () => {
      if (state.playIndex > 0) {
        state.playIndex -= 1;
        loadAndPlayCurrent();
      }
    });
    $('nextBtn').addEventListener('click', () => {
      if (state.playIndex < state.playQueue.length - 1) {
        state.playIndex += 1;
        loadAndPlayCurrent();
      }
    });
    $('seekBar').addEventListener('input', (e) => {
      if (Number.isFinite(audio.duration) && audio.duration > 0) {
        audio.currentTime = (Number(e.target.value) / 100) * audio.duration;
      }
    });
    $('volumeBar').addEventListener('input', (e) => {
      audio.volume = Number(e.target.value);
    });

    audio.addEventListener('play', () => {
      $('playIcon').classList.add('hidden');
      $('pauseIcon').classList.remove('hidden');
    });
    audio.addEventListener('pause', () => {
      $('playIcon').classList.remove('hidden');
      $('pauseIcon').classList.add('hidden');
    });
    audio.addEventListener('timeupdate', () => {
      $('currentTimeText').textContent = formatTime(audio.currentTime);
      if (Number.isFinite(audio.duration) && audio.duration > 0) {
        $('durationTimeText').textContent = formatTime(audio.duration);
        $('seekBar').value = String((audio.currentTime / audio.duration) * 100);
      }
      updateActiveLyricLine(audio.currentTime);
    });
    audio.addEventListener('loadedmetadata', () => {
      $('durationTimeText').textContent = formatTime(audio.duration);
    });
    audio.addEventListener('ended', () => {
      if (state.playIndex < state.playQueue.length - 1) {
        state.playIndex += 1;
        loadAndPlayCurrent();
      }
    });

    // Lyric drawer
    $('toggleLyricDrawerBtn').addEventListener('click', () => {
      state.lyricDrawerOpen = !state.lyricDrawerOpen;
      $('lyricDrawer').classList.toggle('hidden', !state.lyricDrawerOpen);
    });
    $('closeLyricDrawerBtn').addEventListener('click', () => {
      state.lyricDrawerOpen = false;
      $('lyricDrawer').classList.add('hidden');
    });
  }

  bindEvents();
  bootstrap();
})();
