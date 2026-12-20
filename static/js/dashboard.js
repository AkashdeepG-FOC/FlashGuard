/* Live Monitoring Dashboard polling, canvas charts, and controls */

(function () {
  let configSynced = false;

  function showToast(message, type = "info") {
    const container = document.getElementById("toastContainer");
    const el = document.createElement("div");
    el.className = `toast toast-${type}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => el.remove(), 3800);
  }

  function statusClass(status) {
    return `status-${status.replace(/\s+/g, "-")}`;
  }

  function prepareCanvas(canvas) {
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    const width = Math.max(300, Math.floor(rect.width));
    const height = Math.max(200, Math.floor(rect.height));
    if (canvas.width !== width * dpr || canvas.height !== height * dpr) {
      canvas.width = width * dpr;
      canvas.height = height * dpr;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, width, height };
  }

  function drawTrafficChart(history, threshold) {
    const canvas = document.getElementById("trafficChart");
    if (!canvas) return;
    const { ctx, width, height } = prepareCanvas(canvas);

    ctx.clearRect(0, 0, width, height);
    const pad = { top: 18, right: 16, bottom: 26, left: 42 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;

    const points = history && history.length ? history : [{ label: "--:--:--", rps: 0, window_count: 0, http_503: 0 }];
    const maxVal = Math.max(
      threshold * 1.2,
      10,
      ...points.map((p) => Math.max(p.window_count || 0, p.rps || 0, p.http_503 || 0))
    );

    // Grid lines
    ctx.strokeStyle = "rgba(148, 163, 184, 0.14)";
    ctx.lineWidth = 1;
    ctx.font = "11px Inter, system-ui, sans-serif";
    ctx.fillStyle = "#64748b";
    for (let i = 0; i <= 4; i++) {
      const y = pad.top + (plotH * i) / 4;
      const val = Math.round(maxVal * (1 - i / 4));
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(pad.left + plotW, y);
      ctx.stroke();
      ctx.fillText(String(val), 6, y + 4);
    }

    // Threshold dashed reference line
    const threshY = pad.top + plotH * (1 - Math.min(1, threshold / maxVal));
    ctx.save();
    ctx.setLineDash([5, 5]);
    ctx.strokeStyle = "rgba(245, 158, 11, 0.75)";
    ctx.beginPath();
    ctx.moveTo(pad.left, threshY);
    ctx.lineTo(pad.left + plotW, threshY);
    ctx.stroke();
    ctx.restore();
    ctx.fillStyle = "#fbbf24";
    ctx.fillText(`Threshold (${threshold})`, pad.left + 6, Math.max(pad.top + 10, threshY - 5));

    const stepX = points.length > 1 ? plotW / (points.length - 1) : plotW;

    // HTTP 503 bars
    const barW = Math.max(3, Math.min(10, stepX * 0.55));
    ctx.fillStyle = "rgba(239, 68, 68, 0.75)";
    points.forEach((p, idx) => {
      if (!p.http_503) return;
      const x = pad.left + idx * stepX - barW / 2;
      const h = (p.http_503 / maxVal) * plotH;
      ctx.fillRect(x, pad.top + plotH - h, barW, h);
    });

    // Window count line
    ctx.strokeStyle = "#60a5fa";
    ctx.lineWidth = 2;
    ctx.beginPath();
    points.forEach((p, idx) => {
      const x = pad.left + idx * stepX;
      const y = pad.top + plotH * (1 - (p.window_count || 0) / maxVal);
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    // RPS line
    ctx.strokeStyle = "#10b981";
    ctx.lineWidth = 2;
    ctx.beginPath();
    points.forEach((p, idx) => {
      const x = pad.left + idx * stepX;
      const y = pad.top + plotH * (1 - (p.rps || 0) / maxVal);
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    // X-axis labels
    ctx.fillStyle = "#64748b";
    if (points.length > 0) {
      ctx.fillText(points[0].label, pad.left, height - 6);
      const mid = points[Math.floor(points.length / 2)];
      ctx.fillText(mid.label, pad.left + plotW / 2 - 22, height - 6);
      ctx.fillText(points[points.length - 1].label, pad.left + plotW - 48, height - 6);
    }
  }

  function drawLatencyChart(history) {
    const canvas = document.getElementById("latencyChart");
    if (!canvas) return;
    const { ctx, width, height } = prepareCanvas(canvas);

    ctx.clearRect(0, 0, width, height);
    const pad = { top: 18, right: 16, bottom: 26, left: 46 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;

    const points = history && history.length ? history : [{ label: "--:--:--", avg_response_time_ms: 0 }];
    const maxVal = Math.max(10, ...points.map((p) => p.avg_response_time_ms || 0)) * 1.15;

    ctx.strokeStyle = "rgba(148, 163, 184, 0.14)";
    ctx.lineWidth = 1;
    ctx.font = "11px Inter, system-ui, sans-serif";
    ctx.fillStyle = "#64748b";
    for (let i = 0; i <= 4; i++) {
      const y = pad.top + (plotH * i) / 4;
      const val = (maxVal * (1 - i / 4)).toFixed(1);
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(pad.left + plotW, y);
      ctx.stroke();
      ctx.fillText(`${val}`, 6, y + 4);
    }

    const stepX = points.length > 1 ? plotW / (points.length - 1) : plotW;

    // Area fill
    ctx.beginPath();
    points.forEach((p, idx) => {
      const x = pad.left + idx * stepX;
      const y = pad.top + plotH * (1 - (p.avg_response_time_ms || 0) / maxVal);
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.lineTo(pad.left + (points.length - 1) * stepX, pad.top + plotH);
    ctx.lineTo(pad.left, pad.top + plotH);
    ctx.closePath();
    const grad = ctx.createLinearGradient(0, pad.top, 0, pad.top + plotH);
    grad.addColorStop(0, "rgba(167, 139, 250, 0.35)");
    grad.addColorStop(1, "rgba(167, 139, 250, 0.0)");
    ctx.fillStyle = grad;
    ctx.fill();

    // Line
    ctx.strokeStyle = "#a78bfa";
    ctx.lineWidth = 2;
    ctx.beginPath();
    points.forEach((p, idx) => {
      const x = pad.left + idx * stepX;
      const y = pad.top + plotH * (1 - (p.avg_response_time_ms || 0) / maxVal);
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    ctx.fillStyle = "#64748b";
    if (points.length > 0) {
      ctx.fillText(points[0].label, pad.left, height - 6);
      const mid = points[Math.floor(points.length / 2)];
      ctx.fillText(mid.label, pad.left + plotW / 2 - 22, height - 6);
      ctx.fillText(points[points.length - 1].label, pad.left + plotW - 48, height - 6);
    }
  }

  function renderRecentLogs(logs) {
    const tbody = document.getElementById("recentLogsBody");
    if (!logs || logs.length === 0) {
      tbody.innerHTML = `<tr><td colspan="10" style="color:var(--text-muted); text-align:center; padding:24px;">
        Waiting for incoming storefront or bot requests...
      </td></tr>`;
      return;
    }

    tbody.innerHTML = logs
      .slice(0, 25)
      .map((row) => {
        const tsShort = (row.timestamp || "").replace("T", " ").slice(0, 23);
        const codeClass =
          row.response_status >= 200 && row.response_status < 300
            ? "code-2xx"
            : row.response_status === 503
            ? "code-503"
            : "code-other";
        const labelClass = row.ground_truth_label === "bot" ? "label-bot" : "label-normal";
        return `<tr>
          <td>${tsShort}</td>
          <td><code>${row.client_id}</code></td>
          <td>${row.http_method}</td>
          <td><code>${row.endpoint}</code></td>
          <td><span class="code-badge ${codeClass}">${row.response_status}</span></td>
          <td>${Number(row.response_time_ms).toFixed(2)} ms</td>
          <td>${row.client_request_count}</td>
          <td>${row.window_request_count}</td>
          <td>${row.experiment_scenario}</td>
          <td><span class="code-badge ${labelClass}">${row.ground_truth_label}</span></td>
        </tr>`;
      })
      .join("");
  }

  async function refreshDashboard() {
    try {
      const res = await fetch("/api/monitoring/metrics?limit=25");
      if (!res.ok) return;
      const data = await res.json();

      const pill = document.getElementById("dashStatusPill");
      pill.className = `status-pill ${statusClass(data.server_status)}`;
      document.getElementById("dashStatusText").textContent = data.server_status;

      document.getElementById("kpiStatus").textContent = data.server_status;
      document.getElementById("kpiOverloadEvents").textContent =
        `Overload events: ${data.overload_events}`;
      document.getElementById("kpiTotalRequests").textContent = data.total_requests;
      document.getElementById("kpiStoredLogs").textContent =
        `Logged in SQLite: ${data.stored_log_count}`;
      document.getElementById("kpiRps").textContent = data.requests_per_second;
      document.getElementById("kpiSuccess").textContent = data.successful_requests;
      document.getElementById("kpiRejected").textContent = data.rejected_requests;
      document.getElementById("kpi503").textContent = data.http_503_responses;
      document.getElementById("kpiAvgLatency").textContent =
        `${Number(data.average_response_time_ms).toFixed(2)} ms`;
      document.getElementById("kpiWindowThreshold").textContent =
        `${data.window_request_count} / ${data.request_threshold}`;

      const pct = Math.min(
        100,
        Math.round((data.window_request_count / Math.max(1, data.request_threshold)) * 100)
      );
      document.getElementById("kpiWindowBar").style.width = `${pct}%`;

      document.getElementById("kpiRecovery").textContent =
        `${Number(data.remaining_recovery_seconds).toFixed(1)} s`;
      document.getElementById("kpiRecoveryConfig").textContent =
        `Window: ${data.time_window_seconds}s · Recovery: ${data.recovery_period_seconds}s`;

      document.getElementById("kpiCpu").textContent = `${data.cpu_usage_percent}%`;
      document.getElementById("kpiRam").textContent = `${data.ram_usage_percent}%`;
      document.getElementById("kpiRamDetail").textContent =
        `${data.ram_used_gb} / ${data.ram_total_gb} GB`;
      document.getElementById("kpiUptime").textContent = `${data.uptime_seconds} s`;

      if (!configSynced) {
        document.getElementById("cfgThreshold").value = data.request_threshold;
        document.getElementById("cfgWindow").value = data.time_window_seconds;
        document.getElementById("cfgRecovery").value = data.recovery_period_seconds;
        configSynced = true;
      }

      drawTrafficChart(data.history, data.request_threshold);
      drawLatencyChart(data.history);
      renderRecentLogs(data.recent_logs);
    } catch (_) {
      // Retry silently on next tick
    }
  }

  document.getElementById("manualResetBtn").addEventListener("click", async () => {
    const res = await fetch("/api/admin/reset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reset_counters: false, reset_stock: false }),
    });
    const data = await res.json();
    showToast(data.message || "Server manually reset to NORMAL.", "success");
    refreshDashboard();
  });

  document.getElementById("resetStockBtn").addEventListener("click", async () => {
    const res = await fetch("/api/admin/reset-stock", { method: "POST" });
    const data = await res.json();
    showToast(data.message || "Stock restored.", "success");
  });

  document.getElementById("exportCsvBtn").addEventListener("click", () => {
    window.location.href = "/api/experiments/export";
    showToast("Exporting experiment dataset to CSV...", "info");
  });

  document.getElementById("clearDataBtn").addEventListener("click", async () => {
    const res = await fetch("/api/experiments/clear", { method: "POST" });
    const data = await res.json();
    showToast(data.message || "Cleared experiment logs and counters.", "info");
    refreshDashboard();
  });

  document.getElementById("saveConfigBtn").addEventListener("click", async () => {
    const payload = {
      request_threshold: Number(document.getElementById("cfgThreshold").value),
      time_window_seconds: Number(document.getElementById("cfgWindow").value),
      recovery_period_seconds: Number(document.getElementById("cfgRecovery").value),
    };
    const res = await fetch("/api/monitoring/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res.ok) {
      showToast("Monitoring threshold configuration updated.", "success");
      refreshDashboard();
    } else {
      showToast("Invalid configuration values.", "error");
    }
  });

  refreshDashboard();
  setInterval(refreshDashboard, 1000);
})();
