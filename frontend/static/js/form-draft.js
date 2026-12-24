// Autosave of the admin poem form in the browser (localStorage), one draft per poem or for "new".
const DRAFT_FIELDS = ['title', 'body', 'tags', 'is_draft'];

function draftKey(id) {
  return 'poemDraft:' + (id == null ? 'new' : id);
}

function formValuesEqual(a, b) {
  return DRAFT_FIELDS.every(k => String(a[k] ?? '') === String(b[k] ?? ''));
}

function loadDraft(storage, id) {
  try {
    const raw = storage.getItem(draftKey(id));
    const d = raw ? JSON.parse(raw) : null;
    return d && typeof d === 'object' ? d : null;
  } catch (e) { return null; }
}

function clearDraft(storage, id) {
  try { storage.removeItem(draftKey(id)); } catch (e) { /* storage unavailable */ }
}

// Saves the form unless it equals `base` (the stored poem), in which case the draft is dropped.
// Returns true when a draft is stored.
function syncDraft(storage, id, values, base) {
  if (formValuesEqual(values, base)) { clearDraft(storage, id); return false; }
  try {
    storage.setItem(draftKey(id), JSON.stringify({ ...values, savedAt: Date.now() }));
    return true;
  } catch (e) { return false; }
}

if (typeof module !== 'undefined') module.exports = { draftKey, loadDraft, syncDraft, clearDraft, formValuesEqual };
