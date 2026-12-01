# GridION run sheet: HXB2 test library, first live runs

Sections 1–4 are the 2026-11-17 runs (done; run 2 became the 72 h run). The next run, with the
tuned tool settings, is section 6.

Host GXB03789, user `grid`, repo `/home/grid/NASExperiments`, conda env `selectiveseq_v2`, position X1.
HXB2 test library for us only, so all runs are live (readfish unblocks); no dry runs needed.
MinKNOW's live basecalling is off in all runs: readfish basecalls its chunks itself through the
dorado server, and without MinKNOW's whole-read basecalls on the same server and GPU, readfish's
basecalls wait less. Reads are basecalled afterwards from pod5 with sup and `--emit-moves`.

Three runs on one flow cell:

| run | length | bulk FAST5 | readfish | purpose |
|---|---|---|---|---|
| 1 | ~30 min sequencing | on | none, then mm, then 4 tools | bulk signal for the run inspector; mm baseline comparable to March; first multi-tool test |
| 2 | ~1 h | off | 4 tools | check the multi-tool mechanics before committing 72 h |
| 3 | 72 h | off | 4 tools | pore death against adaptive-sampling throughput |

## 1. Update and check (no flow cell needed) — done 2026-11-17

```bash
cd /home/grid/NASExperiments && git pull
conda activate selectiveseq_v2 && ./setup.sh
scripts/check_tools.sh --sample data/check/hxb2.blow5
```

Result `runs/check_20261117_130108` (readfish 2026.1.0 from the fork): all tools pass, identical to
2026-11-09. HXB2_IN kept / others ejected of 1000 / 2000: mm 601/1905, mg_query 605/1902,
mg_map 653/1890, sp 679/1890, rh 178/1906, rb 809/1846, cl 388/1943, cn 158/1983 (sg keeps
everything).

Before the runs: `git pull` again (this sheet), and check free space with `df -h /home /data`
(run 1 bulk ~9 GB before compression on the data disk; readfish logs of run 3 ~6–8 GB under
`/home/grid/NASExperiments/runs`).

Commands below assume:
```bash
conda activate selectiveseq_v2 && cd /home/grid/NASExperiments
```
Start readfish inside `tmux` so it survives a closed terminal (essential for run 3).

**Before every readfish start, check the dorado server** (MinKNOW manages it; it is not yet
confirmed that it stays up with live basecalling off):
```bash
pgrep -a dorado_basecall            # running, with --port /home/grid/.dorado/dorado-basecall-server.sock
ls -l /home/grid/.dorado/dorado-basecall-server.sock
```
`run_gridion.sh` takes the address from that `--port` (adding `ipc://`), so a different path is
fine. If it is not running, readfish gets no basecalls (it hangs at "Initialising Caller"): turn
live basecalling on for that run and note it.

## 2. Run 1: bulk FAST5 (~30 min of sequencing)

For `ont_signal_viz` (`ont-inspector`): its bulk FAST5 layer is not written yet and gets built on
this recording; its notes ask for 10–15 minutes of bulk FAST5 including a few minutes without
readfish (to tell whether the instrument-wide ADC full-scale samples come from MinKNOW or from
readfish's loop). Bulk output is a run option and costs ~18 GB per hour (5.1 MB/s, raw signal of
all 512 channels), so it gets its own short run.

Minutes count from the start of sequencing, i.e. after MinKNOW's initial pore scan.

- [ ] In MinKNOW, start run 1 on X1 with bulk FAST5 output on (output settings; raw signal, all
  channels), pod5 output on, live basecalling off. Note flow cell, library and run ID.
- [ ] Minutes 0–5: readfish not running. Check the dorado server (above).
- [ ] Minute 5: mm alone (target/control halves, as in March). Note the clock time.
  ```bash
  scripts/run_gridion.sh -t mm -d X1 -n hxb2_run1_mm
  ```
- [ ] Minute 15: stop it (Ctrl-C), then start the 4 tools + control, interleaved by channel.
  Note the clock time.
  ```bash
  scripts/run_gridion.sh -t mm,mg_query,mg_map,rh -d X1 -n hxb2_run1_arms
  ```
- [ ] Minute 30: stop readfish (Ctrl-C), then end the MinKNOW run.

## 3. Run 2: multi-tool check (~1 h, no bulk)

- [ ] Before run 2 (readfish stopped): update readfish. It fixes the lag of run 1's multi-tool
  part (mm's decisions fell up to 26 s behind) and shows a status line per tool on screen every
  10 s (`mm: …`, `mg_query: …`, …, `control: …`):
  ```bash
  git pull && ./setup.sh
  ```
  `setup.sh` pulls `code/readfish` and reinstalls it (about a minute). Check: `run_info.txt` of
  the new run shows `code/readfish ak/parallel-arms 9f370b1` (or later).
- [ ] While run 2 runs: the `Wait:` in the status lines stays below about 0.5 s for every tool.

- [ ] Start run 2 on the same flow cell, bulk output off, otherwise as run 1 (pod5 on, live
  basecalling off). Check the dorado server.
- [ ] Once reads come in:
  ```bash
  scripts/run_gridion.sh -t mm,mg_query,mg_map,rh -d X1 -n hxb2_run2_arms
  ```
- [ ] Check while it runs:
  - `channels.toml` in the MinKNOW run directory shows five interleaved regions (mm, mg_query,
    mg_map, rh, control).
  - In `runs/<timestamp>_arms_X1/`, each tool's `*_batches.tsv` grows, and `wait_s` stays well
    below a second (`tail` them).
  - The dorado server stays up, and `top` shows CPU headroom.
- [ ] After ~1 h, stop readfish, end the run, and copy back `runs/` (or send me the arms run
  directories) if anything looks off. If all is fine, go on with run 3.

## 4. Run 3: 72 h, pore death against adaptive-sampling throughput (no bulk)

Interleaving makes this comparison clean: each tool's channels are spread evenly over the flow
cell, so pore death per tool is not confounded with position (the March half split showed a
spatial gradient), and the control region (never unblocked) is the baseline. Per channel we then
compare unblock rate and sequenced yield against when the channel's pores die. This is also the
long run the inspector's `channel_survival` has been waiting for.

- [ ] Start run 3 on the same flow cell, 72 h, bulk output off, pod5 on, live basecalling off.
  Check the dorado server. Keep MinKNOW's periodic pore
  (mux) scans at their default: they are what pore death is measured from.
- [ ] In `tmux`:
  ```bash
  scripts/run_gridion.sh -t mm,mg_query,mg_map,rh -d X1 -n hxb2_run3_arms_72h
  ```
- [ ] Note the time of every intervention: library reloads, flushes, readfish restarts. Any
  stretch without readfish changes the unblock rate, so if readfish stops, restart it with the
  same command and note the gap.
- [ ] Check readfish once or twice a day (`tmux attach`; `tail` of the `*_batches.tsv`), and
  disk space.
- [ ] After 72 h: stop readfish, end the run.

## 6. 2026-12-01: tuned tools cn, sp, mg_map, mm + control

Tool settings from Sayan's HXB2 sweep (`021ca7b`, `experiments/hxb2.env`): every tool keeps more
targets at more other reads kept, and most indices use new k-mer sizes, so they are rebuilt. No
code changes, so no `setup.sh`. Checked on the dev server: the indices build, the 4-tool config
validates, and on `data/check/hxb2_6000.fastq` (HXB2_IN kept of 1000 / other reads kept of 2000):
cn 776/135, sp 823/161, mg_map 894/197, mm 871/157 (before: cn 158/17, sp 679/110, mg_map
653/110, mm 601/95).

- [ ] Update, rebuild the changed indices (cl, sp, mg, mm, rb, cn; rh and sg unchanged), check:
  ```bash
  conda activate selectiveseq_v2 && cd /home/grid/NASExperiments
  git pull
  EXPERIMENT=$PWD/experiments/hxb2.env SITE=$PWD/sites/gridion.env \
      scripts/task_runner.sh -t build_experiment_indices 1-5,8
  scripts/check_tools.sh -t cn -t sp -t mg_map -t mm --sample data/check/hxb2.blow5
  ```
  The kept/ejected counts should be close to the numbers above (this sample is basecalled live,
  so a few reads differ). The build overwrites `tmp/hxb2/<tool>`; the collinearity index shrinks
  from 4.3 GB to ~260 MB.
- [ ] Note the library load: volume, ng and fmol (run 2: 12 µl, 804 ng, ~700–870 fmol, which
  saturated capture; ~200–300 fmol suggested, see CLAUDE.md).
- [ ] Start the MinKNOW run: bulk off, pod5 on, live basecalling off, default pore scans. Check
  the dorado server (section 1).
- [ ] In `tmux`, once reads come in:
  ```bash
  scripts/run_gridion.sh -t cn,sp,mg_map,mm -d X1 -n hxb2_tuned_arms
  ```
  Regions are interleaved in this order: channel c goes to cn, sp, mg_map, mm, control for
  (c − 1) mod 5 = 0…4. `run_info.txt` should show commit `9fdc527` or later.
- [ ] Check as in run 2: `channels.toml` shows the five regions, `wait_s` in each
  `*_batches.tsv` stays well below a second, the dorado server stays up.
- [ ] Note every intervention (reloads, flushes, readfish restarts) with clock time.

### Two flow cells in parallel (as run on 2026-12-01)

Both loaded with 200 fmol, both with cn, sp, mg_map, mm interleaved with a control:
- **X1**: the HXB2 library, enrich HXB2_IN (everything above in this section).
- **X2**: lambda phage DNA mixed with the Zymo mock community, **deplete lambda**:
  `experiments/lambda.env` with the regions file `deplete_control` (any read that maps to the
  lambda-only index is unblocked; unmapped reads get a second chunk, then are kept).
  Checked on the dev server with simulated reads (1000 lambda, 2003 Zymo fragments, 6% errors)
  and the 3000 HXB2 check reads: every tool unblocks all lambda fragments; wrongly unblocked
  Zymo / HXB2 reads: mm 0/0, cn 0/1, mg_map 0/0, sp 25/21.

The two readfish instances share MinKNOW's dorado server and the GPU (8 tool workers
instead of 4), so watch `wait_s`.

- [ ] X1: update, rebuild and check as above.
- [ ] X2: lambda reference (J02459.1, header renamed so all tools report the same contig),
  indices (sp, mg, mm, cn) and check:
  ```bash
  mkdir -p data/refs/lambda
  curl -s "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=nuccore&id=J02459.1&rettype=fasta&retmode=text" \
      | sed '1s/.*/>lambda/' > data/refs/lambda/lambda.fasta
  grep -v '>' data/refs/lambda/lambda.fasta | tr -d '\n' | wc -c     # 48502
  EXPERIMENT=$PWD/experiments/lambda.env SITE=$PWD/sites/gridion.env \
      scripts/task_runner.sh -t build_experiment_indices 2-4,8
  scripts/check_tools.sh -e experiments/lambda.env -t cn -t sp -t mg_map -t mm
  ```
  No check sample for lambda, so this checks import, index paths and `readfish validate`
  only. The indices go to `tmp/lambda/`.
- [ ] Note per flow cell: position, flow cell ID, sample, load (volume, ng, fmol).
- [ ] Start both MinKNOW runs (settings as above) and check the dorado server.
- [ ] One tmux window per position. `--arm-threads 1` keeps 8 of the 16 cores free for
  MinKNOW; mapping takes ≤0.03 ms per read, so one thread per tool is enough:
  ```bash
  scripts/run_gridion.sh -t cn,sp,mg_map,mm -d X1 -n hxb2_tuned_X1_200fmol --arm-threads 1
  scripts/run_gridion.sh -t cn,sp,mg_map,mm -d X2 -e experiments/lambda.env -n lambda_zymo_deplete_X2_200fmol --arm-threads 1
  ```
  Run directories: `runs/<timestamp>_arms_X1/` and `runs/<timestamp>_arms_X2/`. For X2,
  `readfish validate` prints "targets on 1 contig … 100.00% of the genome" per tool region.
- [ ] Check both as above. On X2 the tool regions should unblock roughly the lambda share of
  reads and keep the rest (`*_readfish_<tool>.tsv`: `unblock` rows against `stop_receiving`).
  If `wait_s` climbs well above 0.5 s on both positions, the shared server is the
  bottleneck: note the time.
- [ ] Disk: readfish logs grow ~2–3 GB per position per day under `runs/`; `df -h /home /data`
  once a day.

## 5. Copy back to the dev server

- [ ] The three MinKNOW run directories (pod5, `channels.toml`, `pore_scan_data_*.csv`,
  `sequencing_summary`, reports; run 1 also the bulk FAST5).
- [ ] `runs/` entries of the three runs: config, `run_info.txt`, readfish TSVs per tool
  (`*_readfish_<tool>.tsv`), `*_batches.tsv`, logs.
- [ ] The intervention times of run 3, and the clock times from run 1.

**Afterwards on the dev server:** basecall the pod5s with sup (`dorado basecaller ... --emit-moves`,
as the inspector asks) and align to `refs/all_refs.fasta` as for March.

**What we look at afterwards:** per tool the wait / basecall / align times per batch, decision
latency (sequence length and chunks at decision), enrichment of HXB2_IN against the control
region and against March (mm live: 57.9% of HXB2_IN kept), and in run 3 pore survival per
channel against unblock rate and yield, per tool and for the control.
