'use strict';

const QUIC_GO = 'https://github.com/quic-go/quic-go';

const STYLES = {
  'quic-go<-quic-go': {name: 'quic-go ← quic-go', color: 'var(--quic-go)', lineType: 'solid'},
  'quic-go<-msquic': {name: 'quic-go ← MsQuic', color: 'var(--msquic)', lineType: 'solid'},
  'msquic<-quic-go': {name: 'MsQuic ← quic-go', color: 'var(--msquic)', lineType: 'solid'},
  'msquic<-msquic': {name: 'MsQuic ← MsQuic', color: 'var(--msquic)', lineType: 'dashed'},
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

function format(value) {
  return value.toLocaleString('en', {maximumSignificantDigits: 3});
}

function describeResult(result) {
  if (!result) return 'not measured';
  const {v: values, failed = 0} = result;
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
    <b>${point.sha.slice(0, 7)}</b> ${point.date}<br>
    ${echarts.format.encodeHTML(point.subject)}
    <table>${rows.join('')}</table>
    Go ${point.versions.go}, MsQuic ${point.versions.msquic}`;
}

// The commits that a test measured, oldest first, each with its results by pairing.
function pointsOf(data, test) {
  const {runs, series} = data.tests[test];
  const points = [];
  data.commits.forEach((commit, i) => {
    if (!runs[i]) return; // the test didn't run at this commit
    const results = {};
    for (const pairing in series) results[pairing] = series[pairing][i];
    points.push({...commit, versions: runs[i].env, results});
  });
  return points;
}

function drawChart(element, points, pairings) {
  // The SVG renderer lets the charts use the page's CSS colors, which follow the dark mode.
  const chart = echarts.init(element, null, {renderer: 'svg'});
  chart.setOption({
    animation: false,
    aria: {enabled: true},
    grid: {left: 0, right: 0, top: 10, bottom: 70},
    legend: {bottom: 0, itemHeight: 5, textStyle: {color: 'var(--text)'}},
    xAxis: {type: 'category', data: points.map(point => point.date), axisLabel: {color: 'var(--muted)'}},
    yAxis: {axisLabel: {color: 'var(--muted)'}, splitLine: {lineStyle: {color: 'var(--grid)'}}},
    tooltip: {
      trigger: 'axis',
      confine: true,
      extraCssText: 'white-space: normal',
      backgroundColor: 'var(--background)',
      textStyle: {color: 'var(--text)'},
      formatter: ([{dataIndex}]) => tooltip(points[dataIndex], pairings),
    },
    series: pairings.map(pairing => ({
      type: 'line',
      name: STYLES[pairing].name,
      color: STYLES[pairing].color,
      lineStyle: {type: STYLES[pairing].lineType},
      symbol: 'circle',
      showAllSymbol: true,
      emphasis: {disabled: true},
      data: points.map(({results}) => results[pairing]?.v.length ? median(results[pairing].v) : null),
    })),
  });
  window.addEventListener('resize', () => chart.resize());

  // A click anywhere in the plot opens the commits since the previous point on GitHub.
  // chart.on('click') would only fire on the points themselves.
  chart.getZr().on('click', ({offsetX, offsetY}) => {
    if (!chart.containPixel('grid', [offsetX, offsetY])) return; // e.g. a click on the legend
    const i = chart.convertFromPixel({xAxisIndex: 0}, offsetX);
    const {sha} = points[i];
    window.open(i > 0 ? `${QUIC_GO}/compare/${points[i - 1].sha}...${sha}` : `${QUIC_GO}/commit/${sha}`);
  });
}

async function main() {
  const response = await fetch('data.json', {cache: 'no-cache'});
  if (!response.ok) throw new Error(`HTTP status ${response.status}`);
  const data = await response.json();

  document.querySelector('#synthetic').hidden = !data.synthetic;
  document.querySelector('#built').textContent = data.built;
  for (const element of document.querySelectorAll('.chart')) {
    const {test, role} = element.dataset;
    if (data.tests[test]) {
      drawChart(element, pointsOf(data, test), PAIRINGS[role]);
    } else {
      element.textContent = 'No results yet';
    }
  }
}

main().catch(error => {
  document.querySelector('#error').textContent = `Could not load the results: ${error.message}`;
});
