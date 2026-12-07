# Add a language

A language is *added* when the box can show captions for it, and *good* when a native speaker has reviewed it. Please do both.

## What you need

- Python and this repository (see [CONTRIBUTING.md](../CONTRIBUTING.md)).
- Someone fluent in the language to review the result.

## Steps

1. **Check TranslateGemma supports it.** The code in `Lang.tg` must be one its chat template accepts. Do not change the translation prompt template.
2. **Add a row** to `pentecost_box/languages.py`: code, English name, native name, the TranslateGemma code, the Whisper code, `rtl=True` if right-to-left, and a tier (`beta` for new languages).
3. **Voice.** Add a Piper voice only if its *dataset license* allows commercial use (check its MODEL_CARD). Otherwise leave it captions-only or use Chatterbox if the language is on its card. Never use the banned voices in [CONTRIBUTING.md](../CONTRIBUTING.md#banned-models).
   If you add a Piper voice, add its entry to `pentecost_box/manifest.toml` with the license.
4. **Glossary.** Copy `pentecost_box/data/glossary/fr.json` to `<code>.json`. Add the church terms (grace, salvation, baptism, Holy Spirit, and so on). Mark the file `"status": "starter seed, needs native-speaker review"` until a native speaker approves it.
5. **Bible.** Add a licensed or public-domain Bible for the language. See [ADD_A_BIBLE.md](ADD_A_BIBLE.md).
6. **Test.** Run `pytest` and `pbox selftest`. Both must pass.
7. **Review.** Ask a native speaker to read translated sample sermons. We aim for 95% of meaning correct and zero glossary errors. Include their name (or "anonymous reviewer") in the pull request. Do not post identifying details of people in risky places.
8. **Open a pull request** using the "Add my language" issue and the PR template.

Language support is in the language table [LANGUAGES.md](LANGUAGES.md); update it in the same pull request.
