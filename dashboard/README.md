# Dashboard

The page behind perf.quic-go.net: throughput and handshake rates of quic-go's master branch, with MsQuic for comparison. `build_dashboard.py` writes `site/data.json` from the reports in quic-go/perf-measurements, and `site/app.js` draws it with Apache ECharts.

To see the page locally, build it with clones of both repositories and open http://localhost:8766:

```bash
python3 dashboard/build_dashboard.py ../perf-measurements ../quic-go
python3 -m http.server 8766 --bind 127.0.0.1 --directory dashboard/site
```

`TESTS` in `build_dashboard.py` lists the machines, regions and parameters that the page shows. They are the defaults of the throughput and handshake workflows. All results for a quic-go commit are pooled into one point.

`.github/workflows/dashboard.yml` rebuilds the page every 6 hours, after benchmark runs started by hand, and when `dashboard/` changes on master. It pushes `site/` to the `build` branch, which the web server pulls.

## Third-party code

`site/vendor/echarts.min.js` is Apache ECharts 6.1.0's `dist/echarts.min.js`, unchanged from the npm package (sha512 integrity `q0yaFPgg…HZA==`). Its licence and notice are `site/vendor/echarts.LICENSE` and `site/vendor/echarts.NOTICE`.
