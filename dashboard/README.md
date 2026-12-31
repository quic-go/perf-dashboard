# Dashboard

This is the source of [perf.quic-go.net](https://perf.quic-go.net), which tracks the performance of quic-go's master branch. The results come from [perf-measurements](https://github.com/quic-go/perf-measurements).

## Running locally

With clones of perf-measurements and quic-go next to this repository, run:
```bash
python3 dashboard/build_dashboard.py ../perf-measurements ../quic-go
python3 -m http.server --directory dashboard/site
```

Then open http://localhost:8000.
