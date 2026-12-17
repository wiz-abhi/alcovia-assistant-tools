<div align="center">

# Alcovia Assistant Tools

**A Flask API for Alcovia’s student, parent, and coach assistant.**

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](#quick-start)
[![Flask 3.0.3](https://img.shields.io/badge/Flask-3.0.3-000000?logo=flask)](requirements.txt)

[Quick start](#quick-start) · [Design](#design) · [Project structure](#project-structure) · [API](#api) · [Examples](#example-requests) · [Tests](#tests)

</div>

## Quick start

```sh
git clone https://github.com/wiz-abhi/alcovia-assistant-tools.git
cd alcovia-assistant-tools
python -m pip install -r requirements.txt
python app.py
```

Open [localhost:8000/tools](http://localhost:8000/tools) for the tool catalog. Set `PORT` to override the default.

## Design

```mermaid
flowchart LR
    A["Logged-in app"] --> B["Flask validates request"]
    B --> C["Check caller scope"]
    C --> D["Run tool"]
    D --> E["Return allowed fields"]
    F["Synthetic JSON fixtures"] --> C
    F --> D
    D <-->|"Replay / record actions"| G["JSONL action log"]
```

- **Access.** The logged-in app supplies the trusted identity. Teens access their own record. Parents and assigned coaches need matching links on both sides. Partial name search stays within scope and can return both Aaravs. Actions use exact IDs. Session responses include family summaries, with missing summaries returned as null. Contact details and internal notes stay private.
- **Data.** `meta.json` fixes the clock. Compare UTC and IST by instant. Upcoming results exclude past S006 and cancelled S009. Past results preserve recorded status. Progress dates are inclusive. ST015’s missing roadmap returns `not_found`. FAQ search uses the latest entry per question, limits internal policies to coaches, and returns an empty list when the query has insufficient overlap.
- **Actions.** Rescheduling requires 12 hours’ notice on the current booking and allows three successful moves per student per request month. The service rejects nonfuture times, paused programmes, overlaps, and the Dec 30–Jan 3 break. Adjacent bookings are valid. Feedback and escalation remain available while paused and are recorded locally.
- **Storage.** A lock serializes calls in one process. Successful actions update `actions_log.jsonl` atomically, and rescheduled sessions replay from it after restart. Reset removes the log and restores the original fixture state.

## Project structure

```text
alcovia-assistant-tools/
├── app.py              # Flask routes, access checks, and action log
├── requirements.txt    # Python dependencies
├── test_app.py         # HTTP contract and policy tests
└── data/
    ├── meta.json         # Fixed clock and timezone
    ├── sample_calls.json # Official request and response pairs
    └── *.json            # Student, family, coach, and programme fixtures
```

## API

| Endpoint | Behavior |
| --- | --- |
| `GET /tools` | Tool descriptions, argument schemas, and error guidance |
| `POST /tools/<name>` | Runs a read tool or records an action |
| `POST /reset` | Resets the evaluator’s state |

Success returns `ok: true` with `data`. Failure returns `ok: false` with an `error` containing `code` and `message`.

### Example requests

Send each body as JSON with `Content-Type: application/json` to the listed path on `http://localhost:8000`. The last three examples record actions. Use `POST /reset` to restore the original fixtures before replaying them. See [the official samples](data/sample_calls.json) for expected responses.

| POST path | JSON body |
| --- | --- |
| `/tools/list_students` | `{"caller_id": "P001", "role": "parent", "args": {}}` |
| `/tools/get_roadmap` | `{"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001"}}` |
| `/tools/list_sessions` | `{"caller_id": "ST001", "role": "teen", "args": {"student_id": "ST001", "status": "upcoming"}}` |
| `/tools/get_progress` | `{"caller_id": "P012", "role": "parent", "args": {"student_id": "ST012", "from": "2026-11-01", "to": "2026-12-21"}}` |
| `/tools/search_faqs` | `{"caller_id": "ST004", "role": "teen", "args": {"query": "how long is a mentor session"}}` |
| `/tools/reschedule_session` | `{"caller_id": "P014", "role": "parent", "args": {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00+05:30"}}` |
| `/tools/escalate_to_coach` | `{"caller_id": "P009", "role": "parent", "args": {"student_id": "ST009", "reason": "mentor_change", "summary": "Parent asked to change Vivaan's mentor because the current session timings clash with his football practice. They prefer weekday evenings after 6 PM."}}` |
| `/tools/log_feedback` | `{"caller_id": "ST010", "role": "teen", "args": {"student_id": "ST010", "text": "The last workshop was too fast. I could not finish the exercise."}}` |

## Tests

Run `python -m unittest -v`. The [12 test groups](test_app.py) cover all eight supplied examples, 495 caller–student pairs, FAQ visibility, scheduling conflicts, and replay and reset.
