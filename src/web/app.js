/**
 * 悠悠有品 CS2 饰品市场分析 — 前端交互逻辑
 * Esports Dark Theme — particle background, neon chart, autocomplete, animations
 * 依赖: Chart.js (CDN)
 */

var resultEl = document.getElementById('result');
var keywordEl = document.getElementById('keyword');
var btnEl = document.getElementById('analyzeBtn');
var emptyState = document.getElementById('emptyState');
var dropdownEl = document.getElementById('suggestDropdown');

/* ── Particle Background ── */
(function initBg() {
  var canvas = document.getElementById('bgCanvas');
  if (!canvas) return;
  var ctx = canvas.getContext('2d');
  var particles = [];
  var PARTICLE_COUNT = 60;

  function resize() {
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
  }
  resize();
  window.addEventListener('resize', resize);

  for (var i = 0; i < PARTICLE_COUNT; i++) {
    particles.push({
      x: Math.random() * canvas.width,
      y: Math.random() * canvas.height,
      r: Math.random() * 1.2 + 0.4,
      vx: (Math.random() - 0.5) * 0.3,
      vy: (Math.random() - 0.5) * 0.3,
      alpha: Math.random() * 0.5 + 0.15
    });
  }

  function draw() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    for (var i = 0; i < particles.length; i++) {
      var p = particles[i];
      p.x += p.vx;
      p.y += p.vy;
      if (p.x < 0) p.x = canvas.width;
      if (p.x > canvas.width) p.x = 0;
      if (p.y < 0) p.y = canvas.height;
      if (p.y > canvas.height) p.y = 0;
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(124, 77, 255, ' + p.alpha + ')';
      ctx.fill();
    }
    for (var i = 0; i < particles.length; i++) {
      for (var j = i + 1; j < particles.length; j++) {
        var dx = particles[i].x - particles[j].x;
        var dy = particles[i].y - particles[j].y;
        var dist = Math.sqrt(dx * dx + dy * dy);
        if (dist < 140) {
          ctx.beginPath();
          ctx.moveTo(particles[i].x, particles[i].y);
          ctx.lineTo(particles[j].x, particles[j].y);
          ctx.strokeStyle = 'rgba(124, 77, 255, ' + (0.06 * (1 - dist / 140)) + ')';
          ctx.lineWidth = 0.5;
          ctx.stroke();
        }
      }
    }
    requestAnimationFrame(draw);
  }
  draw();
})();

/* ── Autocomplete / Suggestions ── */
var suggestTimer = null;
var suggestActiveIndex = -1;
var currentSuggestData = []; // 缓存当前建议数据
var selectedMarketHashName = '';
var selectedWearOptions = [];
var suggestRequestId = 0;
var suggestController = null;
var currentAnalysisRequest = null;

keywordEl.addEventListener('input', function() {
  selectedMarketHashName = '';
  // 使正在返回的旧请求失效，避免其空结果关闭新关键词的候选列表。
  suggestRequestId++;
  if (suggestController) {
    suggestController.abort();
    suggestController = null;
  }
  var val = keywordEl.value.trim();
  if (!val || val.length < 1) {
    closeSuggest();
    return;
  }
  clearTimeout(suggestTimer);
  suggestTimer = setTimeout(fetchSuggestions, 300);
});

function fetchSuggestions() {
  var val = keywordEl.value.trim();
  if (!val) return;
  var requestId = ++suggestRequestId;
  if (suggestController) suggestController.abort();
  suggestController = new AbortController();

  fetch('/api/suggest?keyword=' + encodeURIComponent(val), { signal: suggestController.signal })
    .then(function(r) { return r.json(); })
    .then(function(json) {
      // 输入已变化时，不允许过期响应覆盖当前候选项。
      if (requestId !== suggestRequestId || keywordEl.value.trim() !== val) return;
      if (!json.success || !json.data || !json.data.length) {
        closeSuggest();
        return;
      }
      currentSuggestData = json.data;
      renderSuggest(json.data);
    })
    .catch(function(err) {
      if (err.name !== 'AbortError' && requestId === suggestRequestId) closeSuggest();
    });
}

function renderSuggest(items) {
  suggestActiveIndex = -1;
  var html = '';
  for (var i = 0; i < items.length; i++) {
    var item = items[i];
    var priceStr = item.price > 0 ? '¥' + fmt(item.price) : '';
    var listingMeta = Number(item.on_sale_count) > 0
      ? '<span class="suggest-item-meta">' + item.on_sale_count + '在售</span>'
      : '';
    html += '<li data-index="' + i + '" data-name="' + escapeAttr(item.name) + '" data-hash-name="' + escapeAttr(item.hash_name || item.name) + '">' +
      '<span class="suggest-item-name">' + highlightMatch(item.name, keywordEl.value.trim()) + '</span>' +
      '<span class="suggest-item-price">' + priceStr + '</span>' +
      listingMeta +
    '</li>';
  }
  dropdownEl.innerHTML = html;
  dropdownEl.classList.add('show');

  // Click handler — use mousedown to fire before blur
  var lis = dropdownEl.querySelectorAll('li');
  for (var i = 0; i < lis.length; i++) {
    lis[i].addEventListener('mousedown', function(e) {
      e.preventDefault(); // 阻止 input 失焦
      selectItem(currentSuggestData[Number(this.getAttribute('data-index'))]);
    });
  }
}

function highlightMatch(text, query) {
  var idx = text.toLowerCase().indexOf(query.toLowerCase());
  if (idx < 0 || !query) return escapeHtml(text);
  var before = escapeHtml(text.slice(0, idx));
  var match = escapeHtml(text.slice(idx, idx + query.length));
  var after = escapeHtml(text.slice(idx + query.length));
  return before + '<mark class="suggest-highlight">' + match + '</mark>' + after;
}

function selectItem(item) {
  if (!item) return;
  keywordEl.value = item.name;
  selectedWearOptions = item.wear_options || [];
  selectedMarketHashName = item.hash_name || (selectedWearOptions[0] && selectedWearOptions[0].hash_name) || '';
  closeSuggest();
  analyze();
}

function closeSuggest() {
  if (suggestController) {
    suggestController.abort();
    suggestController = null;
  }
  dropdownEl.classList.remove('show');
  dropdownEl.innerHTML = '';
  suggestActiveIndex = -1;
  currentSuggestData = [];
}

/* ── Keyboard navigation ── */
keywordEl.addEventListener('keydown', function(e) {
  var lis = dropdownEl.querySelectorAll('li');
  var isOpen = dropdownEl.classList.contains('show');

  if (e.key === 'ArrowDown') {
    e.preventDefault();
    if (!isOpen && keywordEl.value.trim()) {
      fetchSuggestions();
      return;
    }
    if (lis.length === 0) return;
    suggestActiveIndex = Math.min(suggestActiveIndex + 1, lis.length - 1);
    updateActive(lis);
  } else if (e.key === 'ArrowUp') {
    e.preventDefault();
    if (lis.length === 0) return;
    suggestActiveIndex = Math.max(suggestActiveIndex - 1, 0);
    updateActive(lis);
  } else if (e.key === 'Enter') {
    if (isOpen && suggestActiveIndex >= 0 && lis[suggestActiveIndex]) {
      e.preventDefault();
      selectItem(currentSuggestData[Number(lis[suggestActiveIndex].getAttribute('data-index'))]);
      return;
    }
    closeSuggest();
    analyze();
  } else if (e.key === 'Escape') {
    closeSuggest();
  }
});

function updateActive(lis) {
  for (var i = 0; i < lis.length; i++) {
    lis[i].classList.toggle('active', i === suggestActiveIndex);
  }
  if (suggestActiveIndex >= 0 && lis[suggestActiveIndex]) {
    lis[suggestActiveIndex].scrollIntoView({ block: 'nearest' });
  }
}

/* ── Click outside to close ── */
document.addEventListener('click', function(e) {
  var wrapper = document.querySelector('.search-wrapper');
  if (wrapper && !wrapper.contains(e.target)) {
    closeSuggest();
  }
});

/* ── Chart instance ── */
var chartInstance = null;
var currentTrendData = [];
var activeTrendRange = 30;
var currentHistorySync = null;
var historySyncTimer = null;

function destroyChart() {
  if (chartInstance) { chartInstance.destroy(); chartInstance = null; }
}

/* ── API call ── */
function analyze(triedWearHashes) {
  var kw = keywordEl.value.trim();
  if (!kw) return;
  var tried = triedWearHashes || [];

  destroyChart();
  resultEl.innerHTML = '<div class="loading"><div class="spinner"></div>' +
    (tried.length ? '正在尝试其他磨损版本...' : '正在获取数据...') + '</div>';
  btnEl.disabled = true;

  var url = '/api/analyze?keyword=' + encodeURIComponent(kw);
  if (selectedMarketHashName) url += '&market_hash_name=' + encodeURIComponent(selectedMarketHashName);
  fetch(url)
    .then(function(r) { return r.json(); })
    .then(function(json) {
      btnEl.disabled = false;
      if (!json.success) {
        if ((json.error || '').indexOf('SteamDT 未返回有效行情') !== -1) {
          var attempted = selectedMarketHashName ? tried.concat([selectedMarketHashName]) : tried;
          var fallbackWear = selectedWearOptions.find(function(wear) {
            return wear.hash_name && attempted.indexOf(wear.hash_name) === -1;
          });
          if (fallbackWear) {
            selectedMarketHashName = fallbackWear.hash_name;
            analyze(attempted);
            return;
          }
        }
        resultEl.innerHTML = '<div class="error-box">' + escapeHtml(json.error) + '</div>';
        return;
      }
      render(json.data);
      // 自动滚动到分析结果
      setTimeout(function() {
        resultEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }, 150);
    })
    .catch(function(err) {
      btnEl.disabled = false;
      resultEl.innerHTML = '<div class="error-box">网络错误: ' + escapeHtml(err.message) + '</div>';
    });
}

/* ── Render ── */
function render(d) {
  setAnalysisMeta(d);
  currentAnalysisRequest = { keyword: keywordEl.value.trim(), marketHashName: d.market_hash_name || selectedMarketHashName };
  currentHistorySync = d.history_sync || null;
  var riskClass = d.risk_level === '低' ? 'risk-low' : d.risk_level === '中' ? 'risk-medium' : 'risk-high';
  var sugMap = { '适合入手':'sug-buy', '观望':'sug-watch', '不建议买入':'sug-avoid', '建议出售':'sug-sell' };
  var sugClass = sugMap[d.suggestion] || 'sug-watch';
  var discColor = d.discount_rate >= 0 ? 'green' : 'red';

  var html = '';

  if (selectedWearOptions.length > 1) {
    html += '<div class="wear-selector"><span>选择磨损：</span>';
    for (var wearIndex = 0; wearIndex < selectedWearOptions.length; wearIndex++) {
      var wear = selectedWearOptions[wearIndex];
      var active = wear.hash_name === selectedMarketHashName ? ' active' : '';
      html += '<button class="wear-option' + active + '" onclick="selectWear(' + wearIndex + ')">' + escapeHtml(wear.name) + '</button>';
    }
    html += '</div>';
  }

  // Cards
  html += '<div class="cards">';
  var steamPriceText = d.steam_price > 0 ? '&yen;' + fmt(d.steam_price) : '暂无报价';
  html += card('当前价格', '&yen;' + fmt(d.current_price), 'Steam: ' + steamPriceText);
  html += card('折扣率', fmtPct(d.discount_rate), '最低在售 &yen;' + fmt(d.lowest_price), discColor);
  html += card('在售 / 求购', d.sell_count + ' / ' + d.buy_count, supplyDemandText(d));
  html += card('7日涨跌', fmtPct(d.change_7d), '30日: ' + fmtPct(d.change_30d), d.change_7d >= 0 ? 'green' : 'red');
  html += card('风险等级', '<span class="risk-badge ' + riskClass + '">' + d.risk_level + '</span>', '波动率 ' + fmt(d.volatility));
  html += card('操作建议', '<span class="suggestion-badge ' + sugClass + '">' + d.suggestion + '</span>', '流动性 ' + d.liquidity_score + '/100');
  html += '</div>';

  // Trend chart
  if (d.trend_data && d.trend_data.length > 0) {
    currentTrendData = d.trend_data;
    activeTrendRange = 30;
    html += '<div class="chart-box"><div class="trend-head"><h3>&#x1F4C8; 在售价 / 在售数量走势 <span id="trendRangeStatus"></span></h3>' +
      '<div class="trend-ranges"><button class="trend-range active" onclick="setTrendRange(30)">30日</button>' +
      '<button class="trend-range" onclick="setTrendRange(90)">90日</button>' +
      '<button class="trend-range" onclick="setTrendRange(180)">半年</button>' +
      '<button class="trend-range" onclick="setTrendRange(365)">一年</button></div></div>' +
      '<div id="historyNotice" class="history-notice"></div>' +
      '<div id="listingStatus" class="listing-status"></div><canvas id="trendChart"></canvas></div>';
  }

  // Platform prices table
  if (d.platform_prices && d.platform_prices.length > 0) {
    html += '<div class="table-box"><h3>&#x1F3AE; 多平台比价</h3><table>';
    html += '<thead><tr><th>平台</th><th>在售价</th><th>在售数</th><th>求购价</th><th>求购数</th></tr></thead><tbody>';
    for (var i = 0; i < d.platform_prices.length; i++) {
      var p = d.platform_prices[i];
      var bid = p.bidding_price > 0 ? '&yen;' + fmt(p.bidding_price) : '-';
      var bcnt = p.bidding_count > 0 ? p.bidding_count : '-';
      html += '<tr><td>' + escapeHtml(p.platform) + '</td><td>&yen;' + fmt(p.sell_price) + '</td><td>' + p.sell_count + '</td><td>' + bid + '</td><td>' + bcnt + '</td></tr>';
    }
    html += '</tbody></table></div>';
  }

  // Avg prices
  html += '<div class="cards">';
  html += card('7日均价', '&yen;' + fmt(d.avg_price_7d), '');
  var dayCount = d.trend_data ? new Set(d.trend_data.map(function(t) { return t.localDate; })).size : 0;
  html += card('30日均价', '&yen;' + fmt(d.avg_price_30d), '样本: ' + dayCount + ' 个交易日');
  html += '</div>';

  // Favorite button (only if logged in)
  if (currentUser && d.template_id) {
    html += '<div style="text-align:center;margin-top:12px">' +
      '<button class="fav-btn" id="favBtn" onclick="toggleFavorite()">&#x2B50; 收藏</button>' +
    '</div>';
  }

  resultEl.innerHTML = html;

  if (d.trend_data && d.trend_data.length > 0) {
    setTimeout(function() {
      drawChart(currentTrendData, activeTrendRange);
      renderHistorySync(currentHistorySync);
      pollHistorySync();
    }, 100);
  }

  // Check fav status
  if (currentUser && d.template_id) {
    setTimeout(function() { checkFavorite(d.template_id); }, 50);
  }

  // V5 优先展示后端 AI 报告，避免浏览器持有服务端 API Key。
  if (d.v5) {
    renderV5AiReport(d.ai_report);
  }
}

function renderV5AiReport(report) {
  var reportBox = document.getElementById('aiReport');
  var reportBody = document.getElementById('aiReportBody');
  if (!reportBox || !reportBody) return;
  reportBox.style.display = 'block';
  if (report && report.status === 'ok' && report.content) {
    reportBody.innerHTML = '<div class="ai-text"></div>';
    reportBody.querySelector('.ai-text').textContent = report.content;
    return;
  }
  if (!report || report.status === 'not_requested') {
    reportBody.innerHTML = '<div class="ai-report-choice"><p>需要更进一步的解读？</p><button class="ai-analyze-btn" onclick="requestAiReport()">使用 AI 分析</button></div>';
    return;
  }
  var message = report && report.status === 'unavailable'
    ? '后端 AI 未配置，已返回基础市场数据。'
    : 'AI 报告暂不可用，已返回基础市场数据。';
  var detail = report && report.error ? '<br><span class="ai-report-detail">' + escapeHtml(report.error) + '</span>' : '';
  reportBody.innerHTML = '<div class="ai-report-notice">' + message + detail + '</div>';
}

function requestAiReport() {
  if (!currentAnalysisRequest || !currentAnalysisRequest.keyword) return;
  var reportBody = document.getElementById('aiReportBody');
  if (!reportBody) return;
  reportBody.innerHTML = '<div class="ai-report-loading"><span class="ai-dot"></span><span class="ai-dot"></span><span class="ai-dot"></span></div>';

  var url = '/api/analyze?include_ai=true&keyword=' + encodeURIComponent(currentAnalysisRequest.keyword);
  if (currentAnalysisRequest.marketHashName) url += '&market_hash_name=' + encodeURIComponent(currentAnalysisRequest.marketHashName);
  fetch(url)
    .then(function(response) { return response.json(); })
    .then(function(json) {
      if (!json.success) throw new Error(json.error || 'AI 分析请求失败');
      renderV5AiReport(json.data.ai_report);
    })
    .catch(function(error) {
      reportBody.innerHTML = '<div class="ai-report-error">' + escapeHtml(error.message || 'AI 分析暂不可用') + '</div>';
    });
}

function card(title, value, sub, colorClass) {
  var cls = colorClass ? ' ' + colorClass : '';
  return '<div class="card"><div class="card-title">' + title + '</div><div class="card-value' + cls + '">' + value + '</div>' + (sub ? '<div class="card-sub">' + sub + '</div>' : '') + '</div>';
}

function selectWear(index) {
  var wear = selectedWearOptions[index];
  if (!wear || wear.hash_name === selectedMarketHashName) return;
  selectedMarketHashName = wear.hash_name;
  analyze();
}

/* ── Chart ── */
function setTrendRange(days) {
  activeTrendRange = days;
  var buttons = document.querySelectorAll('.trend-range');
  for (var i = 0; i < buttons.length; i++) {
    buttons[i].classList.toggle('active', buttons[i].textContent === (days === 180 ? '半年' : days === 365 ? '一年' : days + '日'));
  }
  drawChart(currentTrendData, days);
  renderHistorySync(currentHistorySync);
}

function renderHistorySync(sync) {
  var notice = document.getElementById('historyNotice');
  if (!notice) return;
  if (!sync) { notice.textContent = ''; notice.classList.remove('show'); return; }
  var text = '';
  if (sync.status === 'queued') text = '在售价 / 在售数量历史同步已排队，正在等待处理。';
  else if (sync.status === 'running') text = sync.expected_points == null
    ? '正在获取在售价和在售数量历史…'
    : '双历史同步中：已写入 ' + (sync.inserted_points || 0) + ' / ' + sync.expected_points + ' 条。';
  else if (sync.status === 'completed') text = '双历史同步完成：数据源返回 ' + (sync.expected_points || 0) + ' 条，当前可用 ' + (sync.available_days || 0) + ' 个交易日。';
  else if (sync.status === 'failed') text = '在售价 / 在售数量历史同步失败。';
  notice.textContent = text;
  notice.classList.toggle('show', Boolean(text));
  if (sync.status === 'failed') {
    var retry = document.createElement('button');
    retry.className = 'trend-range';
    retry.textContent = '重试同步';
    retry.addEventListener('click', retryHistorySync);
    notice.appendChild(retry);
  }
}

function pollHistorySync() {
  clearTimeout(historySyncTimer);
  if (!currentHistorySync || !currentAnalysisRequest ||
      (currentHistorySync.status !== 'queued' && currentHistorySync.status !== 'running')) return;
  historySyncTimer = setTimeout(function() {
    fetch('/api/history-sync?market_hash_name=' + encodeURIComponent(currentAnalysisRequest.marketHashName))
      .then(function(response) { return response.json(); })
      .then(function(json) {
        if (!json.success) return;
        currentHistorySync = json.data;
        renderHistorySync(currentHistorySync);
        if (currentHistorySync.status === 'completed') analyze();
        else pollHistorySync();
      })
      .catch(function() { pollHistorySync(); });
  }, 2000);
}

function retryHistorySync() {
  if (!currentAnalysisRequest || !currentAnalysisRequest.marketHashName) return;
  fetch('/api/history-sync/retry', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ market_hash_name: currentAnalysisRequest.marketHashName })
  }).then(function(response) { return response.json(); }).then(function(json) {
    if (json.success) { currentHistorySync = json.data; renderHistorySync(currentHistorySync); pollHistorySync(); }
  });
}

function drawChart(trendData, days) {
  var canvas = document.getElementById('trendChart');
  if (!canvas) return;
  // Chart.js 同一 canvas 只能绑定一个实例。切换周期时必须先清理旧图，
  // 否则标题会更新但新数据无法渲染，视觉上仍是上一周期的曲线。
  destroyChart();
  var ctx = canvas.getContext('2d');

  // 同一天只取一个价格：优先当前实时快照，其次取该日最新 K 线，避免时分秒不同导致价格与日期错配。
  var dayMap = {};
  for (var i = 0; i < trendData.length; i++) {
    var td = trendData[i];
    var p = td.price_value || parseFloat(td.price) || 0;
    var key = String(td.localDate || '').slice(0, 10);
    if (!key || p <= 0) continue;
    var previous = dayMap[key];
    var isLive = String(td.source || '').indexOf('steamdt_kline') !== 0;
    var previousIsLive = previous && String(previous.source || '').indexOf('steamdt_kline') !== 0;
    if (!previous || (isLive && !previousIsLive) || (isLive === previousIsLive && String(td.localDate) > previous.timestamp)) {
      dayMap[key] = {
        price: p,
        listingCount: td.listing_count,
        source: td.source || '',
        timestamp: String(td.localDate || '')
      };
    }
  }
  var availableDates = Object.keys(dayMap).sort();
  if (!availableDates.length) return;
  var latestDate = availableDates[availableDates.length - 1];
  var cutoffDate = new Date(latestDate + 'T00:00:00Z');
  cutoffDate.setUTCDate(cutoffDate.getUTCDate() - days + 1);
  var cutoffKey = cutoffDate.toISOString().slice(0, 10);
  var selectedDates = availableDates.filter(function(date) { return date >= cutoffKey; });
  // X 轴始终使用完整窗口。没有行情的日期保留为 null，切换周期时日期范围会真实变化。
  var calendarDates = [];
  var cursor = new Date(cutoffDate.getTime());
  var latestTime = new Date(latestDate + 'T00:00:00Z').getTime();
  while (cursor.getTime() <= latestTime) {
    calendarDates.push(cursor.toISOString().slice(0, 10));
    cursor.setUTCDate(cursor.getUTCDate() + 1);
  }
  var labels = calendarDates.map(function(date) { return date.slice(5); });
  var prices = calendarDates.map(function(date) { return dayMap[date] ? dayMap[date].price : null; });
  var pricedValues = prices.filter(function(price) { return price != null; });
  var highestPrice = Math.max.apply(null, pricedValues);
  var axisDecimals = highestPrice < 1 ? 2 : highestPrice < 100 ? 1 : 0;
  var listingCounts = calendarDates.map(function(date) {
    if (!dayMap[date]) return null;
    var count = parseInt(dayMap[date].listingCount, 10);
    return dayMap[date].listingCount != null && !isNaN(count) && count >= 0 ? count : null;
  });
  var listingSnapshotCount = listingCounts.filter(function(v) { return v != null; }).length;
  var hasListingCount = listingSnapshotCount > 0;
  var rangeStatus = document.getElementById('trendRangeStatus');
  if (rangeStatus) rangeStatus.textContent = '· ' + days + '日窗口 / 当前 ' + selectedDates.length + ' 个交易日';
  var listingStatus = document.getElementById('listingStatus');
  if (listingStatus) {
    listingStatus.textContent = hasListingCount
      ? '在售数量：蓝线（右轴），' + listingSnapshotCount + ' 个 SteamDT 真实快照'
      : '在售数量：暂无历史快照，后续采集后逐步显示。';
  }

  // Gradient fill
  var gradient = ctx.createLinearGradient(0, 0, 0, 340);
  gradient.addColorStop(0, 'rgba(240, 122, 19, 0.18)');
  gradient.addColorStop(0.55, 'rgba(240, 122, 19, 0.05)');
  gradient.addColorStop(1, 'rgba(240, 122, 19, 0)');

  chartInstance = new Chart(ctx, {
    type: 'line',
    data: {
      labels: labels,
      datasets: buildPriceSegments(calendarDates, dayMap, gradient).concat(
        hasListingCount ? buildListingSegments(calendarDates, listingCounts) : []
      )
    },
    options: {
      responsive: true,
      maintainAspectRatio: true,
      aspectRatio: 2.5,
      interaction: { intersect: false, mode: 'index' },
      plugins: {
        legend: {
          display: true,
          align: 'start',
          labels: {
            color: '#aeb3c4', usePointStyle: true, boxWidth: 8, boxHeight: 8,
            filter: function(item) { return Boolean(item.text); }
          }
        },
        tooltip: {
          backgroundColor: '#11131c',
          titleColor: '#dde0ea',
          bodyColor: '#00e5ff',
          borderColor: '#2a2d40',
          borderWidth: 1,
          padding: 12,
          titleFont: { family: "'Rajdhani', sans-serif", size: 13, weight: '600' },
          bodyFont: { family: "'Rajdhani', sans-serif", size: 15, weight: '700' },
          callbacks: {
            label: function(ctx) {
              var value = Number(ctx.parsed.y || 0);
              return ctx.dataset.yAxisID === 'listingCount'
                ? '在售数量  ' + Math.round(value).toLocaleString()
                : '在售价  ¥' + value.toFixed(2);
            }
          }
        }
      },
      scales: {
        x: {
          ticks: { color: '#5a5d6e', maxTicksLimit: 10, font: { family: "'Rajdhani', sans-serif", size: 11, weight: '500' } },
          grid: { color: 'rgba(30,33,48,0.5)' }
        },
        y: {
          ticks: {
            color: '#5a5d6e',
            callback: function(v) { return '¥' + Number(v).toFixed(axisDecimals); },
            font: { family: "'Rajdhani', sans-serif", size: 11, weight: '500' }
          },
          grid: { color: 'rgba(30,33,48,0.5)' }
        },
        listingCount: {
          display: hasListingCount,
          position: 'right',
          beginAtZero: true,
          ticks: {
            color: '#5aa2ff',
            precision: 0,
            callback: function(v) { return Number(v).toLocaleString(); }
          },
          grid: { drawOnChartArea: false }
        }
      }
    }
  });
}

function buildPriceSegments(calendarDates, dayMap, gradient) {
  var segments = [];
  var current = [];
  var previousIndex = null;
  for (var index = 0; index < calendarDates.length; index++) {
    if (!dayMap[calendarDates[index]]) continue;
    if (previousIndex != null && index - previousIndex > 2) {
      segments.push(current); current = [];
    }
    current.push(index);
    previousIndex = index;
  }
  if (current.length) segments.push(current);
  return segments.map(function(indices, segmentIndex) {
    var data = calendarDates.map(function() { return null; });
    indices.forEach(function(index) { data[index] = dayMap[calendarDates[index]].price; });
    return {
      label: segmentIndex === 0 ? '在售价' : '', data: data, yAxisID: 'y', borderColor: '#f07a13', backgroundColor: gradient,
      fill: segmentIndex === 0, tension: 0.35, pointRadius: 0, pointHoverRadius: 5,
      pointHoverBackgroundColor: '#f07a13', pointHoverBorderColor: '#0a0b10',
      pointHoverBorderWidth: 2, borderWidth: 2, spanGaps: true
    };
  });
}

function buildListingSegments(calendarDates, listingCounts) {
  var segments = [];
  var current = [];
  var previousIndex = null;
  for (var index = 0; index < calendarDates.length; index++) {
    if (listingCounts[index] == null) continue;
    if (previousIndex != null && index - previousIndex > 1) {
      segments.push(current); current = [];
    }
    current.push(index);
    previousIndex = index;
  }
  if (current.length) segments.push(current);
  return segments.map(function(indices, segmentIndex) {
    var data = calendarDates.map(function() { return null; });
    indices.forEach(function(index) { data[index] = listingCounts[index]; });
    return {
      type: 'line', label: segmentIndex === 0 ? '在售数量' : '', data: data,
      yAxisID: 'listingCount', borderColor: '#5aa2ff', backgroundColor: 'rgba(90, 162, 255, 0.12)',
      tension: 0.28, pointRadius: indices.length === 1 ? 3 : 0, pointHoverRadius: 5,
      pointHoverBackgroundColor: '#5aa2ff', pointHoverBorderColor: '#0a0b10',
      pointHoverBorderWidth: 2, borderWidth: 2, spanGaps: false
    };
  });
}

/* ── AI Report (streaming SSE — 直连 DeepSeek API) ── */
function fetchAiReport(analysisData) {
  var apiKey = getApiKey();
  var reportBox = document.getElementById('aiReport');
  var reportBody = document.getElementById('aiReportBody');
  if (!reportBox || !reportBody) return;

  // 没有 Key 时显示提示
  if (!apiKey) {
    reportBox.style.display = 'block';
    reportBody.innerHTML = '<div class="ai-report-notice">请先配置 <span class="ai-notice-link" onclick="toggleApiKey()">API Key</span> 以启用 AI 分析报告</div>';
    return;
  }

  reportBox.style.display = 'block';
  reportBody.innerHTML = '<div class="ai-report-loading"><span class="ai-dot"></span><span class="ai-dot"></span><span class="ai-dot"></span></div>';

  var prompt = buildReportPrompt(analysisData);

  fetch('https://api.deepseek.com/chat/completions', {
    method: 'POST',
    headers: {
      'Authorization': 'Bearer ' + apiKey,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      model: 'deepseek-chat',
      messages: [
        {role: 'system', content: '你是一位专业的CS2饰品市场分析师，擅长解读价格数据并给出投资建议。使用中文回复，不要使用markdown格式，用纯文本段落表述。始终基于数据说话，不凭空猜测。'},
        {role: 'user', content: prompt}
      ],
      stream: true,
      max_tokens: 1200,
      temperature: 0.5
    })
  })
    .then(function(response) {
      if (!response.ok) {
        reportBody.innerHTML = '<div class="ai-report-error">AI 服务异常 (HTTP ' + response.status + ')</div>';
        return;
      }
      var reader = response.body.getReader();
      var decoder = new TextDecoder();
      var buffer = '';
      var firstChunk = true;

      function read() {
        reader.read().then(function(result) {
          if (result.done) { return; }
          buffer += decoder.decode(result.value, { stream: true });
          var lines = buffer.split('\n');
          buffer = lines.pop() || '';

          for (var i = 0; i < lines.length; i++) {
            var line = lines[i].trim();
            if (!line || !line.startsWith('data: ')) continue;
            var data = line.slice(6);
            if (data === '[DONE]') { return; }
            try {
              var j = JSON.parse(data);
              var delta = j.choices && j.choices[0] && j.choices[0].delta;
              if (delta && delta.content) {
                if (firstChunk) {
                  reportBody.innerHTML = '<div class="ai-text"></div>';
                  firstChunk = false;
                }
                var textEl = reportBody.querySelector('.ai-text');
                if (textEl) textEl.textContent += delta.content;
              }
            } catch(e) {}
          }
          read();
        }).catch(function() {});
      }
      read();
    })
    .catch(function() {
      reportBody.innerHTML = '<div class="ai-report-error">AI 服务暂不可用，请检查网络或 API Key</div>';
    });
}

function buildReportPrompt(d) {
  var name = d.name || '未知';
  var current = d.current_price || 0;
  var steam = d.steam_price || 0;
  var lowest = d.lowest_price || 0;
  var discount = (d.discount_rate || 0) * 100;
  var discountLevel = d.discount_level || '';
  var change7 = (d.change_7d || 0) * 100;
  var change30 = (d.change_30d || 0) * 100;
  var vol = d.volatility || 0;
  var sell = d.sell_count || 0;
  var buy = d.buy_count || 0;
  var ratio = d.supply_demand_ratio || 0;
  var liq = d.liquidity_score || 0;
  var risk = d.risk_level || '';
  var sug = d.suggestion || '';
  var pattern = d.trend_pattern || '';

  // 跨平台价差
  var spreadStr = '';
  var spread = d.multi_platform_spread || {};
  if (spread.spread_pct > 0) {
    spreadStr = '最低平台: ' + spread.lowest_platform + ' ¥' + fmt(spread.lowest_price) +
      ' / 最高平台: ' + spread.highest_platform + ' ¥' + fmt(spread.highest_price) +
      ' / 价差: ' + spread.spread_pct + '%\n';
  }

  // 价格分层
  var tiersStr = '';
  var tiers = d.price_tiers || [];
  if (tiers.length > 0) {
    tiersStr = '在售价格分层（最低5档）:\n';
    for (var i = 0; i < tiers.length; i++) {
      var t = tiers[i];
      tiersStr += '  第' + t.rank + '档: ¥' + fmt(t.price) + ' (' + t.count + '件)\n';
    }
  }

  // 多平台
  var platLines = '';
  var pp = d.platform_prices || [];
  if (pp.length > 0) {
    platLines = '多平台比价:\n';
    for (var j = 0; j < pp.length; j++) {
      var p = pp[j];
      platLines += '  ' + p.platform + ': 在售¥' + fmt(p.sell_price || 0) + ' (' + (p.sell_count || 0) + '件)';
      if (p.bidding_price > 0) platLines += ' / 求购¥' + fmt(p.bidding_price);
      platLines += '\n';
    }
  }

  return '【市场快照】\n' +
    '饰品名称: ' + name + '\n' +
    '当前价格: ¥' + fmt(current) + ' / Steam参考价: ¥' + fmt(steam) + ' / 折扣率: ' + discount.toFixed(1) + '% (' + discountLevel + ')\n' +
    '最低在售价: ¥' + fmt(lowest) + '\n' +
    '7日涨跌: ' + (change7 >= 0 ? '+' : '') + change7.toFixed(2) + '% / 30日涨跌: ' + (change30 >= 0 ? '+' : '') + change30.toFixed(2) + '%\n' +
    '波动率: ' + vol.toFixed(2) + ' / 趋势形态: ' + pattern + '\n' +
    '在售: ' + sell + '件 / 求购: ' + buy + '件 / 供需比: ' + ratio.toFixed(2) + ' / 流动性: ' + liq + '/100\n' +
    '风险等级: ' + risk + ' / 算法建议: ' + sug + '\n' +
    spreadStr +
    tiersStr +
    platLines +
    '\n---\n' +
    '请基于以上市场快照，撰写一份专业CS2饰品行情分析报告，包含以下六个部分（300-500字，纯文本段落，数据引用准确）：\n\n' +
    '1. 价格定位 — 当前价与Steam参考价的关系，折扣率含义，是高估/合理/低估\n' +
    '2. 趋势判断 — 7日与30日涨跌解读，结合趋势形态给出中期预判\n' +
    '3. 供需格局 — 买卖力量对比（供需比），流动性是否健康\n' +
    '4. 跨平台套利 — 不同平台价差是否存在套利空间，最低价平台是哪个\n' +
    '5. 风险预警 — 主要风险因素（流动性差/波动率高/供给过剩/价格虚高）\n' +
    '6. 操作建议 — 给出具体建议并说明理由（入场时机/适合价位/持仓周期/止损参考）\n\n' +
    '不要简单复述数据，要给出分析判断和可操作的结论。';
}

/* ── Auth ── */
var currentUser = null;

// Init auth on load
initAuth();

function initAuth() {
  fetch('/api/auth/me')
    .then(function(r) { return r.json(); })
    .then(function(j) {
      if (j.success && j.data) {
        currentUser = j.data;
        updateNavbar();
      }
    });
}

function updateNavbar() {
  var navRight = document.getElementById('navRight');
  if (currentUser) {
    navRight.innerHTML =
      '<button class="nav-btn" onclick="showHistory()" style="font-size:12px">&#x1F4DD; 历史</button>' +
      '<button class="nav-btn" onclick="toggleFavPanel()" style="font-size:12px">&#x2B50; 收藏</button>' +
      '<span class="nav-user">&#x1F464; ' + escapeHtml(currentUser.username) + '</span>' +
      '<button class="nav-btn" onclick="doLogout()">退出</button>';
  } else {
    navRight.innerHTML =
      '<button class="nav-btn" onclick="showLoginModal()">登录</button>' +
      '<button class="nav-btn primary" onclick="showRegisterModal()">注册</button>';
  }
}

/* ── Modal ── */
var modalMode = 'login';

function showLoginModal() { modalMode = 'login'; openModal(); }
function showRegisterModal() { modalMode = 'register'; openModal(); }

function openModal() {
  var m = document.getElementById('loginModal');
  var usernameInput = document.getElementById('modalUsername');
  var passwordInput = document.getElementById('modalPassword');
  document.getElementById('modalTitle').textContent = modalMode === 'login' ? '登录' : '注册';
  document.getElementById('modalSubmitBtn').textContent = modalMode === 'login' ? '登录' : '注册';
  document.getElementById('modalSwitchText').textContent = modalMode === 'login' ? '没有账号？' : '已有账号？';
  document.getElementById('modalSwitchLink').textContent = modalMode === 'login' ? '去注册' : '去登录';
  document.getElementById('modalError').textContent = '';
  usernameInput.autocomplete = 'username';
  passwordInput.autocomplete = modalMode === 'login' ? 'current-password' : 'new-password';
  usernameInput.disabled = false;
  passwordInput.disabled = false;
  usernameInput.value = '';
  passwordInput.value = '';
  m.style.display = 'flex';
}

function closeModal() {
  document.getElementById('loginModal').style.display = 'none';
  document.getElementById('modalUsername').disabled = true;
  document.getElementById('modalPassword').disabled = true;
}

function switchModalMode() {
  modalMode = modalMode === 'login' ? 'register' : 'login';
  openModal();
}

function doLogin() {
  var username = document.getElementById('modalUsername').value.trim();
  var password = document.getElementById('modalPassword').value.trim();
  var errEl = document.getElementById('modalError');
  if (!username || !password) { errEl.textContent = '请填写用户名和密码'; return; }

  var url = modalMode === 'login' ? '/api/auth/login' : '/api/auth/register';
  fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: username, password: password })
  })
    .then(function(r) { return r.json(); })
    .then(function(j) {
      if (!j.success) { errEl.textContent = j.error || '操作失败'; return; }
      currentUser = j.data;
      updateNavbar();
      closeModal();
    });
}

function doLogout() {
  fetch('/api/auth/logout', { method: 'POST' })
    .then(function() {
      currentUser = null;
      updateNavbar();
      // 隐藏 AI 报告
      var box = document.getElementById('aiReport');
      if (box) box.style.display = 'none';
    });
}

/* ── Favorites ── */
var currentFavTid = 0;
var currentFavName = '';
var currentFavPrice = 0;
var currentFavSteam = 0;

function checkFavorite(tid) {
  currentFavTid = tid;
  fetch('/api/favorites/check/' + tid)
    .then(function(r) { return r.json(); })
    .then(function(j) {
      var btn = document.getElementById('favBtn');
      if (btn) {
        if (j.data) {
          btn.classList.add('favorited');
          btn.innerHTML = '&#x2605; 已收藏';
        } else {
          btn.classList.remove('favorited');
          btn.innerHTML = '&#x2B50; 收藏';
        }
      }
    })
    .catch(function() {});
}

function toggleFavorite() {
  var btn = document.getElementById('favBtn');
  if (!btn) return;
  if (btn.classList.contains('favorited')) {
    fetch('/api/favorites/' + currentFavTid, { method: 'DELETE' })
      .then(function(r) { return r.json(); })
      .then(function() {
        btn.classList.remove('favorited');
        btn.innerHTML = '&#x2B50; 收藏';
      });
  } else {
    fetch('/api/favorites', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        template_id: currentFavTid,
        name: currentFavName,
        current_price: currentFavPrice,
        steam_price: currentFavSteam,
      })
    })
      .then(function(r) { return r.json(); })
      .then(function(j) {
        if (j.success) {
          btn.classList.add('favorited');
          btn.innerHTML = '&#x2605; 已收藏';
        }
      });
  }
}

// Save analyzed data for fav button
function setAnalysisMeta(d) {
  currentFavTid = d.template_id || 0;
  currentFavName = d.name || '';
  currentFavPrice = d.current_price || 0;
  currentFavSteam = d.steam_price || 0;
}

/* ── History ── */
function showHistory() {
  var panel = document.getElementById('historyPanel');
  var list = document.getElementById('historyList');
  if (panel.style.display === 'block') { panel.style.display = 'none'; return; }

  fetch('/api/history')
    .then(function(r) { return r.json(); })
    .then(function(j) {
      if (!j.success || !j.data.length) {
        list.innerHTML = '<div style="padding:20px;color:var(--muted);font-size:13px">暂无搜索记录</div>';
      } else {
        var html = '';
        for (var i = 0; i < j.data.length; i++) {
          var h = j.data[i];
          html += '<div class="history-item" data-history-keyword="' + escapeAttr(h.keyword) + '">' +
            '<div class="h-keyword">' + escapeHtml(h.keyword) + '</div>' +
            '<div class="h-time">' + (h.created_at || '') + '</div>' +
          '</div>';
        }
        list.innerHTML = html;
        list.querySelectorAll('[data-history-keyword]').forEach(function(item) {
          item.addEventListener('click', function() { replayHistory(this.dataset.historyKeyword); });
        });
      }
      panel.style.display = 'block';
    });
}

function closeHistory() { document.getElementById('historyPanel').style.display = 'none'; }

function replayHistory(kw) {
  closeHistory();
  keywordEl.value = kw;
  analyze();
}

/* ── Dashboard ── */
function toggleFavPanel() {
  var panel = document.getElementById('favPanel');
  var list = document.getElementById('favList');
  if (panel.style.display === 'block') { panel.style.display = 'none'; return; }

  fetch('/api/favorites')
    .then(function(r) { return r.json(); })
    .then(function(j) {
      if (!j.success || !j.data.length) {
        list.innerHTML = '<div style="padding:20px;color:var(--muted);font-size:13px">暂无收藏商品</div>';
      } else {
        var html = '';
        for (var i = 0; i < j.data.length; i++) {
          var f = j.data[i];
          html += '<div class="history-item fav-item" data-favorite-name="' + escapeAttr(f.name) + '">' +
            '<div class="h-keyword">&#x2B50; ' + escapeHtml(f.name) + '</div>' +
            '<div class="h-time">¥' + fmt(f.current_price) + ' | ' + (f.added_at || '') + '</div>' +
          '</div>';
        }
        list.innerHTML = html;
        list.querySelectorAll('[data-favorite-name]').forEach(function(item) {
          item.addEventListener('click', function() {
            closeFavPanel();
            document.getElementById('keyword').value = this.dataset.favoriteName;
            analyze();
          });
        });
      }
      panel.style.display = 'block';
    });
}

function closeFavPanel() {
  document.getElementById('favPanel').style.display = 'none';
}

/* ── Format helpers ── */
function fmt(n) {
  if (n == null || isNaN(n)) return '—';
  return Number(n).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fmtPct(n) {
  if (n == null || isNaN(n)) return '—';
  return (n >= 0 ? '+' : '') + (n * 100).toFixed(2) + '%';
}

function fmtRatio(n) {
  return n == null || !isFinite(n) ? '—' : n.toFixed(2);
}

function supplyDemandText(data) {
  var ratio = data.supply_demand_ratio;
  if (ratio == null || !isFinite(ratio)) return '暂无有效求购数据';
  var status = ratio <= 1 ? '需求偏强' : ratio <= 3 ? '供需均衡' : '供给偏高';
  return '供需比 ' + fmtRatio(ratio) + ' · ' + status;
}

function escapeHtml(s) {
  var d = document.createElement('div');
  d.textContent = s;
  return d.innerHTML;
}

function escapeAttr(s) {
  return String(s).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
