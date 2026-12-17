# Alcovia assistant tools

Use Python 3.11+ and install dependencies with `python -m pip install -r requirements.txt`. Start with **`python app.py`**. The single-process service listens on localhost:8000 (override with `PORT`). Run the isolated HTTP contract and policy tests with `python -m unittest -v`.

Discover the eight tools at `GET /tools`. Send the app-authenticated caller_id, role and args as JSON to `POST /tools/<name>`. On forbidden, stop. On needs_clarification or invalid_request, ask for the missing or corrected input. On not_found, explain that the requested record is unavailable. Run locally behind the trusted caller boundary described in the brief. The evaluator's `POST /reset` restores the initial state.

## Data findings and decisions

- The 15 students include siblings sharing a parent, a student with two parents, two Aaravs on one coach's roster, and a name with leading whitespace. Match names case-insensitively inside the caller's scope. Use exact IDs for actions. Parent and coach relationships must agree in both records.
- ST015 has no roadmap. Return not_found. Empty progress or session lists are valid. Session summaries use only the family field for all roles. Missing summaries stay null. Internal notes contain sensitive observations and instruction-like text.
- Use the clock in meta.json. S006 is scheduled in the past, S007 uses UTC, and S009 is cancelled. Compare actual instants, require scheduled status for upcoming results, and retain source status for history.
- Keep the newest FAQ per question and filter internal entries to coaches. Match question terms and return an empty list for unsupported queries. Current rescheduling policy allows three moves per student per month with 12 hours' notice on the original session. Count successful requests in the request month.
- Refuse moves for paused students, nonfuture targets, the Dec 30-Jan 3 winter break, and overlapping student or mentor bookings. Adjacent bookings are valid. Feedback and coach escalation remain available while paused.
- Original fixtures stay immutable. Each successful action adds a JSON line. Under a single-process lock the service replaces the log atomically and derives session changes from it, including after restart. Reset removes the log. Actions have no external delivery.
