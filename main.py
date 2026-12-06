#!/usr/bin/env python3
"""Undervisited Radar: rank the Roblox games most likely to pass 100k visits.

Reads one snapshot from /input/<id>.in, writes {"ranked": [...]} to
/output/<id>.out. Stdlib only, deterministic, offline.

Method (fitted on the 12 public practice snapshots):
  1. Platform trend: total daily visits of established games (>=25k visits).
     A sharply shrinking platform (last-3-days / first-3-days < 0.90) means a
     nothing week -> answer []. Between 0.90 and 0.94 only near-certain picks.
  2. Per eligible game: a trimmed log-linear fit of the last 14 daily visits
     (iteratively drops one-day spikes > e^1 above the fit), giving a robust
     current level L and daily log-growth b. Positive growth is capped by
     history length (a 4-day fit may not claim the full growth cap: short
     histories are noisy). Project 30 days with growth decaying by 0.95/day
     and daily visits capped at 15x L.
  3. A small logistic model turns the projection, history length, growth,
     favorites share, session length and platform trend into P(breakout).
     Games whose own forecast clears 110k on a 7+ day history with
     non-negative growth, and which the model already rates plausible
     (P >= 0.08), are promoted to P = 0.30: the forecast itself clears the
     bar, so it should not lose to the model's lukewarm score. Emit every
     game with P >= 0.20 (at most 10), likeliest first.
"""
import json
import math
import os
import statistics
import sys

# --- fitted logistic weights (full fit on the 12 practice snapshots, L2=1.0) ---
# Features, in order: log_total, ndays, b, fav_c, sess_c, log_L, visits,
# plat, log_total*ndays, is_new, is_new*log_total.
_W = [-4.8421793821, 0.674700089, 0.2286052846, 0.252853151, 0.383454979,
      0.2979206546, 0.5266418487, -0.2940214702, 0.4442212367, 0.6102459083,
      0.0313176461, -0.1297950412]
_MU = [-2.343659048, 0.8521066208, 0.0165734124, 0.5233433096, 0.6704385211,
       -2.3037487909, 0.2460432674, 1.0983479935, -2.0555628235, 0.1272570937,
       -0.2409444275]
_SD = [1.347982521, 0.2877279672, 0.0632724433, 0.2931234894, 0.3325418681,
       1.5287427086, 0.2551535919, 0.2297245194, 1.4297058993, 0.3332607475,
       0.7868605564]
THRESH = 0.20
STRICT_THRESH = 0.45
RHO = 0.95
CAP = 15.0
B_MAX = 0.20
B_MIN = -0.05
WIN = 14
TRIM = 1.0


def _ols_log(pts):
    """Least squares on log(v) vs x. pts: [(x, v>0)]. Returns (level@last_x, slope)."""
    xs = [x for x, _ in pts]
    ys = [math.log(v) for _, v in pts]
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return math.exp(my), 0.0
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
    a = my - b * mx
    return math.exp(a + b * xs[-1]), b


def _fit_trimmed(pts):
    """OLS on log daily visits, iteratively dropping points > e^TRIM off the fit
    (one-day spikes). Returns (level, slope, kept_points)."""
    pts = list(pts)
    for _ in range(3):
        if len(pts) <= 4:
            break
        xs = [x for x, _ in pts]
        ys = [math.log(v) for _, v in pts]
        n = len(xs)
        mx = sum(xs) / n
        my = sum(ys) / n
        den = sum((x - mx) ** 2 for x in xs)
        if den == 0:
            break
        b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
        a = my - b * mx
        worst_i, worst_r = -1, 0.0
        for i, (x, y) in enumerate(zip(xs, ys)):
            r = abs(y - (a + b * x))
            if r > worst_r:
                worst_i, worst_r = i, r
        if worst_r > TRIM:
            pts.pop(worst_i)
        else:
            break
    if len(pts) < 2:
        return (pts[0][1] if pts else 0.0), 0.0, pts
    level, b = _ols_log(pts)
    return level, b, pts


def _platform_ratio(games):
    """Last-3-days / first-3-days total daily visits of established games."""
    est = [g for g in games
           if isinstance(g.get("visits"), (int, float)) and g["visits"] >= 25000
           and isinstance(g.get("daily_visits"), list) and len(g["daily_visits"]) >= 7]
    if not est:
        return 1.0
    nd = len(est[0]["daily_visits"])
    tot = [sum(g["daily_visits"][i] for g in est) for i in range(nd)]
    return sum(tot[-3:]) / max(1, sum(tot[:3]))


def _project(g):
    """Return (features, projected_30d_total) for one eligible game, or None."""
    d = g.get("daily_visits")
    if not isinstance(d, list) or not d:
        return None
    visits = g.get("visits")
    if not isinstance(visits, (int, float)):
        return None
    n = len(d)
    dsr = g.get("days_since_release", n)
    if not isinstance(dsr, (int, float)) or dsr < 1:
        dsr = n
    start = max(0, n - int(dsr)) if dsr < n else 0
    rel = d[start:]
    win = rel[-WIN:]
    base_x = len(rel) - len(win)
    pts = [(base_x + i, v) for i, v in enumerate(win)
           if isinstance(v, (int, float)) and v > 0]
    if not pts:
        return None
    if len(pts) >= 3:
        level, b, kept = _fit_trimmed(pts)
    elif len(pts) == 2:
        (x0, v0), (x1, v1) = pts
        b = math.log(v1 / v0) / max(1, x1 - x0) if v0 > 0 else 0.0
        level, kept = v1, pts
    else:
        level, b, kept = pts[0][1], 0.0, pts
    kept_vals = [v for _, v in kept]
    m3 = statistics.median(kept_vals[-3:]) if kept_vals else level
    level = math.exp(0.5 * math.log(max(1.0, level)) + 0.5 * math.log(max(1.0, m3)))
    b = max(B_MIN, min(B_MAX, b))
    ndays = len(pts)
    if b > 0:
        # A slope fitted on only a few days is noisy: cap positive growth by
        # history length (nd=4 -> 0.107, nd=14 -> 0.20). Across the practice
        # snapshots only 5 of 28 short-history games whose raw forecast
        # cleared 100k actually broke out, while long-history growers did
        # far better, so a 4-day fit must not claim the full growth cap.
        b = min(b, B_MAX * math.sqrt(ndays / 14.0))
    if ndays < 4:
        b = b * (0.4 + 0.15 * ndays)
    total = float(visits)
    daily = level
    for t in range(1, 31):
        daily = daily * math.exp(b * (RHO ** (t - 1)))
        daily = min(daily, CAP * level)
        total += daily
    return total, level, b, ndays


def _prob(total, level, b, ndays, visits, fav, sess, plat):
    lt = math.log(max(1.0, total) / 100000.0)
    nd = ndays / 14.0
    fav_c = min(fav * 10.0, 1.5)
    sess_c = min(sess, 25.0) / 20.0
    log_l = math.log(max(1.0, level) / 1000.0)
    v = visits / 25000.0
    is_new = 1.0 if ndays <= 4 else 0.0
    feats = [lt, nd, b, fav_c, sess_c, log_l, v, plat, lt * nd, is_new, is_new * lt]
    z = _W[0]
    for i, x in enumerate(feats):
        z += _W[i + 1] * (x - _MU[i]) / _SD[i]
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    ez = math.exp(z)
    return ez / (1.0 + ez)


def rank(snapshot):
    games = snapshot.get("games") or []
    plat = _platform_ratio(games)
    scored = []
    eligible = 0
    for g in games:
        if not isinstance(g, dict):
            continue
        visits = g.get("visits")
        if not isinstance(visits, (int, float)) or visits >= 25000:
            continue
        eligible += 1
        r = _project(g)
        if r is None:
            continue
        total, level, b, ndays = r
        fav = (g.get("favorites") or 0) / max(1, visits)
        sess = g.get("avg_session_min") or 10
        try:
            sess = float(sess)
        except (TypeError, ValueError):
            sess = 10.0
        p = _prob(total, level, b, ndays, visits, fav, sess, plat)
        if total >= 110000.0 and ndays >= 7 and b >= 0.02 and p >= 0.08:
            # The forecast itself clears the 100k bar with margin, on a
            # long history with non-negative growth, and the model already
            # rates the game plausible: trust the forecast over the model's
            # lukewarm score. (Without this, a steady grower sitting just
            # under 25k visits with a 129k forecast was left out while a
            # 4-day spike was picked instead.)
            p = max(p, 0.30)
        scored.append((p, total, str(g["id"])))
    if eligible == 1 and scored:
        return [scored[0][2]]
    if plat < 0.90:
        return []
    thresh = STRICT_THRESH if plat < 0.94 else THRESH
    scored.sort(key=lambda s: (-s[0], -s[1], s[2]))
    return [gid for p, _, gid in scored if p >= thresh][:10]


def _resolve_paths(argv):
    """Returns (input_path, output_path). Accepts file paths or directories."""
    if len(argv) >= 3:
        in_arg, out_arg = argv[1], argv[2]
    elif len(argv) == 2:
        in_arg, out_arg = argv[1], None
    else:
        in_arg, out_arg = "/input", "/output"
    if os.path.isfile(in_arg):
        in_path = in_arg
        if out_arg is None:
            out_path = os.path.splitext(in_path)[0] + ".out"
        elif os.path.isdir(out_arg):
            out_path = os.path.join(out_arg, os.path.basename(in_path)[:-3] + ".out")
        else:
            out_path = out_arg
        return in_path, out_path
    in_dir = in_arg
    out_dir = out_arg or "/output"
    names = sorted(f for f in os.listdir(in_dir) if f.endswith(".in"))
    if not names:
        raise FileNotFoundError("no .in file in %s" % in_dir)
    in_path = os.path.join(in_dir, names[0])
    out_path = os.path.join(out_dir, names[0][:-3] + ".out")
    return in_path, out_path


def main(argv):
    in_path, out_path = _resolve_paths(argv)
    try:
        with open(in_path, "r", encoding="utf-8-sig") as f:
            snapshot = json.load(f)
        picks = rank(snapshot)
    except Exception:
        picks = []
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"ranked": picks}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
