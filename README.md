# Tango Puzzle

A browser-based implementation of the Tango logic puzzle, inspired by the LinkedIn Tango game. Companion to [queens-game](https://github.com/mccorvie/queens-game).

## How to Play

Fill the grid (6×6, except for one 8×8 special, #321) with suns and moons:

- Each row and column has as many suns as moons.
- No more than two of the same symbol may be next to each other in a row or column.
- Cells joined by **=** match. Cells joined by **×** differ.

Click a cell for a sun, again for a moon, and once more to clear it. Right-click cycles the other way.

## Features

- Every official puzzle since #1 (October 8, 2024)
- Timer
- Undo (Ctrl+Z)
- Show errors — highlights broken rules after a short pause
- Randomize — shuffles the puzzle order, and rotates, reflects or swaps the symbols of each board

## Files

| File | Description |
|------|-------------|
| `tango.html` | The game (open in a browser) |
| `puzzles-tango.js` | Puzzle definitions; the format is described at the top |
| `update-tango.py` | Adds any missing official puzzles to `puzzles-tango.js` from the web |

## Updating Puzzles

```bash
./update-tango.py            # --dry-run to preview
```

This adds every missing puzzle up to today's. It cross-checks two answer sites, only accepts boards with exactly one solution, and never changes existing entries. It needs Python 3.9+ and nothing else.

To keep a web server current, run it from cron (times here assume a UTC clock):

```cron
20 12,20 * * * /path/to/tango-game/update-tango.py >> $HOME/tango-update.log 2>&1
```

## Running Locally

No build step required. Open `tango.html` directly, or serve the directory:

```bash
python3 -m http.server 8080
```

## Analytics (optional)

If you want Google Analytics, create a `googletag.html` file in the project root containing your Google tag snippet. This file is excluded from the repository via `.gitignore`.
