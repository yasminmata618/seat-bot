"""
GMU seat bot (GitHub Actions version).

One run checks every watched section every few minutes for about 5 hours, then
the workflow starts the next run. Phone alerts go through ntfy. What it saw is
kept in state.json between runs, so the same opening isn't sent twice.

To stop it early: Actions > GMU seat bot > "..." > Disable workflow, then
cancel the run that is in progress.
"""
import json
import os
import sys
import time
from datetime import date, datetime

import requests

# ---------------- EDIT THIS PART ----------------
TERM = "202710"  # Spring 2027
# Optional settings per course:
#   "only": keep sections with this text in the title or note
#   "seats_only": True means no waitlist alerts, just open seats
COURSES = [
    ("IT", "206", {}),
    ("ENGH", "302", {"only": "Natural Sci", "seats_only": True}),
]
ONLINE_ONLY = True
CHECK_EVERY_SECONDS = 180
RUN_MINUTES = 300  # GitHub ends any run at 6 hours
STOP_AFTER = date(2027, 1, 27)  # add deadline is Jan 26; GitHub runs on UTC time
# ------------------------------------------------

BASE = "https://ssbstureg.gmu.edu/StudentRegistrationSsb/ssb"
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()  # from the repo secret
MANUAL = os.environ.get("MANUAL") == "true"  # someone pressed "Run workflow"
STATE_FILE = "state.json"
RANK = {"FULL": 0, "WAITLIST": 1, "OPEN": 2}


def wanted(x, subject, number, options):
    text = f"{x.get('courseTitle') or ''} {x.get('note') or ''}".lower()
    return (x["subject"] == subject and x["courseNumber"] == number
            and (not ONLINE_ONLY or x["campusDescription"] == "Online")
            and options.get("only", "").lower() in text)


def fetch_course(s, subject, number):
    """Return every section of a course, reading all pages of results."""
    # Without this reset, Banner repeats the previous search's results.
    s.get(f"{BASE}/classSearch/resetDataForm", timeout=30).raise_for_status()
    rows = []
    while True:
        r = s.get(f"{BASE}/searchResults/searchResults", params={
            "txt_subject": subject, "txt_courseNumber": number,
            "txt_term": TERM, "pageOffset": len(rows), "pageMaxSize": 50,
            "sortColumn": "sequenceNumber", "sortDirection": "asc",
        }, timeout=30)
        r.raise_for_status()
        result = r.json()
        page = result.get("data") or []
        rows += page
        if not page or len(rows) >= result["totalCount"]:
            return rows
        time.sleep(1)


def fetch_all():
    """Return ({crn: section}, [errors]) for every watched course."""
    s = requests.Session()
    s.get(f"{BASE}/term/search", params={"mode": "search", "term": TERM},
          timeout=30).raise_for_status()
    sections, errors = {}, []
    for subject, number, options in COURSES:
        try:
            found = [x for x in fetch_course(s, subject, number)
                     if wanted(x, subject, number, options)]
            if not found:
                errors.append(f"{subject} {number}: no matching sections returned")
            for x in found:
                x["seats_only"] = options.get("seats_only", False)
                sections[x["courseReferenceNumber"]] = x
        except (requests.RequestException, ValueError, KeyError) as e:
            errors.append(f"{subject} {number}: {e}")
        time.sleep(1)
    return sections, errors


def name(x):
    return f"{x['subject']} {x['courseNumber']} {x['sequenceNumber']}"


def status(x):
    # An open seat with people waiting is normally offered to them first, so
    # it only counts as OPEN when nobody is on the waitlist.
    if x["seatsAvailable"] > 0 and x["waitCount"] == 0:
        return "OPEN"
    if x["waitAvailable"] > 0 and not x["seats_only"]:
        return "WAITLIST"
    return "FULL"


def describe(x):
    return (f"{name(x):<13} CRN {x['courseReferenceNumber']}  {status(x):<8} "
            f"seats {x['seatsAvailable']}/{x['maximumEnrollment']}  "
            f"waitlist {x['waitCount']}/{x['waitCapacity']}")


def build_alert(x, sections):
    crn = x["courseReferenceNumber"]
    if status(x) == "OPEN":
        title = f"SEAT OPEN: {name(x)}"
        body = f"{x['seatsAvailable']} seat(s). Register now with CRN {crn}."
        priority = 5
    else:
        title = f"Waitlist spot: {name(x)}"
        body = (f"{x['waitAvailable']} waitlist spot(s), {x['waitCount']} "
                f"already waiting. Join with CRN {crn}.")
        priority = 4
    if x["isSectionLinked"]:
        others = [o for o in sections.values() if o["isSectionLinked"]
                  and o["subjectCourse"] == x["subjectCourse"] and o is not x]
        body += "\nLecture and lab must be added together. Other part: "
        body += ", ".join(f"{o['sequenceNumber']} CRN {o['courseReferenceNumber']}"
                          f" ({o['seatsAvailable']} seats)" for o in others) or "see Patriot Web"
    return title, body, priority


def notify(title, body, priority=3):
    try:
        r = requests.post("https://ntfy.sh", json={
            "topic": NTFY_TOPIC, "title": title, "message": body,
            "priority": priority, "click": "https://patriotweb.gmu.edu/",
        }, timeout=30)
        r.raise_for_status()
        return True
    except requests.RequestException as e:
        print(f"  could not send alert, will retry: {e}")
        return False


def process(sections, last):
    """Alert on every section whose status improved since the last check."""
    for crn, x in sections.items():
        now = status(x)
        if RANK[now] > RANK[last.get(crn, "FULL")]:
            title, body, priority = build_alert(x, sections)
            print(f"  ALERT {title}")
            if not notify(title, body, priority):
                continue  # keep the old status so the next check retries
        last[crn] = now


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"last": {}, "bad_checks": 0}


def check(state, first):
    """Do one full check and save what was seen."""
    try:
        sections, errors = fetch_all()
    except Exception as e:  # keep running whatever GMU's site sends back
        sections, errors = {}, [f"GMU site: {e}"]
    counts = [status(x) for x in sections.values()]
    print(f"[{datetime.now():%b %d %H:%M} UTC] {len(counts)} sections, "
          f"{counts.count('OPEN')} open, {len(errors)} problems")
    for x in sections.values():
        if first or status(x) == "OPEN":
            print("  " + describe(x))
    for e in errors:
        print(f"  PROBLEM {e}")

    if first and MANUAL:
        if errors:
            notify("Seat bot has a problem", "\n".join(errors)[:500], 4)
        else:
            notify("Seat bot is working",
                   f"Checking {len(sections)} online sections every "
                   f"{CHECK_EVERY_SECONDS // 60} minutes:\n"
                   + "\n".join(f"{name(x)}: {status(x)}" for x in sections.values()), 4)

    process(sections, state["last"])
    state["bad_checks"] = state["bad_checks"] + 1 if errors else 0
    if state["bad_checks"] == 10:  # about 30 minutes in a row
        notify("Seat bot is having trouble", "\n".join(errors)[:500], 4)
    with open(STATE_FILE, "w") as f:
        json.dump(state, f)


def main():
    active = date.today() <= STOP_AFTER
    if "--active" in sys.argv:  # the workflow asks this before restarting
        sys.exit(0 if active else 1)
    if not active:
        print("The add deadline has passed, nothing to do.")
        return
    if not NTFY_TOPIC:
        sys.exit("NTFY_TOPIC secret is missing. Add it under Settings > "
                 "Secrets and variables > Actions.")
    state = load_state()
    end = time.monotonic() + RUN_MINUTES * 60
    first = True
    while date.today() <= STOP_AFTER:
        check(state, first)
        first = False
        if time.monotonic() + CHECK_EVERY_SECONDS > end:
            return
        time.sleep(CHECK_EVERY_SECONDS)


if __name__ == "__main__":
    main()
