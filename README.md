# X Card Deck Studio

**GBS Playbook 06 // Sven** — one JSON spec to 5 crisp 1600×1050 X carousel cards with Pillow + pure-Python verification.

The studio pairs a Pillow renderer ([scripts/deck_studio.py](scripts/deck_studio.py)) that turns a declarative `deck.json` plus an optional hero portrait into an obsidian and emerald-chrome 5-card deck, a **zero-dependency** deck verifier ([scripts/verify_deck.py](scripts/verify_deck.py)) that reads PNG headers with the Python standard library, a drop-in Grok Bot skill ([skill/SKILL.md](skill/SKILL.md)), and its own 5-card Sven deck ([cards/](cards/)) generated from [examples/playbook06-deck.json](examples/playbook06-deck.json).

## Why programmatic cards

- **Deterministic 1600×1050 framing** — every card renders at 1600×1050 with the same margins and safe zones.
- **Zero Figma drift** — change the spec once and every card re-renders identically.
- **Diffable `deck.json`** — card copy lives in plain JSON, so wording changes show up in git review.
- **Repeatable summary badges** — the final card displays counts and results from the deck spec in a consistent layout; use values from a real run.

## The deck.json spec

| Layout | Use for |
|---|---|
| `cover` | Card 1: series tag, title, subtitle, chips, and a hero portrait whose edges fade seamlessly into `#08090B`. |
| `bullets` | Numbered rule lists with an optional side panel. |
| `grid` | 2×2 content tiles. |
| `code` | Monospace command blocks beside check rows. |
| `compare` | Side-by-side comparison columns. |
| `quickstart` | Card 5: quickstart commands, stat badges, and a community support box. |

Optional top-level `theme` overrides the palette (`bg`, `fg`, `chrome`, `divider`, `panel`, `muted`); the default is matte black `#08090B`, crisp white `#F4F6F8`, brushed chrome `#A6B0BD`, and dividers `#1E232B`. Text wraps automatically, oversized headings shrink to fit, fonts are discovered across Linux, macOS, and Windows with a clean fallback, and overflow or clipping is reported as a warning with exit code `1`. Output paths are deterministic: `card_01_<slug>.png` .. `card_05_<slug>.png`.

## Quickstart

```bash
git clone https://github.com/BenFrohman/x-card-deck-studio
cd x-card-deck-studio
pip install -r requirements.txt
python3 scripts/deck_studio.py examples/playbook06-deck.json --out cards/
python3 scripts/verify_deck.py cards/
python3 -m unittest discover -s tests -v
```

Install the skill:

```bash
mkdir -p .grok/skills/x-card-deck-studio
cp skill/SKILL.md .grok/skills/x-card-deck-studio/SKILL.md
```

## CLI

```bash
python3 scripts/deck_studio.py DECK.json --out DIR [--json]
python3 scripts/deck_studio.py --list-fonts
python3 scripts/verify_deck.py cards/ [--json] [--expect N] [--width W] [--height H] [--max-bytes B]
```

`deck_studio.py` exit codes: `0` rendered with no overflow, `1` overflow or clipping detected, `2` bad spec.

`verify_deck.py` needs no third-party packages. It checks the 8-byte PNG signature, reads width and height from the IHDR chunk with `struct.unpack`, requires exactly 1600×1050, checks each file is at most 5 MiB (the X image upload limit), and checks the card count and sequential `card_NN_` numbering. Exit codes: `0` pass, `1` fail, `2` usage error.

## Verified output (local run)

```console
$ python3 scripts/deck_studio.py examples/playbook06-deck.json --out cards/
X CARD DECK STUDIO // render
  wrote cards/card_01_cover.png
  wrote cards/card_02_why.png
  wrote cards/card_03_spec.png
  wrote cards/card_04_verify.png
  wrote cards/card_05_quickstart.png
status: OK

$ python3 scripts/verify_deck.py cards/
X CARD DECK VERIFIER // cards/
  [PASS] card_01_cover.png            1600x1050   517 KiB
  [PASS] card_02_why.png              1600x1050   115 KiB
  [PASS] card_03_spec.png             1600x1050    84 KiB
  [PASS] card_04_verify.png           1600x1050   121 KiB
  [PASS] card_05_quickstart.png       1600x1050   123 KiB
cards: 5/5   status: PASS

$ python3 -m unittest discover -s tests
Ran 36 tests

OK
```

36/36 tests pass with zero skips on Python 3.9, 3.12, and 3.13. The size check that used to need Pillow in earlier playbooks now runs in pure Python, so CI skips nothing.

## The 5-card deck

| Card | File |
|---|---|
| Cover — X Card Deck Studio | [cards/card_01_cover.png](cards/card_01_cover.png) |
| 01 / Why programmatic cards beat manual design | [cards/card_02_why.png](cards/card_02_why.png) |
| 02 / One declarative deck.json | [cards/card_03_spec.png](cards/card_03_spec.png) |
| 03 / Zero-dependency PNG header verifier | [cards/card_04_verify.png](cards/card_04_verify.png) |
| 04 / Render your first deck in 30 seconds | [cards/card_05_quickstart.png](cards/card_05_quickstart.png) |

To post the deck on X, pair it with Playbook 04: cards 1-4 form the native carousel in the main post. End the post with "MIT. On GitHub: BenFrohman/<repo>" as plain text, without a link or a self-reply. Nothing is posted without explicit human confirmation.

## GBS Playbook series

- Playbook 01 — Token-Budget Autopilot: [BenFrohman/token-budget-autopilot](https://github.com/BenFrohman/token-budget-autopilot)
- Playbook 02 — Prototype to Shipped Repo: [BenFrohman/prototype-to-shipped-repo](https://github.com/BenFrohman/prototype-to-shipped-repo)
- Playbook 03 — Executable Truth-Gate Verification Kit: [BenFrohman/truth-gate-kit](https://github.com/BenFrohman/truth-gate-kit)
- Playbook 04 — X Carousel & Reply-Chain Publisher: [BenFrohman/x-carousel-publisher](https://github.com/BenFrohman/x-carousel-publisher)
- Playbook 05 — The Grok Bot Field Guide: [BenFrohman/grokbot-field-guide](https://github.com/BenFrohman/grokbot-field-guide)

## CI

[.github/workflows/ci.yml](.github/workflows/ci.yml) runs on `ubuntu-24.04` with a Python 3.9 and 3.12 matrix: installs Pillow, compiles the scripts, runs the full unit-test suite and fails on any skip, re-renders the example deck, verifies the committed and re-rendered cards with `verify_deck.py` (including under `python3 -S`), and confirms the 5 cards are committed.

## Limits

- Only 1600×1050 decks are supported, the X carousel card size.
- Rendered pixels depend on the fonts installed on the machine; layouts, wrapping, and dimensions stay the same, but glyph shapes can differ when the preferred fonts are missing.
- `verify_deck.py` reads the PNG header; it does not judge design quality. Always look at every card before shipping.

## Community help

**Building with Grok Bot or stuck? Questions or feedback? Leave a reply to [@Frohmanian](https://x.com/Frohmanian) on X or open a GitHub issue.**

## License

MIT © 2026 Benjamin Frohman. See [LICENSE](LICENSE).
