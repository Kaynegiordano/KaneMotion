// Gestion Multi-Projets + Welcome Overlay + intégration optionnelle KaneMotion
"use strict";
(() => {
  const selProject = document.getElementById("selProject");
  const btnRetouchePsd = document.getElementById("btnRetouchePsd");
  const btnReloadPsd = document.getElementById("btnReloadPsd");
  const btnForgeInpaint = document.getElementById("btnForgeInpaint");
  const btnWelcomeImport = document.getElementById("btnWelcomeImport");

  if (btnWelcomeImport) {
    btnWelcomeImport.addEventListener("click", () => {
      document.getElementById("fileInput")?.click();
    });
  }

  let activeDossier = "";

  async function refreshProjectList() {
    try {
      const res = await fetch("/api/project");
      if (!res.ok) return null;
      const data = await res.json();
      activeDossier = data.dossier || "";
      window.__kaneActiveDossier = activeDossier;
      if (selProject) {
        const list = Array.isArray(data.projects) ? data.projects : [];
        selProject.innerHTML = "";
        if (!list.length) {
          const opt = document.createElement("option");
          opt.value = activeDossier;
          opt.textContent = "Nouveau projet";
          selProject.appendChild(opt);
        } else {
          for (const p of list) {
            const opt = document.createElement("option");
            opt.value = p.dossier;
            const dims = p.width && p.height ? ` (${p.width}×${p.height})` : "";
            const tag = p.live2d ? "" : " · à analyser";
            opt.textContent = p.nom + dims + tag;
            if (p.dossier === activeDossier) opt.selected = true;
            selProject.appendChild(opt);
          }
        }
      }
      const hasExternalEditor = typeof window.__kaneOpenDocument === "function";
      if (btnRetouchePsd) btnRetouchePsd.style.display = hasExternalEditor ? "" : "none";
      if (btnReloadPsd) {
        btnReloadPsd.style.display = (hasExternalEditor || data.hasPsd) ? "" : "none";
        btnReloadPsd.disabled = !data.hasPsd;
      }
      if (btnForgeInpaint) btnForgeInpaint.style.display = data.forgeConfigured ? "" : "none";
      return data;
    } catch (_) {
      return null;
    }
  }

  async function openDossier(dossier) {
    if (!dossier) return;
    const res = await fetch("/api/projets/select", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dossier, autoExtract: true }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Impossible d'ouvrir le projet");
    activeDossier = data.dossier || dossier;
    window.__kaneActiveDossier = activeDossier;
    if (data.extracting && window.__kaneLive2D?.waitJob) {
      await window.__kaneLive2D.waitJob();
    } else if (window.__kaneLive2D?.loadProject) {
      await window.__kaneLive2D.loadProject(data.version || Date.now());
    }
    await refreshProjectList();
  }

  if (selProject) {
    selProject.addEventListener("change", async () => {
      const want = selProject.value;
      if (!want || want === activeDossier) return;
      try {
        await openDossier(want);
        window.__kaneLive2D?.showToast?.("Projet chargé : " + want);
      } catch (err) {
        window.__kaneLive2D?.showToast?.("Erreur projet : " + err.message);
        refreshProjectList();
      }
    });
  }

  if (btnRetouchePsd) {
    btnRetouchePsd.addEventListener("click", async () => {
      btnRetouchePsd.disabled = true;
      try {
        const res = await fetch("/api/export-psd-kaneapp", { method: "POST" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Export PSD impossible");
        await refreshProjectList();
        if (typeof window.__kaneOpenDocument === "function") {
          const r = await window.__kaneOpenDocument(data.dossier || activeDossier);
          if (!r || !r.ok) throw new Error((r && r.error) || "Ouverture dans Retouche impossible");
          window.__kaneLive2D?.showToast?.("calques.psd ouvert dans Retouche — enregistrez (Ctrl+S) puis cliquez « 🔄 PSD ».");
        } else {
          window.__kaneLive2D?.showToast?.("PSD écrit : " + data.path);
        }
      } catch (err) {
        window.__kaneLive2D?.showToast?.("Retouche PSD : " + err.message);
      } finally {
        btnRetouchePsd.disabled = false;
      }
    });
  }

  if (btnReloadPsd) {
    btnReloadPsd.addEventListener("click", async () => {
      btnReloadPsd.disabled = true;
      try {
        const res = await fetch("/api/reload-psd-kaneapp", { method: "POST" });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Rechargement PSD impossible");
        await window.__kaneLive2D?.loadProject?.(data.version || Date.now());
        await refreshProjectList();
        window.__kaneLive2D?.showToast?.("Calques PSD rechargés dans KaneMotion ✓");
      } catch (err) {
        window.__kaneLive2D?.showToast?.("Rechargement PSD : " + err.message);
      } finally {
        btnReloadPsd.disabled = false;
      }
    });
  }

  if (btnForgeInpaint) {
    btnForgeInpaint.addEventListener("click", async () => {
      btnForgeInpaint.disabled = true;
      const old = btnForgeInpaint.textContent;
      btnForgeInpaint.textContent = "⏳ Forge BG...";
      try {
        const res = await fetch("/api/inpaint/forge", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ force: 0.30 }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.error || "Rebouchage Forge impossible");
        await window.__kaneLive2D?.loadProject?.(data.version || Date.now());
        window.__kaneLive2D?.showToast?.("Décor affiné par diffusion locale Forge/Anima ✓");
      } catch (err) {
        window.__kaneLive2D?.showToast?.("Forge BG : " + err.message);
      } finally {
        btnForgeInpaint.disabled = false;
        btnForgeInpaint.textContent = old;
      }
    });
  }

  // API propre pour suite-bridges.cjs de KaneApp
  window.__kaneLive2DHost = {
    openDossier,
    refreshProjectList,
    activeDossier: () => activeDossier,
  };

  // Initialisation + rafraîchissement après upload
  refreshProjectList();
  window.addEventListener("focus", () => refreshProjectList());
})();
