#!/usr/bin/env python3
"""
pore_survival.py
================
Per-channel pore survival of a live adaptive-sampling run against what
readfish did on the channel, to see whether unblocking wears pores out.

Survival comes from MinKNOW's pore scans (`pore_scan_data_*.csv`): the number
of wells classed `single_pore` per channel at each scan. Activity comes from
the sequencing summary. The run is split at the first pore scan at or after
--split-hours: activity is measured before it, survival after it, for the
channels with at least one single-pore well at that scan. (Measuring both over
the same time confounds them: a channel whose pores live longer also reads and
unblocks more.)

Per channel:
  wells0, wells_split   single-pore wells at the first and the split scan
  well_h_after          well-hours after the split scan per well alive then
  death_h               time of the first scan after which no single-pore well
                        is seen again (run end if never)
  unblocks_per_strand_h readfish unblocks per hour with a strand in the pore
  kept_frac             share of that strand time in reads not unblocked
  strand_frac           share of the time before the split with a strand

Prints per region the means/medians and the half-life of the region's wells
(first scan with at least half of its initial wells gone), the Spearman
correlations of the activity measures with well_h_after (all regions and
tools only, permutation p-values), and a permutation test of well_h_after
between the adaptive regions and the control. Regions come from the
readfish TSVs as in scripts/enrichment.py.

Usage
-----
python scripts/pore_survival.py \\
    --pore-scans /data/uzh_ont/2026_11/run2/pore_scan_data_FBD09949_32d5b518_27edada3.csv \\
    --summary /data/uzh_ont/2026_11/run2/sequencing_summary_FBD09949_32d5b518_27edada3.txt \\
    --run-dir /data/uzh_ont/2026_11/20261117_144544_arms_X1 \\
    --output /data/uzh_ont/2026_11/run2/enrichment/pore_survival_per_channel.tsv

Stretches in which MinKNOW did not write unblocked reads (run 2, 4.7-6.3 h)
undercount unblocks, so put the split before them, and leave them out of the
analyses below with --exclude 16816:22589.

--blocking: discrete-time hazard of a well blocking, in 10-min bins. Within
each pore-scan interval every well the channel read from (the summary's `mux`)
is followed from its first to its last read. It blocked if the channel then
moved on to another well and the well is `unavailable` at the next scan, so
its last read dates the block. Each bin is predicted from the bins before it:
  level        log mean reads per bin earlier in the interval
  drop         log(reads in the previous bin / level): a pre-block symptom
  s_per_read   log strand seconds per read in the previous bin
  longest      log longest read in the previous bin
  ub_frac      readfish unblocks / reads in the previous bin
with region dummies (against the control) and 6 h time blocks; bins after
an empty bin are skipped.

--depletion: electrode depletion per well. At each pore scan, single-pore wells
give an electrode offset (intercept / conductance, mV) and an open-pore current
(`pore_median`, pA). Their change since scan 1 is regressed on the well's
cumulative time at voltage (first to last read per interval, summed), bases
(needs --bam) and readfish unblocks, with scan fixed effects. The bias voltage
itself is one value for the whole flow cell.

Both report log-odds (blocking) or mV/pA (depletion) per SD of each predictor
with 95% intervals from resampling channels.
"""
import argparse
import collections
import csv

import numpy as np

from enrichment import channel_regions


def rank(x):
    return np.argsort(np.argsort(x)).astype(float)


def spearman(x, y, n_perm=5000, seed=1):
    rx, ry = rank(np.asarray(x)), rank(np.asarray(y))
    rho = np.corrcoef(rx, ry)[0, 1]
    rng = np.random.default_rng(seed)
    perm = np.array([np.corrcoef(rx, rng.permutation(ry))[0, 1] for _ in range(n_perm)])
    return rho, (np.abs(perm) >= abs(rho)).mean()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pore-scans", required=True, help="MinKNOW pore_scan_data_*.csv")
    parser.add_argument("--summary", required=True, help="MinKNOW sequencing_summary_*.txt")
    parser.add_argument("--run-dir", required=True, help="readfish run directory (regions per channel)")
    parser.add_argument("--split-hours", type=float, default=4.5,
                        help="split at the first pore scan at or after this time (default 4.5)")
    parser.add_argument("--output", help="per-channel TSV")
    parser.add_argument("--blocking", action="store_true", help="blocking hazard model (see above)")
    parser.add_argument("--depletion", action="store_true", help="electrode depletion model (see above)")
    parser.add_argument("--bam", help="aligned BAM of the run, for bases in --depletion")
    parser.add_argument("--exclude", action="append", default=[],
                        help="T0:T1 seconds to leave out of --blocking/--depletion; repeatable")
    args = parser.parse_args()

    regions = channel_regions(args.run_dir)
    names = sorted(set(regions.values()), key=lambda r: (r == "control", r))

    wells = collections.defaultdict(collections.Counter)
    scan_h = {}
    for r in csv.DictReader(open(args.pore_scans)):
        s = int(r["scan_number"])
        scan_h.setdefault(s, float(r["seconds_since_start_of_run"] or 0) / 3600)
        if r["mux_scan_assessment"] == "single_pore":
            wells[int(r["channel"])][s] += 1
    scans = sorted(scan_h)
    times = np.array([scan_h[s] for s in scans])
    split = int(np.argmax(times >= args.split_hours))
    if times[split] < args.split_hours:
        raise SystemExit(f"Error: no pore scan at or after {args.split_hours} h")
    split_s = times[split] * 3600

    act = collections.defaultdict(collections.Counter)
    end_s = 0.0
    for r in csv.DictReader(open(args.summary), delimiter="\t"):
        t, d = float(r["start_time"]), float(r["duration"])
        end_s = max(end_s, t + d)
        if t >= split_s:
            continue
        a = act[int(r["channel"])]
        a["strand"] += d
        if r["end_reason"].startswith("data_service_unblock"):
            a["unblocks"] += 1
        else:
            a["kept"] += d
    dt = np.diff(np.append(times, end_s / 3600))

    rows = []
    for ch in sorted(regions):
        w = np.array([wells[ch][s] for s in scans])
        a = act[ch]
        if w[split] == 0 or a["strand"] < 60:
            continue
        alive = split + np.nonzero(w[split:])[0][-1]
        rows.append(dict(
            channel=ch, region=regions[ch], wells0=int(w[0]), wells_split=int(w[split]),
            well_h_after=round(float((w[split:] * dt[split:]).sum() / w[split]), 2),
            death_h=round(float(times[alive + 1] if alive + 1 < len(times) else end_s / 3600), 2),
            unblocks_per_strand_h=round(a["unblocks"] / (a["strand"] / 3600), 1),
            kept_frac=round(a["kept"] / a["strand"], 4),
            strand_frac=round(a["strand"] / split_s, 4)))

    print(f"split at pore scan {scans[split]} ({times[split]:.1f} h); channels with a single-pore well then")
    print("region      chans  half_life_h  wells@split  well_h_after  death_h  unblocks/strand-h  kept_frac")
    for name in names:
        rs = [r for r in rows if r["region"] == name]
        chs = [c for c, reg in regions.items() if reg == name]
        tot = np.array([sum(wells[c][s] for c in chs) for s in scans])
        half = times[np.argmax(tot <= tot[0] / 2)] if (tot <= tot[0] / 2).any() else float("nan")
        if not rs:
            continue
        print(f"{name:10} {len(rs):6} {half:12.1f} {np.mean([r['wells_split'] for r in rs]):12.2f} "
              f"{np.mean([r['well_h_after'] for r in rs]):13.1f} {np.median([r['death_h'] for r in rs]):8.1f} "
              f"{np.median([r['unblocks_per_strand_h'] for r in rs]):18.0f} {np.median([r['kept_frac'] for r in rs]):10.0%}")

    print("\nSpearman correlation with well_h_after (permutation p)")
    for label, rs in [("all regions", rows), ("adaptive regions", [r for r in rows if r["region"] != "control"])]:
        cells = []
        for x in ("unblocks_per_strand_h", "kept_frac", "strand_frac"):
            rho, p = spearman([r[x] for r in rs], [r["well_h_after"] for r in rs])
            cells.append(f"{x} {rho:+.2f} (p={p:.3f})")
        print(f"  {label} (n={len(rs)}): " + "; ".join(cells))

    c = np.array([r["well_h_after"] for r in rows if r["region"] == "control"])
    t = np.array([r["well_h_after"] for r in rows if r["region"] != "control"])
    if len(c) and len(t):
        obs = t.mean() - c.mean()
        both = np.concatenate([c, t])
        rng = np.random.default_rng(2)
        perm = np.array([(lambda p: p[len(c):].mean() - p[:len(c)].mean())(rng.permutation(both))
                         for _ in range(10000)])
        print(f"\nwell_h_after, adaptive regions vs control: {t.mean():.1f} vs {c.mean():.1f} "
              f"(difference {obs:+.1f}, permutation p={np.mean(np.abs(perm) >= abs(obs)):.3f})")

    if args.output:
        with open(args.output, "w") as f:
            out = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
            out.writeheader()
            out.writerows(rows)

    if args.blocking or args.depletion:
        excluded = [tuple(map(float, e.split(":"))) for e in args.exclude]
        well_runs = WellRuns(args.pore_scans, args.summary, regions, args.bam if args.depletion else None)
        if args.blocking:
            blocking(well_runs, names, excluded)
        if args.depletion:
            depletion(well_runs, excluded, with_bases=bool(args.bam))


BIN_S = 600


class WellRuns:
    """pore scans per well and reads per (interval between scans, channel)"""

    def __init__(self, pore_scans, summary, regions, bam=None):
        self.regions = regions
        self.state, self.meas, start = {}, {}, {}
        for r in csv.DictReader(open(pore_scans)):
            s, key = int(r["scan_number"]), (int(r["channel"]), int(r["well"]))
            start.setdefault(s, float(r["seconds_since_start_of_run"] or 0))
            self.state[(s, *key)] = r["mux_scan_assessment"]
            if r["mux_scan_assessment"] == "single_pore" and r["pore_median"] and float(r["conductance"] or 0) > 0.3:
                self.meas[(s, *key)] = (float(r["intercept"]) / float(r["conductance"]), float(r["pore_median"]))
        self.scans = sorted(start)
        self.bounds = [start[s] for s in self.scans] + [float("inf")]
        bases = {}
        if bam:
            from enrichment import reads_by_parent
            bases = {k: v[1] for k, v in reads_by_parent(bam).items()}
        self.reads = collections.defaultdict(list)   # (interval, channel) -> (start, mux, duration, kb, unblocked)
        self.end_s = 0.0
        for r in csv.DictReader(open(summary), delimiter="\t"):
            t, d = float(r["start_time"]), float(r["duration"])
            self.end_s = max(self.end_s, t + d)
            i = int(np.searchsorted(self.bounds, t, side="right")) - 1
            self.reads[(i, int(r["channel"]))].append(
                (t, int(r["mux"]), d, bases.get(r["read_id"], 0) / 1e3, r["end_reason"].startswith("data_service_unblock")))
        for v in self.reads.values():
            v.sort()

    def intervals(self, excluded):
        """(interval, t0, t1, skip) for each interval between pore scans"""
        for i in range(len(self.scans) - 1):
            t0, t1 = self.bounds[i], min(self.bounds[i + 1], self.end_s)
            yield i, t0, t1, any(t0 < b and t1 > a for a, b in excluded)


def logit(X, y, iters=30):
    b = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-X @ b))
        w = p * (1 - p) + 1e-9
        b += np.linalg.solve(X.T @ (X * w[:, None]) + 1e-6 * np.eye(len(b)), X.T @ (y - p))
    return b


def ols(X, y):
    return np.linalg.lstsq(X, y, rcond=None)[0]


def fit(estimator, y, terms, fixed, channels, n_boot=200, seed=0):
    """per-SD effects of `terms` (dict name -> column) with `fixed` dummy columns, channel bootstrap"""
    names = list(terms)

    def coef(idx):
        Z = np.column_stack([terms[n][idx] for n in names])
        Z = (Z - Z.mean(0)) / (Z.std(0) + 1e-12)
        F = fixed[idx][:, fixed[idx].std(0) > 0]
        return estimator(np.column_stack([np.ones(len(idx)), Z, F]), y[idx])[1:1 + len(names)]

    idx = np.arange(len(y))
    est = coef(idx)
    by = collections.defaultdict(list)
    for j, c in enumerate(channels):
        by[c].append(j)
    chans = list(by)
    rng = np.random.default_rng(seed)
    boot = [coef(np.concatenate([by[c] for c in rng.choice(chans, len(chans))])) for _ in range(n_boot)]
    lo, hi = np.percentile(boot, [2.5, 97.5], axis=0)
    return "  ".join(f"{n} {e:+.2f} [{a:+.2f},{b:+.2f}]" for n, e, a, b in zip(names, est, lo, hi))


def dummies(values, levels):
    return np.column_stack([values == v for v in levels]).astype(float)


def blocking(wr, names, excluded):
    names = sorted(names, key=lambda n: n != "control")   # control is the reference region
    rows = []
    for i, t0, t1, skip in wr.intervals(excluded):
        if skip:
            continue
        for ch in sorted(wr.regions):
            rs = wr.reads.get((i, ch), [])
            for w in {x[1] for x in rs}:
                if wr.state.get((wr.scans[i], ch, w)) != "single_pore":
                    continue
                rw = [x for x in rs if x[1] == w]
                first, last = rw[0][0], rw[-1][0] + rw[-1][2]
                event = (any(x[0] > last and x[1] != w for x in rs)
                         and wr.state.get((wr.scans[i + 1], ch, w)) == "unavailable")
                n = int((last - first) // BIN_S)
                b = np.zeros((n + 1, 4))   # reads, strand s, longest read s, unblocks
                for x in rw:
                    k = min(int((x[0] - first) // BIN_S), n)
                    b[k] += [1, x[2], 0, x[4]]
                    b[k][2] = max(b[k][2], x[2])
                for k in range(3, n + 1):
                    level, prev = b[:k - 1, 0].mean(), b[k - 1]
                    if level == 0 or prev[0] == 0:
                        continue
                    rows.append((ch, names.index(wr.regions[ch]), (first + k * BIN_S) // (6 * 3600),
                                 np.log(level), np.log((prev[0] + 1) / (level + 1)), np.log(prev[1] / prev[0]),
                                 np.log(max(prev[2], 0.1)), prev[3] / prev[0], event and k == n))
    A = np.array(rows, float)
    ch, region, block, level, drop, s_per_read, longest, ub_frac, y = A.T
    fixed = np.column_stack([dummies(region, range(1, len(names))), dummies(block, np.unique(block)[1:])])
    print(f"\nblocking hazard: {len(A)} well-bins of {BIN_S // 60} min, {int(y.sum())} blocks; "
          f"region dummies against {names[0]}: {', '.join(names[1:])}")
    for name in names:
        m = region == names.index(name)
        print(f"  {name:10} hazard per bin {y[m].mean():.2%}, previous bin median {np.median(np.exp(s_per_read[m])):.1f} s/read")
    print("log-odds of blocking per SD [95% CI, channel bootstrap]")
    R = {n: dummies(region, [names.index(n)])[:, 0] for n in names[1:]}
    T = fixed[:, len(names) - 1:]
    for label, terms in [("level, drop, regions", dict(level=level, drop=drop, **R)),
                         ("+ s_per_read", dict(level=level, drop=drop, s_per_read=s_per_read, **R)),
                         ("+ longest", dict(level=level, drop=drop, longest=longest, **R))]:
        print(f"  {label:22}", fit(logit, y, terms, T, ch))
    ad = region != names.index("control")
    print(f"  {'adaptive, + ub_frac':22}", fit(logit, y[ad], dict(level=level[ad], drop=drop[ad], s_per_read=s_per_read[ad],
                                                             ub_frac=ub_frac[ad]), fixed[ad], ch[ad]))


def depletion(wr, excluded, with_bases):
    cum = collections.defaultdict(lambda: np.zeros(3))   # well -> active h, Mb, k unblocks
    rows = []
    for i, scan in enumerate(wr.scans):
        if i > 0:
            for (ch, w), c in cum.items():
                if (scan, ch, w) in wr.meas and (1, ch, w) in wr.meas and ch in wr.regions:
                    now, base = wr.meas[(scan, ch, w)], wr.meas[(1, ch, w)]
                    rows.append((ch, i, now[0] - base[0], now[1] - base[1], *c))
        if i == len(wr.scans) - 1:
            break
        skip = any(wr.bounds[i] < b and wr.bounds[i + 1] > a for a, b in excluded)
        for ch in wr.regions:
            for w in range(1, 5):
                rw = [x for x in wr.reads.get((i, ch), []) if x[1] == w]
                if rw and not skip:
                    cum[(ch, w)] += [(rw[-1][0] + rw[-1][2] - rw[0][0]) / 3600,
                                     sum(x[3] for x in rw) / 1e3, sum(x[4] for x in rw) / 1e3]
    A = np.array(rows, float)
    ch, scan_i, d_offset, d_current, active_h, mb, kub = A.T
    fixed = dummies(scan_i, np.unique(scan_i)[1:])
    terms = dict(active_h=active_h, k_unblocks=kub)
    if with_bases:
        terms["Mb"] = mb
    print(f"\nelectrode depletion: {len(A)} single-pore well measurements with a scan-1 baseline; "
          f"SD active {active_h.std():.1f} h, {mb.std():.2f} Mb, {kub.std():.2f} k unblocks")
    print("change since scan 1 per SD of cumulative activity [95% CI, channel bootstrap], scan fixed effects")
    print("  offset (mV)        ", fit(ols, d_offset, terms, fixed, ch))
    print("  open-pore (pA)     ", fit(ols, d_current, terms, fixed, ch))


if __name__ == "__main__":
    main()
