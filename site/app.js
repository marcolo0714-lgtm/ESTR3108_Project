'use strict';

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
// Keep the explorer controls below the navigation, including when it wraps.
const header = $('.header');
const syncHeaderHeight = () => document.documentElement.style.setProperty('--header-height', `${header.getBoundingClientRect().height}px`);
new ResizeObserver(syncHeaderHeight).observe(header);
syncHeaderHeight();
const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const money = value => new Intl.NumberFormat('en-US', {style:'currency',currency:'USD',maximumFractionDigits:2}).format(value);
const pct = value => `${value > 0 ? '+' : ''}${Number(value).toFixed(3)}%`;
const num = value => Number(value || 0).toLocaleString('en-US');
const date = value => new Date(value + 'T12:00:00Z').toLocaleDateString('en-US', {month:'short',day:'numeric',year:'numeric',timeZone:'UTC'});
const shortDate = value => new Date(value + 'T12:00:00Z').toLocaleDateString('en-US', {month:'short',day:'numeric',timeZone:'UTC'});
const utc = value => new Date(value).toLocaleString('en-GB', {day:'2-digit',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',timeZone:'UTC'}) + ' UTC';
const safeURL = value => {try {const url = new URL(value);return ['http:','https:'].includes(url.protocol) ? url.href : '#';} catch {return '#';}};
const names = ['FinMem','FinAgent','TradingAgents'];
const descriptions = {
  FinMem:'Profile, layered memory, and a working-memory decision.',
  FinAgent:'Market intelligence, chart observation, and two levels of reflection.',
  TradingAgents:'Specialist reports, bull/bear discussion, and risk review.'
};
const roles = {
  reflection_decision:'Reflection and decision',embedding:'Memory embedding',
  reflection_schema_correction:'Decision schema correction',
  LatestMarketIntelligenceSummaryTrading:'Latest market intelligence',
  PastMarketIntelligenceSummaryTrading:'Past market intelligence',
  LowLevelReflectionTrading:'Price reflection',HighLevelReflectionTrading:'Experience reflection',
  DecisionTrading:'Final decision',
  working_memory:'Working memory',decision:'Final decision',market_intelligence:'Market intelligence',
  chart_observation:'Chart observation',low_level_reflection:'Short-term reflection',high_level_reflection:'Experience reflection',
  tool_augmented_decision:'Final decision',technical_analyst:'Technical analyst',news_analyst:'News analyst',
  fundamentals_analyst:'Fundamentals analyst',sentiment_analyst:'Sentiment analyst',bull_researcher:'Bull researcher',
  bear_researcher:'Bear researcher',research_manager:'Research manager',trader:'Proposed trade',
  risk_aggressive:'Aggressive risk review',risk_conservative:'Conservative risk review',risk_neutral:'Neutral risk review',
  portfolio_manager:'Final portfolio decision'
};
const indicatorNames = {sma5:'5-day SMA',sma20:'20-day SMA',rsi14_ewm:'RSI · 14',macd:'MACD',macd_signal:'MACD signal',return_5_sessions:'5-session return'};
let experiments = [], data, days, stocks, page = 'results', selectedStock, selectedDay, selectedFramework = 'FinMem', resultScope = 'all';
const main = $('#main');

function records(stock = selectedStock, day = selectedDay) {
  return data.records.filter(record => record.stock === stock && record.decision_date === day);
}
function recordFor(name) { return records().find(record => record.framework === name); }
function currentObservation() { return records()[0].observation; }
function badge(action) {return `<span class="hold action-${esc(action.toLowerCase())}">${esc(action)}</span>`;}
function formatIndicator(key, value) {return key === 'return_5_sessions' ? pct(value * 100) : Number(value).toFixed(2);}

function useExperiment(run) {
  data = run;
  stocks = Object.keys(run.config.stocks);
  days = [...new Set(run.records.map(record => record.decision_date))].sort();
  if (!stocks.includes(selectedStock)) selectedStock = stocks[0];
  if (!days.includes(selectedDay)) selectedDay = days[0];
  if (resultScope !== 'all' && !stocks.includes(resultScope)) resultScope = 'all';
}
function isUpstream(run = data) {return run.config.implementation === 'upstream_modified';}
function implementationLabel(run = data) {return isUpstream(run) ? 'Modified upstream implementations' : 'Educational adaptations';}
function implementationNote() {return isUpstream() ? "Runs pinned source workflows from the authors with adapted models, data, validation, and execution. This is not an exact reproduction of paper results." : "These are independent, compact educational adaptations, not executions of the original repositories.";}
function provenanceMarkup() {
  if (!isUpstream()) return 'FinMem: three memory layers and lexical retrieval.<br>FinAgent: vision description and two reflection stages.<br>TradingAgents: one research round and one risk-review round.';
  return Object.entries(data.config.source_manifest || {}).map(([name,source]) => `<p><strong>${esc(name)}</strong>: <a href="https://github.com/${esc(source.repository)}/tree/${esc(source.commit)}" target="_blank" rel="noopener noreferrer">${esc(source.commit.slice(0,12))}</a></p>`).join('') + `<p>${esc(data.config.sizing_policy)}</p><p>Cold-start memory, substituted models and headline-only inputs; no paper training phase. FinMem schema validation is ported to a validator with at most one schema correction and explicitly labelled native failure handling. FinAgent uses native default technical strategies without historical strategy-performance files or a trading-history chart. TradingAgents uses the native graph with frozen data tools.</p><p>Embeddings: ${esc(data.config.embedding_model)} (${num(data.config.embedding_dimension)} dimensions). Tool-query rounds per TradingAgents analyst: ${num(data.config.max_tool_rounds)}. FinMem uses observed prices to initialize its price tracker; no training decisions are supplied.</p>`;
}
function experimentLabel(run) {
  return `${date(run.config.decision_start)} - ${shortDate(run.config.decision_end)} | ${implementationLabel(run)}`;
}
function experimentPicker() {
  return `<div class="run-picker"><label for="run-select">Experiment</label><select id="run-select">${experiments.map(run => `<option value="${esc(run.config.run_id)}" ${run === data ? 'selected' : ''}>${esc(experimentLabel(run))}</option>`).join('')}</select><span class="meta">${data.records.length} decisions · ${esc(implementationLabel())}</span></div>`;
}
function bindExperimentPicker() {
  $('#run-select').addEventListener('change', event => {
    const run = experiments.find(item => item.config.run_id === event.target.value);
    const runDays = [...new Set(run.records.map(item => item.decision_date))].sort();
    const day = runDays[Math.max(0, days.indexOf(selectedDay))];
    location.hash = '#' + page + '?' + new URLSearchParams({run:run.config.run_id,stock:selectedStock,date:day});
  });
}
function actionSummary(group) {
  return ['BUY','SELL','HOLD'].map(action => {
    const count = group.filter(record => record.decision.action === action).length;
    return count ? `${count} ${action}` : '';
  }).filter(Boolean).join(' · ');
}
function executedTrades() {return data.records.filter(record => record.execution.filled_quantity !== 0);}

function route() {
  const previousPage = page;
  const [path, query] = location.hash.slice(1).split('?');
  page = path === 'explorer' ? 'explorer' : 'results';
  const params = new URLSearchParams(query || '');
  let requestedRun = experiments.find(run => run.config.run_id === params.get('run'));
  // Preserve old date-only links to the November experiment.
  if (!params.has('run') && params.has('date')) requestedRun = experiments.find(run => run.records.some(record => record.decision_date === params.get('date')));
  if (requestedRun && requestedRun !== data) useExperiment(requestedRun);
  selectedStock = stocks.includes(params.get('stock')) ? params.get('stock') : selectedStock || stocks[0];
  selectedDay = days.includes(params.get('date')) ? params.get('date') : selectedDay || days[0];
  selectedFramework = names.includes(params.get('framework')) ? params.get('framework') : selectedFramework;
  render();
  if (previousPage !== page) {window.scrollTo(0,0);main.focus({preventScroll:true});}
}
function explore(stock = selectedStock, day = selectedDay) {
  const hash = '#explorer?' + new URLSearchParams({run:data.config.run_id,stock,date:day});
  if (location.hash === hash) {route();} else {location.hash = hash;}
}
function render() {
  for (const item of ['results','explorer']) {
    if (item === page) {$('#nav-' + item).setAttribute('aria-current','page');}
    else {$('#nav-' + item).removeAttribute('aria-current');}
  }
  document.title = `${page === 'results' ? 'Results' : `${selectedStock} · ${shortDate(selectedDay)} · Decision Explorer`} · Historical Trading Lab`;
  if (page === 'results') renderResults(); else renderExplorer();
  $('#nav-results').href = '#results?' + new URLSearchParams({run:data.config.run_id});
  $('#nav-explorer').href = '#explorer?' + new URLSearchParams({run:data.config.run_id,stock:selectedStock,date:selectedDay});
  bindExperimentPicker();
}

function getSeries(scope) {
  const initial = scope === 'all' ? data.config.initial_cash_per_stock * stocks.length : data.config.initial_cash_per_stock;
  const accounts = Object.fromEntries(names.map(name => [name,[initial,...(scope === 'all' ? data.summary[name].equity_curve : days.map(day => data.records.find(r => r.stock === scope && r.decision_date === day && r.framework === name).execution.equity))]]));
  const benchmark = scope === 'all' ? data.benchmark.equity_curve : data.benchmark.per_stock[scope].map(fill => fill.equity);
  const fills = data.benchmark.per_stock[scope === 'all' ? stocks[0] : scope];
  return {initial,accounts,benchmark:[initial,...benchmark],labels:['Initial',...fills.map(f => shortDate(f.valuation_date))]};
}
function plottedSeries(series) {
  const overlap = names.every(name => series.accounts[name].every((value,i) => value === series.accounts.FinMem[i]));
  const lines = overlap ? [{name:'All three frameworks (overlapping)',values:series.accounts.FinMem,color:'var(--teal)'}] : names.map((name,i) => ({name,values:series.accounts[name],color:['var(--blue)','var(--teal)','var(--violet)'][i]}));
  return [...lines,{name:'Buy-and-hold',values:series.benchmark,color:'var(--orange)'}];
}
function chartReadout(series,index) {
  return series.labels[index]+' · '+plottedSeries(series).map(line => line.name+': '+money(line.values[index])).join(' · ');
}

function chartMarkup(scope) {
  const series = getSeries(scope), lines = plottedSeries(series), width = innerWidth <= 760 ? Math.max(270,innerWidth-68) : 660, height = innerWidth <= 760 ? 260 : 305;
  const left = 72, right = 24, top = 24, bottom = 42;
  const values = lines.flatMap(line => line.values);
  const low = Math.min(...values), high = Math.max(...values), pad = Math.max((high-low)*.18,series.initial*.0025);
  const min = low-pad, max = high+pad;
  const x = i => left+i*(width-left-right)/(series.labels.length-1);
  const y = value => top+(max-value)*(height-top-bottom)/(max-min);
  const path = points => points.map((v,i) => `${i?'L':'M'}${x(i).toFixed(2)},${y(v).toFixed(2)}`).join(' ');
  let grid = '';
  for (let i=0;i<5;i++) {
    const value = min+(max-min)*i/4, yy = y(value);
    grid += `<line x1="${left}" x2="${width-right}" y1="${yy}" y2="${yy}" stroke="#e8edf1"/><text x="${left-10}" y="${yy+4}" text-anchor="end">${esc('$'+(value/1000).toFixed(1)+'k')}</text>`;
  }
  const ticks = series.labels.map((label,i) => `<text x="${x(i)}" y="${height-12}" text-anchor="middle">${esc(label)}</text>`).join('');
  const hits = series.labels.map((label,i) => `<rect class="chart-hit" data-chart-index="${i}" tabindex="0" role="button" aria-label="${esc(chartReadout(series,i))}" x="${x(i)-18}" y="${top}" width="36" height="${height-top-bottom}"/>`).join('');
  const paths = lines.map(line => `<path data-equity-series="${esc(line.name)}" d="${path(line.values)}" fill="none" stroke="${line.color}" stroke-width="2.4"/>`).join('');
  const dots = lines.map(line => line.values.map((value,i) => `<circle cx="${x(i)}" cy="${y(value)}" r="2.8" fill="${line.color}"/>`).join('')).join('');
  return `<div class="chart-wrap"><svg class="equity-chart" viewBox="0 0 ${width} ${height}" role="img" aria-labelledby="equity-chart-title"><title id="equity-chart-title">Equity curves for the selected experiment: ${lines.map(line=>esc(line.name)).join(', ')}.</title>${grid}${paths}${dots}${ticks}${hits}</svg></div><div class="chart-readout" id="chart-readout" aria-live="polite">${esc(chartReadout(series,series.labels.length-1))}</div><div class="legend">${lines.map(line=>`<span><i class="swatch" style="background:${line.color}"></i>${esc(line.name)}</span>`).join('')}</div>`;
}

function bindChart(scope) {
  const series = getSeries(scope);
  for (const target of $$('.chart-hit')) {
    const show = () => {$('#chart-readout').textContent = chartReadout(series,Number(target.dataset.chartIndex));};
    target.addEventListener('pointerenter',show);target.addEventListener('focus',show);target.addEventListener('click',show);
    target.addEventListener('keydown',event => {if (['Enter',' '].includes(event.key)) {event.preventDefault();show();}});
  }
}

function scopeMetrics(scope, name) {
  return scope === 'all' ? data.summary[name].metrics : data.summary[name].per_stock[scope];
}
function benchmarkMetrics(scope) {
  if (scope === 'all') return data.benchmark.metrics;
  const series = getSeries(scope), curve = series.benchmark.slice(1);
  let peak = series.initial, drawdown = 0;
  for (const value of curve) {peak = Math.max(peak,value);drawdown = Math.max(drawdown,(peak-value)/peak*100);}
  return {final_equity:curve.at(-1),return_pct:(curve.at(-1)/series.initial-1)*100,max_drawdown_pct:drawdown};
}
function resultTable(scope) {
  const rows = names.map(name => {
    const m = scopeMetrics(scope,name);
    const count = data.records.filter(r => r.framework === name && (scope === 'all' || r.stock === scope) && r.execution.filled_quantity !== 0).length;
    return `<tr><td class="strategy ${name.toLowerCase()}">${name}</td><td>${money(m.final_equity)}</td><td>${pct(m.return_pct)}</td><td>${Number(m.max_drawdown_pct).toFixed(2)}%</td><td>${count}</td></tr>`;
  });
  const b = benchmarkMetrics(scope), tradeCount = (scope === 'all' ? stocks : [scope]).reduce((sum,stock) => sum + data.benchmark.per_stock[stock].filter(f => f.filled_quantity !== 0).length,0);
  rows.push(`<tr><td class="strategy benchmark">Buy-and-hold</td><td>${money(b.final_equity)}</td><td>${pct(b.return_pct)}</td><td>${b.max_drawdown_pct.toFixed(2)}%</td><td>${tradeCount}</td></tr>`);
  return `<div class="table-scroll"><table><caption class="meta" style="text-align:left;padding:0 0 8px">${scope === 'all' ? 'All three stock accounts combined' : esc(scope)+' stock account'}</caption><thead><tr><th scope="col">Strategy</th><th scope="col">Final equity</th><th scope="col">Return</th><th scope="col">Max. drawdown</th><th scope="col">Trades</th></tr></thead><tbody>${rows.join('')}</tbody></table></div>`;
}
function renderResults() {
  const stages = data.records.reduce((sum,r) => sum+r.logs.length,0);
  const fallbacks = data.records.filter(r=>r.decision.origin==='native_validation_fallback').length;
  const allHold = data.records.every(record => record.decision.action === 'HOLD');
  const trades = executedTrades();
  const active = names.filter(name => trades.some(record => record.framework === name));
  const visionCount = data.records.flatMap(record=>record.logs).filter(log=>log.model === data.config.vision_model).length;
  const firstFill = data.benchmark.per_stock[stocks[0]][0], lastFill = data.benchmark.per_stock[stocks[0]].at(-1);
  const description = allHold ? 'A five-day look at how LLM trading agents use market evidence. Every framework chose HOLD on every day. Explore the reports, reflections, and debates behind that outcome.' : `A five-day look at how LLM trading agents use market evidence. ${active.join(' and ')} executed trades.${active.length < names.length ? ' '+names.filter(name=>!active.includes(name)).join(' and ')+' stayed in cash.' : ''} Explore what led them to act or wait.`;
  const outcome = allHold ? 'All three frameworks kept their accounts entirely in cash. This run is useful for examining their evidence use and decision process.' : names.map(name=>{const buys=trades.filter(record=>record.framework===name && record.execution.filled_quantity>0);const symbols=[...new Set(buys.map(record=>record.stock))];return symbols.length ? `${name} bought ${symbols.join(' and ')}.` : `${name} stayed in cash.`;}).join(' ');
  main.innerHTML = `${experimentPicker()}<section class="hero"><p class="eyebrow">${shortDate(days[0])}–${shortDate(days.at(-1))}, ${days[0].slice(0,4)} · ${stocks.join(' / ')}</p><h1>Three frameworks.<br>${allHold?'One decision: stay in cash.':'Different decisions.'}</h1><p class="intro">${esc(description)}</p>${fallbacks ? `<p class="aside-note native-fallback-summary">${fallbacks} HOLD ${fallbacks===1?'record came':'records came'} from the native validation-failure policy after an unsuccessful schema correction. These are labelled separately in the explorer.</p>` : ''}<div class="stats"><div class="stat"><strong>${data.records.length}</strong><span>Recorded decisions</span></div><div class="stat"><strong>${stages}</strong><span>${isUpstream() ? 'API stages, including embeddings' : 'Model-stage reports'}</span></div><div class="stat"><strong>${visionCount} / ${days.length*stocks.length}</strong><span>Qwen chart requests completed</span></div><div class="stat"><strong>$${data.cost.billed.toFixed(4)}</strong><span>Selected experiment API usage</span></div></div></section>
  <section aria-labelledby="performance-title"><div class="section-head"><div><h2 id="performance-title">Performance at a glance</h2><p>Starting equity: ${money(getSeries(resultScope).initial)}. Equity includes transaction costs and dividend receivables.</p></div><div class="segmented" aria-label="Performance stock filter">${['all',...stocks].map(s => `<button data-scope="${s}" aria-pressed="${s===resultScope}">${s==='all'?'All stocks':s}</button>`).join('')}</div></div><div class="results-grid"><div class="panel"><div class="panel-heading"><h3>Account equity</h3><span class="meta">USD · session close</span></div>${chartMarkup(resultScope)}</div><div class="panel"><h3>Final results</h3>${resultTable(resultScope)}<p class="table-note">Valuation sessions: ${shortDate(firstFill.valuation_date)}–${shortDate(lastFill.valuation_date)}. Decision sessions: ${shortDate(days[0])}–${shortDate(days.at(-1))}. Initial equity is included in maximum drawdown.</p></div></div></section>
  <aside class="explanation"><p><strong>${allHold?'Zero return means no trades.':`${trades.length} executed trades · ${active.length} active frameworks.`}</strong>${esc(outcome)}</p><button class="button primary" id="explore-why">${allHold?'Explore why they held':'Explore decision logs'}</button></aside>
  <section aria-labelledby="decision-map-title"><div class="section-head"><div><h2 id="decision-map-title">Open any decision day</h2><p>Each cell opens the same evidence and all three frameworks’ recorded decisions.</p></div><span class="meta">3 frameworks per stock / day</span></div><div class="matrix-scroll"><div class="matrix"><span></span>${days.map(day => `<span class="col-head">${shortDate(day)}</span>`).join('')}${stocks.map(stock => `<span class="row-head">${stock}</span>${days.map(day => {const group=records(stock,day),mixed=group.some(record=>record.decision.action!=='HOLD');return `<button class="${mixed?'has-trade':''}" data-explore-stock="${stock}" data-explore-date="${day}" aria-label="Explore ${stock} ${date(day)}"><strong>${mixed?esc(actionSummary(group)):'All HOLD'}</strong><span>${group.length} decisions</span></button>`;}).join('')}`).join('')}</div></div><p class="aside-note">${esc(implementationNote())} The evidence contains historical prices and headlines; full articles, accounting statements, and social data were not supplied.</p></section><div class="bottom-note"><span>Text: DeepSeek V4 Flash · Vision: Qwen3 VL 8B Instruct</span><button class="text-button" data-details>View experiment settings and limitations</button></div>`;
  $$('[data-scope]').forEach(button => button.addEventListener('click',() => {resultScope=button.dataset.scope;render();$(`[data-scope="${resultScope}"]`).focus({preventScroll:true});}));
  $('#explore-why').addEventListener('click',() => explore(stocks[0],days[0]));
  $$('[data-explore-stock]').forEach(button => button.addEventListener('click',() => explore(button.dataset.exploreStock,button.dataset.exploreDate)));
  bindChart(resultScope);bindDetails();
}

function newsMarkup(article, extra = false) {
  return `<li class="news-item" id="news-${esc(article.id)}"><a href="${esc(safeURL(article.url))}" target="_blank" rel="noopener noreferrer">${esc(article.title)}</a><span class="meta">${esc(article.source || 'Source unlisted')} · ${esc(utc(article.publication_time || article.first_seen_utc))}${extra?' · Cited from earlier evidence':''}</span><small>Headline only · ${esc(article.id)}</small></li>`;
}
function resolveReference(value, record) {
  if (typeof value !== 'string') return null;
  const raw = value, id = value.replace(/^news_id_/, '');
  const articles = data.records.filter(r => r.stock===record.stock && r.decision_date<=record.decision_date).flatMap(r=>r.observation.news);
  const article = articles.find(a => a.id===id && a.first_seen_utc<=record.cutoff_utc);
  if (article) return {type:'news',id:article.id,label:article.title,article};
  const obs = record.observation;
  let key = value.startsWith('observation.indicators:') ? value.split(':')[1] : null;
  if (key && Object.hasOwn(obs.indicators,key)) return {type:'indicator',id:key,label:indicatorNames[key] || key};
  if (value.startsWith('indicators_') && Object.hasOwn(obs.indicators,value.slice(11))) {
    key = value.slice(11);return {type:'indicator',id:key,label:indicatorNames[key] || key};
  }
  if (/^volume_\d+$/.test(value) && Number(value.slice(7)) === obs.price_bars.at(-1)?.volume) {
    const day = obs.price_bars.at(-1).date;return {type:'bar',id:day,label:'Volume · '+shortDate(day)};
  }
  for (const [indicator,actual] of Object.entries(obs.indicators)) {
    const prefix = (indicator==='rsi14_ewm'?'rsi14':indicator)+'_';
    if (value.startsWith(prefix)) {
      const reported = value.slice(prefix.length);
      if (/^-?\d+(\.\d+)?$/.test(reported)) {
        const digits = reported.includes('.')?reported.split('.')[1].length:0;
        if (Math.abs(Number(reported)-actual)<=.5*10**(-digits)+1e-10) return {type:'indicator',id:indicator,label:indicatorNames[indicator] || indicator};
      }
    }
  }
  const barDate = value.startsWith('observation.price_bars:') ? value.split(':')[1] : value.startsWith('price_bars_') ? value.slice(11) : null;
  if (barDate && obs.price_bars.some(b=>b.date===barDate)) return {type:'bar',id:barDate,label:'Prices · '+shortDate(barDate)};
  const memory = (record.behaviour.retrieved_memory || []).find(m=>m.id===raw);
  if (memory) return {type:'memory',id:raw,label:'Memory · '+raw,memory};
  return null;
}
function citations(ids, record) {
  if (!ids?.length) return '<p class="meta">No evidence IDs cited in this output.</p>';
  return `<div class="chips">${ids.map(id => {const target=resolveReference(id,record);return target ? `<button class="chip" data-ref="${esc(id)}" data-framework="${record.framework}" title="${esc(target.label)}">${esc(target.type==='news'?'Headline · '+target.id.slice(0,6):target.label)}</button>` : `<span class="chip" title="This reference could not be resolved to the supplied evidence.">Unresolved: ${esc(id)}</span>`;}).join('')}</div>`;
}
function structuredOutput(output, record) {
  let html='';
  for (const [key,value] of Object.entries(output || {})) {
    if (key==='evidence_ids') continue;
    if (Array.isArray(value)) html += `<h3>${esc(key.replaceAll('_',' '))}</h3><ul>${value.map(item=>`<li>${esc(typeof item==='object'?JSON.stringify(item):item)}</li>`).join('')}</ul>`;
    else if (value && typeof value==='object') html += `<details><summary>${esc(key.replaceAll('_',' '))}</summary><pre>${esc(JSON.stringify(value,null,2))}</pre></details>`;
    else if (key==='summary') html += `<p>${esc(value)}</p>`;
    else html += `<p><strong>${esc(key.replaceAll('_',' '))}:</strong> ${esc(value)}</p>`;
  }
  if (output?.evidence_ids) html += citations(output.evidence_ids,record);
  return html;
}
function memoryMarkup(items) {
  if (!items?.length) return '<p class="meta">No items recorded at this stage.</p>';
  return items.map(item => `<div class="memory-item"><small>${esc(item.date || '')} · ${esc(item.layer || '')} · ${esc(item.id || '')}</small><p>${esc(item.text || JSON.stringify(item))}</p>${item.retrieval_score!==undefined?`<small>Retrieval score ${Number(item.retrieval_score).toFixed(3)} · ${num(item.accesses)} accesses</small>`:''}</div>`).join('');
}
function behaviourMarkup(record) {
  if (record.behaviour.native_state) return `<details><summary>Native workflow state and memory</summary><p class="meta">${esc(record.behaviour.citation_note)}</p><pre>${esc(JSON.stringify(record.behaviour.native_state,null,2))}</pre></details>`;
  const b=record.behaviour;
  if (record.framework==='FinMem') return `<details><summary>Profile and retrieved memories</summary><div class="stage-body"><pre>${esc(typeof b.profile==='string'?b.profile:JSON.stringify(b.profile,null,2))}</pre>${memoryMarkup(b.retrieved_memory)}</div></details><details><summary>Memory after this decision</summary>${memoryMarkup(b.memory_after)}</details>`;
  if (record.framework==='FinAgent') return `<details><summary>Previous observed decisions and outcomes</summary><p class="meta">Only outcomes already observable at this decision’s cutoff were supplied.</p>${b.reflection_history?.length?`<pre>${esc(JSON.stringify(b.reflection_history,null,2))}</pre>`:'<p class="meta">No previous decisions for this stock.</p>'}</details><details><summary>Technical tool values</summary><pre>${esc(JSON.stringify(b.tool_results,null,2))}</pre></details>`;
  return `<details><summary>Discussion setup and missing inputs</summary><p class="meta">${num(b.research_rounds)} research round · ${num(b.risk_rounds)} risk round</p><ul class="risks">${(b.missing_inputs||[]).map(item=>`<li>${esc(item)}</li>`).join('')}</ul></details>`;
}
function frameworkMarkup(record) {
  const name=record.framework, ex=record.execution, decision=record.decision;
  return `<article class="framework ${name.toLowerCase()} ${name===selectedFramework?'active-framework':''}" id="framework-${name}" aria-labelledby="title-${name}"><div class="framework-title"><h2 id="title-${name}">${name}</h2>${badge(decision.action)}</div><p class="framework-description">${descriptions[name]}</p>${decision.origin==='native_validation_fallback' ? `<p class="aside-note native-fallback">Native validation fallback: the model responses failed the schema. The framework kept its position under the authors' failure policy.</p>` : ''}<p class="decision-rationale">${esc(decision.rationale)}</p><details><summary>Stated risks (${decision.risks?.length || 0})</summary><ul class="risks">${(decision.risks||[]).map(risk=>`<li>${esc(risk)}</li>`).join('')}</ul></details>${citations(decision.evidence_ids,record)}<div class="mini-accounts"><div><span>Cash after execution</span><strong>${money(ex.portfolio_after.cash)}</strong></div><div><span>Shares held</span><strong>${num(ex.portfolio_after.shares)}</strong></div><div><span>Target allocation</span><strong>${decision.action==='HOLD'?'Unchanged':(decision.target_fraction*100).toFixed(0)+'%'}</strong></div><div><span>Shares traded</span><strong>${num(ex.filled_quantity)}</strong></div></div><details><summary>Order and account details</summary><p class="meta">Execution / valuation: ${date(ex.execution_date)}. ${esc(ex.fill_note)}.</p><pre>${esc(JSON.stringify(ex,null,2))}</pre></details>${behaviourMarkup(record)}<div class="stages-heading">Recorded workflow stages · ${record.logs.length}</div>${record.logs.map((log,index)=>{
    const role=log.stage.split('/').at(-1), model=log.model, cost=Number(log.cost_usd || 0);
    return `<details class="stage" data-stage-index="${index}" data-framework="${name}"><summary><span class="stage-title">${esc(roles[role] || role.replaceAll('_',' '))} <span class="stage-number">${index+1} / ${record.logs.length}</span></span></summary><div class="stage-body"><p class="meta">${esc(model)}${log.provider?' · '+esc(log.provider):''}<br>${num(log.usage?.prompt_tokens)} input / ${num(log.usage?.completion_tokens)} output tokens · $${cost.toFixed(6)}</p>${log.validation && !log.validation.passed ? `<p class="aside-note">This response failed schema validation and was not used as a model decision. See the decision origin and the other recorded attempt.</p>` : ''}${structuredOutput(log.output,record)}<details class="raw-log" data-log-index="${index}" data-framework="${name}"><summary>${log.model===data.config.embedding_model ? 'Request and embedding metadata' : 'Raw request and response'}</summary><pre class="raw-content"></pre></details></div></details>`;
  }).join('')}${record.behaviour.evidence_reference_mapping?`<details><summary>Verified citation mappings</summary><p class="meta">Formatting aliases resolved against the supplied evidence. The raw model outputs above remain unchanged.</p><pre>${esc(JSON.stringify(record.behaviour.evidence_reference_mapping,null,2))}</pre></details>`:''}</article>`;
}
function renderExplorer() {
  const obs=currentObservation(), sample=records()[0], next=sample.execution.execution_date, index=days.indexOf(selectedDay);
  main.innerHTML=`${experimentPicker()}<div class="explorer-heading"><p class="eyebrow">Decision Explorer · ${esc(implementationLabel())}</p><h1>The evidence. The discussion. The decision.</h1><p>Inspect what each framework received and how it explained its final action.</p></div><div class="toolbar"><div class="toolbar-group"><span class="meta">Stock</span><div class="segmented" aria-label="Select stock">${stocks.map(stock=>`<button data-stock="${stock}" aria-pressed="${stock===selectedStock}">${stock}</button>`).join('')}</div></div><div class="toolbar-group"><label for="day-select">Decision date</label><select id="day-select">${days.map(day=>`<option value="${day}" ${day===selectedDay?'selected':''}>${date(day)}</option>`).join('')}</select><button class="button" id="previous-day" ${index===0?'disabled':''}>Previous</button><button class="button" id="next-day" ${index===days.length-1?'disabled':''}>Next</button></div></div>
  <details class="evidence-section" id="shared-evidence" open><summary>Shared market evidence <span class="evidence-title-note">${selectedStock} · Through ${date(selectedDay)}, 4:00 p.m. New York</span></summary><div class="evidence-grid"><div><div class="panel-heading"><h3>Price and volume</h3><span class="meta">Historical input chart</span></div><img class="historical-chart" id="chart-evidence" src="${esc(sample.chart)}" alt="${selectedStock} candlestick and volume chart containing only price sessions through ${date(selectedDay)}" width="960" height="600"><div class="indicators">${Object.entries(obs.indicators).map(([key,value])=>`<div class="indicator" id="indicator-${key}" tabindex="-1"><span>${esc(indicatorNames[key]||key)}</span><strong>${formatIndicator(key,value)}</strong></div>`).join('')}</div><details id="price-table"><summary>Price bars supplied to the model (${obs.price_bars.length})</summary><div class="table-scroll"><table><thead><tr><th>Date</th><th>Open</th><th>High</th><th>Low</th><th>Close</th><th>Volume</th></tr></thead><tbody>${obs.price_bars.map(bar=>`<tr id="bar-${bar.date}" tabindex="-1"><td>${shortDate(bar.date)}</td><td>${bar.open.toFixed(2)}</td><td>${bar.high.toFixed(2)}</td><td>${bar.low.toFixed(2)}</td><td>${bar.close.toFixed(2)}</td><td>${num(bar.volume)}</td></tr>`).join('')}</tbody></table></div></details></div><div><div class="panel-heading"><h3>Headlines supplied · ${obs.news.length}</h3><span class="meta">Massive · publication timestamps</span></div><p class="meta">Titles only. Links open original sources; no full article text or provider sentiment scores were supplied.</p><ol class="news-list">${obs.news.map(article=>newsMarkup(article)).join('')}</ol><div id="earlier-evidence"></div></div></div><p class="aside-note">Input cutoff: ${esc(utc(obs.cutoff_utc))}. Missing sources: ${esc(obs.missing_sources.join(', '))}. Publication time does not independently verify when a headline became available.</p></details>
  <div class="framework-head"><h2>Compare the three decisions</h2><p>Decision: ${date(selectedDay)} · Next-session execution and valuation: ${date(next)}. Explanations are recorded model outputs.</p></div><div class="framework-tabs" role="tablist" aria-label="Framework on small screens">${names.map(name=>`<button role="tab" id="tab-${name}" aria-controls="framework-${name}" aria-selected="${name===selectedFramework}" tabindex="${name===selectedFramework?0:-1}" data-framework-tab="${name}">${name}</button>`).join('')}</div><div class="framework-grid">${names.map(name=>frameworkMarkup(recordFor(name))).join('')}</div><div class="bottom-note"><span>Each framework started with ${money(data.config.initial_cash_per_stock)} in this stock account.</span><button class="text-button" data-details>Experiment settings, cost, and limitations</button></div><div id="evidence-announcement" class="meta" role="status" aria-live="polite"></div>`;
  $$('[data-stock]').forEach(button=>button.addEventListener('click',()=>explore(button.dataset.stock,selectedDay)));
  $('#day-select').addEventListener('change',event=>explore(selectedStock,event.target.value));
  $('#previous-day').addEventListener('click',()=>explore(selectedStock,days[index-1]));
  $('#next-day').addEventListener('click',()=>explore(selectedStock,days[index+1]));
  $$('[data-framework-tab]').forEach((button,i)=>{
    button.addEventListener('click',()=>selectFramework(button.dataset.frameworkTab));
    button.addEventListener('keydown',event=>{if (['ArrowRight','ArrowLeft','Home','End'].includes(event.key)) {event.preventDefault();const nextIndex=event.key==='Home'?0:event.key==='End'?2:(i+(event.key==='ArrowRight'?1:2))%3;selectFramework(names[nextIndex]);$('#tab-'+names[nextIndex]).focus();}});
  });
  $$('.raw-log').forEach(detail=>detail.addEventListener('toggle',()=>{
    if (!detail.open || detail.dataset.loaded) return;
    const log=recordFor(detail.dataset.framework).logs[Number(detail.dataset.logIndex)];
    $('.raw-content',detail).textContent=JSON.stringify({model:log.model,provider:log.provider,request:log.prompt,response:log.response_message || log.output,finish_reason:log.finish_reason,original_response_text:log.text,validation:log.validation,usage:log.usage,cost_usd:log.cost_usd},null,2);
    detail.dataset.loaded='true';
  }));
  main.addEventListener('click',handleCitation,{once:true});
  bindDetails();
}
function handleCitation(event) {
  const button=event.target.closest('[data-ref]');
  if (button) showReference(button.dataset.ref,recordFor(button.dataset.framework));
  main.addEventListener('click',handleCitation,{once:true});
}
function selectFramework(name) {
  selectedFramework=name;
  $$('[data-framework-tab]').forEach(button=>{const active=button.dataset.frameworkTab===name;button.setAttribute('aria-selected',String(active));button.tabIndex=active?0:-1;});
  $$('.framework').forEach(article=>article.classList.toggle('active-framework',article.id==='framework-'+name));
}
function showReference(value,record) {
  const ref=resolveReference(value,record);
  if (!ref) return;
  $$('.highlight').forEach(element=>element.classList.remove('highlight'));
  $('#shared-evidence').open=true;
  let target;
  if (ref.type==='news') {
    target=document.getElementById('news-'+ref.id);
    if (!target) {
      $('#earlier-evidence').insertAdjacentHTML('beforeend',`<h3 style="margin-top:20px">Earlier cited evidence</h3><ol class="news-list">${newsMarkup(ref.article,true)}</ol>`);
      target=document.getElementById('news-'+ref.id);
    }
  } else if (ref.type==='indicator') target=document.getElementById('indicator-'+ref.id);
  else if (ref.type==='bar') {$('#price-table').open=true;target=document.getElementById('bar-'+ref.id);}
  else {
    $('#earlier-evidence').insertAdjacentHTML('beforeend',`<div id="memory-citation-${esc(ref.id)}"><h3 style="margin-top:20px">Cited memory</h3>${memoryMarkup([ref.memory])}</div>`);
    target=document.getElementById('memory-citation-'+ref.id);
  }
  if (target) {
    target.classList.add('highlight');target.setAttribute('tabindex','-1');
    target.scrollIntoView({block:'center',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
    target.focus({preventScroll:true});$('#evidence-announcement').textContent='Highlighted evidence: '+ref.label;
  }
}
function bindDetails() {$$('[data-details]').forEach(button=>button.addEventListener('click',openDetails));}
function openDetails() {
  const cfg=data.config;
  $('#details-content').innerHTML=`<p class="eyebrow">Recorded experiment</p><h2 id="details-title">Experiment details</h2><p>${esc(implementationNote())}</p><dl><dt>Stocks</dt><dd>${stocks.map(s=>esc(s)+' · '+esc(cfg.stocks[s])).join('<br>')}</dd><dt>Decision sessions</dt><dd>${date(days[0])}–${date(days.at(-1))}</dd><dt>Information cutoff</dt><dd>4:00 p.m. America/New_York on each decision date</dd><dt>Execution</dt><dd>Next available session’s opening price; valuation at that session’s close</dd><dt>Starting capital</dt><dd>${money(cfg.initial_cash_per_stock)} per stock; ${money(cfg.initial_cash_per_stock*stocks.length)} per framework</dd><dt>Constraints</dt><dd>Whole shares, long-only, no borrowing or transfers between stock accounts</dd><dt>Costs</dt><dd>${cfg.fee_bps} basis points commission + ${cfg.slippage_bps} basis points slippage per side</dd><dt>Dividends</dt><dd>Accrued on the ex-dividend date for prior holdings, as nonspendable receivables. Payment dates and taxes are not modeled; stock splits are unsupported.</dd><dt>Models</dt><dd>Text: ${esc(cfg.text_model)}<br>Vision: ${esc(cfg.vision_model)}</dd><dt>Sources</dt><dd>Yahoo Finance via yfinance · Massive ticker-news headlines</dd><dt>Implementation</dt><dd>${provenanceMarkup()}</dd></dl><h3>API spending</h3><dl><dt>Billed usage</dt><dd>$${data.cost.billed.toFixed(8)}</dd><dt>Retained reservation</dt><dd>$${data.cost.reserved.toFixed(8)} for failed requests in this experiment; not confirmed billed usage</dd><dt>Budget cap</dt><dd>${money(cfg.budget_usd)} across attempts</dd></dl><h3>How to interpret this run</h3><ul><li>${esc(actionSummary(data.records))}. ${executedTrades().length} framework trades executed.</li><li>Five days demonstrates behavior; it does not establish investment skill.</li>${data.limitations.map(item=>`<li>${esc(item)}</li>`).join('')}<li>Model explanations may contain unsupported interpretations or mistakes. A source link or citation does not certify every claim in a report.</li><li>${isUpstream() ? 'Adapted upstream results depend on our models, cold start, categorical sizing and missing sources. They do not reproduce the published experiments.' : 'These compact adaptations do not establish how the authors’ implementations perform.'}</li></ul><h3>Record and provenance</h3><p class="meta">Completed ${esc(utc(data.completed_at))}<br>Run: ${esc(cfg.run_id)}<br>Dataset hash: <code>${esc(data.dataset_hash)}</code></p><p><a class="export-link" href="${esc(data.download_path || 'data/experiment.json')}" download="${esc(data.config.run_id)}.json">Download the website’s recorded dataset</a></p><p class="meta">This viewer reads saved files. Viewing or filtering the results makes no paid model calls.</p>`;
  $('#details-dialog').showModal();document.body.classList.add('dialog-open');
}

$('#details-open').addEventListener('click',()=>{if (data) openDetails();});
$('#details-dialog').addEventListener('close',()=>document.body.classList.remove('dialog-open'));
window.addEventListener('hashchange',()=>{if (data) route();});
try {
  const bundle = window.TRADING_LAB_EXPERIMENTS;
  experiments = bundle?.runs || [window.TRADING_LAB_DATA].filter(Boolean);
  const result = experiments.find(run => run.config.run_id === bundle?.default_run) || experiments[0];
  if (!result) throw new Error('The bundled dataset is missing. Keep the data folder alongside index.html.');
  if (result.state!=='complete' || result.records?.length!==45) throw new Error('A complete recorded experiment is required.');
  if (experiments.some(run => run.state !== 'complete' || run.records?.length !== 45)) throw new Error('Every bundled experiment must be complete.');
  useExperiment(result);route();
} catch(error) {
  main.innerHTML=`<div class="error" role="alert"><h1>The experiment bundle is incomplete</h1><p>${esc(error.message)}</p><p>Restore the data folder or run the export script to rebuild this website.</p><button class="button" id="retry-load">Reload</button></div>`;
  $('#retry-load').addEventListener('click',()=>location.reload());
}
