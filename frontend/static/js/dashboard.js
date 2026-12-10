async function refreshDashboardFromDB() {
    try {
        const res = await fetch("/api/scans");
        if (!res.ok) return;
        const data = await res.json();
        const s = data.summary;

        const elProj = document.getElementById("stat-projects");
        const elIssues = document.getElementById("stat-issues");
        const elHigh = document.getElementById("stat-high");
        const elFresh = document.getElementById("stat-freshness");
        if (elProj) elProj.textContent = s.projects_scanned;
        if (elIssues) elIssues.textContent = s.total_issues;
        if (elHigh) elHigh.textContent = s.high_severity;
        if (elFresh) elFresh.textContent = `${s.avg_freshness}%`;

        const total = s.total_issues > 0 ? s.total_issues : 1;
        const highPct = s.total_issues > 0 ? (s.high_severity / total) * 100 : 0;
        const medPct = s.total_issues > 0 ? (s.medium_severity / total) * 100 : 0;
        const lowPct = s.total_issues > 0 ? (s.low_severity / total) * 100 : 0;

        const sevNum = document.getElementById("sev-total-num");
        const sevLabel = document.getElementById("sev-total-label");
        if (sevNum) sevNum.textContent = s.total_issues;
        if (sevLabel) sevLabel.textContent = `Total issues across ${s.total_scans} scan(s)`;

        const setWidth = (id, pct) => {
            const el = document.getElementById(id);
            if (el) el.style.width = `${pct.toFixed(1)}%`;
        };
        setWidth("seg-high", highPct);
        setWidth("seg-medium", medPct);
        setWidth("seg-low", lowPct);
        setWidth("bar-high", highPct);
        setWidth("bar-medium", medPct);
        setWidth("bar-low", lowPct);

        const setCount = (id, count, pct) => {
            const el = document.getElementById(id);
            if (el) el.innerHTML = `${count} <small>(${Math.round(pct)}%)</small>`;
        };
        setCount("count-high", s.high_severity, highPct);
        setCount("count-medium", s.medium_severity, medPct);
        setCount("count-low", s.low_severity, lowPct);

        const recentBody = document.getElementById("recent-scans-tbody");
        if (recentBody) recentBody.innerHTML = renderScanRows(data.scans.slice(0, 5), false);
    } catch {
        // Keep existing state if refresh fails
    }
}
