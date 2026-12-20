// Sidebar collapse (remembered), confirmation dialogs, loading buttons and toasts.
(function () {
  if (window.Chart) { Chart.defaults.maintainAspectRatio = false; Chart.defaults.font.family = '"Inter", system-ui, sans-serif';
    Chart.defaults.font.size = 12; Chart.defaults.color = "#64748b"; Chart.defaults.borderColor = "#eef2f7";
    Chart.defaults.plugins.legend.labels.usePointStyle = true; Chart.defaults.plugins.legend.labels.boxWidth = 8;
    Chart.defaults.elements.bar.borderRadius = 6; Chart.defaults.elements.arc.borderWidth = 2; Chart.defaults.elements.arc.borderColor = "#fff";
    Chart.defaults.plugins.tooltip.backgroundColor = "#0f172a"; Chart.defaults.plugins.tooltip.padding = 10; Chart.defaults.plugins.tooltip.cornerRadius = 8;
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) { Chart.defaults.animation = false; } }
  const body = document.body;
  if (localStorage.getItem("sidebar-collapsed") === "1") body.classList.add("sidebar-collapsed");
  document.querySelectorAll("[data-toggle-sidebar]").forEach(btn => btn.addEventListener("click", () => {
    if (window.innerWidth <= 768) { body.classList.toggle("sidebar-open"); return; }
    body.classList.toggle("sidebar-collapsed");
    localStorage.setItem("sidebar-collapsed", body.classList.contains("sidebar-collapsed") ? "1" : "0");
  }));

  const toast = Swal.mixin({ toast: true, position: "top-end", showConfirmButton: false, timer: 4500, timerProgressBar: true });
  document.querySelectorAll("#django-messages [data-level]").forEach(el => {
    const lvl = el.dataset.level;
    const icon = lvl === "error" ? "error" : (lvl === "warning" ? "warning" : (lvl === "success" ? "success" : "info"));
    if (icon === "error" || icon === "warning") {
      Swal.fire({ icon, title: icon === "error" ? "Action not completed" : "Please note", text: el.textContent.trim() });
    } else { toast.fire({ icon, title: el.textContent.trim() }); }
  });

  // Show or hide a password, and warn when Caps Lock is on
  document.querySelectorAll("[data-toggle-password]").forEach(btn => btn.addEventListener("click", () => {
    const input = document.querySelector(btn.dataset.togglePassword);
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    btn.setAttribute("aria-pressed", show ? "true" : "false");
    btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
    btn.querySelector("i").className = show ? "bi bi-eye-slash" : "bi bi-eye";
    input.focus();
  }));
  const caps = document.querySelector("[data-caps-warning]");
  if (caps) document.querySelectorAll("input[type=password]").forEach(i => ["keydown", "keyup"].forEach(ev =>
    i.addEventListener(ev, e => { if (e.getModifierState) caps.classList.toggle("show", e.getModifierState("CapsLock")); })));
  // Sign-in form: highlight empty fields instead of sending an empty form
  document.querySelectorAll("[data-auth-form]").forEach(form => form.addEventListener("submit", e => {
    let ok = true;
    form.querySelectorAll("input[required]").forEach(i => { const empty = !i.value.trim(); i.classList.toggle("is-invalid", empty); if (empty) ok = false; });
    if (!ok) { e.preventDefault(); e.stopImmediatePropagation(); form.querySelector(".is-invalid").focus(); }
  }, true));

  function setLoading(form) {
    form.querySelectorAll("button[type=submit]").forEach(b => {
      b.disabled = true;
      b.dataset.originalHtml = b.innerHTML;
      b.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>' + (b.dataset.loadingText || "Working…");
    });
  }

  document.querySelectorAll("form").forEach(form => form.addEventListener("submit", e => {
    const submitter = e.submitter;
    const message = (submitter && submitter.dataset.confirm) || form.dataset.confirm;
    if (message && !form.dataset.confirmed) {
      e.preventDefault();
      Swal.fire({ icon: "question", title: "Are you sure?", text: message, showCancelButton: true,
                  confirmButtonText: (submitter && submitter.dataset.confirmLabel) || "Yes, continue" })
        .then(r => {
          if (!r.isConfirmed) return;
          form.dataset.confirmed = "1";
          if (submitter && submitter.name) {
            const h = document.createElement("input"); h.type = "hidden"; h.name = submitter.name; h.value = submitter.value; form.appendChild(h);
          }
          setLoading(form); form.submit();
        });
      return;
    }
    setLoading(form);
  }));

  // Live final = CAT + SA on the mark entry grid
  document.querySelectorAll("tr[data-mark-row]").forEach(row => {
    const cat = row.querySelector("[data-cat]"), sa = row.querySelector("[data-sa]"), fin = row.querySelector("[data-final]");
    const upd = () => {
      const c = parseFloat(cat.value), s = parseFloat(sa.value);
      const ok = !isNaN(c) && !isNaN(s) && c >= 0 && c <= 40 && s >= 0 && s <= 60;
      fin.textContent = ok ? (c + s).toFixed(1) : "—";
      cat.classList.toggle("is-invalid", cat.value !== "" && (isNaN(c) || c < 0 || c > 40));
      sa.classList.toggle("is-invalid", sa.value !== "" && (isNaN(s) || s < 0 || s > 60));
    };
    if (cat && sa) { cat.addEventListener("input", upd); sa.addEventListener("input", upd); upd(); }
  });

  // New accounts: show the username that will be made from the last name (the server makes the final one).
  document.querySelectorAll("[data-username-preview]").forEach(box => {
    const last = box.closest("form").querySelector("input[name=last_name]");
    if (!last) return;
    const upd = () => {
      const base = last.value.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]/g, "");
      box.hidden = !base;
      box.querySelector("[data-username-value]").textContent = base;
    };
    last.addEventListener("input", upd); upd();
  });

  // Sign-in: besides the browser's own "Save password?" offer (the fields carry autocomplete="username"
  // and "current-password"), browsers with the Credential Management API are asked to save the login
  // only after the server accepted it, so a wrong password is never offered for saving.
  document.querySelectorAll("form[data-auth-form]").forEach(form => {
    if (!("PasswordCredential" in window) || !window.isSecureContext || !navigator.credentials) return;
    form.addEventListener("submit", async e => {
      if (e.defaultPrevented) return;  // empty fields were caught first
      e.preventDefault();
      const user = form.querySelector("input[name=username]"), pass = form.querySelector("input[name=password]");
      try {
        const res = await fetch(form.action, { method: "POST", body: new FormData(form), credentials: "same-origin" });
        const loginPath = new URL(form.action, location.href).pathname;
        if (res.redirected && new URL(res.url).pathname !== loginPath) {
          try {
            await navigator.credentials.store(new PasswordCredential({ id: user.value.trim(), password: pass.value, name: user.value.trim() }));
          } catch (err) { /* the person declined, or the browser does not save here */ }
          location.assign(res.url);
          return;
        }
        // Wrong details: show the page the server sent back, with its error message.
        const html = await res.text();
        document.open(); document.write(html); document.close();
      } catch (err) {
        form.submit();  // network trouble: fall back to the plain form
      }
    });
  });
})();
