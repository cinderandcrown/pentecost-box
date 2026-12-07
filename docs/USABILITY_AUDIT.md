# Usability audit (Nielsen's 10 heuristics) and what changed

Audited 2026-12-07 as a first-time volunteer, on a 390x844 phone and a 1280x800 laptop. Evidence: `ui-v2/` screenshots and `ui-v2/e2e-results-demo.json`.

| # | Heuristic | Found | Fixed |
|---|---|---|---|
| 1 | Visibility of system status | Header chips used terms like "HTTPS pulpit link". No single "what do I do now". | New **Next step** banner on top of the console (changes with the state). "Live now / Not started" is large. Chips say "Private: never goes online", "1 listening". |
| 2 | Match with the real world | "ASR", "MT", "TTS", "Supervisor", "pulpit", "model server", "https". | Plain words everywhere ("Hearing the speaker", "Translating", "Speaking voice", "A phone as the microphone"). Technical names live under **Advanced**. |
| 3 | User control and freedom | No way to redo setup. | Setup guide has Back / Skip for now and can be reopened (Get ready → "Walk me through it step by step"). Stop asks to confirm. |
| 4 | Consistency | Two ways to say languages / voices. | One list, one wording. Gold = the next action, ember = Stop. |
| 5 | Error prevention | Start with no sound source or no language. | Guide blocks Next without a language or sound test; Start explains what is missing. |
| 6 | Recognition rather than recall | PIN rules hidden until error. | PIN rules on the first screen; "Show PIN" box; every step says "Step N of 6" (the first step picks the screen language). |
| 7 | Flexibility and efficiency | Everything was one flat menu. | Daily items (Live, Get ready, Notes, Languages, Invite, Past services) in the bar; rarely-used items under **More**; system and agents under **Advanced**. |
| 8 | Aesthetic and minimalist design | Eleven chips and four panels on the first screen. | One banner, one Start button, details folded away. |
| 9 | Help users recover from errors | Raw errors such as "PortAudio library not found". | `friendly()` maps errors to a sentence and a next action ("pick another microphone in Get ready"). |
| 10 | Help and documentation | Docs only in the repo. | In-app Help box, one-page Quick Start (`/print/quickstart`), poster and table tent (`/print/poster`, `/print/tent`). |

Also: the same Bible verse twice in a row is now shown once (agent, console list and listener page all skip a repeat within 90 s).

## Still open
* Nobody who has never seen the box has run it yet; the E2E is scripted. Ask two volunteers to try the Quick Start cold and time them.
* Listener notice messages are shown in the language the operator typed (no auto-translation).
* Arabic, Persian and Chinese wording on the poster is machine-checked only; have a native reader confirm before printing 100 copies.
