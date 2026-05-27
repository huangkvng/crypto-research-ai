import './style.css'

const app = document.querySelector('#app')

async function loadLatestReport() {
  app.innerHTML = '<div class="loading">Analyzing market data...</div>'

  try {
    // In a real app, this would be a dynamic endpoint
    // For now we try to load the latest report from the public/data folder
    const response = await fetch('/latest_report.json')
    if (!response.ok) throw new Error('Report not found')
    const data = await response.json()
    renderDashboard(data)
  } catch (err) {
    app.innerHTML = `
      <div class="glass card animate-fade-in" style="margin-top: 4rem; text-align: center;">
        <h2 style="color: #f43f5e">Report Unavailable</h2>
        <p>Could not load the latest intelligence report. Please run the generation script first.</p>
        <button onclick="location.reload()" class="glass" style="margin-top: 1rem; padding: 0.5rem 1.5rem; color: white; cursor: pointer;">Retry</button>
      </div>
    `
  }
}

function renderDashboard(report) {
  const { market_context, main_thesis, scenarios, risks, actions, date } = report

  app.innerHTML = `
    <header class="animate-fade-in">
      <div style="display: flex; justify-content: space-between; align-items: flex-end;">
        <h1>Market Intelligence</h1>
        <div style="color: var(--text-dim); margin-bottom: 2.5rem; font-weight: 600;">${date}</div>
      </div>
    </header>

    <!-- Market Highlights -->
    <div class="dashboard-grid animate-fade-in" style="animation-delay: 0.1s">
      <div class="glass card">
        <div class="card-title">Bitcoin</div>
        <div class="card-value">${report.metrics.btc.price}</div>
        <div class="card-delta ${report.metrics.btc.change_24h.startsWith('+') ? 'delta-plus' : 'delta-minus'}">
          ${report.metrics.btc.change_24h} (24h)
        </div>
      </div>
      <div class="glass card">
        <div class="card-title">Ethereum</div>
        <div class="card-value">${report.metrics.eth.price}</div>
        <div class="card-delta ${report.metrics.eth.change_24h.startsWith('+') ? 'delta-plus' : 'delta-minus'}">
          ${report.metrics.eth.change_24h} (24h)
        </div>
      </div>
      <div class="glass card">
        <div class="card-title">BTC Dominance</div>
        <div class="card-value">${report.metrics.dominance}</div>
        <div class="card-delta">${report.metrics.dominance_change}</div>
      </div>
      <div class="glass card">
        <div class="card-title">DeFi TVL</div>
        <div class="card-value">${report.metrics.tvl}</div>
        <div class="card-delta">${report.metrics.tvl_change}</div>
      </div>
    </div>

    <!-- Main Thesis -->
    <section class="report-section glass animate-fade-in" style="margin-top: 2rem; animation-delay: 0.2s">
      <div class="card-title">Executive Thesis</div>
      <div class="thesis-text">${main_thesis}</div>
    </section>

    <!-- Scenarios -->
    <section class="report-section animate-fade-in" style="animation-delay: 0.3s">
      <h2>Forecast Scenarios</h2>
      <div class="scenario-grid">
        ${scenarios.map(s => `
          <div class="glass scenario-card">
            <div class="tag tag-${s.type.toLowerCase()}">${s.type}</div>
            <div style="font-weight: 600; margin-bottom: 0.5rem; color: white;">${s.scenario}</div>
            <p style="font-size: 0.9rem; color: var(--text-dim); margin-bottom: 1rem;">${s.because}</p>
            <div style="font-size: 0.85rem; padding-top: 1rem; border-top: 1px solid var(--border-card);">
              <strong>Trigger:</strong> ${s.trigger}<br>
              <strong>Confirm:</strong> ${s.confirm}
            </div>
          </div>
        `).join('')}
      </div>
    </section>

    <div class="list-container animate-fade-in" style="animation-delay: 0.4s">
       <!-- Risks -->
      <section class="report-section glass">
        <div class="card-title" style="color: #f43f5e">Key Risks</div>
        <div style="margin-top: 1rem;">
          ${risks.map(r => `<div class="list-item">${r}</div>`).join('')}
        </div>
      </section>

      <!-- Actions -->
      <section class="report-section glass">
        <div class="card-title" style="color: var(--accent)">Strategic Actions</div>
        <div style="margin-top: 1rem;">
          ${actions.map(a => `<div class="list-item">${a}</div>`).join('')}
        </div>
      </section>
    </div>
  `
}

loadLatestReport()
