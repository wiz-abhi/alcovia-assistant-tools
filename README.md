# Alcovia Assistant Tools

A Flask API for an assistant that reads student records and records actions on behalf of teens, parents, and coaches. The repository includes the original synthetic fixtures, sample calls, and tests.

## Run and verify

With Python 3.11+, run `python -m pip install -r requirements.txt` once, then start with `python app.py`. The service listens on `localhost:8000` (`PORT` overrides the port). Run `python -m unittest -v` for the 12 test groups, covering all eight official examples, all 495 caller–student pairs, FAQ visibility, scheduling conflicts, and action replay and reset.

## API

`GET /tools` describes the tools, argument schemas, and error codes. `POST /tools/<name>` accepts JSON such as `{"caller_id":"P001","role":"parent","args":{"student_id":"ST001"}}`. Success returns `{"ok":true,"data":{...}}`. On failure, `error.code` tells the assistant whether to stop (`forbidden`), report missing data (`not_found`), ask for an argument (`needs_clarification`), or explain a constraint (`invalid_request`). See [sample calls](data/sample_calls.json) for response shapes.

| Read tools | Action tools |
| --- | --- |
| `list_students`, `get_roadmap`, `list_sessions`, `get_progress`, `search_faqs` | `reschedule_session`, `escalate_to_coach`, `log_feedback` |

## Design and data decisions

- **Validate → authorize → read or act → return approved fields.** The logged-in app supplies the trusted identity. Teens can access themselves. Parents and coaches need matching links on both sides. Keep this API behind that trust boundary. Name search is case-insensitive and returns all authorized matches, including both Aaravs when in scope. Actions use exact IDs. Contact details and internal session notes stay private. Missing family summaries return null.
- **Use the recorded facts.** `meta.json` supplies the clock. Compare actual timestamps across UTC and IST. Upcoming sessions must be scheduled and future-facing, so past S006 and cancelled S009 are excluded. Historical records retain source status. Progress dates are inclusive. ST015's missing roadmap returns `not_found`. Empty lists represent zero matches.
- **Use the latest policy.** The newest FAQ supersedes earlier entries for the same question. Internal FAQs are coach-only. Search returns an empty list when question terms provide insufficient evidence. Rescheduling uses 12 hours’ notice on the existing booking and three successful moves per student per request month. It rejects paused programmes, past targets, overlapping student or mentor bookings, and the Dec 30–Jan 3 break. Adjacent bookings are valid. Feedback and escalation are available while paused.
- **Keep fixtures immutable.** The single-process lock serializes state changes. Each accepted action adds a JSON line through atomic replacement of `actions_log.jsonl`. Reschedule changes replay from the log after restart. `POST /reset` clears the log and restores fixture state. Coach tasks and feedback are recorded locally.
