const { createApp } = Vue;

const app = createApp({
  data() {
    return {
      user: null,
      loginForm: { username: "admin", password: "" },
      logging: false,
      loginError: "",
      page: "dashboard",
      menu: [
        { key: "dashboard", icon: "📊", label: "Dashboard" },
        { key: "inventory", icon: "💊", label: "Inventory" },
        { key: "stock", icon: "📦", label: "Stock & Lots" },
        { key: "reports", icon: "📈", label: "Reports" },
        { key: "users", icon: "👥", label: "Users" },
      ],
      dash: {},
      daily: {},
      backups: [],
      categories: [],
      medicines: [],
      inv: { q: "", category: "" },
      lots: [],
      stock: { q: "", status: "" },
      alerts: { expired: [], expiring: [], low_stock: [] },
      medModal: false,
      medForm: {},
      reportDefs: [
        { key: "stock", label: "Stock report", desc: "All lots with opening and balance remaining" },
        { key: "expiry", label: "Expiry report", desc: "Expiry status of every lot (expired / 30d / 60d / safe)" },
        { key: "lowstock", label: "Low stock report", desc: "Items at or below reorder level" },
        { key: "movements", label: "Movement ledger", desc: "Every stock in/out transaction" },
      ],
      reportStart: "",
      reportEnd: "",
      users: [],
      userModal: false,
      userForm: { username: "", password: "", full_name: "", role: "cashier" },
      toasts: [],
      toastId: 0,
      newCategoryMode: false,
      newCategoryName: "",
      scanModal: false,
      scanMode: "inventory",
      manualBarcode: "",
      scanMsg: "",
      scanFound: null,
      scanAddQty: 1,
      scanAddExpiry: "",
      scanAddBatch: "",
      scanUnknown: false,
      scanUnknownCode: "",
      scanUnknownForm: { name: "", category: "", newCategory: "", qty: 1, expiry: "" },
      importModal: false,
      quickSell: { open: false, q: "", selected: null, qty: 1, price: 0, customer: "" },
      _reader: null,
      gdrive: { connected: false, email: null, credentials: false },
      gdriveBackups: [],
    };
  },
  computed: {
    menuItems() {
      return this.user && this.user.role !== "admin"
        ? this.menu.filter((m) => m.key !== "users")
        : this.menu;
    },
    quickResults() {
      if (!this.quickSell.open || !this.quickSell.q.trim()) return [];
      const q = this.quickSell.q.trim().toLowerCase();
      return this.medicines.filter((m) => m.stock_qty > 0 && m.name.toLowerCase().includes(q)).slice(0, 8);
    },
    netToday() {
      let inQ = 0, outQ = 0;
      for (const m of this.daily.movements || []) {
        if (m.qty > 0) inQ += m.qty;
        else outQ += -m.qty;
      }
      return Math.round((inQ - outQ) * 10) / 10;
    },
  },
  watch: {
    medModal(v) {
      if (!v && this.page === "stock") this.loadStockData();
    },
    page(v) {
      if (v === "reports") {
        this.loadBackups();
        if (this.user && this.user.role === "admin" && this.gdrive.connected) this.loadGDriveBackups();
      }
    },
  },
  methods: {
    // ---------- helpers ----------
    fmt(n) {
      const x = Number(n);
      return Number.isInteger(x) ? x.toString() : x.toFixed(1);
    },
    cur(n) {
      return "₹" + Number(n || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 });
    },
    catPct(q) {
      const max = Math.max(...this.dash.category_stock.map((c) => c.qty), 1);
      return Math.round((q / max) * 100);
    },
    // ---------- navigation with filters ----------
    async goPage(page, status, category) {
      if (page === "stock") {
        this.stock.status = status || "";
        this.stock.q = "";
      } else if (page === "inventory") {
        this.inv.category = category || "";
        this.inv.q = "";
      }
      this.page = page;
      const loader = this.loaders[page];
      if (loader) {
        try {
          await this[loader]();
        } catch (e) {
          if (this.user) this.toast(e.message, "err");
        }
      }
    },
    onCategoryChange() {
      if (this.medForm.category === "__new__") {
        this.newCategoryMode = true;
        this.medForm.category = "";
      } else {
        this.newCategoryMode = false;
      }
    },
    lotClass(l) {
      if (!l.expiry_date) return "b-gray";
      const d = new Date(l.expiry_date);
      const now = Date.now();
      const diff = (d.getTime() - now) / 86400000;
      if (diff < 0) return "b-red";
      if (diff <= 30) return "b-orange";
      if (diff <= 60) return "b-yellow";
      return "b-green";
    },
    lotLabel(l) {
      if (!l.expiry_date) return "No expiry";
      const d = new Date(l.expiry_date);
      const diff = (d.getTime() - Date.now()) / 86400000;
      if (diff < 0) return "EXPIRED";
      if (diff <= 30) return `${Math.ceil(diff)}d left`;
      if (diff <= 60) return `${Math.ceil(diff)}d left`;
      return "ok";
    },
    toast(msg, type = "ok") {
      const id = ++this.toastId;
      this.toasts.push({ id, msg, type });
      setTimeout(() => (this.toasts = this.toasts.filter((t) => t.id !== id)), 3200);
    },
    // ---------- auth ----------
    async doLogin() {
      this.logging = true;
      this.loginError = "";
      try {
        const r = await fetch("/api/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(this.loginForm),
        });
        const j = await r.json();
        if (!r.ok) throw new Error(j.error || "Login failed");
        this.user = j;
        this.init();
      } catch (e) {
        this.loginError = e.message;
      } finally {
        this.logging = false;
      }
    },
    async logout() {
      await fetch("/api/logout", { method: "POST" });
      this.user = null;
      this.page = "dashboard";
    },
    // ---------- api helper ----------
    async api(url, opts = {}) {
      const headers = opts.headers || {};
      if (opts.body && typeof opts.body !== "string") {
        headers["Content-Type"] = "application/json";
        opts.body = JSON.stringify(opts.body);
      }
      const r = await fetch(url, { ...opts, headers });
      if (r.status === 401) {
        this.user = null;
        throw new Error("Session expired");
      }
      const ct = r.headers.get("content-type") || "";
      const j = ct.includes("json") ? await r.json() : {};
      if (!r.ok) throw new Error(j.error || "Request failed");
      return j;
    },
    // ---------- navigation ----------
    async go(p) {
      if (p === "users" && this.user.role !== "admin") {
        this.toast("Admin access required", "err");
        return;
      }
      this.page = p;
      if (this.loaders[p]) {
        try {
          await this.loaders[p]();
        } catch (e) {
          if (this.user) this.toast(e.message, "err");
        }
      }
    },
    // ---------- loaders ----------
    loaders: {
      dashboard: "_ldash",
      inventory: "_linv",
      stock: "_lstock",
      users: "_lusers",
    },
    async _ldash() {
      const [d, day] = await Promise.all([this.api("/api/dashboard"), this.api("/api/daily")]);
      this.dash = d;
      this.daily = day;
    },
    async _linv() {
      const params = new URLSearchParams();
      if (this.inv.q) params.set("q", this.inv.q);
      if (this.inv.category) params.set("category", this.inv.category);
      this.medicines = await this.api("/api/medicines?" + params);
    },
    async _lstock() {
      const params = new URLSearchParams();
      if (this.stock.q) params.set("q", this.stock.q);
      if (this.stock.status) params.set("status", this.stock.status);
      const rows = await this.api("/api/stock/lots?" + params);
      this.lots = rows;
      this.alerts = await this.api("/api/stock/alerts");
      this.$nextTick(() => this.renderCharts());
    },
    async _lusers() {
      this.users = await this.api("/api/users");
    },
    async loadInventory() {
      await this._linv();
    },
    async loadStockData() {
      await this._lstock();
    },
    // ---------- stock charts ----------
    renderCharts() {
      const catCanvas = document.getElementById("catChart");
      const expCanvas = document.getElementById("expChart");
      if (!catCanvas || !expCanvas) return;
      if (typeof Chart === "undefined") return this.renderBars();
      try {
        if (this._catChart) this._catChart.destroy();
        if (this._expChart) this._expChart.destroy();
        const cats = {};
        const exp = { safe: 0, expiring: 0, expired: 0 };
        const today = new Date();
        today.setHours(0, 0, 0, 0);
        const in60 = new Date(today.getTime() + 60 * 86400000);
        for (const l of this.lots) {
          if (l.quantity <= 0) continue;
          cats[l.category] = (cats[l.category] || 0) + l.quantity;
          if (!l.expiry_date) {
            exp.safe += l.quantity;
          } else {
            const d = new Date(l.expiry_date + "T00:00:00");
            if (d < today) exp.expired += l.quantity;
            else if (d <= in60) exp.expiring += l.quantity;
            else exp.safe += l.quantity;
          }
        }
        this.hideBars();
        const catEntries = Object.entries(cats).sort((a, b) => b[1] - a[1]).slice(0, 10);
        this._catChart = new Chart(catCanvas, {
          type: "bar",
          data: {
            labels: catEntries.map(([k]) => k),
            datasets: [{ label: "Units", data: catEntries.map(([, v]) => v), backgroundColor: "#3b82f6", borderRadius: 6 }],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { display: false } },
            scales: {
              y: { beginAtZero: true, grid: { color: "#1e293b" }, ticks: { color: "#94a3b8" } },
              x: { grid: { display: false }, ticks: { color: "#94a3b8" } },
            },
          },
        });
        this._expChart = new Chart(expCanvas, {
          type: "doughnut",
          data: {
            labels: ["Safe", "Expiring <60d", "Expired"],
            datasets: [{ data: [exp.safe, exp.expiring, exp.expired], backgroundColor: ["#22c55e", "#f59e0b", "#ef4444"], borderWidth: 0 }],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { position: "bottom", labels: { color: "#94a3b8" } } },
          },
        });
      } catch (e) {
        this.renderBars();
      }
    },
    hideBars() {
      const catBox = document.getElementById("catBars");
      const expBox = document.getElementById("expBars");
      const catCanvas = document.getElementById("catChart");
      const expCanvas = document.getElementById("expChart");
      if (catBox) catBox.style.display = "none";
      if (expBox) expBox.style.display = "none";
      if (catCanvas) catCanvas.style.display = "";
      if (expCanvas) expCanvas.style.display = "";
    },
    renderBars() {
      const catBox = document.getElementById("catBars");
      const expBox = document.getElementById("expBars");
      const catCanvas = document.getElementById("catChart");
      const expCanvas = document.getElementById("expChart");
      if (!catBox || !expBox) return;
      if (catCanvas) catCanvas.style.display = "none";
      if (expCanvas) expCanvas.style.display = "none";
      catBox.style.display = "";
      expBox.style.display = "";
      const cats = {};
      const exp = { safe: 0, expiring: 0, expired: 0 };
      const today = new Date();
      today.setHours(0, 0, 0, 0);
      const in60 = new Date(today.getTime() + 60 * 86400000);
      for (const l of this.lots) {
        if (l.quantity <= 0) continue;
        cats[l.category] = (cats[l.category] || 0) + l.quantity;
        if (!l.expiry_date) {
          exp.safe += l.quantity;
        } else {
          const d = new Date(l.expiry_date + "T00:00:00");
          if (d < today) exp.expired += l.quantity;
          else if (d <= in60) exp.expiring += l.quantity;
          else exp.safe += l.quantity;
        }
      }
      const entries = Object.entries(cats).sort((a, b) => b[1] - a[1]);
      const max = Math.max(...entries.map((e) => e[1]), 1);
      catBox.innerHTML = entries.length
        ? entries.map(([k, v]) => `
            <div class="bar" style="margin-bottom:8px">
              <span style="width:130px;font-size:13px">${k}</span>
              <span class="track"><span class="fill" style="width:${Math.round((v / max) * 100)}%"></span></span>
              <span style="width:70px;text-align:right;font-size:13px" class="muted">${this.fmt(v)}</span>
            </div>`).join("")
        : '<div class="empty">No stock data</div>';
      const total = exp.safe + exp.expiring + exp.expired || 1;
      const rows = [["Safe", exp.safe, "#22c55e"], ["Expiring <60d", exp.expiring, "#f59e0b"], ["Expired", exp.expired, "#ef4444"]].filter((r) => r[1] > 0);
      expBox.innerHTML = rows.length
        ? rows.map(([label, val, color]) => `
            <div class="bar" style="margin-bottom:8px">
              <span style="width:130px;font-size:13px">${label}</span>
              <span class="track"><span class="fill" style="width:${Math.round((val / total) * 100)}%;background:${color}"></span></span>
              <span style="width:70px;text-align:right;font-size:13px" class="muted">${this.fmt(val)}</span>
            </div>`).join("")
        : '<div class="empty">No stock data</div>';
    },
    // ---------- medicine ----------
    openMedicine(m) {
      this.newCategoryMode = false;
      this.newCategoryName = "";
      this.medForm = m
        ? { ...m }
        : { name: "", category: "", barcode: "", _add_qty: 0, _add_expiry: "" };
      this.medModal = true;
    },
    async saveMedicine() {
      try {
        if (this.newCategoryName) this.medForm.category = this.newCategoryName;
        const body = { ...this.medForm };
        delete body._add_qty;
        delete body._add_expiry;
        let mid = this.medForm.id;
        if (mid) {
          await this.api(`/api/medicines/${mid}`, { method: "PUT", body });
        } else {
          const r = await this.api("/api/medicines", { method: "POST", body });
          mid = r.id;
        }
        const addQty = Number(this.medForm._add_qty || 0);
        if (mid && addQty > 0) {
          await this.api(`/api/medicines/${mid}/batches`, {
            method: "POST",
            body: { quantity: addQty, expiry_date: this.medForm._add_expiry || null, batch_ref: "" },
          });
        }
        this.medModal = false;
        this.toast("Medicine saved");
        await this._linv();
        await this._lstock();
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    async delMedicine(m) {
      if (!confirm(`Delete ${m.name}? This also removes its lots.`)) return;
      await this.api(`/api/medicines/${m.id}`, { method: "DELETE" });
      this.toast("Deleted");
      await this._linv();
    },
    // ---------- backups ----------
    async loadBackups() {
      try {
        this.backups = await this.api("/api/backups");
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    async backupNow() {
      try {
        const j = await this.api("/api/backup", { method: "POST" });
        this.toast(j.message || "Backup created");
        await this.loadBackups();
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    kb(n) {
      return (n / 1024).toFixed(1) + " KB";
    },
    // ---------- google drive sync ----------
    async loadGDriveStatus() {
      try {
        this.gdrive = await this.api("/api/sync/status");
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    async connectGDrive() {
      try {
        const j = await this.api("/api/sync/connect", { method: "POST" });
        if (j.error) {
          this.toast(j.error, "err");
          return;
        }
        this.toast("Browser opened — sign in to Google and authorize. Then come back here.");
        this._pollGDriveAuth();
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    _pollGDriveAuth() {
      const poll = async () => {
        try {
          const st = await this.api("/api/sync/status");
          if (st.connected) {
            this.gdrive = st;
            this.toast("Connected to Google Drive!");
            this.loadGDriveBackups();
            return;
          }
          if (st.auth_error) {
            this.toast("Auth failed: " + st.auth_error, "err");
            return;
          }
          setTimeout(poll, 2000);
        } catch (e) {
          setTimeout(poll, 3000);
        }
      };
      poll();
    },
    async disconnectGDrive() {
      if (!confirm("Disconnect from Google Drive?")) return;
      try {
        await this.api("/api/sync/disconnect", { method: "POST" });
        this.toast("Disconnected from Google Drive");
        this.gdrive = { connected: false, email: null, credentials: false };
        this.gdriveBackups = [];
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    async uploadToGDrive() {
      try {
        this.toast("Creating backup and uploading...", "ok");
        const j = await this.api("/api/sync/upload", { method: "POST" });
        this.toast(j.message || "Uploaded to Google Drive");
        await this.loadBackups();
        await this.loadGDriveBackups();
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    async loadGDriveBackups() {
      if (!this.gdrive.connected) return;
      try {
        this.gdriveBackups = await this.api("/api/sync/backups");
      } catch (e) {
        this.gdriveBackups = [];
      }
    },
    async downloadFromGDrive(backup) {
      if (!confirm(`Restore from ${backup.name}? This will replace your current database. A backup will be saved first.`)) return;
      try {
        const j = await this.api("/api/sync/download", { method: "POST", body: { file_id: backup.id } });
        this.toast(j.message || "Restored from Google Drive");
        window.location.reload();
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    async deleteGDriveBackup(backup) {
      if (!confirm(`Delete ${backup.name} from Google Drive?`)) return;
      try {
        await this.api("/api/sync/delete", { method: "POST", body: { file_id: backup.id } });
        this.toast("Deleted from Google Drive");
        await this.loadGDriveBackups();
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    // ---------- users ----------
    openUser() {
      this.userForm = { username: "", password: "", full_name: "", role: "cashier" };
      this.userModal = true;
    },
    async saveUser() {
      try {
        await this.api("/api/users", { method: "POST", body: this.userForm });
        this.userModal = false;
        this.toast("User added");
        await this._lusers();
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    async delUser(u) {
      if (!confirm(`Delete user ${u.username}?`)) return;
      await this.api(`/api/users/${u.id}`, { method: "DELETE" });
      this.toast("Deleted");
      await this._lusers();
    },
    // ---------- reports ----------
    reportUrl(key, fmt) {
      let u = `/api/reports/${key}/${fmt}`;
      const p = new URLSearchParams();
      if (this.reportStart) p.set("start", this.reportStart);
      if (this.reportEnd) p.set("end", this.reportEnd);
      const qs = p.toString();
      if (qs) u += "?" + qs;
      return u;
    },
    clearReportDates() {
      this.reportStart = "";
      this.reportEnd = "";
    },
    async download(url) {
      const r = await fetch(url);
      if (!r.ok) return this.toast("Export failed", "err");
      const blob = await r.blob();
      const parts = url.split("?")[0].split("/").filter(Boolean);
      const fmt = parts[parts.length - 1];
      const type = parts[parts.length - 2] || "report";
      const ext = fmt === "excel" ? "xlsx" : fmt;
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${type}_report.${ext}`;
      a.click();
      URL.revokeObjectURL(a.href);
    },
    async uploadExcel(e) {
      const file = e.target.files[0];
      if (!file) return;
      if (!confirm("This will ADD new medicines and UPDATE existing stock quantities from the Excel. Existing sales, purchases and suppliers are kept. Continue?")) {
        e.target.value = "";
        return;
      }
      const fd = new FormData();
      fd.append("file", file);
      const r = await fetch("/api/import", { method: "POST", body: fd });
      const j = await r.json();
      if (!r.ok) return this.toast(j.error || "Import failed", "err");
      this.importModal = false;
      let msg = `Added ${j.added} medicines, ${j.lots} lots · updated ${j.updated} medicines (${j.updated_lots} lots)`;
      if (j.skipped && j.skipped.length) msg += ` · ${j.skipped.length} sheet(s) skipped`;
      if (j.backup) msg += ` · backup: ${j.backup}`;
      this.toast(msg);
      await this._ldash();
      await this._linv();
      await this._lstock();
      e.target.value = "";
    },
    openImportModal() {
      this.importModal = true;
    },
    // ---------- barcode scanner ----------
    async startScan(mode) {
      if (typeof Html5Qrcode === "undefined") {
        this.toast("Scanner library failed to load — check internet connection", "err");
        return;
      }
      this.scanMode = mode;
      this.scanMsg = "";
      this.scanFound = null;
      this.scanUnknown = false;
      this.manualBarcode = "";
      this.scanModal = true;
      await this.$nextTick();
      const reader = new Html5Qrcode("reader");
      this._reader = reader;
      try {
        await reader.start(
          { facingMode: "environment" },
          { fps: 10, qrbox: { width: 250, height: 250 } },
          (text) => this.lookupBarcode(text.trim()),
          () => {}
        );
      } catch (e) {
        this.scanMsg = "Camera unavailable — type the barcode below instead.";
      }
    },
    async closeScan() {
      if (this._reader) {
        try {
          await this._reader.stop();
          this._reader.clear();
        } catch (e) {}
        this._reader = null;
      }
      this.scanModal = false;
    },
    async lookupBarcode(code) {
      code = (code || "").trim();
      if (!code) return;
      try {
        const med = await this.api(`/api/barcode/${encodeURIComponent(code)}`);
        this.scanFound = med;
        this.scanAddQty = 1;
        this.scanAddExpiry = "";
        this.scanAddBatch = "";
        this.scanMsg = "";
      } catch (e) {
        this.scanUnknownCode = code;
        this.scanUnknownForm = { name: "", category: "", newCategory: "", qty: 1, expiry: "" };
        this.scanUnknown = true;
      }
    },
    async addStockToScanned() {
      const qty = Number(this.scanAddQty || 0);
      if (qty <= 0) return this.toast("Enter a quantity", "err");
      const medName = this.scanFound.name;
      await this.api(`/api/medicines/${this.scanFound.id}/batches`, {
        method: "POST",
        body: { quantity: qty, expiry_date: this.scanAddExpiry || null, batch_ref: this.scanAddBatch || "" },
      });
      this.scanFound = null;
      this.toast(`Added ${qty} units to ${medName}`);
      await this._linv();
      await this._lstock();
      await this._ldash();
    },
    async createScannedMedicine() {
      const f = this.scanUnknownForm;
      const name = (f.name || "").trim();
      const category = f.category === "__new__" ? (f.newCategory || "").trim() : f.category;
      if (!name || !category) return this.toast("Name and category required", "err");
      try {
        const r = await this.api("/api/medicines", {
          method: "POST",
          body: { name, category, barcode: this.scanUnknownCode },
        });
        const qty = Number(f.qty || 0);
        if (qty > 0) {
          await this.api(`/api/medicines/${r.id}/batches`, {
            method: "POST",
            body: { quantity: qty, expiry_date: f.expiry || null, batch_ref: "" },
          });
        }
        this.scanUnknown = false;
        this.scanFound = null;
        this.toast(`${name} created with barcode`);
        await this._linv();
        await this._lstock();
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    // ---------- quick sell ----------
    available(mid) {
      const m = this.medicines.find((x) => x.id === mid);
      return m ? m.stock_qty : null;
    },
    openQuickSell() {
      this.quickSell = { open: true, q: "", selected: null, qty: 1, price: 0, customer: "" };
      this.$nextTick(() => {
        const el = this.$refs.qsInput;
        if (el) el.focus();
      });
    },
    quickSelect(m) {
      this.quickSell.selected = m;
      this.quickSell.qty = 1;
      this.quickSell.price = m.price || 0;
    },
    quickPickFirst() {
      if (!this.quickSell.selected && this.quickResults.length) this.quickSelect(this.quickResults[0]);
    },
    async quickSellNext(closeAfter = false) {
      try {
        const s = this.quickSell;
        if (!s.selected) return this.toast("Search and pick a medicine", "err");
        const qty = Number(s.qty || 0);
        if (qty <= 0) return this.toast("Enter a quantity", "err");
        if (qty > s.selected.stock_qty) return this.toast(`Only ${s.selected.stock_qty} in stock`, "err");
        const r = await this.api("/api/sales", {
          method: "POST",
          body: {
            sale_date: today(),
            customer_name: s.customer || "",
            discount: 0,
            items: [{ medicine_id: s.selected.id, quantity: qty, unit_price: s.price, batch_id: null }],
          },
        });
        this.toast(`Sold ${qty} × ${s.selected.name} — ${this.cur(r.total)}`);
        await this._linv();
        await this._lstock();
        await this._ldash();
        if (closeAfter) {
          s.open = false;
        } else {
          s.q = "";
          s.selected = null;
          s.qty = 1;
          s.customer = "";
          this.$nextTick(() => {
            const el = this.$refs.qsInput;
            if (el) el.focus();
          });
        }
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    // ---------- init ----------
    async init() {
      await Promise.all([this._ldash(), this._linv(), this._lstock()]);
      await this.api("/api/categories").then((c) => (this.categories = c));
      if (this.user.role === "admin") {
        await this._lusers();
        await this.loadGDriveStatus();
      }
    },
  },
  async mounted() {
    if (typeof Chart !== "undefined") Chart.defaults.color = "#94a3b8";
    try {
      const r = await fetch("/api/me");
      const j = await r.json();
      if (j.user) {
        this.user = j.user;
        await this.init();
      }
    } catch (e) {
      // stay on login
    }
  },
});

function today() {
  const d = new Date();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${m}-${day}`;
}

app.mount("#app");
