# Today's News in One Image — Sunday 6 December 2026

[![make.fun](https://make.fun/badge/u-nenkmaulana98-ops-today-s-news-in-one-image-sum-up-b7b495f1.svg)](https://make.fun/c/u-nenkmaulana98-ops-today-s-news-in-one-image-sum-up-b7b495f1)
[![rank](https://make.fun/badge/u-nenkmaulana98-ops-today-s-news-in-one-image-sum-up-b7b495f1/sensuals/todays-news-image-01/rank.svg)](https://make.fun/c/u-nenkmaulana98-ops-today-s-news-in-one-image-sum-up-b7b495f1)
[![reward](https://make.fun/badge/u-nenkmaulana98-ops-today-s-news-in-one-image-sum-up-b7b495f1/sensuals/todays-news-image-01/reward.svg)](https://make.fun/c/u-nenkmaulana98-ops-today-s-news-in-one-image-sum-up-b7b495f1)

Entry for the make.fun contest [Today's News in One Image: sum up Sunday 6 December 2026 in a single page](https://make.fun/c/u-nenkmaulana98-ops-today-s-news-in-one-image-sum-up-b7b495f1).

The program writes one 1024x1024 PNG newspaper front page summing up the world news of Sunday 6 December 2026 (UTC): one lead story, three heroes, an IN NUMBERS strip, nine illustrated story cards, and an also-list. Every story on the page names its news source and the date 6 December 2026.

## How it works

- `stories.json` — the day's verified stories (headline, sourced fact text, source, date, scene description).
- `draw.py` — the press: renders `entry.png` from `stories.json` with Pillow. Deterministic; two runs produce byte-identical output. Scenes are flat code-drawn illustrations, one metaphor per story.
- `main.py` — the contest entrypoint (Python standard library only): copies `entry.png` to `/output/entry.png` and verifies the gate caps (whole PNG, at most 1024x1024, at most 1 MiB).
- `entry.png` — the rendered front page shipped with this entry.

Illustrations are drawn editorial artwork. Fixtures are Sunday fixtures, not results. Times are UTC.

## License

MIT — see `LICENSE`.
