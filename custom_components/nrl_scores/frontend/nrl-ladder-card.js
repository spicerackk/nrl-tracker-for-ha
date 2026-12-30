(() => {
const esc = (x) => String(x ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

class NRLLadderCard extends HTMLElement {
  set hass(hass) {
    if (!this.content) {
      this.innerHTML = `
        <ha-card>
          <div class="card-content" style="padding: 16px;">
            <div id="ladder-container"></div>
          </div>
        </ha-card>
      `;
      this.content = this.querySelector('#ladder-container');
    }
    
    if (!this.config) return;
    const stateObj = hass.states[this.config.entity];
    if (this.drawn && this.drawn === stateObj) return; // nothing new for this team
    this.drawn = stateObj;
    if (!stateObj) {
      this.content.innerHTML = `<div>${this.config.entity ? `Entity not found: ${esc(this.config.entity)}` : "Choose any NRL Tracker sensor."}</div>`;
      return;
    }
    
    const attrs = stateObj.attributes;
    if (!attrs.ladder || attrs.ladder.length === 0) {
      this.content.innerHTML = `<div style="text-align: center; color: var(--secondary-text-color);">No ladder data available.</div>`;
      return;
    }
    
    let html = `
      <style>
        .ladder-table { width: 100%; border-collapse: collapse; text-align: center; font-size: 14px; }
        .ladder-table th { padding: 8px 4px; font-weight: bold; border-bottom: 1px solid var(--divider-color); color: var(--secondary-text-color); }
        .ladder-table td { padding: 8px 4px; border-bottom: 1px solid var(--divider-color); }
        .ladder-table .own { background: rgba(128, 128, 128, 0.18); }
        .ladder-team { display: flex; align-items: center; text-align: left; gap: 8px; font-weight: bold; }
        .ladder-logo { width: 24px; height: 24px; object-fit: contain; }
      </style>
      <table class="ladder-table">
        <thead>
          <tr>
            <th style="text-align: left;">Pos</th>
            <th style="text-align: left;">Team</th>
            <th>P</th>
            <th>W</th>
            <th>D</th>
            <th>L</th>
            <th>Diff</th>
            <th>Pts</th>
          </tr>
        </thead>
        <tbody>
    `;
    
    attrs.ladder.forEach(team => {
      html += `
        <tr${team.team === attrs.team_name ? ' class="own"' : ''}>
          <td style="text-align: left;">${esc(team.position)}</td>
          <td>
            <div class="ladder-team">
              <img src="${esc(team.logo)}" class="ladder-logo" onerror="this.style.display='none'">
              ${esc(team.team)}
            </div>
          </td>
          <td>${esc(team.played)}</td>
          <td>${esc(team.wins)}</td>
          <td>${esc(team.drawn)}</td>
          <td>${esc(team.lost)}</td>
          <td>${esc(team.diff)}</td>
          <td style="font-weight: bold;">${esc(team.points)}</td>
        </tr>
      `;
    });
    
    html += `</tbody></table>`;
    this.content.innerHTML = html;
  }

  setConfig(config) {
    this.config = config;
    this.drawn = null;
  }

  getCardSize() {
    return 10;
  }

  static getConfigForm() {
    return {
      schema: [{ name: 'entity', required: true, selector: { entity: { filter: { integration: 'nrl_scores', domain: 'sensor' } } } }],
      computeLabel: () => 'Any NRL Tracker sensor in that competition',
    };
  }

  static getStubConfig(hass) {
    return { entity: Object.keys(hass?.states || {}).find((id) => id.startsWith('sensor.nrl_')) || '' };
  }
}

if (!customElements.get('nrl-ladder-card')) {
  customElements.define('nrl-ladder-card', NRLLadderCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: 'nrl-ladder-card',
    name: 'NRL Ladder Card',
    description: "The ladder for your team's competition.",
    preview: true,
    documentationURL: 'https://github.com/spicerackk/nrl-tracker-for-ha',
  });
}
})();
