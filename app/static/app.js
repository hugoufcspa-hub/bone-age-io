/* BoneAge IO — Fluxo minimalista: Sexo + Lateralidade (Esquerda | Direita | 2 mãos) + arrastar .dcm -> laudo */

const state = {
  file: null,
  sex: null,
  lateralityMode: "L", // "L" (Esquerda) | "R" (Direita) | "B" (2 mãos)
  bilateralRegion: "left_half", // "left_half" | "right_half" | "custom"
  bilateralIsRightHand: false,
  customCropNorm: null, // [x, y, w, h]
  croppingMode: false,
  dragStart: null,
  boneAgeMonths: null,
  reports: null,
  reportFormat: "estruturado",
  analyzing: false,
};

const $ = (id) => document.getElementById(id);

function showToast(msg, ms = 2600) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._t);
  showToast._t = setTimeout(() => el.classList.add("hidden"), ms);
}

function getEffectiveLaterality() {
  if (state.lateralityMode === "R") return "R";
  if (state.lateralityMode === "B") return state.bilateralIsRightHand ? "R" : "L";
  return "L";
}

function getEffectiveHandRegion() {
  if (state.lateralityMode !== "B") return "full";
  if (state.bilateralRegion === "custom") return "full";
  return state.bilateralRegion;
}

function getChronologicalAgeMonths() {
  const y = parseFloat($("caYears").value);
  const m = parseFloat($("caMonths").value);
  if (Number.isNaN(y) && Number.isNaN(m)) return null;
  const total = (Number.isNaN(y) ? 0 : y) * 12 + (Number.isNaN(m) ? 0 : m);
  return total >= 0 ? Math.round(total * 100) / 100 : null;
}

function setAgeInputs(totalMonths) {
  if (totalMonths === null || totalMonths === undefined || Number.isNaN(totalMonths)) {
    $("caYears").value = "";
    $("caMonths").value = "";
    return;
  }
  const rounded = Math.round(totalMonths * 2) / 2;
  const y = Math.floor(rounded / 12);
  const m = Math.round((rounded - y * 12) * 10) / 10;
  $("caYears").value = y;
  $("caMonths").value = m;
}

function setSexUI(sex, fromDicom = false) {
  state.sex = sex;
  document.querySelectorAll(".sex-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.sex === sex);
  });
  $("sexTag").classList.toggle("hidden", !fromDicom);
}

function setLateralityModeUI(mode, fromDicom = false) {
  state.lateralityMode = mode === "R" || mode === "B" ? mode : "L";
  document.querySelectorAll(".lat-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.lat === state.lateralityMode);
  });
  $("latTag").classList.toggle("hidden", !fromDicom);

  const isBilateral = state.lateralityMode === "B";
  $("bilateralBar").classList.toggle("hidden", !isBilateral);
  if (!isBilateral) {
    state.croppingMode = false;
    state.customCropNorm = null;
    state.bilateralIsRightHand = false;
    $("chkBilateralRightHand").checked = false;
  }
  updateRegionOverlayUI();
}

function updateRegionOverlayUI() {
  document.querySelectorAll(".reg-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.region === state.bilateralRegion);
  });

  const overlay = $("regionOverlay");
  const selBox = $("selectionBox");
  const frame = $("imageFrame");
  const tip = $("cropTip");

  const isBilateral = state.lateralityMode === "B";
  frame.classList.toggle("cropping", isBilateral && state.croppingMode);
  tip.classList.toggle("hidden", !(isBilateral && state.croppingMode));

  if (!isBilateral) {
    overlay.className = "region-overlay hidden";
    selBox.classList.add("hidden");
    return;
  }

  if (state.bilateralRegion === "left_half") {
    overlay.className = "region-overlay mask-right";
    selBox.classList.add("hidden");
  } else if (state.bilateralRegion === "right_half") {
    overlay.className = "region-overlay mask-left";
    selBox.classList.add("hidden");
  } else if (state.bilateralRegion === "custom" && state.customCropNorm) {
    overlay.className = "region-overlay hidden";
    const [nx, ny, nw, nh] = state.customCropNorm;
    selBox.style.left = `${(nx * 100).toFixed(2)}%`;
    selBox.style.top = `${(ny * 100).toFixed(2)}%`;
    selBox.style.width = `${(nw * 100).toFixed(2)}%`;
    selBox.style.height = `${(nh * 100).toFixed(2)}%`;
    selBox.classList.remove("hidden");
  } else {
    overlay.className = "region-overlay hidden";
    selBox.classList.add("hidden");
  }
}

function resetToLanding() {
  state.file = null;
  state.boneAgeMonths = null;
  state.reports = null;
  state.bilateralRegion = "left_half";
  state.bilateralIsRightHand = false;
  state.customCropNorm = null;
  state.croppingMode = false;
  $("chkBilateralRightHand").checked = false;
  setSexUI(null, false);
  setLateralityModeUI("L", false);
  setAgeInputs(null);
  $("ageTag").classList.add("hidden");
  $("fileInput").value = "";
  $("landingState").classList.remove("hidden");
  $("workspaceState").classList.add("hidden");
  $("btnNewExam").classList.add("hidden");
}

/* Status da IA */
async function pollStatus() {
  const pill = $("statusDot");
  try {
    const res = await fetch("/api/status");
    const data = await res.json();
    const eng = data.engine;
    if (eng.loaded) {
      pill.className = "status-pill ready";
      pill.textContent = "IA pronta · 100% local";
    } else if (eng.loading) {
      pill.className = "status-pill loading";
      pill.textContent = "Carregando IA...";
      setTimeout(pollStatus, 1500);
    } else if (eng.error) {
      pill.className = "status-pill error";
      pill.textContent = "Erro na IA";
      pill.title = eng.error;
    } else {
      pill.className = "status-pill loading";
      pill.textContent = "Preparando IA...";
      fetch("/api/warmup", { method: "POST" }).finally(() => setTimeout(pollStatus, 1000));
    }
  } catch {
    pill.className = "status-pill error";
    pill.textContent = "Servidor offline";
  }
}

/* Fluxo principal: arrastar .dcm -> lê metadados -> gera laudo automaticamente */
async function handleFile(file) {
  if (!file) return;
  const preSelectedSex = state.file ? null : state.sex;
  const preSelectedLat = state.file ? "L" : state.lateralityMode;

  state.file = file;
  state.boneAgeMonths = null;
  state.reports = null;
  state.customCropNorm = null;
  state.croppingMode = false;
  state.bilateralRegion = "left_half";
  state.bilateralIsRightHand = false;
  $("chkBilateralRightHand").checked = false;

  $("landingState").classList.add("hidden");
  $("workspaceState").classList.remove("hidden");
  $("btnNewExam").classList.remove("hidden");
  $("resultPanel").classList.add("hidden");
  $("needSexPrompt").classList.add("hidden");
  $("inlineNotice").classList.add("hidden");
  $("loadingOverlay").classList.remove("hidden");

  const fd = new FormData();
  fd.append("file", file);

  try {
    const res = await fetch("/api/inspect", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Não foi possível abrir o arquivo.");

    const meta = data.metadata;
    $("xrayImg").src = "data:image/png;base64," + data.preview_b64;

    if (meta.sex) {
      setSexUI(meta.sex, true);
    } else {
      setSexUI(preSelectedSex, false);
    }

    // Se DICOM indicar bilateral (B) ou imagem muito larga, já ativa "2 mãos" automaticamente!
    const isWide = meta.width && meta.height && meta.width / meta.height >= 1.15;
    if (meta.laterality === "B") {
      setLateralityModeUI("B", true);
    } else if (isWide && preSelectedLat !== "B") {
      setLateralityModeUI("B", false);
    } else if (meta.laterality === "L" || meta.laterality === "R") {
      setLateralityModeUI(meta.laterality, true);
    } else {
      setLateralityModeUI(preSelectedLat, false);
    }

    if (meta.chronological_age_months !== null) {
      setAgeInputs(meta.chronological_age_months);
      $("ageTag").classList.remove("hidden");
    } else {
      setAgeInputs(null);
      $("ageTag").classList.add("hidden");
    }

    const importantWarnings = (meta.warnings || []).filter(
      (w) => !w.includes("não-DICOM")
    );
    if (importantWarnings.length) {
      $("inlineNotice").textContent = importantWarnings.join(" ");
      $("inlineNotice").classList.remove("hidden");
    }

    if (state.sex) {
      await runAnalyze();
    } else {
      $("loadingOverlay").classList.add("hidden");
      $("needSexPrompt").classList.remove("hidden");
    }
  } catch (err) {
    $("loadingOverlay").classList.add("hidden");
    showToast("Erro: " + err.message, 4500);
  }
}

async function runAnalyze() {
  if (!state.file || !state.sex || state.analyzing) return;
  if (state.lateralityMode === "B" && state.bilateralRegion === "custom" && !state.customCropNorm) {
    return;
  }

  state.analyzing = true;
  $("needSexPrompt").classList.add("hidden");
  $("loadingOverlay").classList.remove("hidden");

  const fd = new FormData();
  fd.append("file", state.file);
  fd.append("sex", state.sex);
  const ca = getChronologicalAgeMonths();
  if (ca !== null) fd.append("chronological_age_months", String(ca));
  fd.append("laterality", getEffectiveLaterality());
  fd.append("hand_region", getEffectiveHandRegion());
  fd.append("use_histogram_matching", "true");
  fd.append("generate_heatmap", "false");

  if (state.lateralityMode === "B" && state.bilateralRegion === "custom" && state.customCropNorm) {
    fd.append("crop_x", String(state.customCropNorm[0]));
    fd.append("crop_y", String(state.customCropNorm[1]));
    fd.append("crop_w", String(state.customCropNorm[2]));
    fd.append("crop_h", String(state.customCropNorm[3]));
  }

  try {
    const res = await fetch("/api/analyze", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Erro ao analisar exame.");

    state.boneAgeMonths = data.inference.bone_age_months;
    state.reports = data.reports;
    renderResult(data.assessment, data.reports);
    pollStatus();
  } catch (err) {
    showToast("Erro: " + err.message, 4500);
  } finally {
    state.analyzing = false;
    $("loadingOverlay").classList.add("hidden");
  }
}

async function refreshReportOnly() {
  if (state.boneAgeMonths === null || !state.sex) return;
  try {
    const res = await fetch("/api/report/regenerate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        bone_age_months: state.boneAgeMonths,
        sex: state.sex,
        chronological_age_months: getChronologicalAgeMonths(),
        laterality: getEffectiveLaterality(),
        include_normal_morphology: false,
        additional_findings: "",
      }),
    });
    const data = await res.json();
    if (!res.ok) return;
    state.reports = data.reports;
    renderResult(data.assessment, data.reports);
  } catch {
    // ignore
  }
}

function renderResult(assessment, reports) {
  $("resultPanel").classList.remove("hidden");
  $("boneAgeValue").textContent = assessment.bone_age_formatted;
  $("boneAgeMonths").textContent = `${assessment.bone_age_months.toFixed(1).replace(".", ",")} meses`;

  const badge = $("statusBadge");
  if (assessment.classification && assessment.classification !== "unknown") {
    badge.className = `clinical-badge ${assessment.classification}`;
    if (assessment.classification === "normal") {
      badge.textContent = `Compatível (±2 DP · Z = ${assessment.z_score >= 0 ? "+" : ""}${assessment.z_score.toFixed(2).replace(".", ",")})`;
    } else if (assessment.classification === "advanced") {
      badge.textContent = `Adiantada (> +2 DP · Z = +${assessment.z_score.toFixed(2).replace(".", ",")})`;
    } else {
      badge.textContent = `Atrasada (< -2 DP · Z = ${assessment.z_score.toFixed(2).replace(".", ",")})`;
    }
    badge.classList.remove("hidden");
  } else {
    badge.classList.add("hidden");
  }

  $("reportText").value =
    state.reportFormat === "conciso" ? reports.conciso : reports.estruturado;
}

function debounce(fn, ms) {
  let t;
  return (...args) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...args), ms);
  };
}

function bindCropDrag() {
  const stage = $("imgStage");
  const selBox = $("selectionBox");

  function relCoords(e) {
    const rect = stage.getBoundingClientRect();
    const x = Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width)));
    const y = Math.max(0, Math.min(1, (e.clientY - rect.top) / Math.max(1, rect.height)));
    return { x, y };
  }

  stage.addEventListener("mousedown", (e) => {
    if (state.lateralityMode !== "B" || !state.croppingMode || !state.file) return;
    e.preventDefault();
    state.dragStart = relCoords(e);
    selBox.classList.remove("hidden");
    selBox.style.left = `${state.dragStart.x * 100}%`;
    selBox.style.top = `${state.dragStart.y * 100}%`;
    selBox.style.width = "0%";
    selBox.style.height = "0%";
  });

  window.addEventListener("mousemove", (e) => {
    if (!state.croppingMode || !state.dragStart) return;
    const cur = relCoords(e);
    const x1 = Math.min(state.dragStart.x, cur.x);
    const y1 = Math.min(state.dragStart.y, cur.y);
    const w = Math.abs(cur.x - state.dragStart.x);
    const h = Math.abs(cur.y - state.dragStart.y);
    selBox.style.left = `${x1 * 100}%`;
    selBox.style.top = `${y1 * 100}%`;
    selBox.style.width = `${w * 100}%`;
    selBox.style.height = `${h * 100}%`;
  });

  window.addEventListener("mouseup", (e) => {
    if (!state.croppingMode || !state.dragStart) return;
    const cur = relCoords(e);
    const x1 = Math.min(state.dragStart.x, cur.x);
    const y1 = Math.min(state.dragStart.y, cur.y);
    const w = Math.abs(cur.x - state.dragStart.x);
    const h = Math.abs(cur.y - state.dragStart.y);
    state.dragStart = null;

    if (w >= 0.08 && h >= 0.08) {
      state.bilateralRegion = "custom";
      state.customCropNorm = [x1, y1, w, h];
      state.croppingMode = false;
      updateRegionOverlayUI();
      if (state.sex) runAnalyze();
    } else {
      selBox.classList.add("hidden");
      showToast("Arraste uma área maior sobre a mão desejada.");
    }
  });
}

function bindEvents() {
  const dz = $("dropzone");
  const fileInput = $("fileInput");

  dz.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => {
    if (fileInput.files?.[0]) handleFile(fileInput.files[0]);
  });

  // Drag & drop em qualquer lugar da janela
  let dragDepth = 0;
  window.addEventListener("dragenter", (e) => {
    if (!e.dataTransfer?.types?.includes("Files")) return;
    e.preventDefault();
    dragDepth++;
    $("dragOverlay").classList.remove("hidden");
  });
  window.addEventListener("dragover", (e) => {
    if (e.dataTransfer?.types?.includes("Files")) e.preventDefault();
  });
  window.addEventListener("dragleave", () => {
    dragDepth = Math.max(0, dragDepth - 1);
    if (dragDepth === 0) $("dragOverlay").classList.add("hidden");
  });
  window.addEventListener("drop", (e) => {
    if (!e.dataTransfer?.files?.length) return;
    e.preventDefault();
    dragDepth = 0;
    $("dragOverlay").classList.add("hidden");
    const f = e.dataTransfer.files[0];
    if (f) handleFile(f);
  });

  // Colar imagem com Ctrl+V / Cmd+V
  window.addEventListener("paste", (e) => {
    const items = e.clipboardData?.items || [];
    for (const item of items) {
      if (item.kind === "file") {
        const f = item.getAsFile();
        if (f) {
          handleFile(f);
          break;
        }
      }
    }
  });

  $("btnNewExam").addEventListener("click", resetToLanding);

  // Sexo -> reanalisa automaticamente
  document.querySelectorAll(".sex-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const next = btn.dataset.sex;
      const changed = state.sex !== next;
      setSexUI(next, false);
      if (state.file && (changed || state.boneAgeMonths === null)) {
        runAnalyze();
      }
    });
  });

  // Lateralidade (Esquerda | Direita | 2 mãos) -> reanalisa automaticamente
  document.querySelectorAll(".lat-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const next = btn.dataset.lat;
      const changed = state.lateralityMode !== next;
      if (next === "B" && !state.bilateralRegion) {
        state.bilateralRegion = "left_half";
      }
      setLateralityModeUI(next, false);
      if (state.file && state.sex && changed) {
        runAnalyze();
      }
    });
  });

  // Sub-opções de "2 mãos": Metade esq. | Metade dir. | Recortar área
  document.querySelectorAll(".reg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.region;
      if (target === "custom") {
        state.bilateralRegion = "custom";
        state.customCropNorm = null;
        state.croppingMode = true;
        updateRegionOverlayUI();
        return;
      }
      const changed = state.bilateralRegion !== target || state.croppingMode;
      state.bilateralRegion = target;
      state.customCropNorm = null;
      state.croppingMode = false;
      updateRegionOverlayUI();
      if (state.file && state.sex && changed) {
        runAnalyze();
      }
    });
  });

  $("chkBilateralRightHand").addEventListener("change", () => {
    state.bilateralIsRightHand = $("chkBilateralRightHand").checked;
    if (state.file && state.sex && state.lateralityMode === "B") {
      runAnalyze();
    }
  });

  // Idade cronológica -> atualiza laudo instantaneamente
  const onAgeEdit = debounce(() => {
    $("ageTag").classList.add("hidden");
    refreshReportOnly();
  }, 250);
  $("caYears").addEventListener("input", onAgeEdit);
  $("caMonths").addEventListener("input", onAgeEdit);

  // Formato do laudo
  $("fmtStructured").addEventListener("click", () => {
    state.reportFormat = "estruturado";
    $("fmtStructured").classList.add("active");
    $("fmtConcise").classList.remove("active");
    if (state.reports) $("reportText").value = state.reports.estruturado;
  });
  $("fmtConcise").addEventListener("click", () => {
    state.reportFormat = "conciso";
    $("fmtConcise").classList.add("active");
    $("fmtStructured").classList.remove("active");
    if (state.reports) $("reportText").value = state.reports.conciso;
  });

  // Copiar laudo
  $("btnCopy").addEventListener("click", async () => {
    const txt = $("reportText").value;
    if (!txt) return;
    try {
      await navigator.clipboard.writeText(txt);
      showToast("Laudo copiado!");
    } catch {
      $("reportText").select();
      document.execCommand("copy");
      showToast("Laudo copiado!");
    }
  });

  bindCropDrag();
}

document.addEventListener("DOMContentLoaded", () => {
  bindEvents();
  pollStatus();
});
