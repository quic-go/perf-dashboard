# Dashboard

The page behind perf.quic-go.net: quic-go master's throughput and handshake rates, with MsQuic as a peer and baseline. It is static: `site/index.html` and `site/app.js` fetch `site/data.json` and draw it with Apache ECharts.

## Viewing it

```bash
python3 -m http.server 8766 --bind 127.0.0.1 --directory dashboard/site
```

Then open http://localhost:8766. Opening `index.html` as a file doesn't work, because the browser won't fetch `data.json` from disk.

## Building it

`build_dashboard.py` writes `site/data.json` from the reports in quic-go/perf-measurements:

```bash
git clone https://github.com/quic-go/perf-measurements ../perf-measurements
python3 dashboard/build_dashboard.py ../perf-measurements                       # clones quic-go into a temporary directory
python3 dashboard/build_dashboard.py ../perf-measurements --quic-go ../quic-go  # uses an existing clone and its origin/master
```

- `TESTS` in the script lists the dashboard's machines, regions and parameters. Results from other setups are skipped, so changing an entry drops that test's earlier points.
- The throughput tests download 3 GB. The throughput workflow defaults to 1 GB, so set `download_bytes` to 3000000000 when starting a run for the dashboard.
- A result belongs to the quic-go commit that its runner images were built from. All results for a commit are pooled into one point.
- Also skipped are results with qlogs, results that failed before the benchmark started, results where the two nodes ran different versions, and results for commits that aren't on master. The output counts the skipped results by reason.

The tests run with `python3 -m unittest discover -s dashboard`.

## Deploying it

`.github/workflows/dashboard.yml` builds the page daily, when `dashboard/` changes on master, and by hand. It pushes `site/` to the `build` branch, which the web server pulls, like quic-go/docs. On pull requests it only tests and builds.

## Synthetic data

The `site/data.json` in this directory holds synthetic data, for working on the page, and the page says so in red. The deployed page never uses it. `synthetic_data.py` writes it. It uses quic-go master's real history, measured as a nightly run would measure it, with made-up numbers:

```bash
python3 dashboard/synthetic_data.py                       # clones quic-go into a temporary directory
python3 dashboard/synthetic_data.py --quic-go ../quic-go  # uses an existing clone and its origin/master
```

The made-up numbers include a receiver regression and its fix, a sender gain, a handshake gain on the server side and a receiver gain. Each is bisected by runs started by hand, on short-RTT throughput or on handshakes. They also include version changes on the images, a missed stretch of nights, a night without a long-RTT run, a night without handshakes, and a night where every short-RTT MsQuic ← quic-go transfer failed. `--quicly` adds quicly as a third implementation.

## data.json

```json
{"synthetic": true,
 "built": "2026-12-13T16:48Z",
 "master": {"sha": "91089d0f…", "date": "2026-12-13", "unmeasured": 22},
 "commits": [{"sha": "e9bbaab5…", "subject": "…", "date": "2026-12-12", "tag": null, "since": 2}],
 "tests": {"tput-short": {
   "regions": {"server": "centralus", "client": "northcentralus"},
   "params": {"download_bytes": 3000000000},
   "runs": [{"at": "2026-12-13T03:12Z", "env": {"machine": "Standard_D8ps_v6", "go": "1.27.5", "msquic": "3c9ec01"}}],
   "series": {"quic-go<-msquic": [{"v": [1.41, 1.52], "failed": 1}]}}}}
```

- `built` is when the file was built.
- `commits` holds the measured master commits, oldest first, in first-parent order, with full hashes. `since` is the number of master commits since the previous measured commit (null for the first). `tag` is the release tags since then.
- `master` is quic-go's master when the file was built. `unmeasured` is the number of its commits after the newest measured commit.
- `tests` has `tput-short`, `tput-long` and `hs`. Each array in a test has one entry per commit:
  - `runs[i]` is null where the test didn't run at that commit, and the lines pass over it.
  - `series[pairing][i]` is null where a run didn't measure that pairing, which leaves a gap. Pairings are `client<-server`. `v` holds the successful results, in Gbit/s or handshakes/s, and `failed` counts the failed ones.
- `synthetic` is true only for made-up data.

The page checks the file when it loads it and shows an error rather than a broken chart.

## Third-party code

`site/echarts.min.js` is Apache ECharts 6.1.0's `dist/echarts.min.js`, unchanged from the npm package (sha512 integrity `q0yaFPgg…HZA==`). Its licence and notice are `site/echarts.LICENSE` and `site/echarts.NOTICE`.
