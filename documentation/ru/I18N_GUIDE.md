# 🌍 Многоязычность (i18n) — Подробное руководство

## 📖 Обзор

Сайт Poetry Site поддерживает полную локализацию интерфейса на **четырех языках**:

- 🇬🇧 **English** (EN)
- 🇷🇺 **Русский** (RU)
- 🇪🇸 **Español** (ES)
- 🇫🇷 **Français** (FR)

Система переводов построена на **клиентской стороне** с помощью JavaScript и `localStorage`.

## 🎯 Как это работает

### 1. Инициализация языка

При загрузке сайта:

1. Проверяется `localStorage` на наличие сохранённого языка
2. Если нет — используется язык браузера (`navigator.language`)
3. Поддерживаются `ru`, `es`, `fr`, `en`
4. Если язык браузера неизвестен — используется русский

```javascript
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
```

### 2. Переключение языка

При выборе языка в выпадающем списке:

1. Текущий язык меняется
2. Сохраняется в `localStorage`
3. Все элементы переводятся
4. Страница перерендеривается

```javascript
function setLanguage(lang, rerender = true) {
  if (!LANGS.includes(lang)) return;
  currentLang = lang;
  localStorage.setItem('lang', lang);           // Сохранение
  document.documentElement.lang = lang;         // Обновление HTML lang
  applyTranslations();                          // Перевод элементов
  updateLangUI();                               // Обновление UI списка
  if (rerender) handleRoute();                  // Перерендеринг страницы
}
```

## 📚 Словарь переводов (I18N)

Переводы хранятся отдельно от кода, по одному JSON-файлу на язык:

```
frontend/static/i18n/
├── en.json
├── ru.json
├── es.json
└── fr.json
```

Каждый файл — плоский объект «ключ → текст»:

```json
{
  "nav.home": "Home",
  "nav.poems": "Poems",
  "poems.title": "Poems",
  "poems.none": "No poems found."
}
```

В `frontend/static/js/app.js` остаются только список языков и загрузчик:

```javascript
const LANGS = ['en', 'ru', 'es', 'fr'];
const I18N = {};  // заполняется loadI18n() из /static/i18n/<lang>.json
```

`loadI18n()` загружает все файлы при старте (вместе с `loadConfig()`), до `initLanguage()`.
Если файл не загрузился, `t()` вернёт сам ключ, страница не сломается.

### Текущие категории переводов:

| Категория | Ключи | Примеры |
|-----------|-------|---------|
| **nav** | Навигация | `nav.home`, `nav.poems`, `nav.login` |
| **hero** | Главная страница | `hero.title`, `hero.subtitle`, `hero.cta` |
| **poems** | Страница стихов | `poems.title`, `poems.none`, `poems.untitled` |
| **comments** | Комментарии | `comments.title`, `comments.empty`, `comments.post` |
| **about** | Об авторе | `about.edit`, `about.nameLabel`, `about.save` |
| **admin** | Админ-панель | `admin.title`, `admin.newPoem`, `admin.delete` |
| **auth** | Аутентификация | `auth.title`, `auth.login`, `auth.invalid` |
| **password** | Смена пароля | `password.current`, `password.new`, `password.change` |
| **generic** | Общие | `generic.error` |

**Всего переводов**: 103 ключа в каждом файле

## 🔧 Как добавить новый перевод

### Шаг 1: Добавьте ключ в каждый JSON-файл

Откройте `frontend/static/i18n/en.json`, `ru.json`, `es.json`, `fr.json` и добавьте один и тот же ключ в **каждый**:

```json
"my.newKey": "My new English text"
```

```json
"my.newKey": "Мой новый русский текст"
```

(для `es.json` и `fr.json` — перевод на соответствующий язык). Набор ключей во всех файлах должен совпадать.

### Шаг 2: Используйте в HTML

Используйте атрибут `data-i18n`:

```html
<!-- Простой текст -->
<button data-i18n="my.newKey">Click me</button>

<!-- HTML (как в hero.title) -->
<h1 data-i18n-html="my.newKey">Click me</h1>
```

### Шаг 3: Используйте в JavaScript

```javascript
// Простой вызов
const text = t('my.newKey');
console.log(text);  // "My new English text" или "Мой новый русский текст"

// С переменными
const count = 5;
const text = t('comments.title', { count });
// Result: "Reflections (5)" или "Размышления (5)"
```

### Шаг 4: Примените переводы

При загрузке страницы или при смене языка автоматически вызывается:

```javascript
function applyTranslations() {
  // Переводит все элементы с data-i18n
  document.querySelectorAll('[data-i18n]').forEach(el => {
    el.textContent = t(el.dataset.i18n);
  });
  
  // Переводит все элементы с data-i18n-html
  document.querySelectorAll('[data-i18n-html]').forEach(el => {
    el.innerHTML = t(el.dataset.i18nHtml);
  });
}
```

## 💡 Примеры использования

### Пример 1: Добавление нового элемента навигации

```javascript
// 1. В en.json, ru.json, es.json, fr.json добавьте ключ nav.gallery:
//    "nav.gallery": "Gallery"   /   "nav.gallery": "Галерея"   / ...

// 2. В HTML добавьте элемент:
<li><a href="/gallery" data-page="gallery" data-i18n="nav.gallery">Gallery</a></li>

// 3. Языки автоматически применятся при загрузке или смене языка
```

### Пример 2: Динамический текст с переменными

```javascript
// 1. В JSON-файлах:
//    en.json: "comments.title": "Reflections ({count})"
//    ru.json: "comments.title": "Размышления ({count})"

// 2. Использование функции t():
const count = comments.length;
const title = t('comments.title', { count });
// "Reflections (5)" или "Размышления (5)"
```

### Пример 3: HTML с форматированием

```javascript
// 1. В JSON-файлах:
//    en.json: "hero.title": "Words<br><em>in the dark</em>"
//    ru.json: "hero.title": "Слова<br><em>в темноте</em>"

// 2. В HTML используйте data-i18n-html:
<h1 data-i18n-html="hero.title"></h1>

// 3. Результат:
// <h1>Words<br><em>in the dark</em></h1>
```

## 🎨 Переключатель языков

### Внешний вид в навигации

```html
<div class="lang-switch" aria-label="Language">
  <select class="lang-select" id="lang-select" aria-label="Language">
    <option value="en" data-i18n="lang.en">English</option>
    <option value="ru" data-i18n="lang.ru">Русский</option>
    <option value="es" data-i18n="lang.es">Español</option>
    <option value="fr" data-i18n="lang.fr">Français</option>
  </select>
</div>
```

### Стили (CSS)

```css
.lang-switch {
  display: inline-flex;
  align-items: center;
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 2px 6px;
}

.lang-select {
  font-family: 'Montserrat', sans-serif;
  font-size: 0.62rem;
  font-weight: 500;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  background: transparent;
  color: var(--muted);
  border: 0;
  outline: none;
  cursor: pointer;
  padding: 4px 6px;
  appearance: none;
}
```

### Инициализация (JavaScript)

```javascript
function initLanguage() {
  setLanguage(currentLang, false);
  const select = document.getElementById('lang-select');
  if (select) {
    select.addEventListener('change', e => setLanguage(e.target.value));
  }
}
```

## 🔄 Поток выполнения смены языка

```
Пользователь выбирает язык в выпадающем списке
          ↓
    setLanguage(lang)
          ↓
  ┌─────────────────────────────────────┐
  │ currentLang = lang                  │
  │ localStorage.setItem('lang', lang)  │
  │ document.documentElement.lang = lang│
  │ applyTranslations()                 │
  │ updateLangUI()                      │
  │ handleRoute() [опционально]         │
  └─────────────────────────────────────┘
          ↓
  applyTranslations() переводит все элементы
  updateLangUI() обновляет выбранный язык
          ↓
  Страница отображается на новом языке
```

## 💾 Сохранение выбора

Выбранный язык **сохраняется в localStorage** браузера:

```javascript
localStorage.setItem('lang', 'ru');  // Сохранено как 'ru'

// При следующем визите:
let currentLang = localStorage.getItem('lang') || 'ru';
// currentLang = 'ru'
```

Это означает, что пользовательский выбор языка **сохраняется между сеансами**.

## 🌐 Расширение на новые языки

Подробная инструкция: `ADD_NEW_LANGUAGE.md`. Коротко, для нового языка (например, `de`):

1. Создайте `frontend/static/i18n/de.json` со всеми 103 ключами.
2. Добавьте `'de'` в `LANGS` в `app.js`.
3. Добавьте пункт в селектор в `index.html`: `<option value="de" data-i18n="lang.de">Deutsch</option>`
   и ключ `lang.de` во все JSON-файлы.
4. Добавьте локаль для дат в `fmtDate()` и `fmtDateTime()` (`app.js`).

## 🚨 Обработка ошибок

Если ключ перевода не найден:

```javascript
function t(key, vars = {}) {
  const dict = I18N[currentLang] || I18N.ru || {};
  let str = dict[key] || (I18N.ru || {})[key] || (I18N.en || {})[key] || key;  // Fallback
  return str;
}
```

Пример:
```javascript
t('nonexistent.key');  // Вернёт: 'nonexistent.key'
```

## 📱 Мобильная поддержка

Переключатель языков **полностью адаптивен**:

- На десктопе: видно в правом углу навигации
- На мобиле: переключатель остаётся видимым (может быть скрыт в меню)

## 🔐 Безопасность

- Переводы — статические файлы `/static/i18n/*.json`, их отдаёт nginx (API для i18n нет)
- `localStorage` используется **только для хранения выбора пользователя**
- Все языки загружаются один раз при старте, переключение языка не делает новых запросов
- nginx кэширует `/static/` на 7 дней (`immutable`): после правки JSON браузеры могут показывать старый текст, пока кэш не истечёт или не будет сброшен

## 📊 Статистика переводов

```
Всего ключей в каждом файле: 103
Поддерживаемые языки: 4 (EN, RU, ES, FR)
Категории переводов: 9
Статус: 100% локализирован ✅
```

---

**Нужна помощь с переводами?** Отредактируйте JSON-файлы в `/frontend/static/i18n/` и перезагрузите страницу.
