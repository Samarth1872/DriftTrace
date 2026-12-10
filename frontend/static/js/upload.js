document.addEventListener("DOMContentLoaded", () => {
    initUploadPanels();
});

function initUploadPanels() {
    const MAX_CLIENT_BYTES = 10 * 1024 * 1024;

    document.querySelectorAll("[data-dropzone]").forEach((dropzone) => {
        const prefix = dropzone.dataset.dropzone;
        const input = document.querySelector(`[data-file-input="${prefix}"]`);
        const fileInfo = document.querySelector(`[data-file-info="${prefix}"]`);
        const fileName = document.querySelector(`[data-file-name="${prefix}"]`);
        const fileSize = document.querySelector(`[data-file-size="${prefix}"]`);
        const clearBtn = document.querySelector(`[data-clear-file="${prefix}"]`);
        const notice = document.querySelector(`[data-upload-notice="${prefix}"]`);
        const analyzeBtn = document.querySelector(`[data-analyze-btn="${prefix}"]`);
        const resultBox = document.querySelector(`[data-upload-result="${prefix}"]`);
        const resultProject = document.querySelector(`[data-result-project="${prefix}"]`);
        const resultSrc = document.querySelector(`[data-result-src="${prefix}"]`);
        const resultMd = document.querySelector(`[data-result-md="${prefix}"]`);
        const resultUnsupported = document.querySelector(`[data-result-unsupported="${prefix}"]`);
        const languageStats = document.querySelector(`[data-language-stats="${prefix}"]`);
        const resultWarning = document.querySelector(`[data-result-warning="${prefix}"]`);
        const startScanBtn = document.querySelector(`[data-start-scan-btn="${prefix}"]`);
        const resultViewBtn = document.querySelector(`[data-result-view-report="${prefix}"]`);

        if (!input || !fileInfo || !fileName || !fileSize || !notice || !analyzeBtn) return;

        let selectedFile = null;
        let inspectedProject = null;

        function setNotice(message, type = "") {
            notice.classList.remove("error", "success");
            if (type) notice.classList.add(type);
            notice.textContent = message;
        }

        function resetSelection(keepNotice = false) {
            selectedFile = null;
            inspectedProject = null;
            input.value = "";
            fileInfo.hidden = true;
            analyzeBtn.disabled = true;
            analyzeBtn.textContent = "Inspect Project";
            if (resultBox) resultBox.hidden = true;
            if (resultWarning) resultWarning.hidden = true;
            if (languageStats) languageStats.innerHTML = "";
            if (startScanBtn) {
                startScanBtn.disabled = false;
                startScanBtn.hidden = false;
                startScanBtn.textContent = "Start Analysis";
            }
            if (resultViewBtn) resultViewBtn.hidden = true;
            if (!keepNotice) {
                setNotice("Select a .zip archive to inspect compatibility before starting analysis.");
            }
        }

        function handleFile(file) {
            if (!file) return;
            if (!file.name.toLowerCase().endsWith(".zip")) {
                resetSelection(true);
                setNotice("Invalid file type. Please choose a .zip project archive.", "error");
                return;
            }
            if (file.size <= 0) {
                resetSelection(true);
                setNotice("The selected ZIP file is empty.", "error");
                return;
            }
            if (file.size > MAX_CLIENT_BYTES) {
                resetSelection(true);
                setNotice("File exceeds the 10 MB upload limit.", "error");
                return;
            }

            selectedFile = file;
            inspectedProject = null;
            const kb = (file.size / 1024).toFixed(1);
            fileName.textContent = file.name;
            fileSize.textContent = `${kb} KB`;
            fileInfo.hidden = false;
            analyzeBtn.disabled = false;
            if (resultBox) resultBox.hidden = true;
            if (resultWarning) resultWarning.hidden = true;
            if (languageStats) languageStats.innerHTML = "";
            setNotice("ZIP archive selected. Click 'Inspect Project' to check file compatibility.");
        }

        dropzone.addEventListener("click", () => input.click());
        dropzone.addEventListener("keydown", (e) => {
            if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                input.click();
            }
        });

        dropzone.addEventListener("dragover", (e) => {
            e.preventDefault();
            dropzone.classList.add("drag-over");
        });

        dropzone.addEventListener("dragleave", () => {
            dropzone.classList.remove("drag-over");
        });

        dropzone.addEventListener("drop", (e) => {
            e.preventDefault();
            dropzone.classList.remove("drag-over");
            handleFile(e.dataTransfer.files[0]);
        });

        input.addEventListener("change", () => {
            handleFile(input.files[0]);
        });

        if (clearBtn) {
            clearBtn.addEventListener("click", () => resetSelection(false));
        }

        analyzeBtn.addEventListener("click", async () => {
            if (!selectedFile) return;

            const formData = new FormData();
            formData.append("project_zip", selectedFile);

            analyzeBtn.disabled = true;
            analyzeBtn.textContent = "Inspecting...";
            setNotice("Extracting and checking project compatibility...");
            if (resultBox) resultBox.hidden = true;
            if (resultWarning) resultWarning.hidden = true;
            if (languageStats) languageStats.innerHTML = "";

            try {
                const response = await fetch("/api/upload/inspect", {
                    method: "POST",
                    body: formData,
                });
                const data = await response.json();

                if (!response.ok) {
                    throw new Error(data.error || "Project inspection failed.");
                }

                inspectedProject = {
                    project_id: data.project_id,
                    project_name: data.project_name,
                };

                if (resultProject) resultProject.textContent = data.project_name;
                if (resultSrc) resultSrc.textContent = data.python_files_count || 0;
                if (resultMd) resultMd.textContent = data.markdown_files_count || 0;
                if (resultUnsupported) resultUnsupported.textContent = data.unsupported_files_count || 0;

                // Render language stats
                if (languageStats && data.files_by_language) {
                    renderLanguageStats(languageStats, data.files_by_language);
                }

                if (resultWarning) {
                    if (data.warning) {
                        resultWarning.innerHTML = `
                            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                                <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path>
                                <line x1="12" y1="9" x2="12" y2="13"></line>
                                <line x1="12" y1="17" x2="12.01" y2="17"></line>
                            </svg>
                            ${data.warning}
                        `;
                        resultWarning.hidden = false;
                    } else {
                        resultWarning.hidden = true;
                    }
                }

                if (startScanBtn) {
                    startScanBtn.hidden = false;
                    startScanBtn.disabled = false;
                    startScanBtn.textContent = "Start Analysis";
                }
                if (resultViewBtn) resultViewBtn.hidden = true;
                if (resultBox) resultBox.hidden = false;

                setNotice("Compatibility check complete. Review the summary below and click 'Start Analysis'.", "success");
            } catch (err) {
                inspectedProject = null;
                setNotice(err.message || "Could not inspect project.", "error");
            } finally {
                analyzeBtn.disabled = !selectedFile;
                analyzeBtn.textContent = "Inspect Project";
            }
        });

        if (startScanBtn) {
            startScanBtn.addEventListener("click", async () => {
                if (!inspectedProject) return;

                startScanBtn.disabled = true;
                startScanBtn.textContent = "Analyzing...";
                setNotice("Running multi-language AST & Markdown consistency analysis...");

                try {
                    const response = await fetch("/api/analyze", {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify(inspectedProject),
                    });
                    const data = await response.json();

                    if (!response.ok) {
                        throw new Error(data.error || "Analysis failed.");
                    }

                    if (resultViewBtn) {
                        resultViewBtn.href = `/reports/${data.scan_id}`;
                        resultViewBtn.hidden = false;
                    }
                    startScanBtn.hidden = true;

                    setNotice(
                        `Scan #${data.scan_id} saved (${data.summary.total_issues} issue(s), freshness ${data.summary.freshness_percentage}). Redirecting to report...`,
                        "success"
                    );
                    if (typeof refreshDashboardFromDB === "function") {
                        await refreshDashboardFromDB();
                    }
                    window.location.href = `/reports/${data.scan_id}`;
                } catch (err) {
                    startScanBtn.disabled = false;
                    startScanBtn.textContent = "Start Analysis";
                    setNotice(err.message || "Could not complete analysis.", "error");
                }
            });
        }
    });
}

function renderLanguageStats(container, filesByLanguage) {
    const languageColors = {
        "Python": "lang-python",
        "Java": "lang-java",
        "C": "lang-c",
        "C++": "lang-cpp",
        "JavaScript": "lang-javascript",
        "Markdown": "lang-markdown",
    };

    const languageIcons = {
        "Python": "🐍",
        "Java": "☕",
        "C": "🔧",
        "C++": "⚙️",
        "JavaScript": "📜",
        "Markdown": "📝",
    };

    let html = '<div class="language-grid">';
    for (const [lang, count] of Object.entries(filesByLanguage)) {
        if (count === 0) continue;
        const colorClass = languageColors[lang] || "lang-unknown";
        const icon = languageIcons[lang] || "📄";
        html += `
            <div class="language-card ${colorClass}">
                <span class="lang-icon">${icon}</span>
                <div class="language-info">
                    <div class="language-name">${lang}</div>
                    <div class="language-meta">
                        <span class="language-file-count">${count} file${count !== 1 ? 's' : ''}</span>
                        <span class="status-badge status-supported">Supported</span>
                    </div>
                </div>
            </div>
        `;
    }
    html += '</div>';
    container.innerHTML = html;
}