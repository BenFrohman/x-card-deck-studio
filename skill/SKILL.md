---
name: x-card-deck-studio
description: X Card Deck Studio (GBS Playbook 06 // Sven). Author a declarative deck.json, render a crisp 5-card 1600x1050 obsidian and emerald-chrome X carousel with scripts/deck_studio.py (Pillow), verify dimensions, card count, and the 5 MiB upload cap with the zero-dependency scripts/verify_deck.py, visually inspect every card before shipping, and hand the deck to BenFrohman/x-carousel-publisher (Playbook 04) for the four-card X drop. Never posts to X without explicit human confirmation.
license: MIT
---

# X Card Deck Studio (GBS Playbook 06 // Sven)

One JSON spec in, five publication-grade 1600x1050 cards out, verified by a pure-Python PNG header reader.

## 1. Author the deck.json

Start from [examples/playbook06-deck.json](../examples/playbook06-deck.json). Top-level keys:

| Key | Meaning |
|---|---|
| \`size\` | Must be \`[1600, 1050]\` (X carousel card size). |
| \`brand\` | Top-left label, default \`GBS // SVEN\`. |
| \`footer_left\` | Default footer-left label for content cards. |
| \`hero\` | Optional portrait PNG, path relative to the deck.json or repo root. |
| \`theme\` | Optional palette override: \`bg\`, \`fg\`, \`chrome\`, \`divider\`, \`panel\`, \`muted\` (hex). Defaults: \`#08090B\`, \`#F4F6F8\`, \`#A6B0BD\`, \`#1E232B\`. |
| \`fonts\` | Optional \`{"sans": "/path/font.ttf", "mono": "/path/font.ttf"}\` overrides. |
| \`cards\` | Exactly 5 card objects, rendered in order to \`card_01_<slug>.png\` .. \`card_05_<slug>.png\`. |

Card layouts (\`layout\` field):

| Layout | Use for | Main fields |
|---|---|---|
| \`cover\` | Card 1 | \`series\`, \`title\` (string or list of lines), \`accent_lines\`, \`subtitle\`, \`chips\`, \`hero\`, \`hero_caption\`, \`top_right\`, \`footer_right\` |
| \`bullets\` | Numbered rules | \`eyebrow\`, \`title\`, \`items[{n,title,body}]\`, optional \`aside{blocks[{label,value,lines,highlight}]}\` |
| \`grid\` | 2x2 tiles | \`eyebrow\`, \`title\`, \`cells[{tag,title,body,code}]\`, \`columns\` |
| \`code\` | Commands + checks | \`eyebrow\`, \`title\`, \`columns[{label,kind: code or checks,lines or items,weight,size}]\` |
| \`compare\` | Side-by-side | \`eyebrow\`, \`title\`, \`left{...}\`, \`right{...}\` (same fields as code columns) |
| \`quickstart\` | Card 5 | \`eyebrow\`, \`title\`, \`blocks[{label,lines,size,weight}]\`, \`stats[{k,v}]\`, \`cta{label,lines,hero}\` |

Keep copy short: one idea per card, titles under ~45 characters, body lines that wrap to 2 lines. Only put numbers on cards that were actually produced by a run (test counts, verifier output).

## 2. Render

\`\`\`bash
pip install -r requirements.txt
python3 scripts/deck_studio.py examples/playbook06-deck.json --out cards/
python3 scripts/deck_studio.py my-deck.json --out out/ --json
python3 scripts/deck_studio.py --list-fonts
\`\`\`

The renderer wraps text automatically, shrinks oversized headings, discovers fonts across Linux, macOS, and Windows (falling back cleanly to Pillow's default), blends the hero portrait's edges into the background, and writes deterministic file names. Exit \`0\` = rendered with no overflow, \`1\` = overflow or clipping detected (the warnings name the card and line), \`2\` = bad spec.

## 3. Verify

\`\`\`bash
python3 scripts/verify_deck.py cards/
python3 scripts/verify_deck.py cards/ --json
\`\`\`

\`verify_deck.py\` uses only the Python standard library. It checks the PNG magic bytes, reads width and height from the IHDR chunk with \`struct.unpack\`, requires exactly 1600x1050, checks each file is at most 5 MiB (X upload limit), and checks the card count and sequential \`card_NN_\` numbering. Exit \`0\` = pass, \`1\` = fail, \`2\` = usage error.

Then run the tests:

\`\`\`bash
python3 -m unittest discover -s tests -v
\`\`\`

## 4. Visually inspect every card

Open all five PNGs and check each one before shipping:

1. Typography is crisp and no text is cut off, overlapping, or touching a panel border.
2. On the cover, the hero portrait fades seamlessly into the background with no visible rectangle.
3. Spacing is balanced; columns and rows align.
4. Every number, command, and URL on a card matches the live repo and the real test output.
5. Card 5 carries the quickstart commands and the community support line.

If anything is off, edit the deck.json (shorten copy, adjust \`size\`, \`weight\`, or line breaks), re-render, re-verify, and inspect again.

## 5. Pair with Playbook 04 for the four-card X drop

Use [BenFrohman/x-carousel-publisher](https://github.com/BenFrohman/x-carousel-publisher): cards 1-4 form the native carousel in the main post. End the post with "MIT. On GitHub: BenFrohman/<repo>" as plain text, without a link or a self-reply.

\`\`\`bash
python3 scripts/x_drop.py drop.json --dry-run
python3 scripts/x_drop.py drop.json --bundle x-drop-bundle
\`\`\`

Never publish to X without explicit human confirmation.

## Install as a Grok Bot skill

\`\`\`bash
mkdir -p .grok/skills/x-card-deck-studio
cp skill/SKILL.md .grok/skills/x-card-deck-studio/SKILL.md
\`\`\`

## Community help

Building with Grok Bot or stuck? Questions or feedback? Leave a reply to **@Frohmanian** on X or open a GitHub issue.
