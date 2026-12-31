#!/usr/bin/env python3
"""
Fill in every missing official Tango puzzle in puzzles-tango.js, up to today's.

    ./update-tango.py             # add whatever is missing
    ./update-tango.py --dry-run   # report only, write nothing
    ./update-tango.py --check 700 814   # compare existing entries to the web

Boards come from two independent answer sites. A board is only used if it has
exactly one solution and that solution is the one the site published. If the
sites disagree the puzzle is skipped; if only one has it, it is added with a
note.

Existing entries are never modified. Standard library only.
Exit status: 0 = up to date, 1 = some puzzles could not be added.
"""

import argparse
import json
import os
import re
import sys
import tempfile
import time
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

PUZZLES_JS = Path(__file__).resolve().parent / "puzzles-tango.js"
FIRST_DATE = date(2024, 10, 8)  # puzzle #1; same anchor as tango.html
USER_AGENT = "tango-puzzle-updater"
DELAY = 0.3  # seconds between requests, to be polite
SAVE_EVERY = 25  # save progress regularly during a long first download

HEADER = """\
// Tango Puzzle Library
//
// "number" is the official puzzle number; the date is calculated from it.
//   Anchor: #1 = 2024-10-08
//
// givens: one string per row.     S = sun, M = moon, . = empty
// right:  clues between each cell and the one to its right (one fewer per row).
// down:   clues between each cell and the one below it (one fewer row).
//         = same symbol, x = opposite symbols, . = no clue
//
// Boards are 6x6, except #321, which is 8x8.

const PUZZLES = [
];
"""


def puzzle_date(number):
    return FIRST_DATE + timedelta(days=number - 1)


def latest_number():
    """Today's puzzle number. New puzzles appear at midnight Pacific."""
    today = datetime.now(ZoneInfo("America/Los_Angeles")).date()
    return (today - FIRST_DATE).days + 1


# ── Sources: each takes a puzzle number and returns (puzzle, solution) or None
#    puzzle = {"givens": [...], "right": [...], "down": [...]}, solution = "SMMS..." read row by row

def fetch(url):
    time.sleep(DELAY)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", "replace")


def find_dict(node, wanted):
    """Depth-first search of nested JSON for a dict that satisfies wanted()."""
    stack = [node]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if wanted(node):
                return node
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return None


def build(n, givens, clues):
    """givens: n*n chars. clues: (row, col, 'r' or 'd', '=' or 'x') tuples."""
    right = [["."] * (n - 1) for _ in range(n)]
    down = [["."] * n for _ in range(n - 1)]
    for r, c, direction, kind in clues:
        if kind not in "=x":
            raise ValueError(f"unknown clue {kind!r}")
        (right if direction == "r" else down)[r][c] = kind
    return {
        "givens": [givens[r * n:(r + 1) * n] for r in range(n)],
        "right": ["".join(row) for row in right],
        "down": ["".join(row) for row in down],
    }


def from_awa(number):
    """The page embeds the board as JSON. Goes all the way back to #1."""
    html = fetch(f"https://awa.games/linkedin-games/tango/{number}/")
    for script in re.findall(r"<script[^>]*json[^>]*>(.*?)</script>", html, re.S):
        try:
            data = json.loads(script)
        except ValueError:
            continue
        entry = find_dict(data, lambda d: d.get("number") == number
                          and isinstance(d.get("board"), dict) and "givens" in d["board"])
        if not entry:
            continue
        n = entry["grid"]["cols"]
        clues = []
        for clue in entry["board"].get("constraints", []):
            i, direction, kind = re.fullmatch(r"(\d+)([rd])([=x])", clue).groups()
            clues.append((*divmod(int(i), n), direction, kind))
        cells = re.findall(r'<i class="s (sun|moon)"', html)[:n * n]
        solution = "".join("S" if s == "sun" else "M" for s in cells)
        return build(n, entry["board"]["givens"], clues), solution
    return None


def from_thewordfinder(number):
    """Page state is JSON. Its archive starts at #567 (2026-04-27)."""
    if number < 567:
        return None
    html = fetch(f"https://www.thewordfinder.com/linkedin-games-hub/tango-hints/{number}/")
    m = re.search(r'<script id="ng-state"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return None
    # Unknown numbers redirect to the latest puzzle, so match the number.
    entry = find_dict(json.loads(m[1]), lambda d: d.get("puzzle_number") == number
                      and isinstance(d.get("game"), dict))
    if not entry:
        return None
    game = entry["game"]
    symbol = {"sun": "S", "moon": "M"}
    n = game["size"]
    givens = ["."] * (n * n)
    for cell in game["lockedCells"]:
        givens[cell["row"] * n + cell["col"]] = symbol[cell["symbol"]]
    clues = []
    for k in game["constraints"]:
        (r1, c1), (r2, c2) = sorted([(k["row1"], k["col1"]), (k["row2"], k["col2"])])
        direction = {(0, 1): "r", (1, 0): "d"}[(r2 - r1, c2 - c1)]
        clues.append((r1, c1, direction, {"opposite": "x", "equal": "="}[k["type"]]))
    solution = "".join(symbol[s] for row in game["solution"] for s in row)
    return build(n, "".join(givens), clues), solution


SOURCES = {
    "awa.games": from_awa,
    "thewordfinder.com": from_thewordfinder,
}


# ── Validation ───────────────────────────────────────────────────────────────

def solve(p, limit=2):
    """Return up to `limit` solutions as strings, read row by row."""
    n = len(p["givens"])
    board, found = [], []

    def fits(i, v):
        r, c = divmod(i, n)
        if p["givens"][r][c] not in (".", v):
            return False
        row = board[r * n:i]
        col = board[c::n]
        for line in (row, col):
            if line.count(v) == n // 2 or line[-2:] == [v, v]:
                return False
        if c and p["right"][r][c - 1] != "." and (row[-1] == v) != (p["right"][r][c - 1] == "="):
            return False
        if r and p["down"][r - 1][c] != "." and (col[-1] == v) != (p["down"][r - 1][c] == "="):
            return False
        return True

    def step(i):
        if i == n * n:
            found.append("".join(board))
            return
        for v in "SM":
            if len(found) < limit and fits(i, v):
                board.append(v)
                step(i + 1)
                board.pop()

    step(0)
    return found


def problem_with(p, solution):
    """Return why a puzzle is not usable, or None if it is fine."""
    n = len(p["givens"])
    if n % 2 or not 4 <= n <= 12:
        return "unexpected board size"
    shape = [("givens", n, n, "SM."), ("right", n, n - 1, "=x."), ("down", n - 1, n, "=x.")]
    for key, rows, cols, chars in shape:
        if len(p[key]) != rows or any(len(r) != cols or set(r) - set(chars) for r in p[key]):
            return f"malformed {key}"
    solutions = solve(p)
    if len(solutions) != 1:
        return "more than one solution" if solutions else "no solution"
    if solutions[0] != solution:
        return "does not match its published solution"
    return None


def look_up(number):
    """Return (puzzle or None, message)."""
    votes, notes = {}, []
    for name, source in SOURCES.items():
        try:
            result = source(number)
            if result:
                problem = problem_with(*result)
                if problem:
                    notes.append(f"{name}: {problem}")
                else:
                    votes.setdefault(json.dumps(result[0]), []).append(name)
        except Exception as e:  # one broken site must not stop the other
            if getattr(e, "code", None) != 404:
                notes.append(f"{name}: {type(e).__name__}: {e}")
    extra = f" ({'; '.join(notes)})" if notes else ""
    if not votes:
        return None, "not found" + extra
    if len(votes) > 1:
        return None, "sources disagree" + extra
    (puzzle, names), = votes.items()
    label = "SINGLE SOURCE: " if len(names) == 1 else "agreed: "
    return json.loads(puzzle), label + ", ".join(names) + extra


# ── puzzles-tango.js ───────────────────────────────────────────────────────────────

ENTRY = re.compile(
    r"^[ \t]*\{\s*number:\s*(\d+),"
    r"\s*givens:\s*(\[[^\]]*\]),\s*right:\s*(\[[^\]]*\]),\s*down:\s*(\[[^\]]*\]),?\s*\}", re.M)


def existing_puzzles(text):
    puzzles = {}
    for m in ENTRY.finditer(text):
        number = int(m[1])
        if number in puzzles:
            sys.exit(f"puzzles-tango.js lists #{number} twice; fix that first.")
        puzzles[number] = dict(zip(("givens", "right", "down"), map(json.loads, m.group(2, 3, 4))))
    # Guard against hand-edited entries this parser cannot see, which would
    # otherwise look missing and be added a second time.
    expected = len(re.findall(r"^(?!\s*//).*?\bnumber:\s*\d", text, re.M))
    if expected != len(puzzles):
        sys.exit(f"Only understood {len(puzzles)} of {expected} entries in puzzles-tango.js; not touching it.")
    return puzzles


def insert(text, number, p):
    """Insert before the first older puzzle, keeping newest-first order."""
    entry = (f"  {{\n    number: {number},\n"
             f"    givens: {json.dumps(p['givens'])},\n"
             f"    right:  {json.dumps(p['right'])},\n"
             f"    down:   {json.dumps(p['down'])}\n  }}")
    for m in ENTRY.finditer(text):
        if int(m[1]) < number:
            return text[:m.start()] + entry + ",\n" + text[m.start():]
    end = text.rindex("];")
    head = text[:end].rstrip()
    comma = "" if head.endswith(("[", ",")) else ","
    return f"{head}{comma}\n{entry}\n{text[end:]}"


def save(path, text):
    """Replace the file in one step, so the website never sees half of it."""
    existing_puzzles(text)  # sanity check
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def main():
    ap = argparse.ArgumentParser(description="Add missing puzzles to puzzles-tango.js.")
    ap.add_argument("--dry-run", action="store_true", help="look up puzzles but write nothing")
    ap.add_argument("--check", nargs="+", type=int, metavar="N",
                    help="compare these existing puzzles with the web; writes nothing")
    args = ap.parse_args()

    text = PUZZLES_JS.read_text(encoding="utf-8") if PUZZLES_JS.exists() else HEADER
    have = existing_puzzles(text)

    if args.check:
        ok = True
        for number in args.check:
            puzzle, message = look_up(number)
            same = puzzle is not None and have.get(number) == puzzle
            ok &= same
            print(f"#{number} {'matches' if same else 'DOES NOT MATCH'} ({message})")
        return 0 if ok else 1

    missing = [n for n in range(1, latest_number() + 1) if n not in have]
    if not missing:
        print(f"puzzles-tango.js is up to date (#{max(have)}).")
        return 0

    added = 0
    for count, number in enumerate(missing, 1):
        puzzle, message = look_up(number)
        print(f"#{number} {puzzle_date(number)} {'ok  ' if puzzle else 'SKIP'} {message}", flush=True)
        if puzzle:
            text = insert(text, number, puzzle)
            added += 1
        if added and not args.dry_run and (count % SAVE_EVERY == 0 or count == len(missing)):
            save(PUZZLES_JS, text)

    failed = len(missing) - added
    print(f"{'Would add' if args.dry_run else 'Added'} {added} puzzle(s); {failed} still missing.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
