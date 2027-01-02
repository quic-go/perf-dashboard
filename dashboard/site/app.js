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

// The events that are marked in the charts, from top to bottom, and how many rows of names they can take up.
const EVENTS = {
  'pull-request': {rows: 3, url: ({pr}) => `${QUIC_GO}/pull/${pr}`},
  'go-version': {rows: 1, url: ({name}) => `https://go.dev/doc/devel/release#${name}`},
  'release': {rows: 1, url: ({name}) => `${QUIC_GO}/releases/tag/${name}`},
};
const EVENT_ROW_HEIGHT = 18; // the line height of .events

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

// The selected dates are in the URL, so that links include them and the back button works: #2026-12-01..2026-12-24
function selectedDates() {
  return location.hash.match(/^#([\d-]+)\.\.([\d-]+)$/)?.slice(1);
}

function selected(points) {
  const [from, to] = selectedDates() ?? [];
  return from ? points.filter(({date}) => from <= date && date <= to) : points;
}

function initDatePicker(points) {
  const picker = document.querySelector('#picker');
  const calendar = picker.querySelector('calendar-range');
  const dates = points.map(({date}) => date).sort();
  const [first, last] = [dates[0], dates.at(-1)];
  [calendar.min, calendar.max] = [first, last];
  const show = () => {
    const [from, to] = selectedDates() ?? [first, last];
    document.querySelector('#dates button').textContent = `${from} – ${to}`;
    document.querySelector('#dates a').hidden = !selectedDates();
    calendar.value = selectedDates()?.join('/') ?? '';
    calendar.focusedDate = to;
    calendar.tentative = undefined;
  };
  show();
  document.querySelector('#dates').hidden = false;
  picker.addEventListener('beforetoggle', show); // forgets a range that was only half picked
  window.addEventListener('hashchange', show);
  calendar.addEventListener('change', () => {
    location.hash = calendar.value.replace('/', '..');
    picker.hidePopover();
  });
}

// Puts the tooltip next to the line, right above the mouse. It only moves when the mouse gets to another commit,
// so that the mouse can reach the link.
function steadyTooltip(chart) {
  const gap = 5; // so small that the mouse reaches the tooltip before the next commit
  let commit, y;
  chart.on('hideTip', () => { commit = undefined; });
  // ECharts doesn't notice when the mouse leaves through the tooltip.
  chart.getDom().addEventListener('mouseleave', () =>
    chart.dispatchAction({type: 'updateAxisPointer', currTrigger: 'leave'}));
  return ([, mouseY], [{dataIndex}], element, rect, {contentSize: [width, height]}) => {
    if (dataIndex !== commit) [commit, y] = [dataIndex, mouseY];
    const x = chart.convertToPixel({xAxisIndex: 0}, dataIndex);
    const {left: chartLeft, top} = chart.getDom().getBoundingClientRect();
    // It can cover the chart next to it, but it's too narrow to reach the line there.
    const row = [...chart.getDom().closest('.charts').querySelectorAll('.chart')].map(el => el.getBoundingClientRect());
    const fitsRight = x + gap + width <= chart.getWidth();
    const fitsLeft = chartLeft + x - gap - width >= row[0].left;
    const left = !fitsRight && fitsLeft ? x - gap - width : Math.min(x + gap, row.at(-1).right - chartLeft - width);
    const bar = Math.max(0, document.querySelector('#buttons').getBoundingClientRect().bottom); // sticks to the top
    const fitsAbove = Math.min(0, top - bar) + y - height > 10; // without covering the names of the events or the bar
    const fitsBelow = top + y + height + 10 <= innerHeight;
    return [left, fitsAbove || !fitsBelow ? y - height - gap : y + gap];
  };
}

// Draws a line for every event, with its name above the plot. If two names don't fit, the older event is left out.
function drawEvents(chart, points) {
  const container = chart.getDom().previousElementSibling;
  const position = i => chart.convertToPixel({xAxisIndex: 0}, i);
  const bottom = chart.convertToPixel({yAxisIndex: 0}, 0);
  container.innerHTML = `<div class="pointer" style="bottom: ${-bottom}px" hidden></div>`;
  const pullRequests = []; // the positions of their lines, from right to left
  let top = 0;
  for (const [kind, {rows, url}] of Object.entries(EVENTS)) {
    if (!document.querySelector(`#${kind}`).checked) continue;
    const ends = []; // where the next name has to end in each row
    for (let i = points.length - 1; i >= 0; i--) {
      const events = points[i].events.filter(event => event.kind === kind);
      if (!events.length) continue;
      const links = events.map(event =>
        `<a href="${url(event)}" target="_blank">${echarts.format.encodeHTML(event.name)}</a>`);
      container.insertAdjacentHTML('beforeend', `<div class="${kind}"><span>${links.join(', ')}</span></div>`);
      const line = container.lastChild;
      const name = line.firstChild;
      const x = position(i);
      const {width} = name.getBoundingClientRect();
      let left = x - width; // the name ends at the line
      if (kind !== 'pull-request') {
        // It's centered above the line instead, if there's room between the lines of the pull requests.
        const min = pullRequests.find(other => other < x) ?? 0;
        const max = pullRequests.findLast(other => other > x) ?? position(points.length - 1);
        left = Math.min(Math.max(min, x - width / 2), max - width);
      }
      left = Math.max(0, left);
      const row = ends.findLastIndex(end => left + width > end) + 1; // so that its line doesn't cross another name
      if (row >= rows) {
        line.remove();
        continue;
      }
      ends[row] = left - 8;
      if (kind === 'pull-request') pullRequests.push(x);
      line.style = `left: ${x}px; top: ${top + (row + 1) * EVENT_ROW_HEIGHT}px; bottom: ${-bottom}px`;
      name.style.left = `${left - x}px`;
    }
    top += ends.length * EVENT_ROW_HEIGHT;
  }
  container.style.height = `${top}px`;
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

  chart.clear();
  chart.setOption({
    animation: false,
    aria: {enabled: true},
    textStyle: {fontFamily: 'system-ui, sans-serif'},
    title: {
      text: points.length ? '' : 'No results in this time range',
      left: 'center',
      top: 'middle',
      textStyle: {color: 'var(--muted)', fontSize: 14, fontWeight: 'normal'},
    },
    grid: {left: 0, right: hasRoomForLabels ? 170 : 0, top: 8, bottom: hasRoomForLabels ? 0 : 70},
    legend: {show: !hasRoomForLabels, selectedMode: false, bottom: 0, itemHeight: 5, textStyle: {color: 'var(--text)'}},
    xAxis: {type: 'category', data: points.map(point => point.date), axisLabel: {color: 'var(--muted)'}},
    yAxis: {axisLabel: {color: 'var(--muted)'}, splitLine: {lineStyle: {color: 'var(--grid)'}}},
    tooltip: {
      trigger: 'axis',
      axisPointer: {type: 'none'}, // drawPointers draws the line
      enterable: true, // so that the link can be clicked
      className: 'tooltip',
      transitionDuration: 0,
      // ECharts measures the tooltip at its previous position, where it can stick out of the page and widen it.
      // Without the transform, it's measured in the chart's top left corner.
      extraCssText: 'white-space: normal; overflow-wrap: break-word; max-width: min(100%, 325px); transform: none',
      backgroundColor: 'var(--background)',
      textStyle: {color: 'var(--text)'},
      formatter: ([{dataIndex}]) => tooltip(points[dataIndex], pairings),
      position: tooltipPosition,
    },
    brush: {xAxisIndex: 0, seriesIndex: [], brushStyle: {color: 'var(--text)', opacity: 0.15}},
    toolbox: {show: false}, // the brush's buttons
    series: [...lines, ...bands, ...(everyRun ? runs : [])],
  }, {lazyUpdate: true}); // the action below draws the chart, otherwise it would be drawn twice
  const isTouchScreen = matchMedia('(hover: none)').matches; // dragging scrolls the page there
  const brushType = isTouchScreen ? false : 'lineX';
  chart.dispatchAction({type: 'takeGlobalCursor', key: 'brush', brushOption: {brushType}});
  drawEvents(chart, points);
}

// Dragging across a chart sets the date picker to the dates of these commits.
function selectDatesOnDrag(chart, points) {
  chart.on('brush', () => chart.updateLabelLayout()); // otherwise, the labels next to the lines move
  chart.on('brushEnd', ({areas: [{range: [left, right], coordRange: [first, last]}]}) => {
    chart.dispatchAction({type: 'brush', areas: []});
    if (right - left <= 4) return; // a click
    const dates = selected(points).slice(first, last + 1).map(({date}) => date).sort(); // they aren't always in order
    if (dates.length > 1) location.hash = `${dates[0]}..${dates.at(-1)}`;
  });
}

// A click anywhere in the plot opens the commits since the previous point on GitHub.
function openCommitsOnClick(chart, points) {
  // chart.on('click') would only fire on the points themselves.
  chart.getZr().on('click', ({offsetX, offsetY}) => {
    if (matchMedia('(hover: none)').matches) return; // on a touch screen, a tap shows the tooltip
    if (!chart.containPixel('grid', [offsetX, offsetY])) return;
    const i = points.indexOf(selected(points)[chart.convertFromPixel({xAxisIndex: 0}, offsetX)]);
    if (i < 0) return;
    const {sha} = points[i];
    window.open(i > 0 ? `${QUIC_GO}/compare/${points[i - 1].sha}...${sha}` : `${QUIC_GO}/commit/${sha}`);
  });
}

// Draws a line at this commit in every chart, or hides the lines.
function drawPointers(charts, sha) {
  for (const {chart, points} of charts) {
    const line = chart.getDom().previousElementSibling.querySelector('.pointer');
    const i = selected(points).findIndex(point => point.sha === sha);
    line.hidden = i < 0;
    line.style.left = `${chart.convertToPixel({xAxisIndex: 0}, i)}px`;
  }
}

// Pointing at a commit in one chart draws the line in all of them.
function drawPointersOnHover(charts) {
  let current; // the chart with the mouse
  for (const {chart, points} of charts) {
    chart.on('updateAxisPointer', ({axesInfo: [axis]}) => {
      if (axis) current = chart;
      else if (chart !== current) return; // on a touch screen, a chart is left after the next one was tapped
      drawPointers(charts, selected(points)[axis?.value]?.sha);
    });
  }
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
  if (newestPoints.length) {
    showLatestResult(newestPoints);
    initDatePicker(Object.values(data.tests).flat());
  }
  const charts = [];
  for (const element of document.querySelectorAll('.chart')) {
    const {test, role} = element.dataset;
    const points = data.tests[test];
    if (!points.length) {
      element.textContent = 'No results yet';
      continue;
    }
    // The SVG renderer lets the charts use the page's CSS colors, which follow the dark mode.
    const chart = echarts.init(element, null, {renderer: 'svg'});
    element.insertAdjacentHTML('beforebegin', '<div class="events"></div>');
    charts.push({chart, points});
    const tooltipPosition = steadyTooltip(chart);
    const draw = () => drawChart(chart, selected(points), PAIRINGS[role], tooltipPosition);
    draw();
    openCommitsOnClick(chart, points);
    selectDatesOnDrag(chart, points);
    window.addEventListener('hashchange', draw);
    chart.getZr().on('contextmenu', draw); // otherwise, a right click starts a drag
    document.querySelector('#controls').addEventListener('change', draw);
    window.addEventListener('resize', () => {
      chart.resize();
      draw();
    });
  }
  drawPointersOnHover(charts);
}

main().catch(error => {
  document.querySelector('#error').textContent = `Could not load the results: ${error.message}`;
});
