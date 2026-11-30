/* Utilitas bersama Hidro Toolkit Dashboard (100% lokal, tanpa CDN) */

window.HidroApp = (() => {
  async function apiRequest(url, options = {}) {
    const resp = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const text = await resp.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = { detail: text || "Respon server tidak valid." };
    }
    if (!resp.ok) {
      throw new Error(data.detail || `Permintaan gagal (${resp.status})`);
    }
    return data;
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(msg, type = "info") {
    let box = document.getElementById("hidro-toast");
    if (!box) {
      box = document.createElement("div");
      box.id = "hidro-toast";
      box.className = "fixed bottom-5 right-5 z-[100] flex flex-col gap-2 max-w-md";
      document.body.appendChild(box);
    }
    const colors = {
      info: "bg-primary-container text-on-primary border-secondary-fixed",
      success: "bg-emerald-700 text-white border-emerald-400",
      error: "bg-error text-on-error border-error-container",
      warn: "bg-tertiary-fixed text-on-tertiary-fixed border-tertiary-container",
    };
    const item = document.createElement("div");
    item.className = `px-4 py-3 rounded-xl shadow-lg border text-sm font-medium flex items-center gap-2 ${colors[type] || colors.info}`;
    item.textContent = msg;
    box.appendChild(item);
    setTimeout(() => item.remove(), 4500);
  }

  async function openFolder(scope = "root", subpath = null) {
    try {
      await apiRequest("/api/files/open-folder", {
        method: "POST",
        body: JSON.stringify({ scope, subpath }),
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function openFile(scope, path) {
    try {
      await apiRequest("/api/files/open-file", {
        method: "POST",
        body: JSON.stringify({ scope, path }),
      });
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  function formatDuration(sec) {
    const s = Math.max(0, Math.round(Number(sec) || 0));
    if (s < 60) return `${s} dtk`;
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${m} mnt ${r} dtk`;
  }

  /**
   * Mengelola tampilan "Proses Berjalan" via SSE nyata + pemulihan saat refresh halaman.
   */
  class ProcessMonitor {
    constructor(opts) {
      this.kind = opts.kind; // "spi" | "hujan" | null
      this.els = opts.els;   // { container, title, badge, percentText, progressBar, elapsed, stages, logsBox, logsToggleBtn, cancelBtn, doneBox, doneText, downloadBtn, openFolderBtn, rerunBtn, errorBox, errorText, retryBtn }
      this.onCompleted = opts.onCompleted || (() => {});
      this.onStateChange = opts.onStateChange || (() => {});
      this.eventSource = null;
      this.currentJobId = null;
      this.logsVisible = true;
      this._bindControls();
    }

    _bindControls() {
      const { cancelBtn, logsToggleBtn, retryBtn, rerunBtn } = this.els;
      if (cancelBtn) {
        cancelBtn.addEventListener("click", async () => {
          if (!this.currentJobId) return;
          cancelBtn.disabled = true;
          try {
            await apiRequest(`/api/jobs/${this.currentJobId}/cancel`, { method: "POST" });
            showToast("Permintaan pembatalan dikirim...", "warn");
          } catch (err) {
            showToast(err.message, "error");
          }
        });
      }
      if (logsToggleBtn && this.els.logsBox) {
        logsToggleBtn.addEventListener("click", () => {
          this.logsVisible = !this.logsVisible;
          this.els.logsBox.classList.toggle("hidden", !this.logsVisible);
          logsToggleBtn.querySelector("span:last-child").textContent = this.logsVisible
            ? "Sembunyikan Log"
            : "Tampilkan Log";
        });
      }
      if (retryBtn) {
        retryBtn.addEventListener("click", () => {
          this.hide();
          if (this.els.onRetry) this.els.onRetry();
        });
      }
      if (rerunBtn) {
        rerunBtn.addEventListener("click", () => {
          this.hide();
          if (this.els.onRetry) this.els.onRetry();
        });
      }
    }

    show() {
      if (this.els.container) {
        this.els.container.classList.remove("hidden");
      }
    }

    hide() {
      if (this.els.container) {
        this.els.container.classList.add("hidden");
      }
    }

    async restoreActiveJob() {
      try {
        const res = await apiRequest("/api/jobs/active");
        if (res.job && (!this.kind || res.job.kind === this.kind)) {
          this.attach(res.job);
          return res.job;
        }
      } catch {
        // abaikan jika gagal cek awal
      }
      return null;
    }

    attach(job) {
      if (!job) return;
      this.currentJobId = job.job_id;
      this.show();
      this.renderState(job);
      if (this.eventSource) {
        this.eventSource.close();
        this.eventSource = null;
      }
      if (job.status === "running") {
        this.eventSource = new EventSource(`/api/jobs/${job.job_id}/stream`);
        this.eventSource.addEventListener("state", (ev) => {
          const state = JSON.parse(ev.data);
          this.renderState(state);
          if (state.status !== "running") {
            this.eventSource.close();
            this.eventSource = null;
            if (state.status === "completed") {
              this.onCompleted(state);
            }
          }
        });
        this.eventSource.onerror = () => {
          // Biarkan EventSource reconnect otomatis atau cek status via fetch
          setTimeout(async () => {
            if (!this.currentJobId) return;
            try {
              const res = await apiRequest(`/api/jobs/${this.currentJobId}`);
              if (res.job) this.renderState(res.job);
            } catch {}
          }, 1000);
        };
      }
    }

    renderState(job) {
      this.onStateChange(job);
      const {
        title, badge, percentText, progressBar, elapsed,
        stages, logsBox, cancelBtn, doneBox, doneText,
        downloadBtn, openFolderBtn, errorBox, errorText,
      } = this.els;

      if (title) title.textContent = job.title || "Proses Berjalan";
      if (percentText) percentText.textContent = `${Math.round(job.percent || 0)}%`;
      if (progressBar) progressBar.style.width = `${Math.min(100, Math.max(0, job.percent || 0))}%`;
      if (elapsed) elapsed.textContent = formatDuration(job.elapsed_seconds);

      if (badge) {
        if (job.status === "running") {
          badge.className = "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-tertiary-fixed text-on-tertiary-fixed font-label-sm font-semibold";
          badge.innerHTML = `<span class="w-2 h-2 rounded-full bg-secondary animate-ping"></span><span>Sedang Berjalan</span>`;
        } else if (job.status === "completed") {
          badge.className = "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-800 font-label-sm font-semibold";
          badge.innerHTML = `<span class="material-symbols-outlined text-[14px]">check_circle</span><span>Selesai</span>`;
        } else if (job.status === "cancelled") {
          badge.className = "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-100 text-amber-900 font-label-sm font-semibold";
          badge.innerHTML = `<span class="material-symbols-outlined text-[14px]">cancel</span><span>Dibatalkan</span>`;
        } else {
          badge.className = "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-error-container text-on-error-container font-label-sm font-semibold";
          badge.innerHTML = `<span class="material-symbols-outlined text-[14px]">error</span><span>Gagal</span>`;
        }
      }

      if (cancelBtn) {
        cancelBtn.classList.toggle("hidden", job.status !== "running");
        cancelBtn.disabled = false;
      }

      if (stages && Array.isArray(job.stages)) {
        stages.innerHTML = job.stages
          .map((st) => {
            if (st.status === "done") {
              return `<div class="flex items-center gap-2 text-xs text-primary font-medium"><span class="material-symbols-outlined text-[16px] text-secondary">check_circle</span><span>${escapeHtml(st.name)}</span></div>`;
            }
            if (st.status === "running") {
              return `<div class="flex items-center gap-2 text-xs text-on-surface font-semibold bg-tertiary-fixed/40 px-2 py-1 rounded"><span class="material-symbols-outlined text-[16px] text-secondary animate-spin">autorenew</span><span>${escapeHtml(st.name)}</span></div>`;
            }
            if (st.status === "error" || st.status === "cancelled") {
              return `<div class="flex items-center gap-2 text-xs text-error font-medium"><span class="material-symbols-outlined text-[16px]">error</span><span>${escapeHtml(st.name)}</span></div>`;
            }
            return `<div class="flex items-center gap-2 text-xs text-on-surface-variant opacity-70"><span class="material-symbols-outlined text-[16px]">radio_button_unchecked</span><span>${escapeHtml(st.name)}</span></div>`;
          })
          .join("");
      }

      if (logsBox && Array.isArray(job.logs)) {
        logsBox.innerHTML = job.logs
          .map((line) => {
            const isErr = line.includes("[ERROR]") || line.includes("[DIBATALKAN]");
            const cls = isErr ? "text-red-300" : line.includes("Selesai") || line.includes("selesai") ? "text-tertiary-fixed" : "text-slate-100";
            return `<div class="${cls} font-code-sm leading-relaxed">${escapeHtml(line)}</div>`;
          })
          .join("");
        logsBox.scrollTop = logsBox.scrollHeight;
      }

      if (doneBox) {
        const showDone = job.status === "completed";
        doneBox.classList.toggle("hidden", !showDone);
        if (showDone && job.result) {
          const res = job.result;
          if (doneText) {
            if (res.scope === "spi" && res.output_mode === "pisah") {
              const filesHtml = (res.files || [])
                .map(
                  (f) =>
                    `<div class="flex items-center justify-between gap-2 text-xs py-0.5"><span class="font-code-sm">${escapeHtml(f.filename)} (${f.size_mb} MB, ${f.n_das} DAS)</span><a href="/api/files/download?scope=spi&path=${encodeURIComponent(f.rel_path)}" class="text-secondary font-semibold hover:underline">Unduh</a></div>`
                )
                .join("");
              doneText.innerHTML = `<div>${res.n_success}/${res.n_total} pulau selesai di <strong>${escapeHtml(res.folder_rel || "data SOS/")}</strong></div><div class="mt-1.5 flex flex-col divide-y divide-surface-container">${filesHtml}</div>`;
            } else if (res.scope === "spi") {
              doneText.textContent = `File ${res.filename} (${res.size_mb} MB, ${res.n_months} bulan x ${res.n_das} DAS) siap digunakan.`;
            } else if (res.pdf_filename) {
              const pptLink = res.ppt_rel_path
                ? ` • <a href="/api/files/download?scope=hujan&path=${encodeURIComponent(res.ppt_rel_path)}" class="text-secondary font-semibold hover:underline">Unduh PPT (.pptx)</a>`
                : "";
              const warnNote = (res.coord_warnings && res.coord_warnings.length)
                ? `<div class="mt-1 text-xs text-amber-800 bg-amber-100 px-2 py-1 rounded">Peringatan koordinat: ${escapeHtml(res.coord_warnings.join("; "))}</div>`
                : "";
              doneText.innerHTML = `<div>Folder: <strong>hasil/${escapeHtml(res.folder_proses || "")}/</strong> • ${escapeHtml(res.pdf_filename)} • ${escapeHtml(res.excel_filename)} (${res.n_grafik || 0} grafik)${pptLink}</div>${warnNote}`;
            } else {
              doneText.textContent = `Proses ${res.mode || ""} selesai dengan sukses.`;
            }
          }
          if (openFolderBtn) {
            openFolderBtn.onclick = () =>
              openFolder(res.scope === "spi" ? "spi" : "hujan", res.folder_proses || null);
          }
          if (downloadBtn) {
            const dlRel = res.rel_path || res.pdf_rel_path || (res.files && res.files[0] && typeof res.files[0] === "string" ? `gabungan/${res.files[0]}` : "");
            if (dlRel) {
              downloadBtn.classList.remove("hidden");
              downloadBtn.textContent = res.pdf_rel_path ? "Unduh PDF" : "Unduh File";
              downloadBtn.onclick = () => {
                window.location.href = `/api/files/download?scope=${encodeURIComponent(res.scope)}&path=${encodeURIComponent(dlRel)}`;
              };
            } else {
              downloadBtn.classList.add("hidden");
            }
          }
        }
      }

      if (errorBox) {
        const showErr = job.status === "failed" || job.status === "cancelled";
        errorBox.classList.toggle("hidden", !showErr);
        if (showErr && errorText) {
          errorText.textContent = job.error || "Proses terhenti.";
        }
      }
    }
  }

  return {
    apiRequest,
    escapeHtml,
    showToast,
    openFolder,
    openFile,
    formatDuration,
    ProcessMonitor,
  };
})();
