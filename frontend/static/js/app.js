// ─── CONFIG ───────────────────────────────────────────────────────────────────
const API = '/api';
let POET_NAME = 'Famous poet'; // Will be loaded from API

// ─── I18N ─────────────────────────────────────────────────────────────────────
const LANGS = ['en', 'ru', 'es', 'fr'];
const I18N = {}; // filled by loadI18n() from /static/i18n/<lang>.json

async function loadI18n() {
  await Promise.all(LANGS.map(async lang => {
    try {
      const res = await fetch(`/static/i18n/${lang}.json`);
      if (res.ok) I18N[lang] = await res.json();
    } catch (e) {
      console.error('Failed to load language', lang, e);
    }
  }));
}

let currentLang = (() => {
  const stored = localStorage.getItem('lang');
  const browser = (navigator.language || '').toLowerCase();
  const detected = browser.startsWith('ru')
    ? 'ru'
    : browser.startsWith('es')
      ? 'es'
      : browser.startsWith('fr')
        ? 'fr'
        : browser.startsWith('en')
          ? 'en'
          : 'ru';
  const initial = stored || detected || 'ru';
  return LANGS.includes(initial) ? initial : 'ru';
})();

function t(key, vars = {}) {
  const dict = I18N[currentLang] || I18N.ru || {};
  let str = dict[key] || (I18N.ru || {})[key] || (I18N.en || {})[key] || key;
  // Always include poet name in variables
  const allVars = { poet: POET_NAME, ...vars };
  Object.keys(allVars).forEach(k => {
    str = str.replace(new RegExp(`\\{${k}\\}`, 'g'), allVars[k]);
  });
  return str;
}

function applyTranslations() {
  document.querySelectorAll('[data-i18n]').forEach(el => {
    el.textContent = t(el.dataset.i18n);
  });
  document.querySelectorAll('[data-i18n-html]').forEach(el => {
    el.innerHTML = t(el.dataset.i18nHtml);
  });
}

function updateLangUI() {
  const select = document.getElementById('lang-select');
  if (!select) return;
  select.value = currentLang;
}

function setLanguage(lang, rerender = true) {
  if (!LANGS.includes(lang)) return;
  currentLang = lang;
  localStorage.setItem('lang', lang);
  document.documentElement.lang = lang;
  applyTranslations();
  updateLangUI();
  if (rerender) handleRoute();
}

function initLanguage() {
  setLanguage(currentLang, false);
  const select = document.getElementById('lang-select');
  if (select) {
    select.addEventListener('change', e => setLanguage(e.target.value));
  }
}

// ─── STATE ────────────────────────────────────────────────────────────────────
let token = localStorage.getItem('token') || null;
let currentTag = null;
let editingPoemId = null;

// ─── CONFIG LOADER ────────────────────────────────────────────────────────────
async function loadConfig() {
  try {
    const res = await fetch(API + '/config');
    if (res.ok) {
      const config = await res.json();
      POET_NAME = config.poet_name || 'Famous poet';
    }
  } catch (err) {
    console.warn('Failed to load config, using default poet name', err);
  }
}

// ─── INIT ─────────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', async () => {
  await Promise.all([loadConfig(), loadI18n()]);
  initLanguage();
  updateAuthUI();
  handleRoute();
  window.addEventListener('popstate', handleRoute);
});

// ─── ROUTING ──────────────────────────────────────────────────────────────────
function handleRoute() {
  const { page, param } = parseRoute(location.pathname);
  navigate(page, false, param);
}

function navigate(page, push = true, param = null) {
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.nav-links a').forEach(a => a.classList.remove('active'));

  const pageEl = document.getElementById(`page-${page}`);
  if (!pageEl) return;
  pageEl.classList.add('active');

  const link = document.querySelector(`.nav-links a[data-page="${page}"]`);
  if (link) link.classList.add('active');

  if (push) {
    const url = routeUrl(page, param);
    // opening the form that is already in the address bar (e.g. after restoring a version) adds no history entry
    if (url !== location.pathname) history.pushState({page, param}, '', url);
  }

  window.scrollTo(0, 0);

  if (page === 'home') loadHome();
  else if (page === 'poems') loadPoems();
  else if (page === 'poem') loadPoem(param);
  else if (page === 'about') loadAbout();
  else if (page === 'admin') {
    if (!token) { showLoginModal(); return; }
    loadAdminPoems();
    loadAboutForm();
    if (param === 'new') showPoemForm();
    else if (param) openPoemById(param);
    else hidePoemForm();
  }
}

// ─── API HELPERS ──────────────────────────────────────────────────────────────
async function apiFetch(path, opts = {}) {
  const headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const res = await fetch(API + path, { ...opts, headers });
  if (res.status === 401 && token) logout();  // expired/invalid token: back to home, log in again
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || res.statusText);
  }
  if (res.status === 204) return null;
  return res.json();
}

// ─── AUTH ─────────────────────────────────────────────────────────────────────
async function login(e) {
  e.preventDefault();
  const user = document.getElementById('login-user').value;
  const pass = document.getElementById('login-pass').value;
  const err = document.getElementById('login-error');
  err.textContent = '';
  try {
    const body = new URLSearchParams({ username: user, password: pass });
    const res = await fetch(API + '/auth/login', { method: 'POST', body });
    if (!res.ok) throw new Error(t('auth.invalid'));
    const data = await res.json();
    token = data.access_token;
    localStorage.setItem('token', token);
    updateAuthUI();
    closeModal();
    toast(t('auth.welcome'));
    if (location.pathname.startsWith('/admin')) handleRoute(); else navigate('admin');
  } catch (e) {
    err.textContent = e.message;
  }
}

function logout() {
  token = null;
  localStorage.removeItem('token');
  updateAuthUI();
  navigate('home');
  toast(t('auth.loggedOut'));
}

function updateAuthUI() {
  const isLoggedIn = !!token;
  document.getElementById('nav-login-btn').style.display = isLoggedIn ? 'none' : '';
  document.getElementById('nav-logout-btn').style.display = isLoggedIn ? '' : 'none';
  document.getElementById('nav-admin-link').style.display = isLoggedIn ? '' : 'none';
}

// ─── HOME ─────────────────────────────────────────────────────────────────────
async function loadHome() {
  try {
    const [poemsData, favData] = await Promise.all([
      apiFetch('/poems?limit=6'),
      apiFetch('/poems?favorites=true&limit=10')
    ]);
    const favs = favData.poems || [];
    document.getElementById('favorites-section').style.display = favs.length ? '' : 'none';
    document.getElementById('home-favorites').innerHTML = favs.map(renderPoemCard).join('');
    const poems = poemsData.poems || [];
    const container = document.getElementById('home-poems');
    if (!poems.length) {
      container.innerHTML = `<p style="color:var(--muted);font-style:italic;font-size:1rem">${t('poems.noneHome')}</p>`;
      return;
    }
    container.innerHTML = poems.map(renderPoemCard).join('');
  } catch(e) { console.error(e); }
}

// ─── POEMS LIST ───────────────────────────────────────────────────────────────
async function loadPoems(tag = null, page = 1) {
  currentTag = tag;
  try {
    const tagParam = tag ? `&tag=${encodeURIComponent(tag)}` : '';
    const [poemsData, allTags] = await Promise.all([
      apiFetch(`/poems?page=${page}&limit=10${tagParam}`),
      apiFetch('/poems/tags')
    ]);

    const poems = poemsData.poems || [];
    const total = poemsData.total || 0;
    const totalPages = poemsData.total_pages || 1;
    const currentPage = poemsData.page || 1;

    // Render tags bar
    const tagsBar = document.getElementById('tags-bar');
    tagsBar.innerHTML = [
      `<button class="tag-filter ${!tag ? 'active' : ''}" onclick="loadPoems(null, 1)">${t('poems.all')}</button>`,
      ...allTags.map(tg =>
        `<button class="tag-filter ${tag === tg.name ? 'active' : ''}" onclick="loadPoems('${esc(tg.name)}', 1)">${esc(tg.name)} <span style="opacity:.6">(${tg.count})</span></button>`
      )
    ].join('');

    // Render poem cards
    const list = document.getElementById('poems-list');
    if (!poems.length) {
      list.innerHTML = `<p style="color:var(--muted);font-style:italic;padding:3rem 0">${t('poems.none')}</p>`;
      return;
    }
    list.innerHTML = poems.map(renderPoemCard).join('');

    // Render pagination
    renderPagination(currentPage, totalPages, tag);
  } catch(e) { console.error(e); }
}

function renderPagination(currentPage, totalPages, tag) {
  const paginationContainer = document.getElementById('pagination');
  if (!paginationContainer) {
    // Create pagination container if it doesn't exist
    const list = document.getElementById('poems-list');
    const container = document.createElement('div');
    container.id = 'pagination';
    container.className = 'pagination';
    list.parentNode.insertBefore(container, list.nextSibling);
  }

  const pagination = document.getElementById('pagination');

  if (totalPages <= 1) {
    pagination.innerHTML = '';
    return;
  }

  let pages = [];

  // Previous button
  if (currentPage > 1) {
    pages.push(`<button class="page-btn" onclick="loadPoems(${tag ? `'${esc(tag)}'` : 'null'}, ${currentPage - 1})">←</button>`);
  }

  // Page numbers
  const maxVisible = 5;
  let startPage = Math.max(1, currentPage - Math.floor(maxVisible / 2));
  let endPage = Math.min(totalPages, startPage + maxVisible - 1);

  if (endPage - startPage < maxVisible - 1) {
    startPage = Math.max(1, endPage - maxVisible + 1);
  }

  if (startPage > 1) {
    pages.push(`<button class="page-btn" onclick="loadPoems(${tag ? `'${esc(tag)}'` : 'null'}, 1)">1</button>`);
    if (startPage > 2) {
      pages.push(`<span class="page-ellipsis">...</span>`);
    }
  }

  for (let i = startPage; i <= endPage; i++) {
    const active = i === currentPage ? 'active' : '';
    pages.push(`<button class="page-btn ${active}" onclick="loadPoems(${tag ? `'${esc(tag)}'` : 'null'}, ${i})">${i}</button>`);
  }

  if (endPage < totalPages) {
    if (endPage < totalPages - 1) {
      pages.push(`<span class="page-ellipsis">...</span>`);
    }
    pages.push(`<button class="page-btn" onclick="loadPoems(${tag ? `'${esc(tag)}'` : 'null'}, ${totalPages})">${totalPages}</button>`);
  }

  // Next button
  if (currentPage < totalPages) {
    pages.push(`<button class="page-btn" onclick="loadPoems(${tag ? `'${esc(tag)}'` : 'null'}, ${currentPage + 1})">→</button>`);
  }

  pagination.innerHTML = pages.join('');
}

// ─── SINGLE POEM ──────────────────────────────────────────────────────────────
async function loadPoem(uuid) {
  const container = document.getElementById('poem-detail');
  container.innerHTML = `<p style="padding:4rem 0;color:var(--muted);font-style:italic">${t('poems.loading')}</p>`;
  try {
    const poem = await apiFetch(`/poems/uuid/${uuid}`);
    const comments = await apiFetch(`/comments/${poem.id}`);

    const adminActions = token ? `
      <div class="poem-admin-actions">
        <button class="btn-secondary" onclick="openEditPoem(${poem.id})">${t('admin.edit')}</button>
        <button class="btn-danger" onclick="deletePoem(${poem.id})">${t('admin.delete')}</button>
      </div>` : '';

    const imageBlock = poem.image_url
      ? `<img class="poem-image" src="${esc(poem.image_url)}" alt="${esc(poem.title || t('poems.untitled'))}">`
      : '';

    const layoutClass = poem.image_url ? 'poem-layout' : 'poem-layout no-image';

    container.innerHTML = `
      <div class="poem-back" onclick="navigate('poems')">${t('poems.back')}</div>
      <div class="${layoutClass}">
        ${imageBlock}
        <div class="poem-text">
          ${favoriteStar(poem)}
          <h1 class="poem-full-title ${!poem.title ? 'untitled' : ''}">${poem.title || t('poems.untitled')}</h1>
          <div class="poem-full-meta">
            ${poem.tags.map(tg => `<span class="tag" onclick="navigate('poems');setTimeout(()=>loadPoems('${esc(tg)}', 1),50)">${esc(tg)}</span>`).join('')}
            <span class="poem-date">${fmtDateTime(poem.created_at)}</span>
          </div>
          <div class="poem-body">${esc(poem.body)}</div>
          ${adminActions}
        </div>
      </div>
      <div class="comments-section">
        <h3>${t('comments.title', { count: comments.length })}</h3>
        <div id="comments-list">${renderComments(comments, poem.id)}</div>
        <form class="comment-form" onsubmit="addComment(event, ${poem.id})">
          <input type="text" id="comment-author" placeholder="${t('comments.namePlaceholder')}" maxlength="80">
          <textarea id="comment-body" rows="3" placeholder="${t('comments.bodyPlaceholder')}" required></textarea>
          <button class="btn-primary" type="submit">${t('comments.post')}</button>
        </form>
      </div>
    `;
  } catch(e) {
    container.innerHTML = `<p style="padding:4rem;color:var(--muted)">${t('poems.notFound')}</p>`;
  }
}

function renderComments(comments, poemId) {
  if (!comments.length) return `<p style="color:var(--muted);font-style:italic;font-size:.95rem;margin-bottom:1.5rem">${t('comments.empty')}</p>`;
  return comments.map(c => `
    <div class="comment" id="comment-${c.id}">
      <div class="comment-author">${esc(c.author)}</div>
      <div class="comment-body">${esc(c.body)}</div>
      <div class="comment-date">${fmtDateTime(c.created_at)}</div>
      ${token ? `<span class="comment-delete" onclick="deleteComment(${c.id}, ${poemId})">✕</span>` : ''}
    </div>
  `).join('');
}

async function addComment(e, poemId) {
  e.preventDefault();
  const author = document.getElementById('comment-author').value.trim() || t('comments.anonymous');
  const body = document.getElementById('comment-body').value.trim();
  if (!body) return;
  try {
    await apiFetch(`/comments/${poemId}`, {
      method: 'POST',
      body: JSON.stringify({ author, body })
    });
    document.getElementById('comment-author').value = '';
    document.getElementById('comment-body').value = '';
    const comments = await apiFetch(`/comments/${poemId}`);
    document.getElementById('comments-list').innerHTML = renderComments(comments, poemId);
    toast(t('comments.posted'));
  } catch(e) { toast(t('comments.postError'), true); }
}

async function deleteComment(commentId, poemId) {
  console.log('[Comment] Deleting comment:', commentId, 'from poem:', poemId);
  if (!confirm(t('comments.deleteConfirm'))) return;
  try {
    await apiFetch(`/comments/${commentId}`, { method: 'DELETE' });
    if (!poemId) {
      console.warn('[Comment] poemId is undefined!');
      return;
    }
    const comments = await apiFetch(`/comments/${poemId}`);
    document.getElementById('comments-list').innerHTML = renderComments(comments, poemId);
    toast(t('comments.deleted'));
  } catch(e) {
    console.error('[Comment] Error:', e);
    toast(t('generic.error'), true);
  }
}

async function deleteCommentFromAdmin(commentId) {
  console.log('[Admin] Deleting comment:', commentId);
  if (!confirm(t('comments.deleteConfirm'))) return;
  try {
    console.log('[Admin] Sending DELETE request for comment:', commentId);
    const response = await apiFetch(`/comments/${commentId}`, { method: 'DELETE' });
    console.log('[Admin] Delete response:', response);
    toast(t('comments.deleted'));
    console.log('[Admin] Reloading comments list...');
    await loadAdminComments();
    console.log('[Admin] Comments list reloaded');
  } catch(e) {
    console.error('[Admin] Error deleting comment:', e);
    toast(t('generic.error'), true);
  }
}

// ─── ABOUT ────────────────────────────────────────────────────────────────────
async function loadAbout() {
  try {
    const data = await apiFetch('/about');
    const container = document.getElementById('about-content');
    const photo = data.photo_url
      ? `<img src="${esc(data.photo_url)}" class="about-photo" alt="${esc(data.name)}">`
      : '';
    const editBtn = token
      ? `<button class="btn-secondary about-edit-btn" onclick="navigate('admin');setTimeout(()=>adminTab('about'),100)">${t('about.edit')}</button>`
      : '';
    container.innerHTML = `
      ${photo}
      <h1 class="about-name">${esc(data.name)}</h1>
      <div class="about-bio">${esc(data.bio)}</div>
      ${editBtn}
    `;
  } catch(e) { console.error(e); }
}

// ─── ADMIN ────────────────────────────────────────────────────────────────────
function adminTab(name) {
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.querySelectorAll('.admin-panel').forEach(p => p.style.display = 'none');
  event.target.classList.add('active');
  document.getElementById(`admin-${name}`).style.display = '';
  if (name === 'comments') {
    loadAdminComments();
  }
}

// Admin poems list
async function loadAdminPoems() {
  try {
    const poemsData = await apiFetch('/poems?limit=1000');
    const poems = poemsData.poems || [];
    const list = document.getElementById('admin-poems-list');
    if (!poems.length) {
      list.innerHTML = `<p style="color:var(--muted);font-style:italic;padding:1rem 0">${t('admin.none')}</p>`;
      return;
    }
    list.innerHTML = poems.map(p => `
      <div class="admin-poem-item ${p.is_draft ? 'admin-poem-item-draft' : ''}">
        ${p.is_draft ? `<span class="admin-poem-draft-badge">${t('admin.draft')}</span>` : ''}
        <span class="admin-poem-item-title ${!p.title ? '' : ''}">${p.title || `<em>${t('poems.untitledShort')}</em>`}</span>
        <div class="admin-poem-item-tags">${p.tags.map(tg => `<span class="tag">${esc(tg)}</span>`).join('')}</div>
        <div class="admin-poem-item-actions">
          <button class="btn-secondary" onclick="openEditPoem(${p.id})">${t('admin.edit')}</button>
          <button class="btn-danger" onclick="deletePoem(${p.id})">${t('admin.delete')}</button>
        </div>
      </div>
    `).join('');
  } catch(e) { console.error(e); }
}

// Admin comments list
async function loadAdminComments() {
  try {
    console.log('[Admin] Loading all comments...');
    const comments = await apiFetch('/comments/admin/all');
    console.log('[Admin] Loaded comments:', comments.length);
    const list = document.getElementById('admin-comments-list');
    if (!comments.length) {
      list.innerHTML = `<p style="color:var(--muted);font-style:italic;padding:1rem 0">${t('admin.comments.none')}</p>`;
      return;
    }
    list.innerHTML = comments.map(c => `
      <div class="admin-comment-item">
        <div class="admin-comment-header">
          <span class="admin-comment-author">${esc(c.author)}</span>
          <span class="admin-comment-date">${fmtDateTime(c.created_at)}</span>
        </div>
        <div class="admin-comment-body">${esc(c.body)}</div>
        <div class="admin-comment-footer">
          <a href="/poems/${c.poem_uuid}" onclick="navigate('poems');setTimeout(()=>loadPoem('${c.poem_uuid}'),100)" class="admin-comment-poem-link">
            📖 ${esc(c.poem_title)} →
          </a>
          <button class="btn-danger btn-small" onclick="deleteCommentFromAdmin(${c.id})">${t('admin.delete')}</button>
        </div>
      </div>
    `).join('');
    console.log('[Admin] Comments list updated');
  } catch(e) {
    console.error('[Admin] Error loading comments:', e);
  }
}

// Show new poem form
function showPoemForm(poem = null) {
  editingPoemId = poem ? poem.id : null;
  const form = document.getElementById('admin-poem-form');
  const imagePreview = poem?.image_url
    ? `<div class="poem-image-preview"><img src="${esc(poem.image_url)}" alt="${esc(poem.title || t('poems.untitled'))}"></div>`
    : '';
  const removeBtn = poem?.image_url
    ? `<button class="btn-danger btn-small" type="button" onclick="removePoemImage()">${t('admin.form.imageRemove')}</button>`
    : '';
  form.style.display = '';
  form.innerHTML = `
    <div class="poem-form">
      <div id="pf-draft-notice"></div>
      <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 1.5rem;">
        <h3 style="font-family:'IM Fell English',serif;font-size:1.4rem;margin:0">${poem ? t('admin.editPoemTitle') : t('admin.newPoemTitle')}</h3>
        <label style="display: flex; align-items: center; gap: 0.5rem; margin: 0; font-family: 'Montserrat', sans-serif; font-size: 0.7rem; font-weight: 500; letter-spacing: 0.1em; text-transform: uppercase; color: var(--muted); width: 20%;">
          <input type="checkbox" id="pf-draft" style="width: 20%; min-width: 18px;" ${poem?.is_draft ? 'checked' : ''}>
          <span style="width: 80%;">${t('admin.form.draftLabel')}</span>
        </label>
      </div>
        </label>
      </div>
      <label>${t('admin.form.titleLabel')}
        <input type="text" id="pf-title" value="${esc(poem?.title || '')}" placeholder="${t('admin.form.titlePlaceholder')}">
      </label>
      <label>${t('admin.form.bodyLabel')}
        <textarea id="pf-body" rows="12" placeholder="${t('admin.form.bodyPlaceholder')}" required>${esc(poem?.body || '')}</textarea>
      </label>
      <label>${t('admin.form.tagsLabel')}
        <input type="text" id="pf-tags" value="${esc((poem?.tags || []).join(', '))}" placeholder="${t('admin.form.tagsPlaceholder')}">
      </label>
      <label>${t('admin.form.imageLabel')}
        <input type="file" id="pf-image" accept="image/jpeg,image/png" onchange="previewPoemImage(event)">
      </label>
      <div id="pf-image-preview">${imagePreview}</div>
      ${removeBtn}
      ${editingPoemId ? `<button class="btn-secondary btn-small" type="button" onclick="showVersionHistory(${editingPoemId})" data-i18n="admin.versions.button">📜 Version History</button>` : ''}
      ${renderAiPanel(editingPoemId)}
      <div class="poem-form-actions">
        <button class="btn-primary" onclick="savePoem()">${poem ? t('admin.form.save') : t('admin.form.publish')}</button>
        <button class="btn-secondary" onclick="cancelPoemForm()">${t('admin.form.cancel')}</button>
      </div>
    </div>
  `;
  initFormDraft(poem);
  if (editingPoemId) { refreshAiUsage(); loadAiFix(editingPoemId); loadAiCritique(editingPoemId); }
  form.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

// ─── FORM DRAFT AUTOSAVE (browser localStorage; the image file is not kept) ───
let poemFormBase = null;  // form values of the stored poem; a draft is kept only while the form differs
let draftTimer = null;

function readFormValues() {
  return {
    title: document.getElementById('pf-title').value,
    body: document.getElementById('pf-body').value,
    tags: document.getElementById('pf-tags').value,
    is_draft: document.getElementById('pf-draft').checked ? 1 : 0,
  };
}

function scheduleDraftSave() {
  clearTimeout(draftTimer);
  const id = editingPoemId;
  draftTimer = setTimeout(() => {
    if (document.getElementById('pf-title') && id === editingPoemId) syncDraft(localStorage, id, readFormValues(), poemFormBase);
  }, 500);
}

function initFormDraft(poem) {
  clearTimeout(draftTimer);
  poemFormBase = { title: poem?.title || '', body: poem?.body || '', tags: (poem?.tags || []).join(', '), is_draft: poem?.is_draft ? 1 : 0 };
  const saved = loadDraft(localStorage, editingPoemId);
  if (saved && !formValuesEqual(saved, poemFormBase)) {
    document.getElementById('pf-title').value = saved.title ?? '';
    document.getElementById('pf-body').value = saved.body ?? '';
    document.getElementById('pf-tags').value = saved.tags ?? '';
    document.getElementById('pf-draft').checked = !!Number(saved.is_draft);
    document.getElementById('pf-draft-notice').innerHTML = `
      <p style="margin:0 0 1rem;padding:0.6rem 0.9rem;border:1px solid var(--border);font-size:0.85rem">
        ${esc(t('admin.form.draftRestored', { date: new Date(saved.savedAt).toLocaleString() }))}
        <button class="btn-secondary btn-small" type="button" onclick="discardFormDraft()">${t('admin.form.draftDiscard')}</button>
      </p>`;
  } else if (saved) {
    clearDraft(localStorage, editingPoemId);
  }
  ['pf-title', 'pf-body', 'pf-tags'].forEach(id => document.getElementById(id).addEventListener('input', scheduleDraftSave));
  document.getElementById('pf-draft').addEventListener('change', scheduleDraftSave);
}

function discardFormDraft() {
  clearTimeout(draftTimer);
  clearDraft(localStorage, editingPoemId);
  if (editingPoemId) openPoemById(editingPoemId); else showPoemForm();
}

function cancelPoemForm() {
  clearTimeout(draftTimer);
  clearDraft(localStorage, editingPoemId);
  closePoemForm();
}

function hidePoemForm() {
  document.getElementById('admin-poem-form').style.display = 'none';
  editingPoemId = null;
}

function closePoemForm() {
  hidePoemForm();
  if (location.pathname !== '/admin') history.pushState({page: 'admin', param: null}, '', '/admin');
}

async function openPoemById(id) {
  try {
    showPoemForm(await apiFetch(`/poems/${id}`));
  } catch (e) {
    toast(t('admin.loadError'), true);
    closePoemForm();
  }
}

function openEditPoem(id) {
  navigate('admin', true, id);
}

async function savePoem() {
  const title = document.getElementById('pf-title').value.trim();
  const body = document.getElementById('pf-body').value.trim();
  const tagsRaw = document.getElementById('pf-tags').value;
  const tags = tagsRaw.split(',').map(tg => tg.trim()).filter(Boolean);
  const is_draft = document.getElementById('pf-draft').checked ? 1 : 0;
  const imageFile = document.getElementById('pf-image').files[0];
  if (!body) { toast(t('admin.form.bodyRequired'), true); return; }
  if (imageFile) {
    if (!['image/jpeg', 'image/png'].includes(imageFile.type)) {
      toast(t('admin.form.imageTypeError'), true);
      return;
    }
    if (imageFile.size > 1024 * 1024) {
      toast(t('admin.form.imageTooLarge'), true);
      return;
    }
  }
  try {
    let poem;
    if (editingPoemId) {
      poem = await apiFetch(`/poems/${editingPoemId}`, {
        method: 'PUT',
        body: JSON.stringify({ title, body, tags, is_draft })
      });
      toast(t('admin.poemUpdated'));
    } else {
      poem = await apiFetch('/poems', {
        method: 'POST',
        body: JSON.stringify({ title, body, tags, is_draft })
      });
      toast(t('admin.poemPublished'));
    }

    if (imageFile) {
      try {
        await uploadPoemImage(poem.id, imageFile);
      } catch (e) {
        toast(t('admin.form.imageUploadError'), true);
      }
    }

    clearTimeout(draftTimer);
    clearDraft(localStorage, editingPoemId);
    closePoemForm();
    loadAdminPoems();
  } catch(e) { toast(t('admin.saveError'), true); }
}

async function uploadPoemImage(poemId, file) {
  const formData = new FormData();
  formData.append('file', file);
  const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
  const res = await fetch(API + `/poems/${poemId}/image`, {
    method: 'POST',
    headers,
    body: formData
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

async function removePoemImage() {
  const preview = document.getElementById('pf-image-preview');
  if (!editingPoemId) {
    document.getElementById('pf-image').value = '';
    preview.innerHTML = '';
    return;
  }
  try {
    await apiFetch(`/poems/${editingPoemId}/image`, { method: 'DELETE' });
    preview.innerHTML = '';
  } catch (e) {
    toast(t('admin.form.imageDeleteError'), true);
  }
}

async function deletePoem(poemId) {
  if (!confirm(t('admin.deleteConfirm'))) return;

  try {
    await apiFetch(`/poems/${poemId}`, { method: 'DELETE' });
    toast(t('admin.deleted'));
    loadAdminPoems();
  } catch(e) {
    toast(t('admin.deleteError'), true);
  }
}

// Version history
async function showVersionHistory(poemId) {
  try {
    const data = await apiFetch(`/poems/${poemId}/versions`);
    const modal = document.createElement('div');
    modal.className = 'version-history-modal';
    modal.innerHTML = `
      <div class="modal version-history" style="display: block; top: 50%; left: 50%; transform: translate(-50%, -50%); max-width: 600px; max-height: 80vh; overflow-y: auto;">
        <h2 style="font-size:1.3rem;margin-bottom:1.5rem" data-i18n="admin.versions.title">${t('admin.versions.title')}</h2>
        <button class="btn-secondary" style="position:absolute;top:1rem;right:1rem;padding:0.4rem 0.8rem;font-size:0.9rem" onclick="this.closest('.version-history-modal').remove();document.querySelector('.version-history-overlay').remove()">✕</button>
        ${renderVersionsList(data)}
      </div>
    `;

    const overlay = document.createElement('div');
    overlay.className = 'modal-overlay version-history-overlay';
    overlay.style.display = 'block';
    overlay.onclick = () => { modal.remove(); overlay.remove(); };

    document.body.appendChild(overlay);
    document.body.appendChild(modal);
  } catch(e) {
    toast(t('admin.versions.loadError'), true);
  }
}

function renderVersionsList(data) {
  const versions = [data.current_version, ...data.history];
  return `
    <div style="display:grid;gap:1rem">
      ${versions.map(v => `
        <div style="border:1px solid var(--border);padding:1rem;border-radius:2px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.8rem">
            <span style="font-weight:500;font-size:0.9rem">Version ${v.version_number}${v.is_current ? ` <span data-i18n="admin.versions.current">(${t('admin.versions.current')})</span>` : ''}</span>
            <span style="font-size:0.8rem;color:var(--muted)">${fmtDateTime(v.created_at)}</span>
          </div>
          <div style="margin-bottom:0.8rem;padding:0.8rem;background:var(--parchment);border-radius:2px;font-size:0.9rem;max-height:120px;overflow-y:auto">
            <strong>${v.title || '— untitled —'}</strong>
            <div style="font-style:italic;color:var(--muted);white-space:pre-wrap;margin-top:0.4rem">${v.body.slice(0, 200)}</div>
          </div>
          ${!v.is_current ? `<button class="btn-secondary btn-small" onclick="restoreVersion(${data.poem_id}, ${v.version_number})" data-i18n="admin.versions.restore">${t('admin.versions.restore')}</button>` : `<span style="color:var(--muted);font-size:0.9rem" data-i18n="admin.versions.latest">${t('admin.versions.latest')}</span>`}
        </div>
      `).join('')}
    </div>
  `;
}

async function restoreVersion(poemId, versionNumber) {
  if (!confirm(t('admin.versions.confirmRestore', { version: versionNumber }))) return;

  try {
    const result = await apiFetch(`/poems/${poemId}/restore/${versionNumber}`, { method: 'POST' });
    toast(result.message);
    document.querySelectorAll('.version-history-modal, .version-history-overlay').forEach(el => el.remove());
    openEditPoem(poemId);
  } catch(e) {
    toast(t('admin.versions.restoreError'), true);
  }
}

function previewPoemImage(event) {
  const file = event.target.files[0];
  const preview = document.getElementById('pf-image-preview');
  if (!file) {
    preview.innerHTML = '';
    return;
  }
  const reader = new FileReader();
  reader.onload = () => {
    preview.innerHTML = `<div class="poem-image-preview"><img src="${reader.result}" alt="preview"></div>`;
  };
  reader.readAsDataURL(file);
}


// Export poems to JSON
async function exportPoems() {
  try {
    const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
    const res = await fetch(API + '/poems/export/poems', { headers });
    if (!res.ok) throw new Error('Export failed');
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `poems-export-${new Date().toISOString().split('T')[0]}.zip`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    toast('Exported poems');
  } catch(e) {
    toast('Export failed', true);
    console.error(e);
  }
}

// Export comments to JSON
async function exportComments() {
  try {
    const data = await apiFetch('/poems/export/comments');
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `comments-export-${new Date().toISOString().split('T')[0]}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    toast(`Exported ${data.total} comments`);
  } catch(e) {
    toast('Export failed', true);
    console.error(e);
  }
}

// Show import dialog
function showImportPoems() {
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = 'application/zip,.zip';
  input.onchange = async (e) => {
    const file = e.target.files[0];
    if (!file) return;

    if (!confirm(`Import poems from ${file.name}? This will add them to your collection.`)) {
      return;
    }

    try {
      const formData = new FormData();
      formData.append('file', file);
      const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
      const res = await fetch(API + '/poems/import', {
        method: 'POST',
        headers,
        body: formData
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Import failed');
      }
      const result = await res.json();
      const msg = `Imported ${result.imported_poems} poems and ${result.imported_comments} comments`;
      toast(msg);
      if (result.errors.length > 0) {
        console.warn('Import errors:', result.errors);
      }
      loadAdminPoems();
    } catch(e) {
      toast('Import failed: ' + e.message, true);
      console.error(e);
    }
  };
  input.click();
}


// About form
async function loadAboutForm() {
  try {
    const data = await apiFetch('/about');
    document.getElementById('about-name').value = data.name || '';
    document.getElementById('about-photo').value = data.photo_url || '';
    document.getElementById('about-bio').value = data.bio || '';
  } catch(e) {}
}

async function saveAbout(e) {
  e.preventDefault();

  const name = document.getElementById('about-name').value.trim();
  const photo_url = document.getElementById('about-photo').value.trim() || null;
  const bio = document.getElementById('about-bio').value.trim();

  try {
    await apiFetch('/about', {
      method: 'PUT',
      body: JSON.stringify({
        name: name || null,
        photo_url: photo_url,
        bio: bio || null
      })
    });

    toast(t('about.saved'));
    loadAbout();
  } catch(e) {
    toast(t('about.saveError'), true);
  }
}

// Admin: clickable star. Visitors: read-only star, shown only for favorites. Drafts can't be favorites.
function favoriteStar(p) {
  if (p.is_draft) return '';
  const on = p.is_favorite;
  if (!token) return on ? `<span class="fav-star on" role="img" aria-label="${t('favorites.title')}" title="${t('favorites.title')}">★</span>` : '';
  const label = t(on ? 'favorites.remove' : 'favorites.add');
  return `<button class="fav-star ${on ? 'on' : ''}" onclick="toggleFavorite(${p.id}, ${!on}, '${esc(p.uuid)}')" aria-label="${label}" aria-pressed="${on}" title="${label}">${on ? '★' : '☆'}</button>`;
}

async function toggleFavorite(id, makeFavorite, uuid) {
  try {
    await apiFetch(`/poems/${id}/favorite`, { method: makeFavorite ? 'POST' : 'DELETE' });
    loadPoem(uuid);
  } catch(e) {
    toast(e.message === 'favorites_limit' ? t('favorites.limit') : e.message, true);
  }
}

function renderPoemCard(p) {
  const image = p.image_url
    ? `<div class="poem-card-image"><img src="${esc(p.image_url)}" alt="${esc(p.title || t('poems.untitled'))}"></div>`
    : '';
  const commentBadge = p.comment_count > 0
    ? `<div class="poem-card-comments">${p.comment_count}</div>`
    : '';
  return `
    <div class="poem-card" onclick="navigate('poem', true, '${esc(p.uuid)}')">
      ${commentBadge}
      ${image}
      <div class="poem-card-title ${!p.title ? 'untitled' : ''}">${p.title || t('poems.untitled')}</div>
      <div class="poem-card-preview">${esc(p.body.slice(0, 200))}</div>
      <div class="poem-card-meta">
        ${p.tags.map(tg => `<span class="tag" onclick="event.stopPropagation();navigate('poems');setTimeout(()=>loadPoems('${esc(tg)}', 1),50)">${esc(tg)}</span>`).join('')}
        <span class="poem-date">${fmtDateTime(p.created_at)}</span>
      </div>
    </div>
  `;
}

function esc(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function fmtDate(iso) {
  if (!iso) return '';
  const locale = currentLang === 'ru'
    ? 'ru-RU'
    : currentLang === 'es'
      ? 'es-ES'
      : currentLang === 'fr'
        ? 'fr-FR'
        : 'en-US';
  return new Date(iso).toLocaleDateString(locale, { year: 'numeric', month: 'long', day: 'numeric' });
}

function fmtDateTime(iso) {
  if (!iso) return '';
  const locale = currentLang === 'ru'
    ? 'ru-RU'
    : currentLang === 'es'
      ? 'es-ES'
      : currentLang === 'fr'
        ? 'fr-FR'
        : 'en-US';
  return new Date(iso).toLocaleString(locale, {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit'
  });
}

// ─── AI ADVICE ────────────────────────────────────────────────────────────────
function renderAiPanel(poemId) {
  if (!poemId) return `<p style="color:var(--muted);font-size:0.85rem">${t('admin.ai.saveFirst')}</p>`;
  return `
    <fieldset class="ai-panel" style="border:1px solid var(--border, #ccc);padding:1rem;margin:1rem 0">
      <legend>${t('admin.ai.title')}</legend>
      <div style="display:flex;flex-wrap:wrap;gap:0.5rem">
        <button class="btn-secondary btn-small ai-btn" type="button" onclick="aiGenerateImage(${poemId})">${t('admin.ai.image')}</button>
        <button class="btn-secondary btn-small ai-btn" type="button" onclick="aiFix(${poemId})">${t('admin.ai.fix')}</button>
        <button class="btn-secondary btn-small ai-btn" type="button" onclick="aiCritique(${poemId})">${t('admin.ai.critique')}</button>
      </div>
      <p id="ai-status" style="font-size:0.8rem;color:var(--muted);margin:0.5rem 0 0"></p>
      <p id="ai-usage" style="font-size:0.8rem;color:var(--muted);margin:0.25rem 0 0"></p>
      <div id="ai-fix-box"></div>
      <div id="ai-critique-box"></div>
    </fieldset>`;
}

async function refreshAiUsage() {
  const el = document.getElementById('ai-usage');
  if (!el) return;
  try {
    const u = await apiFetch('/ai/usage');
    el.textContent = t('admin.ai.usage', { spent: u.spent_usd.toFixed(2), budget: u.budget_usd.toFixed(2) });
  } catch (e) { el.textContent = ''; }
}

// Runs one AI action: disables the buttons, shows progress, reports errors.
async function aiAction(fn) {
  const buttons = document.querySelectorAll('.ai-btn');
  const status = document.getElementById('ai-status');
  buttons.forEach(b => { b.disabled = true; });
  status.textContent = t('admin.ai.running');
  try {
    await fn();
  } catch (e) {
    toast(t('admin.ai.error', { error: e.message }), true);
  } finally {
    buttons.forEach(b => { b.disabled = false; });
    status.textContent = '';
    refreshAiUsage();
  }
}

async function aiRunJob(path) {
  const { job_id } = await apiFetch(path, { method: 'POST' });
  return pollJob(job_id, id => apiFetch(`/ai/jobs/${id}`));
}

function aiGenerateImage(poemId) {
  return aiAction(async () => {
    const job = await aiRunJob(`/ai/poems/${poemId}/image`);
    const preview = document.getElementById('pf-image-preview');
    if (preview) preview.innerHTML = `<div class="poem-image-preview"><img src="/uploads/poems/${esc(job.result.image_filename)}?t=${Date.now()}" alt=""></div>`;
    toast(t('admin.ai.imageDone'));
  });
}

function renderFix(jobId, r) {
  const box = document.getElementById('ai-fix-box');
  if (!box) return;
  if (!r.changes.length) { box.innerHTML = `<div class="ai-critique"><p>${t('admin.ai.noChanges')}</p></div>`; return; }
  box.innerHTML = `<div class="ai-critique">
    <h2>${t('admin.ai.changesTitle')}</h2>
    <ul>${r.changes.map(c => `<li><s>${esc(c.before)}</s> → <b>${esc(c.after)}</b> <small>${esc(c.reason || '')}</small></li>`).join('')}</ul>
    <button class="btn-primary btn-small" type="button" onclick="aiApplyFix(${jobId})">${t('admin.ai.apply')}</button></div>`;
}

// Shows the newest unapplied proposal again after the form is reopened or the page reloaded.
async function loadAiFix(poemId) {
  try {
    const f = await apiFetch(`/ai/poems/${poemId}/fix/latest`);
    if (!f.applied && !f.stale) renderFix(f.job_id, f.result);
  } catch (e) { /* no proposal yet */ }
}

function aiFix(poemId) {
  return aiAction(async () => {
    const job = await aiRunJob(`/ai/poems/${poemId}/fix`);
    renderFix(job.id, job.result);
  });
}

function aiApplyFix(jobId) {
  return aiAction(async () => {
    const res = await apiFetch(`/ai/jobs/${jobId}/apply`, { method: 'POST' });
    if (res.poem) {
      document.getElementById('pf-title').value = res.poem.title || '';
      document.getElementById('pf-body').value = res.poem.body || '';
      poemFormBase = { ...poemFormBase, title: res.poem.title || '', body: res.poem.body || '' };
      scheduleDraftSave();  // keeps any other unsaved edits (tags, draft flag) as a draft
    }
    document.getElementById('ai-fix-box').innerHTML = '';
    toast(t('admin.ai.applied'));
  });
}

function renderCritique(c) {
  // blank lines in model text become separate paragraphs
  const para = text => String(text || '').split(/\n\s*\n/).map(x => x.trim()).filter(Boolean).map(x => `<p>${esc(x)}</p>`).join('');
  const dim = k => `<h3>${t('admin.ai.' + k)} · ${esc(String(c[k].score))}/10</h3>${para(c[k].comment)}`;
  const list = (k) => (c[k] && c[k].length) ? `<h3>${t('admin.ai.' + k)}</h3><ul>${c[k].map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '';
  return `<div class="ai-critique"><h2>${t('admin.ai.critiqueTitle')}</h2>
    ${dim('structure')}${dim('style')}${dim('imagery')}
    ${list('strengths')}${list('weaknesses')}${list('advice')}
    ${c.in_context ? `<h3>${t('admin.ai.inContext')}</h3>${para(c.in_context)}` : ''}</div>`;
}

let aiCritiques = [];  // newest first, as returned by the API

function showCritiqueVersion(idx) {
  const body = document.getElementById('ai-critique-body');
  if (body) body.innerHTML = renderCritique(aiCritiques[idx].critique);
}

function renderCritiqueHistory() {
  const box = document.getElementById('ai-critique-box');
  if (!box || !aiCritiques.length) return;
  const n = aiCritiques.length;
  const options = aiCritiques.map((c, i) => {
    const iso = /[zZ]|[+-]\d\d:?\d\d$/.test(c.created_at) ? c.created_at : c.created_at + 'Z';  // server time is UTC
    const label = t('admin.ai.critiqueOption', { n: n - i, date: new Date(iso).toLocaleString(), summary: c.summary_version });
    return `<option value="${i}">${esc(label)}</option>`;
  }).join('');
  box.innerHTML = (n > 1
    ? `<label style="display:block;margin:0.75rem 0">${t('admin.ai.critiqueVersion')}
         <select onchange="showCritiqueVersion(this.value)">${options}</select></label>`
    : '') + `<div id="ai-critique-body">${renderCritique(aiCritiques[0].critique)}</div>`;
}

async function loadAiCritique(poemId) {
  try {
    aiCritiques = await apiFetch(`/ai/poems/${poemId}/critiques`);
    renderCritiqueHistory();
  } catch (e) { /* no critique yet */ }
}

function aiCritique(poemId) {
  return aiAction(async () => {
    try {
      await aiRunJob(`/ai/poems/${poemId}/critique`);
      await loadAiCritique(poemId);  // the new critique becomes the newest entry of the history
    } catch (e) {
      // 409 from the API means there is no summary yet
      if (/summary/i.test(e.message)) { toast(t('admin.ai.summaryNeeded'), true); return; }
      throw e;
    }
  });
}

// Whole-corpus analysis lives in the admin poems toolbar: costly and slow, so it asks first.
async function aiBootstrap(btn) {
  if (!confirm(t('admin.ai.analyzeAllConfirm'))) return;
  const label = btn.textContent;
  btn.disabled = true;
  btn.textContent = t('admin.ai.running');
  try {
    const job = await aiRunJob('/ai/critic/bootstrap');
    toast(t('admin.ai.summaryDone', { n: job.result.added_poems }));
  } catch (e) {
    toast(t('admin.ai.error', { error: e.message }), true);
  } finally {
    btn.disabled = false;
    btn.textContent = label;
  }
}

let toastTimer;
function toast(msg, isError = false) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.style.background = isError ? 'var(--rust)' : 'var(--ink)';
  el.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), 3000);
}

function showLoginModal() {
  document.getElementById('modal-overlay').classList.add('open');
  document.getElementById('login-modal').classList.add('open');
  setTimeout(() => document.getElementById('login-user').focus(), 100);
}

function closeModal() {
  document.getElementById('modal-overlay').classList.remove('open');
  document.getElementById('login-modal').classList.remove('open');
}
