# search.py — Incremental Search Kitten for kitty

A single-file [kitty](https://sw.kovidgoyal.net/kitty/) kitten that adds
**incremental search with auto-scroll-to-match** over the scrollback buffer.

The killer feature: when you navigate to a match that is outside the current
viewport, kitty **automatically scrolls there** — no manual scrolling needed.

---

## Installation

1. Copy `search.py` to a convenient location, e.g. `~/.config/kitty/search.py`.

2. Add the following line to `~/.config/kitty/kitty.conf`:

   ```
   map ctrl+shift+f launch --allow-remote-control kitty +kitten ~/.config/kitty/search.py
   ```

3. Reload kitty (`ctrl+shift+f5`) or restart.

That's it — no pip packages, no build step. The kitten uses only Python's
standard library and kitty's built-in APIs.

---

## Usage

Press `ctrl+shift+f` (or your configured shortcut) while inside a kitty
window. A search bar appears at the bottom of the screen:

```
/> pattern                [3/47] L I
```

Start typing to search. Results appear instantly.

### Keybindings

| Key             | Action                                      |
| --------------- | ------------------------------------------- |
| Type characters | Append to search pattern (incremental)      |
| `Backspace`     | Delete last character                       |
| `Ctrl+w`        | Delete previous word                        |
| `Ctrl+u`        | Clear entire pattern                        |
| `Ctrl+a`        | Move cursor to start of pattern             |
| `Ctrl+e`        | Move cursor to end of pattern               |
| `Tab`           | Toggle Regex ↔ Literal mode                 |
| `Ctrl+i`        | Toggle case sensitivity                     |
| `Ctrl+n`        | Next match                    |
| `Ctrl+p`        | Previous match                |
| `Enter`         | Jump to current match and exit              |
| `Esc`           | Cancel and restore original scroll position |

---

## Features

### Incremental Search

Search results update after every keystroke — no Enter needed.

### Auto-Scroll to Match ✨

Navigating with `n` / `N` automatically scrolls the viewport to the matching
line, even if it is thousands of lines away. Smooth animation (ease-out
cubic at 60 fps) makes the jump feel polished.

### Regex and Literal Modes

- **Literal** (default, flag `L`): special regex characters are auto-escaped.
  Searching for `$1.00` works as expected.
- **Regex** (flag `R`): full Python `re` syntax.

Toggle with `Tab`.

### Case Sensitivity

- **Case-insensitive** (default, flag `I`)
- **Case-sensitive** (flag `C`)

Toggle with `Ctrl+i`.

### Live Match Counter

The search bar shows `[current/total]` in real time. The counter turns red
when there are no matches.

### Graceful Edge Cases

- Empty scrollback → friendly message, no crash.
- No matches → counter shows `[0/0]`, scroll position unchanged.
- Invalid regex → treated as no match, no crash.
- Pattern longer than 200 characters → silently capped.
- Unicode, emoji, and wide characters → handled natively.

---

## Search Bar Reference

```
/> hello world           [3/47] L I
^  ^^^^^^^^^^^           ^^^^^^ ^ ^
│  │                     │      │ └─ I = case-insensitive  C = case-sensitive
│  │                     │      └─── L = literal mode      R = regex mode
│  │                     └────────── [current / total matches]
│  └──────────────────────────────── pattern you typed
└─────────────────────────────────── search prompt
```

---

## Performance

Measured on Python 3.14 (Linux) on the author's machine; results will vary
by CPU and Python build.

| Scrollback size | Search time |      RAM |
| --------------- | ----------: | -------: |
| 1 000 lines     |     0.25 ms |  0.13 MB |
| 10 000 lines    |     1.47 ms |  1.24 MB |
| 50 000 lines    |     6.35 ms |  6.22 MB |
| 100 000 lines   |    12.43 ms | 12.36 MB |

Incremental search (per keystroke, 10 000-line buffer): avg **1.37 ms**,
max **1.71 ms**.

Cache speedup on repeated identical pattern: **~557×** (cache hits are O(1)).

Run `python benchmark.py` to reproduce these numbers on your machine.

---

## Configuration

All tunable values live as named constants near the top of `search.py`:

| Constant                 | Default | Description                                 |
| ------------------------ | ------- | ------------------------------------------- |
| `MAX_PATTERN_LENGTH`     | `200`   | Maximum characters accepted in search bar   |
| `SMOOTH_SCROLL_DURATION` | `0.20`  | Animation duration in seconds (0 = instant) |
| `SMOOTH_SCROLL_FPS`      | `60`    | Target frames per second for animation      |
| `SEARCH_BAR_HEIGHT`      | `1`     | Rows occupied by the search bar             |

Colours are ANSI 256-colour palette indices and can be changed by editing the
`_COLOUR_*` constants.

---

## Architecture

`search.py` is a single file (~600 lines) with a clean separation of concerns:

```
SearchEngine          Pure-Python search logic, no kitty dependency.
                      Caches last result for O(1) re-renders.

SearchState           Frozen snapshot of all UI state (dataclass).

SearchUI              ANSI-escape rendering of the search bar.
                      No curses, no external libraries.

ScrollbackAccessor    Thin wrapper around kitty's window/screen APIs.
                      Easy to mock in unit tests.

SmoothScroller        Ease-out cubic animation over ScrollbackAccessor.

SearchKitten          Top-level orchestrator; handles key events and
                      wires everything together.
```

---

## Contributing

1. Fork the repo and create a branch.
2. (Optional) Install development tools:
   ```bash
   pip install mypy pylint
   ```
3. Run the unit test suite (the project uses `unittest`):
   ```bash
   python -m unittest -v
   ```
   The current test suite runs 67 tests locally.
4. Run the benchmark harness:
   ```bash
   python benchmark.py
   ```
5. Quick sanity checks:
   ```bash
   python -m py_compile search.py
   ```
6. Run type checks or linters if desired:
   ```bash
   mypy search.py --strict
   pylint search.py
   ```
7. Open a PR with a clear description of what changed and why.

Please follow [PEP 8](https://peps.python.org/pep-0008/) and include Google-
style docstrings on public functions and classes where helpful.

---

## License

MIT — see [LICENSE](https://github.com/Mobinshahidi/kitty-search/blob/main/LICENSE) for details.
