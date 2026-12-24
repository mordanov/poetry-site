/**
 * Unit tests for frontend JavaScript utility functions
 */

describe('Translation Placeholder Tests', () => {
  test('placeholder replacement works', () => {
    const template = 'Hello {name}!';
    const result = template.replace(/\{name\}/g, 'World');
    expect(result).toBe('Hello World!');
  });

  test('multiple placeholders replacement', () => {
    const template = '{poet} — {type}';
    let result = template.replace(/\{poet\}/g, 'Alexander Pushkin');
    result = result.replace(/\{type\}/g, 'Poetry');
    expect(result).toBe('Alexander Pushkin — Poetry');
  });
});

describe('Tag Processing Tests', () => {
  const parseTags = (tagsString) => {
    if (!tagsString) return [];
    return tagsString
      .split(',')
      .map(t => t.trim())
      .filter(t => t.length > 0);
  };

  test('parses comma-separated tags', () => {
    const tags = parseTags('love,nature,peace');
    expect(tags).toEqual(['love', 'nature', 'peace']);
  });

  test('trims whitespace from tags', () => {
    const tags = parseTags('love, nature , peace');
    expect(tags).toEqual(['love', 'nature', 'peace']);
  });

  test('filters empty tags', () => {
    const tags = parseTags('love,,nature,');
    expect(tags).toEqual(['love', 'nature']);
  });

  test('returns empty array for empty string', () => {
    const tags = parseTags('');
    expect(tags).toEqual([]);
  });

  test('returns empty array for null/undefined', () => {
    expect(parseTags(null)).toEqual([]);
    expect(parseTags(undefined)).toEqual([]);
  });
});

describe('URL Parsing Tests', () => {
  const parseRoute = (path) => {
    if (path === '/' || path === '') return { page: 'home' };
    if (path === '/poems') return { page: 'poems' };
    if (path.startsWith('/poems/')) return { page: 'poem', uuid: path.split('/')[2] };
    if (path === '/about') return { page: 'about' };
    if (path === '/admin') return { page: 'admin' };
    return { page: 'home' };
  };

  test('parses home route', () => {
    expect(parseRoute('/')).toEqual({ page: 'home' });
    expect(parseRoute('')).toEqual({ page: 'home' });
  });

  test('parses poems route', () => {
    expect(parseRoute('/poems')).toEqual({ page: 'poems' });
  });

  test('parses individual poem route', () => {
    const uuid = 'abc-123-def-456';
    expect(parseRoute(`/poems/${uuid}`)).toEqual({ page: 'poem', uuid });
  });

  test('parses about route', () => {
    expect(parseRoute('/about')).toEqual({ page: 'about' });
  });

  test('parses admin route', () => {
    expect(parseRoute('/admin')).toEqual({ page: 'admin' });
  });

  test('defaults to home for unknown routes', () => {
    expect(parseRoute('/unknown')).toEqual({ page: 'home' });
  });
});

describe('Date Formatting Tests', () => {
  const formatDate = (isoString) => {
    if (!isoString) return '';
    const date = new Date(isoString);
    return date.toLocaleDateString('en-US', {
      year: 'numeric',
      month: 'short',
      day: 'numeric'
    });
  };

  test('formats ISO date string', () => {
    const result = formatDate('2024-01-15T10:30:00Z');
    expect(result).toBeTruthy();
    expect(result).toContain('2024');
  });

  test('returns empty string for null', () => {
    expect(formatDate(null)).toBe('');
  });

  test('returns empty string for undefined', () => {
    expect(formatDate(undefined)).toBe('');
  });
});

describe('Form Validation Tests', () => {
  const validatePoemForm = (title, body, tags) => {
    const errors = [];

    if (!body || body.trim().length === 0) {
      errors.push('Body is required');
    }

    if (body && body.length > 10000) {
      errors.push('Body is too long (max 10000 characters)');
    }

    if (title && title.length > 255) {
      errors.push('Title is too long (max 255 characters)');
    }

    return errors;
  };

  test('validates valid poem', () => {
    const errors = validatePoemForm('Title', 'Body content', 'tag1,tag2');
    expect(errors).toHaveLength(0);
  });

  test('requires body', () => {
    const errors = validatePoemForm('Title', '', 'tags');
    expect(errors).toContain('Body is required');
  });

  test('validates body length', () => {
    const longBody = 'a'.repeat(10001);
    const errors = validatePoemForm('Title', longBody, 'tags');
    expect(errors).toContain('Body is too long (max 10000 characters)');
  });

  test('validates title length', () => {
    const longTitle = 'a'.repeat(256);
    const errors = validatePoemForm(longTitle, 'Body', 'tags');
    expect(errors).toContain('Title is too long (max 255 characters)');
  });

  test('allows empty title', () => {
    const errors = validatePoemForm('', 'Body content', 'tags');
    expect(errors).toHaveLength(0);
  });
});

describe('Image Validation Tests', () => {
  const validateImage = (file) => {
    const errors = [];
    const maxSize = 1024 * 1024; // 1MB
    const allowedTypes = ['image/jpeg', 'image/png'];

    if (!file) {
      errors.push('No file selected');
      return errors;
    }

    if (!allowedTypes.includes(file.type)) {
      errors.push('Only JPG and PNG are allowed');
    }

    if (file.size > maxSize) {
      errors.push('Image is too large (max 1MB)');
    }

    return errors;
  };

  test('validates valid image', () => {
    const file = {
      type: 'image/jpeg',
      size: 512 * 1024 // 512KB
    };
    const errors = validateImage(file);
    expect(errors).toHaveLength(0);
  });

  test('rejects invalid file type', () => {
    const file = {
      type: 'image/webp',
      size: 512 * 1024
    };
    const errors = validateImage(file);
    expect(errors).toContain('Only JPG and PNG are allowed');
  });

  test('rejects too large file', () => {
    const file = {
      type: 'image/jpeg',
      size: 2 * 1024 * 1024 // 2MB
    };
    const errors = validateImage(file);
    expect(errors).toContain('Image is too large (max 1MB)');
  });

  test('rejects null file', () => {
    const errors = validateImage(null);
    expect(errors).toContain('No file selected');
  });
});

describe('LocalStorage Utilities Tests', () => {
  const mockLocalStorage = (() => {
    let store = {};
    return {
      getItem: (key) => store[key] || null,
      setItem: (key, value) => {
        store[key] = value.toString();
      },
      removeItem: (key) => {
        delete store[key];
      },
      clear: () => {
        store = {};
      }
    };
  })();

  test('can store and retrieve token', () => {
    mockLocalStorage.setItem('token', 'test-token-123');
    expect(mockLocalStorage.getItem('token')).toBe('test-token-123');
  });

  test('can store and retrieve language preference', () => {
    mockLocalStorage.setItem('lang', 'ru');
    expect(mockLocalStorage.getItem('lang')).toBe('ru');
  });

  test('can remove item', () => {
    mockLocalStorage.setItem('key', 'value');
    mockLocalStorage.removeItem('key');
    expect(mockLocalStorage.getItem('key')).toBeNull();
  });

  test('can clear all items', () => {
    mockLocalStorage.setItem('key1', 'value1');
    mockLocalStorage.setItem('key2', 'value2');
    mockLocalStorage.clear();
    expect(mockLocalStorage.getItem('key1')).toBeNull();
    expect(mockLocalStorage.getItem('key2')).toBeNull();
  });
});

describe('Object Serialization Tests', () => {
  test('can serialize poem object to JSON', () => {
    const poem = {
      uuid: 'abc-123',
      title: 'Test Poem',
      body: 'Test content',
      tags: 'test,demo',
      is_draft: 0
    };
    const json = JSON.stringify(poem);
    const parsed = JSON.parse(json);
    expect(parsed.title).toBe('Test Poem');
    expect(parsed.is_draft).toBe(0);
  });

  test('can serialize comment object to JSON', () => {
    const comment = {
      id: 1,
      poem_id: 'abc-123',
      author: 'John',
      body: 'Great poem!',
      created_at: '2024-01-15T10:30:00Z'
    };
    const json = JSON.stringify(comment);
    const parsed = JSON.parse(json);
    expect(parsed.author).toBe('John');
    expect(parsed.body).toBe('Great poem!');
  });
});

describe('String Utility Tests', () => {
  const truncateString = (str, maxLength) => {
    if (!str) return '';
    if (str.length <= maxLength) return str;
    return str.substring(0, maxLength) + '...';
  };

  test('truncates long strings', () => {
    const result = truncateString('This is a very long string', 10);
    expect(result).toBe('This is a ...');
  });

  test('does not truncate short strings', () => {
    const result = truncateString('Short', 10);
    expect(result).toBe('Short');
  });

  test('handles empty string', () => {
    const result = truncateString('', 10);
    expect(result).toBe('');
  });

  test('handles null', () => {
    const result = truncateString(null, 10);
    expect(result).toBe('');
  });
});

describe('Array Utilities Tests', () => {
  const removeDuplicates = (arr) => [...new Set(arr)];

  test('removes duplicate tags', () => {
    const tags = ['love', 'nature', 'love', 'peace', 'nature'];
    const unique = removeDuplicates(tags);
    expect(unique.length).toBe(3);
    expect(unique).toContain('love');
    expect(unique).toContain('nature');
    expect(unique).toContain('peace');
  });

  test('handles empty array', () => {
    const unique = removeDuplicates([]);
    expect(unique).toEqual([]);
  });

  test('handles already unique array', () => {
    const arr = ['a', 'b', 'c'];
    const unique = removeDuplicates(arr);
    expect(unique.length).toBe(3);
  });
});



describe('AI job polling', () => {
  const { pollJob } = require('./static/js/ai-poll.js');

  test('resolves with the job when it is done', async () => {
    const states = [{ status: 'queued' }, { status: 'running' }, { status: 'done', result: { x: 1 } }];
    const fetchJob = jest.fn(async () => states.shift());
    const job = await pollJob(5, fetchJob, 1);
    expect(job.result).toEqual({ x: 1 });
    expect(fetchJob).toHaveBeenCalledTimes(3);
    expect(fetchJob).toHaveBeenCalledWith(5);
  });

  test('rejects with job.error when the job failed', async () => {
    const fetchJob = async () => ({ status: 'failed', error: 'model exploded' });
    await expect(pollJob(5, fetchJob, 1)).rejects.toThrow('model exploded');
  });
});

describe('i18n key parity', () => {
  const fs = require('fs');
  const load = (l) => Object.keys(JSON.parse(fs.readFileSync(`${__dirname}/static/i18n/${l}.json`, 'utf8'))).sort();

  test.each(['es', 'fr', 'ru'])('%s has the same keys as en', (lang) => {
    expect(load(lang)).toEqual(load('en'));
  });

  test('admin.ai keys exist', () => {
    expect(load('en')).toContain('admin.ai.title');
  });
});

describe('Routing helpers', () => {
  const { parseRoute, routeUrl } = require('./static/js/route.js');

  test.each([
    ['/', { page: 'home', param: null }],
    ['', { page: 'home', param: null }],
    ['/poems', { page: 'poems', param: null }],
    ['/poems/abc-123', { page: 'poem', param: 'abc-123' }],
    ['/about', { page: 'about', param: null }],
    ['/admin', { page: 'admin', param: null }],
    ['/admin/poems/new', { page: 'admin', param: 'new' }],
    ['/admin/poems/46', { page: 'admin', param: '46' }],
    ['/admin/poems/46/', { page: 'admin', param: '46' }],
    ['/admin/unknown', { page: 'admin', param: null }],
    ['/nope', { page: 'home', param: null }],
  ])('parseRoute(%s)', (path, expected) => {
    expect(parseRoute(path)).toEqual(expected);
  });

  test.each([
    ['home', null, '/'],
    ['poems', null, '/poems'],
    ['poem', 'abc', '/poems/abc'],
    ['about', null, '/about'],
    ['admin', null, '/admin'],
    ['admin', 'new', '/admin/poems/new'],
    ['admin', 46, '/admin/poems/46'],
  ])('routeUrl(%s, %s)', (page, param, url) => {
    expect(routeUrl(page, param)).toBe(url);
  });

  test('routeUrl and parseRoute round-trip for admin edit', () => {
    expect(parseRoute(routeUrl('admin', 7))).toEqual({ page: 'admin', param: '7' });
  });
});

describe('Poem form draft autosave', () => {
  const { draftKey, loadDraft, syncDraft, clearDraft, formValuesEqual } = require('./static/js/form-draft.js');
  const memoryStorage = () => {
    const m = new Map();
    return { getItem: k => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, v), removeItem: k => m.delete(k) };
  };
  const base = { title: 'Осень', body: 'Листья', tags: 'осень, лес', is_draft: 0 };

  test('keys differ for new poem and edited poem', () => {
    expect(draftKey(null)).not.toBe(draftKey(46));
    expect(draftKey(46)).toBe(draftKey('46'));
  });

  test('changed form is saved and can be loaded back', () => {
    const s = memoryStorage();
    expect(syncDraft(s, 46, { ...base, body: 'Листья падают' }, base)).toBe(true);
    const d = loadDraft(s, 46);
    expect(d.body).toBe('Листья падают');
    expect(typeof d.savedAt).toBe('number');
  });

  test('form equal to the saved poem clears the draft', () => {
    const s = memoryStorage();
    syncDraft(s, 46, { ...base, body: 'x' }, base);
    expect(syncDraft(s, 46, { ...base }, base)).toBe(false);
    expect(loadDraft(s, 46)).toBeNull();
  });

  test('empty new-poem form leaves no draft', () => {
    const s = memoryStorage();
    const empty = { title: '', body: '', tags: '', is_draft: 0 };
    expect(syncDraft(s, null, empty, empty)).toBe(false);
    expect(loadDraft(s, null)).toBeNull();
  });

  test('drafts of different poems do not mix', () => {
    const s = memoryStorage();
    syncDraft(s, 1, { ...base, body: 'один' }, base);
    syncDraft(s, 2, { ...base, body: 'два' }, base);
    expect(loadDraft(s, 1).body).toBe('один');
    clearDraft(s, 1);
    expect(loadDraft(s, 1)).toBeNull();
    expect(loadDraft(s, 2).body).toBe('два');
  });

  test('corrupted JSON and failing storage give no draft instead of throwing', () => {
    const s = memoryStorage();
    s.setItem(draftKey(46), '{not json');
    expect(loadDraft(s, 46)).toBeNull();
    const broken = { getItem() { throw new Error('denied'); }, setItem() { throw new Error('quota'); }, removeItem() { throw new Error('denied'); } };
    expect(loadDraft(broken, 46)).toBeNull();
    expect(syncDraft(broken, 46, { ...base, body: 'x' }, base)).toBe(false);
    expect(() => clearDraft(broken, 46)).not.toThrow();
  });

  test('formValuesEqual compares fields as strings', () => {
    expect(formValuesEqual({ ...base, is_draft: '0' }, base)).toBe(true);
    expect(formValuesEqual({ ...base, tags: 'осень' }, base)).toBe(false);
  });
});
