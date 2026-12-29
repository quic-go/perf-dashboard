# Dashboard

The page behind perf.quic-go.net: throughput and handshake rates of quic-go's master branch, with MsQuic for comparison. `build_dashboard.py` writes `site/data.json` from the reports in quic-go/perf-measurements, and `site/app.js` draws it with Apache ECharts.

To see the page locally, build it with clones of both repositories and open http://localhost:8766:

```bash
python3 dashboard/build_dashboard.py ../perf-measurements ../quic-go
python3 -m http.server 8766 --bind 127.0.0.1 --directory dashboard/site
```

`TESTS` in `build_dashboard.py` lists the machines, regions and parameters that the page shows. They are what `nightly.yml` starts. All results for a quic-go commit are pooled into one point.

The charts mark quic-go's releases, new Go versions, and the pull requests in `pull-requests.json`. To mark another one, add its number and a short name to the test that it affects.

`.github/workflows/dashboard.yml` rebuilds the page every 6 hours, after benchmark runs started by hand, and when `dashboard/` changes on master. It pushes `site/` to the `build` branch, which the web server pulls.
