document.addEventListener("DOMContentLoaded", () => {
    initHealthCheck();
    initMobileSidebar();
});

function initHealthCheck() {
    const statusText = document.getElementById("health-status");
    const statusDot = document.getElementById("health-dot");
    if (!statusText || !statusDot) return;

    fetch("/health")
        .then((res) => {
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            return res.json();
        })
        .then((data) => {
            if (data.status === "ok") {
                statusText.textContent = "Server Online";
                statusDot.classList.add("ok");
            } else {
                statusText.textContent = "Unexpected Status";
                statusDot.classList.add("error");
            }
        })
        .catch(() => {
            statusText.textContent = "Server Offline";
            statusDot.classList.add("error");
        });
}

function closeMobileSidebar() {
    const sidebar = document.getElementById("sidebar");
    const backdrop = document.getElementById("sidebar-backdrop");
    const toggle = document.getElementById("menu-toggle");
    if (sidebar) sidebar.classList.remove("open");
    if (backdrop) backdrop.classList.remove("open");
    if (toggle) toggle.setAttribute("aria-expanded", "false");
}

function initMobileSidebar() {
    const sidebar = document.getElementById("sidebar");
    const backdrop = document.getElementById("sidebar-backdrop");
    const openBtn = document.getElementById("menu-toggle");
    const closeBtn = document.getElementById("sidebar-close");

    if (openBtn && sidebar && backdrop) {
        openBtn.addEventListener("click", () => {
            sidebar.classList.add("open");
            backdrop.classList.add("open");
            openBtn.setAttribute("aria-expanded", "true");
        });
    }

    if (closeBtn) {
        closeBtn.addEventListener("click", closeMobileSidebar);
    }

    if (backdrop) {
        backdrop.addEventListener("click", closeMobileSidebar);
    }
}

function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text ?? "";
    return div.innerHTML;
}

function renderSeverityBadge(level) {
    const safe = escapeHtml(level || "Low");
    return `<span class="severity-badge severity-${safe.toLowerCase()}">${safe}</span>`;
}

function renderScanRows(scans, includeDelete = false) {
    if (!scans || scans.length === 0) {
        return '<tr><td colspan="7">No scans recorded yet. Upload a project ZIP to run your first scan.</td></tr>';
    }
    return scans
        .map((scan) => {
            let sevHtml = renderSeverityBadge("Low");
            if (scan.high_severity > 0) {
                sevHtml = `${renderSeverityBadge("High")} <small>(${scan.high_severity})</small>`;
            } else if (scan.medium_severity > 0) {
                sevHtml = renderSeverityBadge("Medium");
            }

            const deleteBtn = includeDelete
                ? `<button type="button" class="btn btn-danger-outline btn-sm" data-delete-scan="${scan.id}">Delete</button>`
                : "";

            return `
                <tr>
                    <td><strong>${escapeHtml(scan.project_name)}</strong></td>
                    <td><code>${scan.python_files_count} .py</code> / <code>${scan.markdown_files_count} .md</code></td>
                    <td>${scan.total_issues}</td>
                    <td>${sevHtml}</td>
                    <td>${scan.freshness_score}%</td>
                    <td>${escapeHtml(scan.scanned_at)}</td>
                    <td>
                        <div class="action-group">
                            <a href="/reports/${scan.id}" class="btn btn-ghost btn-sm">View Report</a>
                            ${deleteBtn}
                        </div>
                    </td>
                </tr>
            `;
        })
        .join("");
}
