# search.py — Incremental Search Kitten for kitty

A single-file [kitty](https://sw.kovidgoyal.net/kitty/) kitten that adds
**incremental search with auto-scroll-to-match** over the scrollback buffer.

Press your shortcut, type, navigate matches, press Enter: kitty scrolls the
window so the matched line is visible (centred when possible).

---

## Installation

1. Copy `search.py` to your kitty config directory, e.g.
   `~/.config/kitty/search.py`.

2. Add the following line to `~/.config/kitty/kitty.conf`:

   ```
   map ctrl+shift+f kitten search.py
   ```

3. Reload kitty (`ctrl+shift+f5`) or restart.

That's it — no pip packages, no build step. The kitten uses only Python's
standard library and kitty's built-in APIs.

Set `scrollback_lines` above the default (2000) if you want to search deeper
history:

```
scrollback_lines 50000
```

Requires kitty with the kitty keyboard protocol (0.40 or newer recommended;
tested on 0.47.4) and Python 3.9 or newer.

---

## Usage

Press `ctrl+shift+f` (or your configured shortcut) while inside a kitty
window. A search bar appears at the bottom of the screen:

```
/ pattern                [3/47] L I
```

Start typing to search. Results appear instantly, and the viewport jumps to
the current match. The window under the overlay is only scrolled when you
press Enter on a match.

### Keybindings

| Key             | Action                                        |
| --------------- | --------------------------------------------- |
| Type characters | Append to search pattern (incremental)        |
| `Backspace`     | Delete last character                         |
| `Ctrl+w`        | Delete previous word                          |
| `Ctrl+u`        | Clear entire pattern                          |
| `Tab`           | Toggle Literal ↔ Regex mode                   |
| `Ctrl+i`        | Toggle case sensitivity (also `Ctrl+s`)       |
| `Ctrl+n`        | Next match                                    |
| `Ctrl+p`        | Previous match                                |
| `Up` / `Down`   | Scroll the text view by 3 lines               |
| `PgUp` / `PgDn` | Scroll the text view by one page              |
| `Left` / `Right`| Scroll long lines horizontally by 8 columns   |
| `Home` / `End`  | Horizontal start / end of the longest line    |
| `Enter`         | Jump the window to the current match and exit |
| `Esc`           | Cancel without moving the window              |

`Ctrl+i` works because kitty's keyboard protocol distinguishes it from `Tab`;
`Ctrl+s` is an alias for terminals or habits where that is easier.

---

## Features

### Incremental Search

Search results update after every keystroke — no Enter needed.

### Auto-Scroll to Match

The kitten runs in-process, so kitty hands it the real window id. When you
press Enter, the window scrolls to the matched line with
`screen.scroll_to_absolute()`, centring the line when the scrollback allows.

Long logical lines are mapped to their visual rows before scrolling, so wrapped
lines land on the right row.

### Clipped, Horizontally Scrollable Rendering

Every rendered row is clipped and padded to exactly the terminal width, so a
long line never wraps and never corrupts the frame. Rows are shifted by a
horizontal offset bounded by the longest line; the offset resets whenever the
pattern, mode, case or current match changes.

### Regex and Literal Modes

- **Literal** (default, flag `L`): special regex characters are auto-escaped.
  Searching for `$1.00` works as expected.
- **Regex** (flag `R`): full Python `re` syntax.

Toggle with `Tab`.

### Case Sensitivity

- **Case-insensitive** (default, flag `I`)
- **Case-sensitive** (flag `C`)

Toggle with `Ctrl+i` or `Ctrl+s`.

### Live Match Counter

The search bar shows `[current/total]` in real time. The counter turns red
when there are no matches.

### Graceful Edge Cases

- Empty scrollback → friendly message, no crash.
- No matches → counter shows `[0/0]`, viewport unchanged.
- Invalid regex → treated as no match, no crash.
- Pattern longer than 200 characters → silently capped.
- Unicode, emoji, width-0 combining marks and wide characters → measured in
  terminal cells, never overflow the row.

---

## Search Bar Reference

```
/ hello world            [3/47] L I
^ ^^^^^^^^^^^            ^^^^^^ ^ ^
│ │                      │      │ └─ I = case-insensitive  C = case-sensitive
│ │                      │      └─── L = literal mode      R = regex mode
│ │                      └────────── [current / total matches]
│ └───────────────────────────────── pattern you typed
└─────────────────────────────────── search prompt
```

---

## Performance

Measured on Python 3.14 (Linux) on the author's machine; results will vary
by CPU and Python build. The compiled pattern is cached for repeated renders,
so per-keystroke highlight rendering does not recompile per line.

| Scrollback size | Search time |      RAM |
| --------------- | ----------: | -------: |
| 1 000 lines     |     0.25 ms |  0.13 MB |
| 10 000 lines    |     1.47 ms |  1.24 MB |
| 50 000 lines    |     6.35 ms |  6.22 MB |
| 100 000 lines   |    12.43 ms | 12.36 MB |

Run `python benchmark.py` to reproduce these numbers on your machine.

---

## Configuration

All tunable values live as named constants near the top of `search.py`:

| Constant             | Default | Description                                    |
| -------------------- | ------- | ---------------------------------------------- |
| `MAX_PATTERN_LENGTH` | `200`   | Maximum characters accepted in search bar      |
| `SEARCH_BAR_HEIGHT`  | `1`     | Rows occupied by the search bar                |
| `VSCROLL_STEP`       | `3`     | Lines moved per Up/Down press                  |
| `HSCROLL_STEP`       | `8`     | Columns moved per Left/Right press             |

Colours are ANSI 256-colour palette indices held in the `_FG_*` / `_BG_*`
constants.

---

## Architecture

`search.py` is a single file with a clean separation of concerns:

```
SearchEngine          Pure-Python search logic with pattern and result cache.
                      No kitty dependency.

SearchState           Mutable UI/search state (plain class).

render_line /         Cell-width aware rendering helpers. Every row is
render_bar            clipped and padded to exactly the terminal width.

SearchScreen          Frame composer + vertical/horizontal viewport state.

SearchController      Key dispatch and editing, no I/O; drives the engine,
                      state and screen. Fully unit-tested outside kitty.

SearchHandler         Thin kitty TUI handler: translates KeyEvents to
                      logical key names and paints the frame.

handle_result         @result_handler(type_of_input='screen-history'):
                      receives the accepted line index and scrolls the
                      target window with scroll_to_absolute().
```

The kitten declares `type_of_input='screen-history'`, so kitty feeds the
window's scrollback (history included) on stdin before the TUI loop starts.

---

## Contributing

1. Fork the repo and create a branch.
2. Run the unit test suite (standard library `unittest`, no kitty needed):
   ```bash
   python -m unittest -v
   ```
   The current test suite runs 105 tests locally, including render-width
   invariants, horizontal scroll clamping, key dispatch and the
   `scroll_to_absolute` arithmetic.
3. Run the benchmark harness:
   ```bash
   python benchmark.py
   ```
4. Quick syntax check:
   ```bash
   python -m py_compile search.py
   ```
5. Open a PR with a clear description of what changed and why.

Please follow [PEP 8](https://peps.python.org/pep-0008/) and include Google-
style docstrings on public functions and classes where helpful.

---

## License

MIT — see [LICENSE](https://github.com/Mobinshahidi/kitty-search/blob/main/LICENSE) for details.
