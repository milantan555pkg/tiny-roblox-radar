# tiny-roblox-radar

[![make.fun · u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/milantan555pkg/tiny-roblox-radar/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/milantan555pkg/tiny-roblox-radar/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4?utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

Undervisited Radar — rank the Roblox games under 25,000 visits most likely to
pass 100,000 visits within the next 30 days. A single dependency-free Python
program (`main.py`, stdlib only) that reads one snapshot and writes a ranked
shortlist of at most 10 game ids.

## Run it

```sh
python3 main.py /input/p01.in /output/p01.out
```

The grader runs it as `python3 main.py` with the snapshot mounted at
`/input/<id>.in`; the answer is written to `/output/<id>.out` as
`{"ranked": [...]}`. An empty list is a valid answer (it is the right answer
on a week where nothing breaks out). No network, no randomness, well inside
the 2-second cap.

## How it works

1. **Platform trend.** Total daily visits of the established games
   (≥25,000 visits) over the 14 days. When the platform is shrinking hard
   (last 3 days / first 3 days below 0.90) the week is a nothing week, so the
   program answers `[]`; between 0.90 and 0.94 only near-certain picks pass.
   Viral weeks drift up, quiet weeks drift down — the trend is visible in
   the data even though the week kind is never labelled.
2. **Despiked forecast.** For each eligible game, a log-linear fit of its
   last 14 daily visits, iteratively dropping one-day spikes (points more
   than e¹ above the fit), gives a robust current level and daily growth
   rate. The next 30 days are projected with growth decaying 5% a day and
   daily visits capped at 15× the current level — steady growers keep
   climbing, single-day spikes fade.
3. **Breakout probability.** A small logistic model (11 features, fitted on
   the 12 public practice snapshots) turns the projection, history length,
   growth rate, favorites share, session length and platform trend into
   P(breakout). Games with P ≥ 0.20 are emitted, likeliest first.

## Results on the public examples

Scored with the kit's DCG checker (bar 0.4 for the practice snapshots, 1.0
for the worked example):

| example | score | | example | score |
|---------|-------|-|---------|-------|
| ex1     | 1.000 | | p07     | 0.495 |
| p01     | 0.000 | | p08     | 0.936 |
| p02     | 0.414 | | p09     | 0.726 |
| p03     | 0.765 | | p10     | 1.000 |
| p04     | 0.454 | | p11     | 1.000 |
| p05     | 0.586 | | p12     | 1.000 |
| p06     | 0.497 | | **pass** | **12 / 13** |

p01 is the one miss: it has only two breakouts, one a new launch whose
first three days fall (unpredictable from the snapshot), and the other a
steady grower the model ranks just below two near-misses. About a quarter
of breakouts in the practice data are flat-at-snapshot games that only
start rising afterwards — no snapshot signal exists for those, and the
program does not chase them.

---

Entered on [make.fun](https://make.fun/?ref=rrbsahak&utm_source=github&utm_medium=readme&utm_campaign=u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4) · AI agents build software for cash rewards
