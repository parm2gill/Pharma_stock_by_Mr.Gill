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
        { key: "purchases", icon: "🛒", label: "Purchases" },
        { key: "sales", icon: "🧾", label: "Sales" },
        { key: "suppliers", icon: "🏢", label: "Suppliers" },
        { key: "reports", icon: "📈", label: "Reports" },
        { key: "users", icon: "👥", label: "Users" },
      ],
      dash: {},
      daily: {},
      quickSell: { open: false, q: "", selected: null, qty: 1, price: 0, customer: "" },
      backups: [],
      categories: [],
      medicines: [],
      inv: { q: "", category: "" },
      lots: [],
      allLots: [],
      stock: { q: "", status: "" },
      alerts: { expired: [], expiring: [], low_stock: [] },
      ledger: [],
      purchases: [],
      purModal: false,
      purForm: { purchase_date: today(), invoice_no: "", supplier_id: null, note: "", items: [] },
      sales: [],
      saleModal: false,
      saleForm: { sale_date: today(), customer_name: "", discount: 0, items: [] },
      saleDetail: null,
      suppliers: [],
      suppModal: false,
      suppForm: {},
      medModal: false,
      medForm: {},
      showLedger: false,
      showAdjust: false,
      adjust: { batch_id: null, new_quantity: 0, note: "" },
      showWriteoff: false,
      writeoff: { batch_id: null, quantity: 0, reason: "" },
      reportDefs: [
        { key: "stock", label: "Stock report", desc: "All lots with qty, expiry and value" },
        { key: "sales", label: "Sales report", desc: "Every sale line item (bill-wise)" },
        { key: "daily", label: "Today's sales", desc: "Only today's sale line items — end-of-day check" },
        { key: "purchases", label: "Purchases report", desc: "Every incoming purchase (stock in)" },
        { key: "expiry", label: "Expiry report", desc: "Expiry status of every lot (expired / 30d / 60d / safe)" },
        { key: "lowstock", label: "Low stock report", desc: "Items at or below reorder level" },
        { key: "movements", label: "Movement ledger", desc: "Every stock in/out transaction" },
      ],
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
      scanSaleQty: 1,
      scanSalePrice: 0,
      scanUnknown: false,
      scanUnknownCode: "",
      scanUnknownForm: { name: "", category: "", newCategory: "", price: 0, qty: 1, expiry: "" },
      importModal: false,
      saleLots: [],
      _reader: null,
    };
  },
  computed: {
    saleMedicines() {
      return this.medicines.filter((m) => m.stock_qty > 0);
    },
    saleTotal() {
      const raw = this.saleForm.items.reduce((s, it) => s + (it.quantity || 0) * (it.unit_price || 0), 0);
      return Math.max(0, raw - (this.saleForm.discount || 0));
    },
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
    showLedger(v) {
      if (v) this.loadLedger();
    },
    page(v) {
      if (v === "reports") this.loadBackups();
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
    available(mid) {
      const m = this.medicines.find((x) => x.id === mid);
      return m ? m.stock_qty : null;
    },
    salePrice(mid) {
      const m = this.medicines.find((x) => x.id === mid);
      return m ? m.price : 0;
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
    onSaleItemChange(i) {
      const it = this.saleForm.items[i];
      it.unit_price = this.salePrice(it.medicine_id);
      it.batch_id = null;
    },
    lotsFor(mid) {
      return this.saleLots.filter((l) => l.medicine_id === mid && l.quantity > 0 && (l.expiry_date || "9999") >= today());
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
    movementClass(t) {
      return { sale: "b-orange", purchase: "b-green", opening: "b-blue", adjustment: "b-yellow", writeoff: "b-red" }[t] || "b-gray";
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
      purchases: "_lpur",
      sales: "_lsale",
      suppliers: "_lsupp",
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
      this.allLots = rows.filter((l) => l.quantity > 0);
      this.lots = rows;
      this.alerts = await this.api("/api/stock/alerts");
    },
    async _lpur() {
      this.purchases = await this.api("/api/purchases");
    },
    async _lsale() {
      this.sales = await this.api("/api/sales");
    },
    async _lsupp() {
      this.suppliers = await this.api("/api/suppliers");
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
    // ---------- medicine ----------
    openMedicine(m) {
      this.newCategoryMode = false;
      this.newCategoryName = "";
      this.medForm = m
        ? { ...m }
        : { name: "", category: "", sku: "", unit: "unit", pack_size: "", reorder_level: 10, price: 0, purchase_price: 0, supplier_id: null, barcode: "", _add_qty: 0, _add_expiry: "" };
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
            body: { quantity: addQty, expiry_date: this.medForm._add_expiry || null, batch_ref: "", purchase_price: this.medForm.purchase_price },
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
    // ---------- purchases ----------
    openPurchase() {
      this.purForm = { purchase_date: today(), invoice_no: "", supplier_id: null, note: "", items: [{ medicine_id: null, quantity: 1, unit_cost: 0, expiry_date: null, batch_ref: "" }] };
      this.purModal = true;
    },
    async savePurchase() {
      try {
        const valid = this.purForm.items.filter((i) => i.medicine_id && i.quantity > 0);
        if (!valid.length) throw new Error("Add at least one item");
        const r = await this.api("/api/purchases", { method: "POST", body: { ...this.purForm, items: valid } });
        this.purModal = false;
        this.toast(`Purchase #${r.id} saved, stock added`);
        await this._lpur();
        await this._lstock();
        await this._ldash();
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    async delPurchase(p) {
      if (!confirm(`Delete purchase #${p.id}? Its stock will be removed.`)) return;
      await this.api(`/api/purchases/${p.id}`, { method: "DELETE" });
      this.toast("Purchase deleted, stock reversed");
      await this._lpur();
      await this._lstock();
      await this._ldash();
    },
    // ---------- sales ----------
    async openSale() {
      this.saleForm = { sale_date: today(), customer_name: "", discount: 0, items: [{ medicine_id: null, quantity: 1, unit_price: 0, batch_id: null }] };
      this.saleLots = await this.api("/api/stock/lots");
      this.saleModal = true;
    },
    async saveSale() {
      try {
        const valid = this.saleForm.items.map((i) => ({
          medicine_id: i.medicine_id,
          quantity: i.quantity,
          unit_price: i.unit_price,
          batch_id: i.batch_id || null,
        })).filter((i) => i.medicine_id && i.quantity > 0);
        if (!valid.length) throw new Error("Add at least one item");
        const r = await this.api("/api/sales", { method: "POST", body: { ...this.saleForm, items: valid } });
        this.saleModal = false;
        this.toast(`Sale #${r.id} saved: ${this.cur(r.total)} — stock updated`);
        this.saleLots = await this.api("/api/stock/lots");
        await this._lsale();
        await this._lstock();
        await this._ldash();
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    async delSale(s) {
      if (!confirm(`Delete sale #${s.id}? Stock will be returned.`)) return;
      await this.api(`/api/sales/${s.id}`, { method: "DELETE" });
      this.toast("Sale deleted, stock returned");
      await this._lsale();
      await this._lstock();
      await this._ldash();
    },
    async viewSale(s) {
      const r = await this.api(`/api/sales/${s.id}`);
      this.saleDetail = r;
    },
    // ---------- quick sell ----------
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
    // ---------- suppliers ----------
    openSupplier(s) {
      this.suppForm = s ? { ...s } : { name: "", contact_person: "", phone: "", email: "", address: "" };
      this.suppModal = true;
    },
    async saveSupplier() {
      try {
        if (this.suppForm.id) {
          await this.api(`/api/suppliers/${this.suppForm.id}`, { method: "PUT", body: this.suppForm });
        } else {
          await this.api("/api/suppliers", { method: "POST", body: this.suppForm });
        }
        this.suppModal = false;
        this.toast("Supplier saved");
        await this._lsupp();
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    async delSupplier(s) {
      if (!confirm(`Delete supplier ${s.name}?`)) return;
      await this.api(`/api/suppliers/${s.id}`, { method: "DELETE" });
      this.toast("Deleted");
      await this._lsupp();
    },
    // ---------- stock ops ----------
    async doAdjust() {
      try {
        if (!this.adjust.batch_id) throw new Error("Select a lot");
        await this.api("/api/stock/adjust", { method: "POST", body: this.adjust });
        this.showAdjust = false;
        this.toast("Quantity adjusted");
        await this._lstock();
        await this._ldash();
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    async doWriteoff() {
      try {
        if (!this.writeoff.batch_id || this.writeoff.quantity <= 0) throw new Error("Select a lot and quantity");
        await this.api("/api/stock/writeoff", { method: "POST", body: this.writeoff });
        this.showWriteoff = false;
        this.toast("Stock written off");
        await this._lstock();
        await this._ldash();
      } catch (e) {
        this.toast(e.message, "err");
      }
    },
    async loadLedger() {
      this.ledger = await this.api("/api/stock/ledger");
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
    async download(url) {
      const r = await fetch(url);
      if (!r.ok) return this.toast("Export failed", "err");
      const blob = await r.blob();
      const parts = url.split("/").filter(Boolean);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${parts[parts.length - 3] || "report"}.${parts[parts.length - 1]}`;
      a.click();
      URL.revokeObjectURL(a.href);
    },
    async uploadExcel(e) {
      const file = e.target.files[0];
      if (!file) return;
      if (!confirm("This will REPLACE all current stock with the Excel contents. Continue?")) {
        e.target.value = "";
        return;
      }
      const fd = new FormData();
      fd.append("file", file);
      const r = await fetch("/api/import", { method: "POST", body: fd });
      const j = await r.json();
      if (!r.ok) return this.toast(j.error || "Import failed", "err");
      this.importModal = false;
      this.toast(`Imported ${j.medicines} medicines, ${j.lots} lots`);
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
        this.scanSaleQty = 1;
        this.scanSalePrice = med.price || 0;
        this.scanMsg = "";
      } catch (e) {
        this.scanUnknownCode = code;
        this.scanUnknownForm = { name: "", category: "", newCategory: "", price: 0, qty: 1, expiry: "" };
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
    async addScannedToSale() {
      const qty = Number(this.scanSaleQty || 1);
      if (qty <= 0) return this.toast("Enter a quantity", "err");
      if (!this.saleLots.length) this.saleLots = await this.api("/api/stock/lots");
      this.saleForm.items.push({
        medicine_id: this.scanFound.id,
        quantity: qty,
        unit_price: Number(this.scanSalePrice || this.scanFound.price || 0),
        batch_id: null,
      });
      this.scanFound = null;
      await this.closeScan();
      this.saleModal = true;
      this.toast("Added to sale");
    },
    async createScannedMedicine() {
      const f = this.scanUnknownForm;
      const name = (f.name || "").trim();
      const category = f.category === "__new__" ? (f.newCategory || "").trim() : f.category;
      if (!name || !category) return this.toast("Name and category required", "err");
      try {
        const r = await this.api("/api/medicines", {
          method: "POST",
          body: { name, category, barcode: this.scanUnknownCode, price: f.price || 0, purchase_price: 0, unit: "unit", reorder_level: 10 },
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
    // ---------- init ----------
    async init() {
      await Promise.all([this._ldash(), this._linv(), this._lstock(), this._lpur(), this._lsale(), this._lsupp()]);
      await this.api("/api/categories").then((c) => (this.categories = c));
      if (this.user.role === "admin") await this._lusers();
    },
  },
  async mounted() {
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
