const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const store = {
  get(key, fallback = null) {
    try {
      const v = localStorage.getItem(key);
      return v === null ? fallback : v;
    } catch {
      return fallback;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(key, value);
    } catch {}
  }
};

const userId = (() => {
  let id = store.get('cf.uid');
  if (!id || !/^[A-Za-z0-9_-]{8,64}$/.test(id)) {
    id = (crypto.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`).replace(/[^A-Za-z0-9_-]/g, '');
    store.set('cf.uid', id);
  }
  return id;
})();

const LABELS = { tech: 'Tech', finance: 'Finance', global: 'Global', sports: 'Sports' };

const state = {
  category: LABELS[store.get('cf.category')] ? store.get('cf.category') : 'tech',
  page: 0,
  hasMore: true,
  loading: false,
  mode: null,
  providers: [],
  warnings: [],
  articles: new Map(),
  order: [],
  sourceFilter: null,
  controller: null,
  library: { history: [], bookmarks: [], store: null },
  libTab: 'bookmarks',
  summaries: new Map(),
  showing: new Set(),
  pending: new Map(),
  current: null,
  readingTheme: store.get('cf.readingTheme'),
  fontScale: Number(store.get('cf.fontScale', '1')) || 1
};

const el = {
  feed: $('#feed'),
  status: $('#feedStatus'),
  sentinel: $('#sentinel'),
  title: $('#feedTitle'),
  sub: $('#feedSub'),
  notice: $('#notice'),
  chip: $('#filterChip'),
  chipName: $('#filterName'),
  tpl: $('#cardTpl'),
  reader: $('#reader'),
  readerShell: $('#readerShell'),
  readerBody: $('#readerBody'),
  readerSource: $('#readerSource'),
  readerHistory: $('#readerHistory'),
  readerBookmark: $('#readerBookmark'),
  readerSummarize: $('#readerSummarize'),
  readerOriginal: $('#readerOriginal'),
  scrim: $('#scrim'),
  toast: $('#toast')
};

const escapeHtml = (s) =>
  String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

const safeUrl = (u) => {
  try {
    const url = new URL(u, location.href);
    return ['http:', 'https:'].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
};

const hueOf = (s) => {
  let h = 0;
  for (const c of String(s || '')) h = (h * 31 + c.charCodeAt(0)) % 360;
  return h;
};

const initials = (name) =>
  String(name || '?')
    .replace(/^the\s+/i, '')
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0])
    .join('')
    .toUpperCase() || '?';

const rtf = new Intl.RelativeTimeFormat('en', { numeric: 'auto' });
const timeAgo = (iso) => {
  const d = new Date(iso);
  if (isNaN(d)) return '';
  const sec = Math.round((d - Date.now()) / 1000);
  const steps = [
    [60, 'second'],
    [3600, 'minute', 60],
    [86400, 'hour', 3600],
    [604800, 'day', 86400]
  ];
  if (Math.abs(sec) < 45) return 'just now';
  for (const [limit, unit, div = 1] of steps) if (Math.abs(sec) < limit) return rtf.format(Math.round(sec / div), unit);
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric' });
};
const fullDate = (iso) => {
  const d = new Date(iso);
  return isNaN(d) ? '' : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
};

let toastTimer;
const toast = (msg) => {
  el.toast.textContent = msg;
  el.toast.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.toast.classList.remove('show'), 2200);
};

async function api(path, { method = 'GET', body, signal } = {}) {
  const res = await fetch(`/api${path}`, {
    method,
    signal,
    headers: { 'X-User-Id': userId, ...(body ? { 'Content-Type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

const isBookmarked = (id) => state.library.bookmarks.some((b) => b.articleId === id);
const inHistory = (id) => state.library.history.some((h) => h.articleId === id);

const fromSnapshot = (s) => ({
  id: s.articleId,
  title: s.title,
  description: s.description || '',
  content: '',
  contentTruncated: true,
  url: s.url,
  image: s.image,
  author: s.author,
  publishedAt: s.publishedAt,
  category: s.category,
  provider: s.provider,
  source: s.source || {}
});

function applyTheme(theme, persist = true) {
  document.documentElement.dataset.theme = theme;
  if (persist) store.set('cf.theme', theme);
  $('#themeToggle').setAttribute('aria-label', theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
  if (!state.readingTheme) applyReadingTheme(null);
}

function applyReadingTheme(rt) {
  const effective = rt || (document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light');
  el.readerShell.dataset.rt = effective;
  $$('#readingTheme [data-rt]').forEach((b) => b.setAttribute('aria-checked', String(b.dataset.rt === effective)));
}

function applyFontScale() {
  el.readerBody.style.setProperty('--fs', state.fontScale);
  store.set('cf.fontScale', String(state.fontScale));
}

function skeletons(n = 6) {
  const frag = document.createDocumentFragment();
  for (let i = 0; i < n; i++) {
    const s = document.createElement('div');
    s.className = 'card skeleton';
    s.innerHTML = '<div class="thumb"></div><div class="card-body"><div class="sk" style="width:40%"></div><div class="sk" style="height:18px;width:92%"></div><div class="sk" style="height:18px;width:70%"></div><div class="sk" style="width:85%"></div></div>';
    frag.append(s);
  }
  el.feed.append(frag);
}

function renderCard(a) {
  const node = el.tpl.content.firstElementChild.cloneNode(true);
  node.dataset.id = a.id;
  node.dataset.source = a.source?.name || '';
  const hue = hueOf(a.source?.name);
  node.style.setProperty('--hue', hue);
  const thumb = $('.thumb', node);
  $('.thumb-fallback', node).textContent = initials(a.source?.name);
  const img = safeUrl(a.image);
  if (img) {
    const im = new Image();
    im.alt = '';
    im.loading = 'lazy';
    im.decoding = 'async';
    im.referrerPolicy = 'no-referrer';
    im.onload = () => im.classList.add('loaded');
    im.onerror = () => im.remove();
    im.src = img;
    thumb.append(im);
  }
  const tag = $('.source-tag', node);
  tag.textContent = a.source?.name || 'Unknown source';
  tag.title = `Show only ${a.source?.name || 'this source'}${a.source?.domain ? ` (${a.source.domain})` : ''}`;
  const t = $('time', node);
  t.dateTime = a.publishedAt;
  t.textContent = timeAgo(a.publishedAt);
  t.title = fullDate(a.publishedAt);
  $('.card-title', node).textContent = a.title;
  $('.card-desc', node).textContent = a.description || a.content?.split('\n')[0] || '';
  node.setAttribute('aria-label', `${a.title} — ${a.source?.name || ''}`);
  updateCardBookmark(node, a.id);
  updateCardSummary(node, a.id);
  if (state.sourceFilter && node.dataset.source !== state.sourceFilter) node.classList.add('is-hidden');
  return node;
}

const cardOf = (id) => el.feed.querySelector(`.card[data-id="${CSS.escape(id)}"]`);

function updateCardBookmark(card, id) {
  const b = $('.bm-btn', card);
  const on = isBookmarked(id);
  b.setAttribute('aria-pressed', String(on));
  b.setAttribute('aria-label', on ? 'Remove bookmark' : 'Bookmark');
}

function updateCardSummary(card, id) {
  const showing = state.showing.has(id);
  const loading = state.pending.has(id);
  const btn = $('.btn-summarize', card);
  const box = $('.summary', card);
  const desc = $('.card-desc', card);
  btn.classList.toggle('loading', loading);
  btn.disabled = loading;
  $('.lbl', btn).textContent = loading ? 'Summarizing…' : showing ? 'Show original' : 'Summarize';
  card.classList.toggle('expanded', showing);
  box.hidden = !showing;
  desc.hidden = showing;
  if (showing) {
    const ul = $('.summary-list', box);
    ul.replaceChildren(...state.summaries.get(id).bullets.map((b) => Object.assign(document.createElement('li'), { textContent: b })));
  }
}

function setStatus(kind) {
  if (kind === 'loading') el.status.innerHTML = '<span class="spinner" aria-label="Loading more stories"></span>';
  else if (kind === 'end') el.status.textContent = state.order.length ? 'You’re all caught up.' : 'No stories found for this topic right now.';
  else if (kind === 'error') {
    el.status.innerHTML = 'Couldn’t load stories. <button class="text-btn" id="retryBtn" style="color:var(--accent)">Try again</button>';
    $('#retryBtn').onclick = () => loadMore();
  } else el.status.textContent = '';
}

function updateHeader() {
  el.title.textContent = LABELS[state.category];
  const list = currentArticles();
  const visible = state.sourceFilter ? list.filter((a) => a.source?.name === state.sourceFilter).length : list.length;
  const sources = new Set(list.map((a) => a.source?.name).filter(Boolean)).size;
  const via = state.providers.map((p) => p.name).join(' + ');
  el.sub.textContent = list.length ? `${visible} stories from ${sources} source${sources === 1 ? '' : 's'}${via ? ` · via ${via}` : ''}` : 'Loading the latest stories…';
  el.chip.hidden = !state.sourceFilter;
  el.chipName.textContent = state.sourceFilter || '';

  const parts = [];
  if (state.warnings.length) parts.push(`Live news is unavailable (${state.warnings.map((w) => `${w.provider}: ${w.message}`).join('; ')}).`);
  if (state.mode === 'demo') parts.push('Showing demo stories from fictional outlets. Add NEWSAPI_KEY or GNEWS_API_KEY to .env for live headlines.');
  el.notice.hidden = !parts.length;
  el.notice.textContent = parts.join(' ');
}

const currentArticles = () => state.order.map((id) => state.articles.get(id)).filter((a) => a && a.category === state.category);

async function loadMore() {
  if (state.loading || !state.hasMore) return;
  state.loading = true;
  const category = state.category;
  const controller = new AbortController();
  state.controller = controller;
  const first = state.page === 0;
  if (first) skeletons();
  setStatus(first ? '' : 'loading');
  el.feed.setAttribute('aria-busy', 'true');
  try {
    const q = new URLSearchParams({ category, page: String(state.page + 1) });
    if (state.mode === 'demo') q.set('mode', 'demo');
    const data = await api(`/articles?${q}`, { signal: controller.signal });
    if (category !== state.category) return;
    $$('.skeleton', el.feed).forEach((s) => s.remove());
    state.page = data.page;
    state.hasMore = data.hasMore;
    state.mode = data.mode;
    state.providers = data.providers || [];
    if (first) state.warnings = data.warnings || [];
    const frag = document.createDocumentFragment();
    for (const a of data.articles) {
      if (state.articles.has(a.id) && state.order.includes(a.id)) continue;
      state.articles.set(a.id, a);
      state.order.push(a.id);
      frag.append(renderCard(a));
    }
    el.feed.append(frag);
    updateHeader();
    if (!$('#sourcesPanel').hidden) renderSources();
    setStatus(state.hasMore ? '' : 'end');
  } catch (err) {
    if (err.name === 'AbortError') return;
    $$('.skeleton', el.feed).forEach((s) => s.remove());
    setStatus('error');
    console.error(err);
  } finally {
    if (state.controller === controller) {
      state.loading = false;
      el.feed.setAttribute('aria-busy', 'false');
      if (category === state.category) requestAnimationFrame(fillViewport);
    }
  }
}

function fillViewport() {
  if (!state.hasMore || state.loading) return;
  if (el.sentinel.getBoundingClientRect().top < innerHeight + 700) loadMore();
}

function setCategory(cat) {
  if (!LABELS[cat] || cat === state.category) return;
  state.controller?.abort();
  Object.assign(state, { category: cat, page: 0, hasMore: true, loading: false, sourceFilter: null, order: [], warnings: [] });
  store.set('cf.category', cat);
  $$('#tabs .tab').forEach((t) => t.setAttribute('aria-selected', String(t.dataset.category === cat)));
  el.feed.replaceChildren();
  setStatus('');
  updateHeader();
  window.scrollTo({ top: 0, behavior: 'instant' in window ? 'instant' : 'auto' });
  loadMore();
}

function setSourceFilter(name) {
  state.sourceFilter = name || null;
  $$('.card', el.feed).forEach((c) => c.classList.toggle('is-hidden', Boolean(state.sourceFilter) && c.dataset.source !== state.sourceFilter));
  updateHeader();
  if (!$('#sourcesPanel').hidden) renderSources();
  if (state.sourceFilter) toast(`Showing only ${state.sourceFilter}`);
  requestAnimationFrame(fillViewport);
}

async function toggleSummary(id) {
  if (state.pending.has(id)) return;
  if (state.summaries.has(id)) {
    state.showing.has(id) ? state.showing.delete(id) : state.showing.add(id);
    refreshSummaryViews(id);
    return;
  }
  const a = state.articles.get(id) || (state.current?.id === id ? state.current : null);
  if (!a) return;
  state.pending.set(id, true);
  refreshSummaryViews(id);
  try {
    const data = await api('/summarize', {
      method: 'POST',
      body: { id, title: a.title, description: a.description, content: a.content, sourceName: a.source?.name, publishedAt: a.publishedAt }
    });
    state.summaries.set(id, data);
    state.showing.add(id);
  } catch (err) {
    toast(`Summary failed: ${err.message}`);
  } finally {
    state.pending.delete(id);
    refreshSummaryViews(id);
  }
}

function refreshSummaryViews(id) {
  const card = cardOf(id);
  if (card) updateCardSummary(card, id);
  if (state.current?.id === id) renderReader();
}

async function toggleBookmark(a) {
  const on = isBookmarked(a.id);
  try {
    state.library = on
      ? await api(`/library/bookmarks/${encodeURIComponent(a.id)}`, { method: 'DELETE' })
      : await api('/library/bookmarks', { method: 'POST', body: { article: a } });
    toast(on ? 'Removed from bookmarks' : 'Saved to bookmarks');
  } catch (err) {
    toast(`Couldn’t update bookmark: ${err.message}`);
  }
  refreshLibraryViews();
}

async function toggleHistory(a) {
  const on = inHistory(a.id);
  try {
    state.library = on
      ? await api(`/library/history/${encodeURIComponent(a.id)}`, { method: 'DELETE' })
      : await api('/library/history', { method: 'POST', body: { article: a } });
    toast(on ? 'Removed from history' : 'Added to history');
  } catch (err) {
    toast(`Couldn’t update history: ${err.message}`);
  }
  refreshLibraryViews();
}

function refreshLibraryViews() {
  $$('.card[data-id]', el.feed).forEach((c) => updateCardBookmark(c, c.dataset.id));
  const n = state.library.bookmarks.length;
  const badge = $('#bookmarkCount');
  badge.hidden = n === 0;
  badge.textContent = n;
  if (state.current) renderReaderButtons();
  if (!$('#libraryPanel').hidden) renderLibrary();
}

function openReader(article) {
  state.current = article;
  renderReader();
  applyReadingTheme(state.readingTheme);
  applyFontScale();
  if (!el.reader.open) el.reader.showModal();
  document.body.classList.add('no-scroll');
  el.readerBody.scrollTop = 0;
}

function renderReaderButtons() {
  const a = state.current;
  const hist = inHistory(a.id);
  const bm = isBookmarked(a.id);
  el.readerHistory.textContent = hist ? '✓ In History' : 'Add to History';
  el.readerHistory.classList.toggle('is-on', hist);
  el.readerBookmark.textContent = bm ? '★ Bookmarked' : 'Bookmark';
  el.readerBookmark.classList.toggle('is-on', bm);
  const pending = state.pending.has(a.id);
  el.readerSummarize.disabled = pending;
  el.readerSummarize.textContent = pending ? 'Summarizing…' : state.showing.has(a.id) ? 'Hide summary' : '✦ Summarize';
}

function renderReader() {
  const a = state.current;
  if (!a) return;
  const src = a.source || {};
  const srcUrl = safeUrl(src.url);
  const artUrl = safeUrl(a.url);
  const hue = hueOf(src.name);
  el.readerShell.style.setProperty('--hue', hue);
  el.readerSource.innerHTML = `
    <span class="source-avatar" style="--hue:${hue}">${escapeHtml(initials(src.name))}</span>
    <span>${srcUrl ? `<a href="${escapeHtml(srcUrl)}" target="_blank" rel="noopener noreferrer">${escapeHtml(src.name || 'Source')}</a>` : `<strong>${escapeHtml(src.name || 'Source')}</strong>`}
    <small>${escapeHtml(src.domain || '')}${a.provider ? ` · via ${escapeHtml(a.provider === 'demo' ? 'demo data' : a.provider === 'newsapi' ? 'NewsAPI.org' : 'GNews')}` : ''}</small></span>`;

  const paragraphs = String(a.content || '')
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean);
  if (a.description && !paragraphs.some((p) => p.startsWith(a.description.slice(0, 40)))) paragraphs.unshift(a.description);

  const summary = state.showing.has(a.id) && state.summaries.get(a.id);
  const img = safeUrl(a.image);
  el.readerBody.innerHTML = `
    ${img ? `<img class="reader-hero" src="${escapeHtml(img)}" alt="" referrerpolicy="no-referrer" onerror="this.remove()">` : ''}
    <p class="reader-kicker">${escapeHtml(LABELS[a.category] || a.category || 'News')}</p>
    <h2 id="readerTitle">${escapeHtml(a.title)}</h2>
    <div class="reader-byline">${a.author ? `By ${escapeHtml(a.author)} · ` : ''}${escapeHtml(src.name || '')} · <time datetime="${escapeHtml(a.publishedAt)}">${escapeHtml(fullDate(a.publishedAt))}</time></div>
    ${summary ? `<div class="reader-summary"><strong>✦ AI summary</strong><ul>${summary.bullets.map((b) => `<li>${escapeHtml(b)}</li>`).join('')}</ul></div>` : ''}
    <div class="reader-text">${paragraphs.map((p, i) => `<p${i === 0 ? ' class="lede"' : ''}>${escapeHtml(p)}</p>`).join('') || '<p>No preview text was provided for this story.</p>'}</div>
    ${a.contentTruncated && artUrl ? `<p class="reader-limit">The news provider only shares a short preview of this story. <a href="${escapeHtml(artUrl)}" target="_blank" rel="noopener noreferrer">Read the full article on ${escapeHtml(src.name || 'the source site')} ↗</a></p>` : ''}`;

  if (artUrl) {
    el.readerOriginal.href = artUrl;
    el.readerOriginal.hidden = false;
    el.readerOriginal.textContent = `Read at ${src.name || 'source'} ↗`;
  } else el.readerOriginal.hidden = true;
  renderReaderButtons();
}

function closeReader() {
  if (el.reader.open) el.reader.close();
}

function openPanel(id) {
  ['sourcesPanel', 'libraryPanel'].forEach((p) => {
    $(`#${p}`).hidden = p !== id;
    $(`[aria-controls="${p}"]`).setAttribute('aria-expanded', String(p === id));
  });
  el.scrim.hidden = false;
  if (id === 'sourcesPanel') renderSources();
  if (id === 'libraryPanel') {
    renderLibrary();
    loadLibrary();
  }
  $(`#${id} [data-close-panel]`).focus();
}

function closePanels() {
  ['sourcesPanel', 'libraryPanel'].forEach((p) => {
    $(`#${p}`).hidden = true;
    $(`[aria-controls="${p}"]`).setAttribute('aria-expanded', 'false');
  });
  el.scrim.hidden = true;
}

function renderSources() {
  const list = currentArticles();
  const map = new Map();
  for (const a of list) {
    const name = a.source?.name || 'Unknown';
    const s = map.get(name) || { name, domain: a.source?.domain, url: a.source?.url, count: 0 };
    s.count++;
    map.set(name, s);
  }
  const rows = [...map.values()].sort((x, y) => y.count - x.count || x.name.localeCompare(y.name));
  const ul = $('#sourceList');
  ul.innerHTML = `
    <li><button class="source-row ${state.sourceFilter ? '' : 'active'}" data-source="">
      <span class="source-avatar" style="--hue:20">∗</span>
      <span><span class="source-name">All sources</span><span class="source-domain">${rows.length} outlet${rows.length === 1 ? '' : 's'} in ${escapeHtml(LABELS[state.category])}</span></span>
      <span class="source-count">${list.length}</span></button></li>
    ${rows
      .map((s) => {
        const hue = hueOf(s.name);
        const url = safeUrl(s.url);
        return `<li><button class="source-row ${state.sourceFilter === s.name ? 'active' : ''}" data-source="${escapeHtml(s.name)}">
          <span class="source-avatar" style="--hue:${hue}">${escapeHtml(initials(s.name))}</span>
          <span><span class="source-name">${escapeHtml(s.name)}</span><span class="source-domain">${url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer" data-visit>${escapeHtml(s.domain || url)} ↗</a>` : escapeHtml(s.domain || '')}</span></span>
          <span class="source-count">${s.count}</span></button></li>`;
      })
      .join('')}`;

  const box = $('#providerBox');
  if (state.mode === 'demo') {
    box.innerHTML = 'Data: <strong>demo dataset</strong> with fictional outlets. Add an API key for live news from <a href="https://newsapi.org" target="_blank" rel="noopener noreferrer">NewsAPI.org</a> or <a href="https://gnews.io" target="_blank" rel="noopener noreferrer">GNews</a>.';
  } else {
    box.innerHTML = `Headlines gathered via ${state.providers
      .map((p) => (p.homepage ? `<a href="${escapeHtml(p.homepage)}" target="_blank" rel="noopener noreferrer">${escapeHtml(p.name)}</a>` : escapeHtml(p.name)))
      .join(' and ')}. Each story links back to its original publisher.`;
  }
}

async function loadLibrary() {
  try {
    state.library = await api('/library');
    refreshLibraryViews();
  } catch (err) {
    console.error(err);
  }
}

function renderLibrary() {
  const { history, bookmarks, store: kind } = state.library;
  $('#bmCount').textContent = bookmarks.length ? `(${bookmarks.length})` : '';
  $('#histCount').textContent = history.length ? `(${history.length})` : '';
  $$('#libraryTabs [data-lib]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.lib === state.libTab)));
  const items = state.libTab === 'history' ? history : bookmarks;
  $('#clearHistory').hidden = state.libTab !== 'history' || !history.length;
  $('#storeTag').textContent = kind === 'mongodb' ? 'Synced to MongoDB' : kind === 'memory' ? 'Stored in server memory' : '';
  const ul = $('#libraryList');
  if (!items.length) {
    ul.innerHTML = `<li class="lib-empty">${state.libTab === 'history' ? 'Stories you add to history will show up here.' : 'Bookmark stories to read them later.'}</li>`;
    return;
  }
  ul.innerHTML = items
    .map((s) => {
      const img = safeUrl(s.image);
      const when = state.libTab === 'history' ? `Added ${timeAgo(s.at)}` : timeAgo(s.publishedAt);
      return `<li class="lib-item" data-id="${escapeHtml(s.articleId)}">
        <span class="lib-thumb">${escapeHtml(initials(s.source?.name))}${img ? `<img src="${escapeHtml(img)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">` : ''}</span>
        <button class="lib-open" data-open="${escapeHtml(s.articleId)}"><span class="lib-title">${escapeHtml(s.title)}</span><span class="lib-meta">${escapeHtml(s.source?.name || '')} · ${escapeHtml(when)}</span></button>
        <button class="icon-btn lib-remove" data-remove="${escapeHtml(s.articleId)}" aria-label="Remove">×</button>
      </li>`;
    })
    .join('');
}

el.feed.addEventListener('click', (e) => {
  const card = e.target.closest('.card[data-id]');
  if (!card) return;
  const id = card.dataset.id;
  const a = state.articles.get(id);
  if (e.target.closest('.source-tag')) return setSourceFilter(state.sourceFilter === card.dataset.source ? null : card.dataset.source);
  if (e.target.closest('.btn-summarize')) return toggleSummary(id);
  if (e.target.closest('.bm-btn')) return toggleBookmark(a);
  openReader(a);
});

el.feed.addEventListener('keydown', (e) => {
  if (e.key !== 'Enter' || !e.target.matches('.card[data-id]')) return;
  openReader(state.articles.get(e.target.dataset.id));
});

$('#tabs').addEventListener('click', (e) => {
  const t = e.target.closest('.tab');
  if (t) setCategory(t.dataset.category);
});
$('#tabs').addEventListener('keydown', (e) => {
  if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
  const tabs = $$('#tabs .tab');
  const i = tabs.findIndex((t) => t.dataset.category === state.category);
  const next = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
  next.focus();
  setCategory(next.dataset.category);
});

$('#themeToggle').addEventListener('click', () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'));
$('#clearFilter').addEventListener('click', () => setSourceFilter(null));

$('#sourcesBtn').addEventListener('click', () => ($('#sourcesPanel').hidden ? openPanel('sourcesPanel') : closePanels()));
$('#libraryBtn').addEventListener('click', () => ($('#libraryPanel').hidden ? openPanel('libraryPanel') : closePanels()));
el.scrim.addEventListener('click', closePanels);
$$('[data-close-panel]').forEach((b) => b.addEventListener('click', closePanels));

$('#sourceList').addEventListener('click', (e) => {
  if (e.target.closest('[data-visit]')) return;
  const row = e.target.closest('.source-row');
  if (!row) return;
  const name = row.dataset.source || null;
  setSourceFilter(name === state.sourceFilter ? null : name);
  if (name) closePanels();
});

$('#libraryTabs').addEventListener('click', (e) => {
  const b = e.target.closest('[data-lib]');
  if (!b) return;
  state.libTab = b.dataset.lib;
  renderLibrary();
});

$('#libraryList').addEventListener('click', async (e) => {
  const rm = e.target.closest('[data-remove]');
  const open = e.target.closest('[data-open]');
  if (rm) {
    const id = rm.dataset.remove;
    try {
      state.library = await api(`/library/${state.libTab === 'history' ? 'history' : 'bookmarks'}/${encodeURIComponent(id)}`, { method: 'DELETE' });
    } catch (err) {
      toast(err.message);
    }
    refreshLibraryViews();
  } else if (open) {
    const id = open.dataset.open;
    const snap = [...state.library.bookmarks, ...state.library.history].find((s) => s.articleId === id);
    const a = state.articles.get(id) || (snap && fromSnapshot(snap));
    if (a) {
      if (!state.articles.has(id)) state.articles.set(id, a);
      closePanels();
      openReader(a);
    }
  }
});

$('#clearHistory').addEventListener('click', async () => {
  try {
    state.library = await api('/library/history', { method: 'DELETE' });
    toast('History cleared');
  } catch (err) {
    toast(err.message);
  }
  refreshLibraryViews();
});

$('#readerClose').addEventListener('click', closeReader);
el.reader.addEventListener('click', (e) => {
  if (e.target === el.reader) closeReader();
});
el.reader.addEventListener('close', () => {
  document.body.classList.remove('no-scroll');
  const id = state.current?.id;
  state.current = null;
  if (id) cardOf(id)?.focus({ preventScroll: true });
});
el.readerHistory.addEventListener('click', () => state.current && toggleHistory(state.current));
el.readerBookmark.addEventListener('click', () => state.current && toggleBookmark(state.current));
el.readerSummarize.addEventListener('click', () => state.current && toggleSummary(state.current.id));
$('#readingTheme').addEventListener('click', (e) => {
  const b = e.target.closest('[data-rt]');
  if (!b) return;
  state.readingTheme = b.dataset.rt;
  store.set('cf.readingTheme', b.dataset.rt);
  applyReadingTheme(b.dataset.rt);
});
$('#fontDown').addEventListener('click', () => {
  state.fontScale = Math.max(0.85, +(state.fontScale - 0.08).toFixed(2));
  applyFontScale();
});
$('#fontUp').addEventListener('click', () => {
  state.fontScale = Math.min(1.45, +(state.fontScale + 0.08).toFixed(2));
  applyFontScale();
});

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !el.scrim.hidden && !el.reader.open) closePanels();
});

window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (e) => {
  if (!store.get('cf.theme')) applyTheme(e.matches ? 'dark' : 'light', false);
});

new IntersectionObserver((entries) => entries.some((en) => en.isIntersecting) && loadMore(), { rootMargin: '700px 0px' }).observe(el.sentinel);

setInterval(() => $$('.card time', el.feed).forEach((t) => (t.textContent = timeAgo(t.dateTime))), 60000);

$$('#tabs .tab').forEach((t) => t.setAttribute('aria-selected', String(t.dataset.category === state.category)));
applyTheme(document.documentElement.dataset.theme || 'light', false);
updateHeader();
loadLibrary();
loadMore();
