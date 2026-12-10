document.addEventListener("DOMContentLoaded", () => {
    initHistoryFilter();
    initHistoryManagement();
    initReportSelector();
});

function initHistoryFilter() {
    const searchInput = document.getElementById("history-search");
    const table = document.getElementById("history-table");
    if (!searchInput || !table) return;

    searchInput.addEventListener("input", () => {
        const query = searchInput.value.trim().toLowerCase();
        table.querySelectorAll("tbody tr").forEach((row) => {
            const text = row.textContent.toLowerCase();
            row.hidden = !text.includes(query);
        });
    });
}

function showHistoryFeedback(message, type = "success") {
    const box = document.getElementById("history-feedback");
    if (!box) return;
    box.classList.remove("success", "error");
    box.classList.add(type);
    box.textContent = message;
    box.hidden = false;
}

async function refreshHistoryTable() {
    const allBody = document.getElementById("all-scans-tbody");
    const clearAllBtn = document.getElementById("clear-all-history-btn");
    if (!allBody) return;

    const res = await fetch("/api/scans");
    if (!res.ok) return;
    const data = await res.json();
    allBody.innerHTML = renderScanRows(data.scans, true);
    if (clearAllBtn) {
        clearAllBtn.disabled = !data.scans || data.scans.length === 0;
    }
}

function initHistoryManagement() {
    const clearAllBtn = document.getElementById("clear-all-history-btn");

    document.addEventListener("click", async (event) => {
        const delBtn = event.target.closest("[data-delete-scan]");
        if (!delBtn) return;

        const scanId = Number(delBtn.dataset.deleteScan);
        if (!scanId) return;

        const confirmed = window.confirm("Are you sure you want to delete this scan and its report data?");
        if (!confirmed) return;

        delBtn.disabled = true;
        try {
            const res = await fetch(`/api/scans/${scanId}`, { method: "DELETE" });
            const data = await res.json();
            if (!res.ok) throw new Error(data.error || "Could not delete scan.");

            await refreshHistoryTable();
            showHistoryFeedback(data.message || `Scan #${scanId} deleted.`, "success");
        } catch (err) {
            delBtn.disabled = false;
            showHistoryFeedback(err.message || "Failed to delete scan.", "error");
        }
    });

    if (clearAllBtn) {
        clearAllBtn.addEventListener("click", async () => {
            const confirmed = window.confirm(
                "Are you sure you want to delete all scan history? This action cannot be undone."
            );
            if (!confirmed) return;

            clearAllBtn.disabled = true;
            try {
                const res = await fetch("/api/scans", { method: "DELETE" });
                const data = await res.json();
                if (!res.ok) throw new Error(data.error || "Could not clear scan history.");

                await refreshHistoryTable();
                showHistoryFeedback(data.message || "All scan history cleared.", "success");
            } catch (err) {
                clearAllBtn.disabled = false;
                showHistoryFeedback(err.message || "Failed to clear scan history.", "error");
            }
        });
    }
}

function initReportSelector() {
    const selector = document.getElementById("report-scan-selector");
    if (!selector) return;

    selector.addEventListener("change", () => {
        const scanId = selector.value;
        if (scanId) {
            window.location.href = `/reports/${scanId}`;
        }
    });
}
