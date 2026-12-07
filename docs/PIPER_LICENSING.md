# Piper and voice licenses

Checked 2026-12-07 against PyPI, GitHub and each voice's MODEL_CARD on Hugging Face. This is engineering research, **not legal advice**. Have a lawyer confirm before the first release.

## Which Piper do we use?

| Project | License | Status |
|---|---|---|
| `rhasspy/piper` (original), PyPI `piper-tts` up to 1.2.0 | MIT | archived on GitHub ("Development has moved") |
| `OHF-Voice/piper1-gpl`, PyPI `piper-tts` 1.3.0 and later | **GPL-3.0-or-later** | maintained; embeds espeak-ng for phonemization |

- `pyproject.toml` asks for `piper-tts>=1.2` (optional extra `piper`), which installs the **GPL** 1.9.0 today. The dev rig has 1.9.0.
- The code in `pentecost_box/tts/engines.py` supports both: it first looks for a separate `piper` command (a separate process), and otherwise imports `piper` in-process.
- `piper-tts==1.2.0` is MIT, but it depends on `piper-phonemize`, a phonemizer built on espeak-ng, which is licensed GPL-3.0-or-later. So the MIT label on the 1.2.0 wheel does not remove the GPL question; the wheel's contents must be checked.

## Is bundling OK in an Apache-2.0 distribution or the signed Mac app?

**Not recommended without a decision.** Shipping a GPL wheel (or espeak-ng) inside our installers or the signed Mac app is redistribution of GPL code. Importing it in-process makes one combined program, which pulls the GPL obligations toward the whole combined work (source offer, license text, same license for the combination). Apache-2.0 code can be combined with GPL-3.0, but the combined work is then GPL-3.0, which is not what the project wants.

Safer options, best first:

1. **Do not bundle Piper.** Voices are off by default (captions only). This is what the Mac profile does now, and the Mac build leaves `piper-tts` out on purpose.
2. **Optional separate download.** If a user wants Piper voices, they install the `piper` program themselves (or the installer offers it as a separate, clearly labelled download with its GPL license and source link), and the box calls it as a **separate process** over the command line. The Apache-2.0 code does not import it. This is the usual way to keep a GPL program next to non-GPL software ("mere aggregation"), but it still needs a lawyer's confirmation.
3. **Another voice engine** with a permissive license (to be evaluated; many engines also use espeak-ng or GPL data).
4. **Relicense the combination** to GPL. Not planned.

Until the decision is made: no installer or release may include `piper-tts` or `espeak-ng`. Windows and Linux installers that use Piper today are scaffolding only.

## Voice model licenses (each voice's dataset license, from its MODEL_CARD)

The voice **files** are separate from the Piper **program**. Each voice carries the license of its training dataset.

| Voice | Dataset license (MODEL_CARD, checked 2026-12-07) | OK to ship? |
|---|---|---|
| es_MX-claude-high | Apache-2.0 | yes |
| es_ES-davefx-medium | CC0 | yes |
| pt_BR-faber-medium | CC0 | yes |
| fa_IR-amir-medium | CC0 | yes |
| fr_FR-siwis-medium | CC BY 4.0 | yes, with a credit line |
| vi_VN-vais1000-medium | CC BY 4.0 | yes, with a credit line |
| Chatterbox Multilingual (Resemble AI) | MIT (code, PyPI) | yes; running it on the Mac GPU (MPS) is not verified |

Left out on purpose (non-commercial or unknown): en_US ryan, ko_KR kss, hi_IN pratham, zh_CN huayan, ru_RU irina, ar_JO kareem, sw_CD lanfrica, en_US lessac, plus XTTS-v2, MMS-TTS and OmniVoice. See [CONTRIBUTING.md](../CONTRIBUTING.md#banned-models).
