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

keywordEl.addEventListener('input', function() {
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

  fetch('/api/suggest?keyword=' + encodeURIComponent(val))
    .then(function(r) { return r.json(); })
    .then(function(json) {
      if (!json.success || !json.data || !json.data.length) {
        closeSuggest();
        return;
      }
      currentSuggestData = json.data;
      renderSuggest(json.data);
    })
    .catch(function() { closeSuggest(); });
}

function renderSuggest(items) {
  suggestActiveIndex = -1;
  var html = '';
  for (var i = 0; i < items.length; i++) {
    var item = items[i];
    var priceStr = item.price > 0 ? '¥' + fmt(item.price) : '';
    html += '<li data-index="' + i + '" data-name="' + escapeAttr(item.name) + '">' +
      '<span class="suggest-item-name">' + highlightMatch(item.name, keywordEl.value.trim()) + '</span>' +
      '<span class="suggest-item-price">' + priceStr + '</span>' +
      '<span class="suggest-item-meta">' + item.on_sale_count + '在售</span>' +
    '</li>';
  }
  dropdownEl.innerHTML = html;
  dropdownEl.classList.add('show');

  // Click handler — use mousedown to fire before blur
  var lis = dropdownEl.querySelectorAll('li');
  for (var i = 0; i < lis.length; i++) {
    lis[i].addEventListener('mousedown', function(e) {
      e.preventDefault(); // 阻止 input 失焦
      var name = this.getAttribute('data-name');
      selectItem(name);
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

function selectItem(name) {
  keywordEl.value = name;
  // 不关闭下拉面板，保持搜索结果可见
  analyze();
}

function closeSuggest() {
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
      var name = lis[suggestActiveIndex].getAttribute('data-name');
      selectItem(name);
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

/* ── API Key management ── */
function getApiKey() {
  var uid = currentUser ? currentUser.id : 'anonymous';
  return localStorage.getItem('deepseek_api_key_' + uid) || '';
}

function saveApiKey() {
  var input = document.getElementById('apikeyInput');
  var key = (input.value || '').trim();
  if (!key || !key.startsWith('sk-')) {
    alert('API Key 格式不正确，应以 sk- 开头');
    return;
  }
  var uid = currentUser ? currentUser.id : 'anonymous';
  localStorage.setItem('deepseek_api_key_' + uid, key);
  input.value = '';
  document.getElementById('apikeyPanel').style.display = 'none';
  updateApiKeyToggle();
}

function removeApiKey() {
  var uid = currentUser ? currentUser.id : 'anonymous';
  localStorage.removeItem('deepseek_api_key_' + uid);
  updateApiKeyToggle();
}

function toggleApiKey() {
  var panel = document.getElementById('apikeyPanel');
  var isVisible = panel.style.display !== 'none';
  panel.style.display = isVisible ? 'none' : 'flex';
  if (!isVisible) {
    var input = document.getElementById('apikeyInput');
    var saved = getApiKey();
    input.placeholder = saved ? '已保存: ' + saved.slice(0, 8) + '...' : 'sk-xxxxxxxx';
    input.value = '';
    input.focus();
  }
}

function updateApiKeyToggle() {
  var toggle = document.getElementById('apikeyToggle');
  var key = getApiKey();
  toggle.innerHTML = key ? '&#x2699; API Key &#x2705;' : '&#x2699; API Key';
  // 如果已打开 API Key 面板，刷新 placeholder
  var input = document.getElementById('apikeyInput');
  if (input && document.getElementById('apikeyPanel').style.display !== 'none') {
    var saved = getApiKey();
    input.placeholder = saved ? '已保存: ' + saved.slice(0, 8) + '...' : 'sk-xxxxxxxx';
  }
}

// 初始化
updateApiKeyToggle();

/* ── Chart instance ── */
var chartInstance = null;

function destroyChart() {
  if (chartInstance) { chartInstance.destroy(); chartInstance = null; }
}

/* ── API call ── */
function analyze() {
  var kw = keywordEl.value.trim();
  if (!kw) return;

  destroyChart();
  resultEl.innerHTML = '<div class="loading"><div class="spinner"></div>正在获取数据...</div>';
  btnEl.disabled = true;

  fetch('/api/analyze?keyword=' + encodeURIComponent(kw))
    .then(function(r) { return r.json(); })
    .then(function(json) {
      btnEl.disabled = false;
      if (!json.success) {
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
  var riskClass = d.risk_level === '低' ? 'risk-low' : d.risk_level === '中' ? 'risk-medium' : 'risk-high';
  var sugMap = { '适合入手':'sug-buy', '观望':'sug-watch', '不建议买入':'sug-avoid', '建议出售':'sug-sell' };
  var sugClass = sugMap[d.suggestion] || 'sug-watch';
  var discColor = d.discount_rate >= 0 ? 'green' : 'red';

  var html = '';

  // Cards
  html += '<div class="cards">';
  html += card('当前价格', '&yen;' + fmt(d.current_price), 'Steam: &yen;' + fmt(d.steam_price));
  html += card('折扣率', fmtPct(d.discount_rate), '最低在售 &yen;' + fmt(d.lowest_price), discColor);
  html += card('在售 / 求购', d.sell_count + ' / ' + d.buy_count, '供需比 ' + fmtRatio(d.supply_demand_ratio));
  html += card('7日涨跌', fmtPct(d.change_7d), '30日: ' + fmtPct(d.change_30d), d.change_7d >= 0 ? 'green' : 'red');
  html += card('风险等级', '<span class="risk-badge ' + riskClass + '">' + d.risk_level + '</span>', '波动率 ' + fmt(d.volatility));
  html += card('操作建议', '<span class="suggestion-badge ' + sugClass + '">' + d.suggestion + '</span>', '流动性 ' + d.liquidity_score + '/100');
  html += '</div>';

  // Trend chart
  if (d.trend_data && d.trend_data.length > 0) {
    html += '<div class="chart-box"><h3>&#x1F4C8; 30日价格走势</h3><canvas id="trendChart"></canvas></div>';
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

  // Summary
  var sumColor = d.risk_level === '低' ? 'green' : d.risk_level === '中' ? 'yellow' : 'red';
  html += '<div class="summary ' + sumColor + '">' + escapeHtml(d.summary) + '</div>';

  // Favorite button (only if logged in)
  if (currentUser) {
    html += '<div style="text-align:center;margin-top:12px">' +
      '<button class="fav-btn" id="favBtn" onclick="toggleFavorite()">&#x2B50; 收藏</button>' +
    '</div>';
  }

  resultEl.innerHTML = html;

  if (d.trend_data && d.trend_data.length > 0) {
    setTimeout(function() { drawChart(d.trend_data); }, 100);
  }

  // Check fav status
  if (currentUser) {
    setTimeout(function() { checkFavorite(d.template_id); }, 50);
  }

  // 请求 AI 分析报告 — 只在启用时调用
  if (aiEnabled) {
    setTimeout(function() { fetchAiReport(d); }, 300);
  } else {
    var box = document.getElementById('aiReport');
    if (box) box.style.display = 'none';
  }
}

function card(title, value, sub, colorClass) {
  var cls = colorClass ? ' ' + colorClass : '';
  return '<div class="card"><div class="card-title">' + title + '</div><div class="card-value' + cls + '">' + value + '</div>' + (sub ? '<div class="card-sub">' + sub + '</div>' : '') + '</div>';
}

/* ── Chart ── */
function drawChart(trendData) {
  var canvas = document.getElementById('trendChart');
  if (!canvas) return;
  var ctx = canvas.getContext('2d');

  // Aggregate by day
  var dayMap = {};
  for (var i = 0; i < trendData.length; i++) {
    var td = trendData[i];
    var key = td.localDate || '';
    if (!dayMap[key]) dayMap[key] = { sum: 0, count: 0 };
    var p = td.price_value || parseFloat(td.price) || 0;
    if (p > 0) { dayMap[key].sum += p; dayMap[key].count += 1; }
  }
  var days = Object.keys(dayMap).sort();
  var labels = days.map(function(d) { return d.slice(5); });
  var prices = days.map(function(d) { return dayMap[d].sum / dayMap[d].count; });

  // Gradient fill
  var gradient = ctx.createLinearGradient(0, 0, 0, 340);
  gradient.addColorStop(0, 'rgba(0, 229, 255, 0.2)');
  gradient.addColorStop(0.5, 'rgba(124, 77, 255, 0.06)');
  gradient.addColorStop(1, 'rgba(124, 77, 255, 0)');

  chartInstance = new Chart(ctx, {
    type: 'line',
    data: {
      labels: labels,
      datasets: [{
        label: '价格 (RMB)',
        data: prices,
        borderColor: '#00e5ff',
        backgroundColor: gradient,
        fill: true,
        tension: 0.35,
        pointRadius: 0,
        pointHoverRadius: 5,
        pointHoverBackgroundColor: '#00e5ff',
        pointHoverBorderColor: '#0a0b10',
        pointHoverBorderWidth: 2,
        borderWidth: 2
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: true,
      aspectRatio: 2.5,
      interaction: { intersect: false, mode: 'index' },
      plugins: {
        legend: { display: false },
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
            label: function(ctx) { return '¥' + (ctx.parsed.y || 0).toFixed(2); }
          }
        }
      },
      scales: {
        x: {
          ticks: { color: '#5a5d6e', maxTicksLimit: 10, font: { family: "'Rajdhani', sans-serif", size: 11, weight: '500' } },
          grid: { color: 'rgba(30,33,48,0.5)' }
        },
        y: {
          ticks: { color: '#5a5d6e', callback: function(v) { return '¥' + v; }, font: { family: "'Rajdhani', sans-serif", size: 11, weight: '500' } },
          grid: { color: 'rgba(30,33,48,0.5)' }
        }
      }
    }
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
var aiEnabled = localStorage.getItem('ai_enabled') !== '0'; // 默认开启

// Init auth on load
initAuth();

function initAuth() {
  fetch('/api/auth/me')
    .then(function(r) { return r.json(); })
    .then(function(j) {
      if (j.success && j.data) {
        currentUser = j.data;
        updateNavbar();
        updateApiKeyToggle();
      }
    });
}

function updateNavbar() {
  var navRight = document.getElementById('navRight');
  var apiToggle = document.getElementById('apikeyToggle');
  if (currentUser) {
    navRight.innerHTML =
      '<button class="nav-btn" onclick="showHistory()" style="font-size:12px">&#x1F4DD; 历史</button>' +
      '<button class="nav-btn" onclick="toggleFavPanel()" style="font-size:12px">&#x2B50; 收藏</button>' +
      '<span class="nav-user">&#x1F464; ' + escapeHtml(currentUser.username) + '</span>' +
      '<button class="nav-btn" onclick="doLogout()">退出</button>';
    if (apiToggle) apiToggle.style.display = 'block';
    updateApiKeyToggle();
  } else {
    navRight.innerHTML =
      '<button class="nav-btn" onclick="showLoginModal()">登录</button>' +
      '<button class="nav-btn primary" onclick="showRegisterModal()">注册</button>';
    if (apiToggle) apiToggle.style.display = 'none';
  }
}

/* ── Modal ── */
var modalMode = 'login';

function showLoginModal() { modalMode = 'login'; openModal(); }
function showRegisterModal() { modalMode = 'register'; openModal(); }

function openModal() {
  var m = document.getElementById('loginModal');
  document.getElementById('modalTitle').textContent = modalMode === 'login' ? '登录' : '注册';
  document.getElementById('modalSubmitBtn').textContent = modalMode === 'login' ? '登录' : '注册';
  document.getElementById('modalSwitchText').textContent = modalMode === 'login' ? '没有账号？' : '已有账号？';
  document.getElementById('modalSwitchLink').textContent = modalMode === 'login' ? '去注册' : '去登录';
  document.getElementById('modalError').textContent = '';
  document.getElementById('modalUsername').value = '';
  document.getElementById('modalPassword').value = '';
  m.style.display = 'flex';
}

function closeModal() { document.getElementById('loginModal').style.display = 'none'; }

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
      updateApiKeyToggle();
      closeModal();
    });
}

function doLogout() {
  fetch('/api/auth/logout', { method: 'POST' })
    .then(function() {
      currentUser = null;
      updateNavbar();
      // 退出时隐藏 API Key 区域，清空残留
      document.getElementById('apikeyToggle').style.display = 'none';
      document.getElementById('apikeyPanel').style.display = 'none';
      var inp = document.getElementById('apikeyInput');
      if (inp) { inp.value = ''; inp.placeholder = 'sk-xxxxxxxx'; }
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
  return !isFinite(n) ? '—' : n.toFixed(2);
}

function escapeHtml(s) {
  var d = document.createElement('div');
  d.textContent = s;
  return d.innerHTML;
}

function escapeAttr(s) {
  return String(s).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}
