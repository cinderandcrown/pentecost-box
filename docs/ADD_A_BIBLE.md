# Add a Bible translation

Scripture on the box comes **only from Bible files**, looked up by verse id. The machine never writes verses.

## The licensing rule

Only add a text that is **public domain** or has a license that clearly allows redistribution with the box.
That means one of:

1. Public domain (say how you know: the publisher's statement or a reliable source).
2. A Creative Commons license (note the exact version and keep the credit line; CC BY-SA means share-alike applies to the text).
3. A written permission from the copyright holder that covers this use.

Do **not** add NLT, NKJV, ESV, NIV or any other text under a publisher's license without a written agreement from the publisher.
Do **not** commit Bible text files to this repository. The repo stores only the manifest entry. The file is downloaded from the publisher.
If you are not sure, ask first in an issue.

## Steps

1. Find the publisher's download (verse-per-line text, USFM or a reference table).
2. Add a `[[bible]]` entry in `pentecost_box/manifest.toml` with: id, language, name, abbrev, format (`vpl`, `usfm` or `reftab`), url, license, copyright line, and `versification` if it is not "eng".
3. Check it: it must hold the whole Bible (or say clearly it is New Testament only), Genesis 1:1, John 3:16 and Revelation 22:21 must be present, and no verse may be empty.
   Set `verified = true`, `verified_on` and `verses`. If the file is incomplete, set `ship = false` and say why in `note`.
4. Try an import: `pbox bible import FILE --id ID --lang CODE --name "NAME" --format usfm --license "..." --copyright "..."` then `pbox bible list`.
5. The copyright line is shown on every verse card. Check it reads correctly.
6. Add the license to [THIRD_PARTY_LICENSES.md](../THIRD_PARTY_LICENSES.md) and [LANGUAGES.md](LANGUAGES.md) in the same pull request.
7. Open a pull request with the "Add a Bible translation" issue.
