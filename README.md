<div align="center">

# Alcovia Assistant Tools

**A Flask API for Alcovia’s student, parent, and coach assistant.**

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](#quick-start)
[![Flask 3.0.3](https://img.shields.io/badge/Flask-3.0.3-000000?logo=flask)](requirements.txt)

[Quick start](#quick-start) · [Design](#design) · [API](#api) · [Tests](#tests)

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

## API

| Endpoint | Behavior |
| --- | --- |
| `GET /tools` | Tool descriptions, argument schemas, and error guidance |
| `POST /tools/<name>` | Runs a read tool or records an action |
| `POST /reset` | Resets the evaluator’s state |

- **Read** · `list_students`, `get_roadmap`, `list_sessions`, `get_progress`, `search_faqs`
- **Act** · `reschedule_session`, `escalate_to_coach`, `log_feedback`

Send `{"caller_id":"P001","role":"parent","args":{"student_id":"ST001"}}` to `POST /tools/get_roadmap`. Success returns `ok: true` with `data`. Failure returns `ok: false` with an `error` containing `code` and `message`. See the [sample calls](data/sample_calls.json) for response shapes.

## Tests

Run `python -m unittest -v`. The [12 test groups](test_app.py) cover all eight supplied examples, 495 caller–student pairs, FAQ visibility, scheduling conflicts, and replay and reset. The [Flask service](app.py), [fixtures](data/), and [tests](test_app.py) are in the repository root.
