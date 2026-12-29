# CoachZini Prices

A free web page with auction house prices for World of Warcraft: Forever, made for beginners.
It shows what things usually cost, how that changed, and what is worth crafting.

- `collector/` reads Blizzard's official game data service. Plain Python, nothing to install.
- `site/` is the page. Plain HTML, CSS and JavaScript.
- `tests/` checks both against a stand-in service with made-up prices.

## How it stays within Blizzard's rules

- The page is free and has no paid parts.
- Prices, names and recipes are kept for less than 30 days. They are never stored in this repository.
- The key lives only in GitHub's encrypted secrets, as `BLIZZARD_ID` and `BLIZZARD_SECRET`.

All prices come from Blizzard Entertainment. This fan project isn't made, approved or supported by Blizzard.
World of Warcraft and Blizzard Entertainment are trademarks of Blizzard Entertainment, Inc.

The fonts Sora and Inter are used under the SIL Open Font License; the licences are in `site/fonts`.

## Try it at home

    python3 tests/sample.py sample
    python3 -m http.server --directory sample

Then open http://localhost:8000. All prices in that copy are made up.
