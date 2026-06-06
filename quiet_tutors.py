
from __future__ import annotations

import argparse
import csv
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path


TODAY = date(2026, 5, 29)
QUIET_DAYS = 21


def clean_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


def parts(name: str) -> list[str]:
    return clean_name(name).split()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, object]], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def parse_session_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def possible_abbreviation(log_name: str, roster_name: str) -> bool:
    """Catch names like 'J. Smith' or 'Sarah L.' without deciding ambiguity here."""
    log = parts(log_name)
    roster = parts(roster_name)
    if len(log) != 2 or len(roster) < 2:
        return False

    log_first, log_last = log
    roster_first, roster_last = roster[0], roster[-1]
    first_ok = log_first == roster_first or (
        len(log_first) == 1 and log_first == roster_first[:1]
    )
    last_ok = log_last == roster_last or (
        len(log_last) == 1 and log_last == roster_last[:1]
    )
    return first_ok and last_ok


def match_name(
    session_name: str,
    tutors: list[dict[str, str]],
    exact_names: dict[str, dict[str, str]],
) -> tuple[str | None, str]:
    cleaned = clean_name(session_name)
    if cleaned in exact_names:
        return exact_names[cleaned]["tutor_id"], "exact name match"

    matches = [tutor for tutor in tutors if possible_abbreviation(session_name, tutor["name"])]
    if len(matches) == 1:
        tutor = matches[0]
        return tutor["tutor_id"], f"abbreviation match to {tutor['name']}"
    if len(matches) > 1:
        names = ", ".join(tutor["name"] for tutor in matches)
        return None, f"ambiguous abbreviation: {names}"

    return None, "no roster match"


def build_reports(tutors_path: Path, sessions_path: Path, out_dir: Path) -> None:
    tutors = read_csv(tutors_path)
    sessions = read_csv(sessions_path)
    exact_names = {clean_name(tutor["name"]): tutor for tutor in tutors}

    last_seen: dict[str, date] = {}
    match_notes: dict[str, set[str]] = defaultdict(set)
    unmatched_counts: Counter[tuple[str, str]] = Counter()
    unmatched_latest: dict[str, date] = {}

    for session in sessions:
        session_date = parse_session_date(session["date"])
        session_name = session["tutor_name"]
        tutor_id, note = match_name(session_name, tutors, exact_names)

        if tutor_id:
            last_seen[tutor_id] = max(last_seen.get(tutor_id, session_date), session_date)
            match_notes[tutor_id].add(note)
            continue

        unmatched_counts[(session_name, note)] += 1
        unmatched_latest[session_name] = max(
            unmatched_latest.get(session_name, session_date), session_date
        )

    quiet_rows = []
    for tutor in tutors:
        tutor_id = tutor["tutor_id"]
        last_session = last_seen.get(tutor_id)
        days_since = None if last_session is None else (TODAY - last_session).days
        if days_since is not None and days_since < QUIET_DAYS:
            continue

        quiet_rows.append(
            {
                "tutor_id": tutor_id,
                "name": tutor["name"],
                "subject": tutor["subject"],
                "phone": tutor["phone"],
                "email": tutor["email"],
                "last_session_date": "" if last_session is None else last_session.isoformat(),
                "days_since_session": "" if days_since is None else days_since,
                "reason": "no matched sessions found"
                if days_since is None
                else f"{days_since} days since last session",
                "match_notes": "; ".join(sorted(match_notes.get(tutor_id, []))),
                "suggested_action": "Check in and confirm availability for students.",
            }
        )

    unmatched_rows = [
        {
            "session_tutor_name": name,
            "session_count": count,
            "latest_session_date": unmatched_latest[name].isoformat(),
            "issue": issue,
        }
        for (name, issue), count in unmatched_counts.items()
    ]

    out_dir.mkdir(parents=True, exist_ok=True)
    quiet_fields = [
        "tutor_id",
        "name",
        "subject",
        "phone",
        "email",
        "last_session_date",
        "days_since_session",
        "reason",
        "match_notes",
        "suggested_action",
    ]
    unmatched_fields = ["session_tutor_name", "session_count", "latest_session_date", "issue"]

    quiet_rows.sort(key=lambda row: (row["last_session_date"] or "0000-00-00", row["name"]))
    unmatched_rows.sort(key=lambda row: row["session_tutor_name"])
    write_csv(out_dir / "quiet_tutors.csv", quiet_rows, quiet_fields)
    write_csv(out_dir / "unmatched_session_names.csv", unmatched_rows, unmatched_fields)

    print(f"Quiet tutors: {len(quiet_rows)}")
    print(f"Unmatched session names: {len(unmatched_rows)}")
    print(f"Wrote: {out_dir / 'quiet_tutors.csv'}")
    print(f"Wrote: {out_dir / 'unmatched_session_names.csv'}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Report quiet TMJ tutors.")
    parser.add_argument("--sessions", default="sessions.csv", type=Path)
    parser.add_argument("--tutors", default="tutors.csv", type=Path)
    parser.add_argument("--out", default=".", type=Path)
    args = parser.parse_args()
    build_reports(args.tutors, args.sessions, args.out)


if __name__ == "__main__":
    main()
