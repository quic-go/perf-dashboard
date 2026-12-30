'use strict';

const QUIC_GO = 'https://github.com/quic-go/quic-go';

const STYLES = {
  'quic-go<-quic-go': {name: 'quic-go ← quic-go', color: 'var(--orange)'},
  'quic-go<-msquic': {name: 'quic-go ← MsQuic', color: 'var(--blue)'},
  'msquic<-quic-go': {name: 'MsQuic ← quic-go', color: 'var(--blue)'},
  'msquic<-msquic': {name: 'MsQuic ← MsQuic', color: 'var(--gray)'},
};

// The pairings in each chart, by quic-go's role.
const PAIRINGS = {
  client: ['quic-go<-quic-go', 'quic-go<-msquic', 'msquic<-msquic'],
  server: ['quic-go<-quic-go', 'msquic<-quic-go', 'msquic<-msquic'],
};

function median(values) {
  const sorted = values.toSorted((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

// The 95% confidence interval of the median: the range between two of the runs, equally far from both ends.
// It doesn't assume any distribution of the runs. How many of them are below the true median follows
// a binomial distribution, approximated here by a normal distribution with a standard deviation of sqrt(n)/2.
function confidenceInterval(values) {
  const sorted = values.toSorted((a, b) => a - b);
  const n = sorted.length;
  const i = Math.max(0, Math.floor((n - 1) / 2 - 1.96 * Math.sqrt(n) / 2));
  return [sorted[i], sorted[n - 1 - i]];
}

function format(value) {
  return value.toLocaleString('en', {maximumSignificantDigits: 3});
}

function describeResult(result) {
  if (!result) return 'not measured';
  const {values, failed} = result;
  if (!values.length) return `${failed} failed`;
  const range = `${format(Math.min(...values))} to ${format(Math.max(...values))}`;
  const failures = failed ? `, ${failed} failed` : '';
  return `<b>${format(median(values))}</b> (n=${values.length}, ${range}${failures})`;
}

function tooltip(point, pairings) {
  const rows = pairings.map(pairing => {
    const {name, color} = STYLES[pairing];
    return `<tr><td style="color: ${color}">${name}</td><td>${describeResult(point.results[pairing])}</td></tr>`;
  });
  return `
    <a href="${QUIC_GO}/commit/${point.sha}" target="_blank"><b>${point.sha.slice(0, 7)}</b>
    ${echarts.format.encodeHTML(point.subject)}</a><br>
    ${point.date}
    <table>${rows.join('')}</table>
    ${point.go}, MsQuic ${point.msquic.slice(0, 7)}`;
}

// Puts the tooltip right above the mouse. It only moves when the mouse gets to another commit,
// so that the mouse can reach the link.
function steadyTooltip(chart) {
  let commit, y;
  const reset = () => { commit = undefined; };
  chart.on('hideTip', reset);
  chart.getDom().addEventListener('mouseleave', reset); // leaving through the tooltip doesn't trigger hideTip
  return ([, mouseY], [{dataIndex}], element, rect, {contentSize: [width, height]}) => {
    if (dataIndex !== commit) [commit, y] = [dataIndex, mouseY];
    const x = chart.convertToPixel({xAxisIndex: 0}, dataIndex) - width / 2;
    const left = Math.max(0, Math.min(x, chart.getWidth() - width));
    const fitsAbove = chart.getDom().getBoundingClientRect().top + y - height > 10;
    return [left, fitsAbove ? y - height - 10 : y + 10];
  };
}

function drawChart(chart, points, pairings, tooltipPosition) {
  const hasRoomForLabels = chart.getWidth() > 450; // next to the lines, otherwise there's a legend
  const lines = pairings.map(pairing => ({
    type: 'line',
    ...STYLES[pairing],
    symbol: 'circle',
    symbolSize: 5,
    showAllSymbol: true,
    emphasis: {disabled: true}, // ECharts can't compute hover colors from CSS variables
    endLabel: {
      show: hasRoomForLabels,
      color: 'inherit',
      formatter: ({seriesName, value}) => `${seriesName} {bold|${format(value)}}`,
      rich: {bold: {fontWeight: 'bold'}},
    },
    labelLayout: {x: chart.getWidth() - 160, moveOverlap: 'shiftY'},
    data: points.map(({results}) => results[pairing]?.values.length ? median(results[pairing].values) : null),
  }));
  const bands = pairings.map(pairing => {
    // With fewer than 5 runs, even the full range falls well short of 95%.
    const intervals = points.map(({results}) =>
      results[pairing]?.values.length >= 5 ? confidenceInterval(results[pairing].values) : null);
    return {
      type: 'custom',
      ...STYLES[pairing],
      encode: {x: 0, y: [1, 2]},
      z: 1, // below the lines
      silent: true,
      data: intervals.flatMap((interval, i) => interval ? [[i, ...interval]] : []),
      // Draws one shape for all commits up to the next one without an interval.
      renderItem(params, api) {
        const first = api.value(0);
        if (intervals[first - 1]) return; // already part of a shape
        const end = intervals.indexOf(null, first);
        const band = intervals.slice(first, end < 0 ? undefined : end);
        const edge = side => band.flatMap((interval, i) => {
          const [x, y] = api.coord([first + i, interval[side]]);
          return band.length > 1 ? [[x, y]] : [[x - 4, y], [x + 4, y]]; // a single commit has no width
        });
        return {
          type: 'polygon',
          emphasisDisabled: true, // see above, custom series set it here
          shape: {points: [...edge(0), ...edge(1).reverse()]},
          style: {fill: STYLES[pairing].color, opacity: 0.2},
        };
      },
    };
  });
  const runs = pairings.map(pairing => ({
    type: 'scatter',
    ...STYLES[pairing],
    symbolSize: 4,
    itemStyle: {opacity: 0.4},
    emphasis: {disabled: true},
    data: points.flatMap(({results}, i) => (results[pairing]?.values ?? []).map(value => [i, value])),
  }));
  const everyRun = document.querySelector('#every-run').checked;

  chart.setOption({
    animation: false,
    aria: {enabled: true},
    textStyle: {fontFamily: 'system-ui, sans-serif'},
    grid: {left: 0, right: hasRoomForLabels ? 170 : 0, top: 20, bottom: hasRoomForLabels ? 0 : 70},
    legend: {show: !hasRoomForLabels, selectedMode: false, bottom: 0, itemHeight: 5, textStyle: {color: 'var(--text)'}},
    xAxis: {type: 'category', data: points.map(point => point.date), axisLabel: {color: 'var(--muted)'}},
    yAxis: {axisLabel: {color: 'var(--muted)'}, splitLine: {lineStyle: {color: 'var(--grid)'}}},
    tooltip: {
      trigger: 'axis',
      axisPointer: {z: 0, lineStyle: {type: 'solid', color: 'var(--grid)'}}, // behind the bands
      enterable: true, // so that the link can be clicked
      transitionDuration: 0,
      // ECharts measures the tooltip at its previous position, where it can stick out of the page and widen it.
      // Without the transform, it's measured in the chart's top left corner.
      extraCssText: 'white-space: normal; overflow-wrap: break-word; max-width: min(100%, 380px); transform: none',
      backgroundColor: 'var(--background)',
      textStyle: {color: 'var(--text)'},
      formatter: ([{dataIndex}]) => tooltip(points[dataIndex], pairings),
      position: tooltipPosition,
    },
    series: [...lines, ...bands, ...(everyRun ? runs : [])],
  }, {notMerge: true});
}

// A click anywhere in the plot opens the commits since the previous point on GitHub.
function openCommitsOnClick(chart, points) {
  // chart.on('click') would only fire on the points themselves.
  chart.getZr().on('click', ({offsetX, offsetY}) => {
    if (matchMedia('(hover: none)').matches) return; // on a touch screen, a tap shows the tooltip
    if (!chart.containPixel('grid', [offsetX, offsetY])) return;
    const i = chart.convertFromPixel({xAxisIndex: 0}, offsetX);
    const {sha} = points[i];
    window.open(i > 0 ? `${QUIC_GO}/compare/${points[i - 1].sha}...${sha}` : `${QUIC_GO}/commit/${sha}`);
  });
}

function showLatestResult(points) {
  const {sha, measured, go, msquic} = points.sort((a, b) => a.measured < b.measured ? -1 : 1).at(-1);
  document.querySelector('#latest').innerHTML = `
    Latest result: <a href="${QUIC_GO}/commit/${sha}">${sha.slice(0, 7)}</a>, measured ${measured} ·
    ${go} · MsQuic ${msquic.slice(0, 7)}`;
}

async function main() {
  const response = await fetch('data.json', {cache: 'no-cache'});
  if (!response.ok) throw new Error(`HTTP status ${response.status}`);
  const data = await response.json();

  document.querySelector('#built').textContent = data.built;
  const newestPoints = Object.values(data.tests).flatMap(points => points.slice(-1));
  if (newestPoints.length) showLatestResult(newestPoints);
  for (const element of document.querySelectorAll('.chart')) {
    const {test, role} = element.dataset;
    const points = data.tests[test];
    if (!points.length) {
      element.textContent = 'No results yet';
      continue;
    }
    // The SVG renderer lets the charts use the page's CSS colors, which follow the dark mode.
    const chart = echarts.init(element, null, {renderer: 'svg'});
    const tooltipPosition = steadyTooltip(chart);
    const draw = () => drawChart(chart, points, PAIRINGS[role], tooltipPosition);
    draw();
    openCommitsOnClick(chart, points);
    document.querySelector('#every-run').addEventListener('change', draw);
    window.addEventListener('resize', () => {
      chart.resize();
      draw();
    });
  }
}

main().catch(error => {
  document.querySelector('#error').textContent = `Could not load the results: ${error.message}`;
});
