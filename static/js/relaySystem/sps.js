(function () {
  'use strict';

  function qs(sel, root) {
    return (root || document).querySelector(sel);
  }

  function qsa(sel, root) {
    return Array.from((root || document).querySelectorAll(sel));
  }

  function setText(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
  }

  function formatValue(value, suffix) {
    if (value === null || value === undefined || value === '') return '--';
    if (typeof value === 'boolean') return value ? 'Closed' : 'Open';
    const num = Number(value);
    if (Number.isFinite(num)) {
      return `${num.toFixed(2)}${suffix || ''}`;
    }
    return `${value}${suffix || ''}`;
  }

  const hourlyState = {};
  const hourlyCommitted = {};

  function getCookie(name) {
    const value = `; ${document.cookie}`;
    const parts = value.split(`; ${name}=`);
    if (parts.length === 2) return parts.pop().split(';').shift();
    return '';
  }

  function getRelayCode() {
    const fromAuto = qs('#autoauto[data-url]');
    if (fromAuto) {
      const match = fromAuto.dataset.url.match(/\/(?:sp|auto|api-data-today)\/([^/]+)/);
      if (match && match[1]) return match[1];
    }

    const relayCodeMeta = qs('[data-relay-code]');
    if (relayCodeMeta) return relayCodeMeta.dataset.relayCode;

    const pathMatch = window.location.pathname.match(/\/(?:detail|spsdetail|sp|sp-api|relay-edit)\/([^/]+)/);
    return pathMatch ? pathMatch[1] : '';
  }

  function getWsUrl(relayCode) {
    const proto = window.location.protocol === 'https:' ? 'wss://' : 'ws://';
    return `${proto}${window.location.host}/ws/data/${relayCode}/`;
  }

  function applyCommonFields(payload) {
    if (!payload) return;
    const timestamp = payload.timestamp || payload.created_at || payload.updated_at;
    const when = timestamp ? new Date(timestamp) : new Date();
    const readable = when.toLocaleString();

    setText('day', readable);
    setText('hourly', when.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }));
    setText('station', payload.code || payload.relay_code || payload.station || '--');

    setText('powerR', formatValue(payload.av_r || payload.power_r || payload.active_power, ''));
    setText('powerY', formatValue(payload.av_y || payload.power_y, ''));
    setText('powerB', formatValue(payload.av_b || payload.power_b, ''));
    setText('ampR', formatValue(payload.amp_r || payload.current_a, ''));
    setText('ampY', formatValue(payload.amp_y || payload.current_b, ''));
    setText('ampB', formatValue(payload.amp_b || payload.current_c, ''));
    setText('voltR', formatValue(payload.volt_r || payload.voltage_an, ''));
    setText('voltY', formatValue(payload.volt_y || payload.voltage_bn, ''));
    setText('voltB', formatValue(payload.volt_b || payload.voltage_cn, ''));
    setText('temp', formatValue(payload.temp || payload.temperature, ''));
    setText('relay-status-chip', payload.breaker_status ? 'Online' : 'Offline');
    setText('live-voltage-an', formatValue(payload.voltage_an, ' kV'));
    setText('live-current-a', formatValue(payload.current_a, ' A'));
    setText('live-active-power', formatValue(payload.active_power, ' MW'));
    setText('live-frequency', formatValue(payload.frequency_hz, ' Hz'));
    setText('live-breaker', payload.breaker_status ? 'Closed' : 'Open');
    setText('live-quality', formatValue(payload.comms_quality, '%'));
    setText('live-connection-state', timestamp ? `Live ${readable}` : 'Live');
    setText('live-stream-time', readable);
    setText('live-stream-label', 'Realtime current reading');
  }

  function updateHourlyLiveCurrent(payload) {
    if (!payload) return;
    const relayCode = payload.relay_code || payload.code;
    if (!relayCode) return;
    const phaseA = document.getElementById(`live-current-a-${relayCode}`);
    const phaseB = document.getElementById(`live-current-b-${relayCode}`);
    const phaseC = document.getElementById(`live-current-c-${relayCode}`);
    if (phaseA) phaseA.textContent = formatValue(payload.current_a ?? payload.amp_r ?? payload.amp_a, ' A');
    if (phaseB) phaseB.textContent = formatValue(payload.current_b ?? payload.amp_y ?? payload.amp_b, ' A');
    if (phaseC) phaseC.textContent = formatValue(payload.current_c ?? payload.amp_b ?? payload.amp_c, ' A');
  }

  function storeHourlyPayload(payload) {
    if (!payload) return;
    const relayCode = payload.relay_code || payload.code;
    if (!relayCode) return;
    hourlyState[relayCode] = payload;
  }

  function renderHourlyCurrent(relayCode, payload, sourceTime) {
    if (!relayCode || !payload) return;
    const hourKey = String(sourceTime.getHours()).padStart(2, '0');
    const cell = document.querySelector(`[data-hour-cell="${relayCode}-${hourKey}"]`);
    if (!cell) return;
    const primary = payload.active_power ?? payload.av_r ?? payload.power_r ?? '--';
    const voltage = payload.voltage_an ?? payload.volt_r ?? '--';
    const current = payload.current_a ?? payload.amp_a ?? payload.amp_r ?? '--';
    cell.innerHTML = `<div>${primary}</div><small>${voltage} / ${current} A</small>`;
    cell.classList.add('hour-cell-live');
    window.setTimeout(() => cell.classList.remove('hour-cell-live'), 1200);
    hourlyCommitted[relayCode] = hourKey;
  }

  function commitHourlyIfNeeded(relayCode, payload, now) {
    if (!relayCode || !payload) return;
    const timestamp = payload.timestamp || payload.created_at || payload.updated_at;
    const sourceTime = timestamp ? new Date(timestamp) : now;
    const hourKey = String(now.getHours()).padStart(2, '0');
    if (hourlyCommitted[relayCode] === hourKey) return;
    if (sourceTime.toDateString() !== now.toDateString()) return;
    renderHourlyCurrent(relayCode, payload, now);
  }

  function refreshHourlyTable(payload, sourceTime) {
    if (!payload) return;
    const relayCode = payload.relay_code || payload.code;
    if (!relayCode) return;

    const rowBadge = document.querySelector(`[data-row-status="${relayCode}"]`);
    if (rowBadge) rowBadge.textContent = sourceTime.toLocaleTimeString();
  }

  function connectRelaySocket(relayCode) {
    if (!relayCode) return null;
    const ws = new WebSocket(getWsUrl(relayCode));
    ws.addEventListener('message', function (event) {
      try {
        const payload = JSON.parse(event.data);
        storeHourlyPayload(payload);
        applyCommonFields(payload);
        updateHourlyLiveCurrent(payload);
      } catch (err) {
        console.error('Bad websocket payload', err);
      }
    });
    ws.addEventListener('open', function () {
      setText('live-connection-state', 'Connected');
      const banner = qs('.relay-live-banner');
      if (banner) {
        banner.classList.add('is-live');
        banner.classList.remove('is-fallback');
      }
      const fallback = document.getElementById('live-fallback-note');
      if (fallback) fallback.textContent = 'Websocket stream active';
    });
    ws.addEventListener('close', function () {
      setText('live-connection-state', 'Reconnecting...');
      const banner = qs('.relay-live-banner');
      if (banner) {
        banner.classList.remove('is-live');
        banner.classList.add('is-fallback');
      }
    });
    return ws;
  }

  async function refreshRelayLatest(relayCode) {
    if (!relayCode) return;
    try {
      const response = await fetch(`/api/v1/relays/${relayCode}/latest/`, { credentials: 'same-origin' });
      if (!response.ok) return;
      const payload = await response.json();
      applyCommonFields(payload);
      refreshHourlyTable(payload);
    } catch (err) {
      console.debug('Latest refresh failed', err);
    }
  }

  async function sendCommand(relayCode, commandType, button) {
    const originalText = button.textContent;
    button.disabled = true;
    button.textContent = 'Sending...';
    try {
      const response = await fetch(`/api/v1/relays/${relayCode}/command/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCookie('csrftoken'),
        },
        credentials: 'same-origin',
        body: JSON.stringify({ command_type: commandType }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || 'Command failed');
      button.textContent = 'Sent';
      window.setTimeout(() => {
        button.textContent = originalText;
        button.disabled = false;
      }, 1200);
    } catch (error) {
      alert(error.message);
      button.textContent = originalText;
      button.disabled = false;
    }
  }

  function initCommandButtons() {
    if (!qsa('.relay-command-btn').length) return;
    qsa('.relay-command-btn').forEach((button) => {
      if (button.disabled) return;
      button.addEventListener('click', () => {
        sendCommand(button.dataset.relayCode, button.dataset.command, button);
      });
    });
  }

  function initHourlyPage() {
    const rows = qsa('[data-row-code]');
    if (!rows.length) return;

    function updateClock() {
      const now = new Date();
      const liveDate = document.getElementById('live-date');
      const liveTime = document.getElementById('live-time');
      if (liveDate) liveDate.textContent = now.toLocaleDateString(undefined, { weekday: 'short', year: 'numeric', month: 'short', day: 'numeric' });
      if (liveTime) liveTime.textContent = now.toLocaleTimeString();

      if (now.getHours() === 0 && now.getMinutes() === 0 && now.getSeconds() < 5) {
        window.location.reload();
      }

      rows.forEach((row) => {
        const relayCode = row.dataset.rowCode;
        const payload = hourlyState[relayCode];
        if (!payload) return;
        commitHourlyIfNeeded(relayCode, payload, now);
      });
    }

    updateClock();
    window.setInterval(updateClock, 1000);

    const relayCodes = rows.map((row) => row.dataset.rowCode);
    relayCodes.forEach((relayCode) => {
      connectRelaySocket(relayCode);
    });
  }

  function initLiveRelayPage() {
    const relayCode = getRelayCode();
    if (!relayCode) return;
    connectRelaySocket(relayCode);
  }

  document.addEventListener('DOMContentLoaded', function () {
    initCommandButtons();
    initLiveRelayPage();
    initHourlyPage();
  });
}());
