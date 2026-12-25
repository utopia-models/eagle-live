# Per-call prep folder (spec 004)

One folder per calendar event: `$EAGLE_LIVE_DATA/prep/<event-id>/` (`prep/store.py` is the only reader and writer).

| File | Content |
|---|---|
| `prep.json` | stamped pack: `venue`, `title`, `interview{when,role,role_source,format,rules}`, `questions[]` (technical first), `ask_them[]`, `sources[]`, `built`, `refreshed`, `event_id` |
| `company.md`, `posting.md` | who the company is, the posting text |
| `reported-qa.md` | questions engineers report, the reported answer, source URL |
| `notes.md` | time, link, people, role assumed |

A question: `{id, q, a, kind: technical|behavioral|recruiter, source: https URL, source_kind, basis: done|how-i-would, similar_company, reported_answer}`.

## Eagle Eye card (for the Architect)
Read `store.card(event_id)` (or the same shape from `GET /prep/<venue>`): `{event_id, venue, title, when, built, refreshed, questions:[{q, a, kind, source}]}`. Render the questions in the order given (technical first) and link each `source`. Do not keep a second copy.

Build: `eagle-live-prep.timer` every 5 minutes runs `prep/build.py`: build at T-60, refresh at T-10 (rebuild only if the event changed). Every model call is Kimi. Answers are true of Tyler (checked against facts.md, candidate.yaml, bank) or "how I would do it".

Kimi runs only as the user the prep runs as, never through sudo (fleet#18872): until a dedicated prep user with no sudo and its own Kimi login exists (fleet#18873, then `EAGLE_LIVE_PREP_KIMI_CMD`), research raises "Kimi research is off" and any failed prep makes `prep/build.py` exit 1, so `eagle-live-prep.service` shows failed.

Kimi builds, the server stores (fleet#18890): the kimi user runs `prep/build.py --event ID --start ISO --company C --push http://127.0.0.1:18787/prep/event/ID`; the server (user eagle) checks the pack, stamps it and writes `<id>/` here through `prep/store`. Body: `{prep, company, posting, reported_qa, notes}`, the same strings `store.write` takes. The timer, run as eagle, keeps an existing pack at T-10 (stamps `refreshed`) instead of calling Kimi.
