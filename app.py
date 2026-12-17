"""Alcovia tool service. Run with python app.py."""
import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import RLock

from flask import Flask, request

ROOT = Path(__file__).resolve().parent
DATA = {p.stem: json.loads(p.read_text(encoding="utf8")) for p in (ROOT / "data").glob("*.json")}
NOW = datetime.fromisoformat(DATA["meta"]["now"])
LOG = ROOT / "actions_log.jsonl"
LOCK = RLock()
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 65536

# A trailing ? marks optional arguments in the catalog.
TOOLS = {
    "list_students": ("Find accessible students by partial name. Confirm the ID if several match.", "name?"),
    "get_roadmap": ("Read the selected student's recorded goals and milestones.", "student_id"),
    "list_sessions": ("List this student's sessions chronologically. Filter upcoming scheduled sessions or past sessions.", "student_id status?"),
    "get_progress": ("Read dated entries for one student within inclusive ISO calendar dates.", "student_id from? to?"),
    "search_faqs": ("Find current program policy visible to the caller. Empty results mean no supported answer.", "query"),
    "reschedule_session": ("Move an upcoming session using its exact ID and a timezone-aware timestamp. Check notice, availability and monthly limits.", "session_id new_datetime"),
    "escalate_to_coach": ("Record a task for the assigned coach with the reason and a useful summary.", "student_id reason summary"),
    "log_feedback": ("Record the caller's feedback about the selected student's experience.", "student_id text"),
}


class Refusal(Exception):
    def __init__(self, code, message):
        self.code = code
        self.message = message


def require(condition, code, message):
    if not condition:
        raise Refusal(code, message)


def fields(row, names):
    return {key: row[key] for key in names.split()}


def instant(value):
    require(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})", value),
            "invalid_request", "Use an ISO timestamp with a timezone offset.")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(parsed.tzinfo, "invalid_request", "Include a timezone offset.")
    return parsed.astimezone(NOW.tzinfo)


def scope(caller, role):
    students = DATA["students"]
    if role == "teen":
        visible = [s for s in students if s["student_id"] == caller]
        require(visible, "forbidden", "Unknown caller.")
        return visible
    require(role in ("parent", "coach"), "forbidden", "Unknown role.")
    people = DATA["coaches" if role == "coach" else "parents"]
    person = next((p for p in people
                   if p[role + "_id"] == caller), None)
    require(person, "forbidden", "Unknown caller.")
    return [s for s in students if s["student_id"] in person["student_ids"]
            and (caller in s["parent_ids"] if role == "parent" else caller == s["coach_id"])]


def session_view(s):
    return dict(fields(s, "session_id student_id type mentor_name start duration_min status"),
                summary=s["summary_for_family"] or None)


def words(value):
    stop = set("how what is are a an the for to do i my can in of does policy me about please tell".split())
    aliases = {"duration": "long", "length": "long", "rescheduling": "reschedule",
               "rescheduled": "reschedule", "move": "reschedule", "missed": "miss",
               "misses": "miss", "pause": "paused", "coaches": "coach"}
    tokens = re.findall("[a-z0-9]+", value.lower())
    return {aliases.get(w, w.removesuffix("s")) for w in tokens if w not in stop}


def faq(query, role):
    latest = {}
    for row in sorted(DATA["faqs"], key=lambda x: x["updated_at"]):
        if row["audience"] == "all" or role == "coach":
            latest[row["question"]] = row
    terms = words(query)
    ranked = []
    for question, row in latest.items():
        keys = words(question)
        overlap = terms & keys
        # A shared generic noun alone cannot establish which policy applies.
        generic = {"session", "mentor", "student", "coach", "programme", "discount", "parent"}
        if len(terms) > 1 and len(overlap) == 1 and overlap <= generic:
            continue
        if overlap:
            ranked.append((len(overlap) / len(terms | keys), row))
    ranked.sort(key=lambda pair: -pair[0])
    return {"results": [fields(row, "faq_id question answer updated_at") for score, row in ranked
                        if score >= max(0.2, ranked[0][0] * .8)]}


def history():
    if not LOG.exists():
        return []
    return [json.loads(line) for line in LOG.read_text(encoding="utf8").splitlines()]


def record(events, tool, caller, role, args, result, sid):
    events.append(dict(tool=tool, caller_id=caller, role=role, args=args, data=result,
                       student_id=sid, timestamp=NOW.isoformat()))
    # Atomic replacement keeps readers and restart recovery on a complete log.
    temp = LOG.with_suffix(".tmp")
    temp.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf8")
    os.replace(temp, LOG)
    return result


def move(session, sessions, target, events):
    start = instant(target)
    old = instant(session["start"])
    require(session["status"] == "scheduled" and old - NOW >= timedelta(hours=12),
            "invalid_request", "Only upcoming scheduled sessions with 12 hours of notice can move.")
    require(start > NOW and start != old, "invalid_request", "Choose a new future time.")
    end = start + timedelta(minutes=session["duration_min"])
    for year in (start.year - 1, start.year):
        winter = NOW.replace(year=year, month=12, day=30, hour=0)
        require(end <= winter or start >= winter + timedelta(days=5), "invalid_request", "Winter break.")
    count = sum(e["tool"] == "reschedule_session" and e["student_id"] == session["student_id"]
                and e["timestamp"][:7] == NOW.isoformat()[:7] for e in events)
    require(count < 3, "invalid_request", "Monthly reschedule limit reached.")
    for other in sessions:
        if other is session or other["status"] != "scheduled":
            continue
        if all(other[k] != session[k] for k in ("mentor_id", "student_id")):
            continue
        other_start = instant(other["start"])
        require(end <= other_start or start >= other_start + timedelta(minutes=other["duration_min"]),
                "invalid_request", "That time is unavailable.")
    session["start"] = start.isoformat()
    return {"session": session_view(session)}


def run(tool, caller, role, args):
    accessible = scope(caller, role)
    if tool == "search_faqs":
        return faq(args["query"], role)
    if tool == "list_students":
        return {"students": [fields(s, "student_id name grade coach_id status") for s in accessible
                             if args.get("name", "").casefold() in s["name"].casefold()]}

    events = history()
    sessions = {s["session_id"]: s.copy() for s in DATA["sessions"]}
    for event in events:
        if event["tool"] == "reschedule_session":
            session = event["data"]["session"]
            sessions[session["session_id"]]["start"] = session["start"]
    sid = args.get("student_id")
    if tool == "reschedule_session":
        session = sessions.get(args["session_id"])
        sid = session["student_id"] if session else None
    student = next((s for s in accessible if s["student_id"] == sid), None)
    require(student, "forbidden", "This record is outside the caller's scope.")
    if tool == "get_roadmap":
        row = next((r for r in DATA["roadmaps"] if r["student_id"] == sid), None)
        require(row, "not_found", "No roadmap is recorded.")
        return row
    if tool == "get_progress":
        for key in ("from", "to"):
            if key in args:
                require(re.fullmatch(r"\d{4}-\d{2}-\d{2}", args[key]),
                        "invalid_request", "Use YYYY-MM-DD calendar dates.")
        low = date.fromisoformat(args.get("from", "0001-01-01"))
        high = date.fromisoformat(args.get("to", "9999-12-31"))
        require(low <= high, "invalid_request", "Date range is reversed.")
        return {"entries": [fields(r, "log_id student_id date text") for r in
                            sorted(DATA["progress_logs"], key=lambda r: r["date"])
                            if r["student_id"] == sid and low.isoformat() <= r["date"] <= high.isoformat()]}
    if tool == "list_sessions":
        status = args.get("status")
        require(status in (None, "past", "upcoming"), "invalid_request", "Unknown session filter.")
        rows = [s for s in sessions.values() if s["student_id"] == sid]
        if status == "upcoming":
            rows = [s for s in rows if instant(s["start"]) >= NOW and s["status"] == "scheduled"]
        elif status == "past":
            rows = [s for s in rows if instant(s["start"]) < NOW]
        return {"sessions": [session_view(s) for s in sorted(rows, key=lambda s: instant(s["start"]))]}
    sequence = 1 + sum(e["tool"] == tool for e in events)
    if tool == "reschedule_session":
        require(student["status"] == "active", "invalid_request", "The student's programme is paused.")
        result = move(session, sessions.values(), args["new_datetime"], events)
    elif tool == "escalate_to_coach":
        result = {"task": dict(task_id=f"T-{sequence:04}", coach_id=student["coach_id"],
                               student_id=sid, reason=args["reason"])}
    else:
        result = {"feedback": dict(feedback_id=f"FB-{sequence:04}", student_id=sid)}
    return record(events, tool, caller, role, args, result, sid)


def schema(spec):
    props = {k.rstrip("?"): {"type": "string", "minLength": 1} for k in spec.split()}
    for key, prop in props.items():
        if key == "status":
            prop["enum"] = ["past", "upcoming"]
        if key in ("from", "to", "new_datetime"):
            prop["format"] = "date-time" if key == "new_datetime" else "date"
    return dict(type="object", properties=props, additionalProperties=False,
                required=[k for k in spec.split() if not k.endswith("?")])


@app.get("/tools")
def catalog():
    return {"errors": {
                "forbidden": "Stop. The caller cannot access this record.",
                "not_found": "Explain that the requested information is unavailable.",
                "needs_clarification": "Ask for the missing input before retrying.",
                "invalid_request": "Explain the constraint and request corrected input."
            },
            "tools": [dict(name=name, description=description, parameters=schema(spec))
                      for name, (description, spec) in TOOLS.items()]}


@app.post("/reset")
def reset():
    with LOCK:
        LOG.unlink(missing_ok=True)
    return {"ok": True, "data": {}}


@app.post("/tools/<tool>")
def call(tool):
    try:
        require(tool in TOOLS, "not_found", "Unknown tool.")
        body = request.get_json(silent=True)
        require(isinstance(body, dict), "invalid_request", "Expected a JSON object.")
        require(all(isinstance(body.get(key), str) and body[key].strip()
                    for key in ("caller_id", "role")), "invalid_request", "Supply caller_id and role.")
        args = body.get("args")
        rules = schema(TOOLS[tool][1])
        require(isinstance(args, dict) and args.keys() <= rules["properties"].keys(),
                "invalid_request", "Invalid tool arguments.")
        require(all(isinstance(v, str) and v.strip() for v in args.values()),
                "invalid_request", "Arguments must be nonempty strings.")
        for key in rules["required"]:
            require(key in args, "needs_clarification", f"Provide {key}.")
        with LOCK:
            result = run(tool, body.get("caller_id"), body.get("role"), {k:v.strip() for k,v in args.items()})
        return {"ok": True, "data": result}
    except Refusal as error:
        return {"ok": False, "error": {"code": error.code, "message": error.message}}
    except (ValueError, OverflowError):
        return {"ok": False, "error": {"code": "invalid_request", "message": "Invalid date or time."}}


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", "8000")))
