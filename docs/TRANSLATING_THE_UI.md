# Translating the screens

Every word on the control screen (console), the listener page and the phone-microphone page comes from one set of files:
`pentecost_box/web/locales/<language>.json`. English (`en.json`) is the master list.

## Screen languages

| Code | Language | Direction |
|---|---|---|
| en | English | left to right |
| es | Spanish | left to right |
| pt-BR | Portuguese (Brazil) | left to right |
| fr | French | left to right |
| fa | Persian (Farsi) | right to left |
| ar | Arabic | right to left |
| ko | Korean | left to right |
| zh-Hans | Chinese (Simplified) | left to right |
| ru | Russian | left to right |
| sw | Swahili | left to right |
| hi | Hindi | left to right |
| vi | Vietnamese (listener page only) | left to right |

The list the screens know about is `en.json` → `_meta.available`. The operator picks the screen language in the first
step of the setup guide, or later from the language box at the top of the control screen. The listener page follows the
language the listener taps (then the phone's language), and stores nothing on the phone.

## How a screen picks a translation

1. `?lang=` in the address, if present.
2. The screen language saved on the box (operator screens only).
3. The browser or phone language.
4. English.

A key that is missing in a language falls back to English, and a key missing everywhere shows the key itself. The shared
code is `pentecost_box/web/common/i18n.js` (`t("key")`, `t("key", {n: 3})`). The server uses `pentecost_box/i18n.py`.

## Adding or fixing a translation

1. Open `locales/<language>.json`. Each entry is `"key": "text"`.
2. Keep placeholders exactly as in English, for example `{n}`, `{m}`, `{page}`, `{port}`. They are filled in by the screen.
3. Keep the product name **Pentecost Box** unchanged.
4. Do not leave translator markers such as `[1]` in the text.
5. Run the checks: `pytest tests/test_i18n.py`. They confirm every language has every English key, placeholders match,
   no stray `[1]` markers, the product name is kept, right-to-left languages are marked right-to-left, and the scripts
   have no hard-coded English sentences or literal `t("...")` text.

## Adding a new screen language

1. Copy `en.json` to `locales/<code>.json` and translate the values.
2. Add `<code>` to `_meta.available` in `en.json`, and add it to the language list `UI_LANGS` in `console/console.js`.
3. If the language is written right to left, add its base code to `RTL` in `common/i18n.js` and in `pentecost_box/i18n.py`.

## Adding new text to a screen

Put the English text in `en.json` with a new key (`console.`, `listener.`, `pulpit.`, `setup.` or `ui.` prefix), use
`t("your.key")` in the script or `data-i18n="your.key"` in the HTML, then add the translation to the other files.

## Honest note

The translations were drafted by the box's own translator (TranslateGemma 12B, offline) and cleaned up by hand.
A native speaker should read each language before a church relies on it. Each file says so in `_meta.native_review_needed`.
