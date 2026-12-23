(() => {
  // ../upande_webstore/upande_webstore/public/js/webstore.bundle.ts
  window.__wsTrack = false;
  var sitePath = (path) => {
    var _a;
    return (((_a = document.querySelector("[data-ws-prefix]")) == null ? void 0 : _a.dataset.wsPrefix) || "") + path;
  };
  (() => {
    const call = (method, args) => {
      var _a;
      return fetch(`/api/method/${method}`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Frappe-CSRF-Token": ((_a = window.frappe) == null ? void 0 : _a.csrf_token) || ""
        },
        body: JSON.stringify(args || {})
      }).then(async (r) => {
        var _a2;
        const data = await r.json();
        if (!r.ok) {
          const server = JSON.parse(data._server_messages || "[]").map((m) => {
            try {
              return JSON.parse(m).message;
            } catch (e) {
              return m;
            }
          });
          throw new Error(server.join(" ") || "Request failed");
        }
        if (!/\.(get_|search|list_)|get_cart|get_wishlist/.test(method))
          (_a2 = window.__wsForget) == null ? void 0 : _a2.call(window);
        return data.message;
      });
    };
    const isGuest = () => {
      var _a;
      return !window.frappe || ((_a = window.frappe.session) == null ? void 0 : _a.user) === "Guest" || !window.frappe.csrf_token;
    };
    const toLogin = () => window.location.href = `/login?redirect-to=${encodeURIComponent(window.location.pathname)}`;
    const money = (amount, currency) => `${currency || ""} ${Number(amount).toLocaleString(void 0, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`.trim();
    const esc = (value) => value.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
    function toaster() {
      let el = document.getElementById("ws-toaster");
      if (!el) {
        el = document.createElement("div");
        el.id = "ws-toaster";
        document.body.appendChild(el);
      }
      return el;
    }
    const toast = (message, error) => {
      const el = document.createElement("div");
      el.className = `ws-toast ${error ? "err" : "ok"}`;
      el.innerHTML = `<span class="ws-toast-ico">${error ? "\u2715" : "\u2713"}</span><span>${esc(message)}</span>`;
      toaster().appendChild(el);
      requestAnimationFrame(() => el.classList.add("show"));
      setTimeout(() => {
        el.classList.remove("show");
        setTimeout(() => el.remove(), 250);
      }, 3600);
    };
    async function refreshCartBadge() {
      const badge = document.getElementById("webstore-cart-badge");
      if (!badge || isGuest())
        return;
      try {
        const count = await call("upande_webstore.api.cart.get_cart_count");
        badge.textContent = count > 0 ? String(count) : "";
      } catch (e) {
      }
    }
    const drawer = () => document.getElementById("ws-cart-drawer");
    function renderCart(cart) {
      const body = document.getElementById("ws-drawer-body");
      const foot = document.getElementById("ws-drawer-foot");
      if (!body || !foot)
        return;
      if (!cart.items.length) {
        body.innerHTML = `<div class="ws-drawer-empty">\u{1F9FA}<p>Your basket is empty.</p><a class="btn btn-primary btn-sm" href="${sitePath("/store")}">Browse the store</a></div>`;
        foot.innerHTML = "";
        return;
      }
      body.innerHTML = cart.items.map((line) => `
			<div class="ws-drawer-line" data-item="${esc(line.item_code)}" data-spec="${esc(line.specification || "")}">
				<div class="ws-drawer-line-main">
					<a href="${line.route ? "/" + esc(line.route) : "#"}" class="ws-drawer-title">${esc(line.web_title)}</a>
					<span class="ws-sku">${esc(line.specification ? line.specification : line.item_code)}</span>
				</div>
				<div class="ws-drawer-line-controls">
					<button class="ws-step" data-ws-step="-1" aria-label="Decrease">\u2212</button>
					<span class="ws-step-qty">${line.qty}</span>
					<button class="ws-step" data-ws-step="1" aria-label="Increase">+</button>
					<button class="ws-step ws-step-remove" data-ws-remove aria-label="Remove">\u2715</button>
				</div>
				<div class="ws-drawer-line-amount">${money(line.amount, cart.currency)}</div>
			</div>`).join("");
      foot.innerHTML = `
			<div class="ws-drawer-total"><span>Subtotal</span><strong>${money(cart.total, cart.currency)}</strong></div>
			<a href="${sitePath("/cart")}" class="ws-drawer-checkout">Checkout \u2192</a>`;
    }
    async function openCart() {
      if (isGuest())
        return toLogin();
      const dialog = drawer();
      if (!dialog)
        return;
      if (!dialog.open)
        dialog.showModal();
      try {
        renderCart(await call("upande_webstore.api.cart.get_cart"));
      } catch (e) {
        toast(e.message, true);
      }
    }
    async function stepQty(line, delta) {
      var _a;
      const current = parseFloat(((_a = line.querySelector(".ws-step-qty")) == null ? void 0 : _a.textContent) || "0");
      try {
        const cart = await call("upande_webstore.api.cart.update_qty", {
          item_code: line.getAttribute("data-item"),
          specification: line.getAttribute("data-spec") || null,
          qty: current + delta
        });
        renderCart(cart);
        refreshCartBadge();
      } catch (e) {
        toast(e.message, true);
      }
    }
    const palette = () => document.getElementById("ws-palette");
    let debounceTimer;
    let activeIndex = -1;
    function openPalette() {
      const dialog = palette();
      if (!dialog)
        return;
      if (!dialog.open)
        dialog.showModal();
      const input = dialog.querySelector("#ws-palette-input");
      input == null ? void 0 : input.focus();
      input == null ? void 0 : input.select();
    }
    function renderHits(hits) {
      const list = document.getElementById("ws-palette-results");
      if (!list)
        return;
      activeIndex = hits.length ? 0 : -1;
      if (!hits.length) {
        list.innerHTML = `<div class="ws-palette-empty">Nothing fresh under that name \u2014 try \u201Croses\u201D or \u201Cspray\u201D.</div>`;
        return;
      }
      list.innerHTML = hits.map((hit, index) => `
			<a class="ws-palette-hit${index === 0 ? " active" : ""}" href="/${esc(hit.route)}" data-index="${index}">
				<span class="ws-palette-thumb">${hit.image ? `<img src="${esc(hit.image)}" alt="">` : "\u{1F33F}"}</span>
				<span class="ws-palette-hit-main">
					<span class="ws-palette-hit-title">${esc(hit.web_title)}</span>
					<span class="ws-sku">${esc(hit.category || "")}</span>
				</span>
				<span class="ws-palette-hit-side">${hit.rate != null ? money(hit.rate, hit.currency) : ""}${hit.in_stock ? "" : `<em>out of stock</em>`}</span>
			</a>`).join("");
    }
    function movePalette(delta) {
      const hits = [...document.querySelectorAll(".ws-palette-hit")];
      if (!hits.length)
        return;
      activeIndex = (activeIndex + delta + hits.length) % hits.length;
      hits.forEach((hit, index) => hit.classList.toggle("active", index === activeIndex));
      hits[activeIndex].scrollIntoView({ block: "nearest" });
    }
    function showStock(s) {
      const most = Math.max(0, Math.floor(s.qty || 0));
      document.querySelectorAll(`[data-webstore-add-to-cart="${CSS.escape(s.item_code)}"]`).forEach((add) => {
        var _a;
        const scope = add.closest(".ws-card") || ((_a = add.closest(".form-inline")) == null ? void 0 : _a.parentElement) || null;
        if (!scope)
          return;
        const flag = scope.querySelector(".ws-stock-flag");
        if (flag) {
          flag.classList.toggle("in", s.in_stock);
          flag.classList.toggle("out", !s.in_stock);
          flag.classList.toggle("low", !!s.low);
          flag.replaceChildren(Object.assign(document.createElement("span"), { className: "ws-led" }), document.createTextNode(s.label));
        }
        const badge = scope.querySelector(".ws-stock");
        if (badge && !flag) {
          badge.classList.toggle("in", s.in_stock);
          badge.classList.toggle("out", !s.in_stock);
          badge.replaceChildren(Object.assign(document.createElement("span"), { className: "ws-led" }), document.createTextNode(s.long_label));
        }
        const box = scope.querySelector("[data-webstore-qty], #webstore-qty");
        if (box && s.qty !== null) {
          if (most > 0) {
            box.max = String(most);
            const half = String(Math.max(Math.floor(most / 2), 1));
            box.defaultValue = half;
            if (document.activeElement !== box)
              box.value = half;
            else if (parseInt(box.value || "0", 10) > most)
              box.value = String(most);
          }
          box.disabled = !s.in_stock;
        }
        if (s.in_stock && add.disabled && add.getAttribute("aria-disabled") === "true") {
          add.disabled = false;
          add.removeAttribute("aria-disabled");
        }
        if (!s.in_stock) {
          add.disabled = true;
          add.setAttribute("aria-disabled", "true");
        }
      });
    }
    const onPage = () => [...new Set([...document.querySelectorAll("[data-webstore-add-to-cart]")].map((b) => b.getAttribute("data-webstore-add-to-cart") || "").filter(Boolean))];
    let pending = /* @__PURE__ */ new Set();
    let timer;
    function refreshStock(codes) {
      const here = new Set(onPage());
      codes.filter((c) => here.has(c)).forEach((c) => pending.add(c));
      if (!pending.size || timer)
        return;
      timer = window.setTimeout(async () => {
        const ask = [...pending];
        pending = /* @__PURE__ */ new Set();
        timer = void 0;
        try {
          const now = await call("upande_webstore.api.cart.stock_now", { item_codes: JSON.stringify(ask) });
          (now || []).forEach(showStock);
        } catch (_) {
        }
      }, 300);
    }
    const listen = () => {
      var _a, _b, _c;
      const f = window.frappe;
      if (!((_a = f == null ? void 0 : f.realtime) == null ? void 0 : _a.on))
        return;
      if (!f.realtime.socket)
        (_c = (_b = f.realtime).init) == null ? void 0 : _c.call(_b, window.socketio_port, true);
      f.realtime.on("webstore_stock", (m) => refreshStock((m == null ? void 0 : m.items) || []));
    };
    const f0 = window.frappe;
    if (f0 == null ? void 0 : f0.ready)
      f0.ready(() => setTimeout(listen, 0));
    else
      window.addEventListener("load", listen, { once: true });
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible")
        refreshStock(onPage());
    });
    async function addToCart(itemCode, qty) {
      var _a;
      if (isGuest())
        return toLogin();
      try {
        const cart = await call(
          "upande_webstore.api.cart.add_item",
          qty ? { item_code: itemCode, qty } : { item_code: itemCode }
        );
        toast((cart == null ? void 0 : cart.capped) ? `Only ${cart.capped.in_basket} in stock: ${cart.capped.added} added` : "Added to basket");
        if (cart == null ? void 0 : cart.stock)
          showStock(cart.stock);
        refreshCartBadge();
        if ((_a = drawer()) == null ? void 0 : _a.open)
          openCart();
      } catch (e) {
        toast(e.message, true);
      }
    }
    async function toggleWishlist(product, button) {
      var _a;
      if (isGuest())
        return toLogin();
      try {
        const result = await call("upande_webstore.api.wishlist.toggle", { product });
        toast(result.wishlisted ? "Saved to wishlist" : "Removed from wishlist");
        if (button && document.getElementById("wishlist-grid")) {
          (_a = button.closest(".col-md-4")) == null ? void 0 : _a.remove();
        }
      } catch (e) {
        toast(e.message, true);
      }
    }
    const productRoot = () => document.getElementById("webstore-product");
    async function onAttributeChange() {
      const root = productRoot();
      if (!root || root.getAttribute("data-is-template") !== "1")
        return;
      const selects = [...document.querySelectorAll("select.webstore-attribute")];
      const addBtn = document.getElementById("webstore-variant-add");
      if (!addBtn)
        return;
      if (selects.some((s) => !s.value)) {
        addBtn.disabled = true;
        return;
      }
      const attributes = Object.fromEntries(selects.map((s) => [s.getAttribute("data-attribute") || "", s.value]));
      try {
        const result = await call("upande_webstore.api.variants.resolve_variant", {
          template_item: root.getAttribute("data-item"),
          attributes
        });
        const priceEl = document.getElementById("webstore-variant-price");
        const stockEl = document.getElementById("webstore-variant-stock");
        if (!priceEl || !stockEl)
          return;
        if (!result.item_code || !result.price || !result.stock) {
          priceEl.textContent = "";
          stockEl.textContent = "This combination is not available.";
          addBtn.disabled = true;
          return;
        }
        priceEl.textContent = money(result.price.rate, result.price.currency);
        stockEl.textContent = result.stock.in_stock ? result.stock.low && result.stock.qty != null ? `Only ${Math.floor(result.stock.qty)} left` : result.stock.qty != null ? `In stock: ${result.stock.qty}` : "In stock" : "Out of stock";
        addBtn.disabled = !result.stock.in_stock;
        addBtn.setAttribute("data-variant-item", result.item_code);
      } catch (e) {
        toast(e.message, true);
      }
    }
    const QTY_INPUTS = "[data-webstore-qty], #webstore-qty, .webstore-cart-qty, [data-spec-item], [data-spec-boxes]";
    const isQty = (el) => el instanceof HTMLInputElement && el.matches(QTY_INPUTS);
    document.addEventListener("keydown", (e) => {
      if (!isQty(e.target) || e.ctrlKey || e.metaKey || e.altKey)
        return;
      if (e.key.length === 1 && !/[0-9]/.test(e.key))
        e.preventDefault();
    });
    document.addEventListener("paste", (e) => {
      var _a;
      if (!isQty(e.target))
        return;
      const text = ((_a = e.clipboardData) == null ? void 0 : _a.getData("text")) || "";
      if (/[^0-9]/.test(text)) {
        e.preventDefault();
        const digits = text.replace(/[^0-9]/g, "");
        if (digits)
          document.execCommand("insertText", false, digits);
      }
    });
    document.addEventListener("focusout", (e) => {
      const box = e.target;
      if (!(box instanceof HTMLInputElement) || !box.matches("[data-webstore-qty], #webstore-qty"))
        return;
      if (parseInt(box.value || "0", 10) > 0)
        return;
      const most = parseInt(box.max || "0", 10);
      box.value = String(most > 0 ? Math.max(Math.floor(most / 2), 1) : parseInt(box.defaultValue || "10", 10) || 10);
    });
    document.addEventListener("input", (e) => {
      if (!isQty(e.target))
        return;
      const box = e.target;
      if (box.validity.badInput)
        box.value = "";
      else if (/[^0-9]/.test(box.value))
        box.value = box.value.replace(/[^0-9]/g, "");
    });
    document.addEventListener("click", async (event) => {
      var _a;
      const target = event.target;
      const logout = target.closest("[data-webstore-logout]");
      if (logout) {
        event.preventDefault();
        try {
          await call("logout");
        } catch (e) {
        }
        window.location.href = sitePath("/store");
        return;
      }
      const cartTrigger = target.closest("[data-ws-cart-drawer]");
      if (cartTrigger) {
        event.preventDefault();
        openCart();
        return;
      }
      const searchTrigger = target.closest("[data-ws-palette]");
      if (searchTrigger) {
        event.preventDefault();
        openPalette();
        return;
      }
      const closeTrigger = target.closest("[data-ws-close]");
      if (closeTrigger) {
        (_a = closeTrigger.closest("dialog")) == null ? void 0 : _a.close();
        return;
      }
      const step = target.closest("[data-ws-step]");
      if (step) {
        const line = step.closest(".ws-drawer-line");
        if (line)
          stepQty(line, parseInt(step.getAttribute("data-ws-step") || "0", 10));
        return;
      }
      const remove = target.closest("[data-ws-remove]");
      if (remove) {
        const line = remove.closest(".ws-drawer-line");
        const item = line == null ? void 0 : line.getAttribute("data-item");
        if (item) {
          line == null ? void 0 : line.classList.add("ws-removing");
          try {
            renderCart(await call("upande_webstore.api.cart.remove_item", {
              item_code: item,
              specification: (line == null ? void 0 : line.getAttribute("data-spec")) || null
            }));
            refreshCartBadge();
          } catch (e) {
            line == null ? void 0 : line.classList.remove("ws-removing");
            toast(e.message, true);
          }
        }
        return;
      }
      const add = target.closest("[data-webstore-add-to-cart]");
      if (add) {
        const card = add.closest(".ws-card");
        const qtyInput = (card == null ? void 0 : card.querySelector("[data-webstore-qty]")) || document.getElementById("webstore-qty");
        addToCart(add.getAttribute("data-webstore-add-to-cart") || "", parseInt((qtyInput == null ? void 0 : qtyInput.value) || "1", 10));
        return;
      }
      const variantAdd = target.closest("#webstore-variant-add");
      if (variantAdd) {
        const code = variantAdd.getAttribute("data-variant-item");
        if (code)
          addToCart(code, 1);
        return;
      }
      const wish = target.closest("[data-webstore-wishlist-toggle]");
      if (wish) {
        toggleWishlist(wish.getAttribute("data-webstore-wishlist-toggle") || "", wish);
        return;
      }
      if (target instanceof HTMLDialogElement)
        target.close();
    });
    async function switchCurrency(select) {
      const priceList = select.value;
      select.disabled = true;
      try {
        const result = await call(
          "upande_webstore.api.pricing.set_price_list",
          { price_list: priceList }
        );
        if (result.dropped.length) {
          toast(`Removed from your basket \u2014 not priced in this currency: ${result.dropped.join(", ")}`, true);
          window.setTimeout(() => window.location.reload(), 1400);
        } else {
          window.location.reload();
        }
      } catch (e) {
        toast(e.message, true);
        select.disabled = false;
      }
    }
    document.addEventListener("change", (event) => {
      const target = event.target;
      if (target.matches("select.webstore-attribute")) {
        onAttributeChange();
        return;
      }
      if (target.matches("[data-ws-currency-select]")) {
        switchCurrency(target);
        return;
      }
    });
    document.addEventListener("input", (event) => {
      const input = event.target;
      if (input.id !== "ws-palette-input")
        return;
      window.clearTimeout(debounceTimer);
      debounceTimer = window.setTimeout(async () => {
        const q = input.value.trim();
        if (q.length < 2) {
          renderHits([]);
          return;
        }
        try {
          renderHits(await call("upande_webstore.api.search.search_products", { q }));
        } catch (e) {
        }
      }, 180);
    });
    document.addEventListener("keydown", (event) => {
      var _a;
      const inPalette = (_a = palette()) == null ? void 0 : _a.open;
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        openPalette();
        return;
      }
      if (event.key === "/" && !inPalette && !event.target.matches("input, textarea, select")) {
        event.preventDefault();
        openPalette();
        return;
      }
      if (inPalette) {
        if (event.key === "ArrowDown") {
          event.preventDefault();
          movePalette(1);
        }
        if (event.key === "ArrowUp") {
          event.preventDefault();
          movePalette(-1);
        }
        if (event.key === "Enter") {
          const active = document.querySelector(".ws-palette-hit.active");
          if (active) {
            event.preventDefault();
            window.location.href = active.href;
          }
        }
      }
    });
    function initReveals() {
      const nodes = [...document.querySelectorAll(".rv:not(.in)")];
      if (!nodes.length || !("IntersectionObserver" in window)) {
        nodes.forEach((n) => n.classList.add("in"));
        return;
      }
      const io = new IntersectionObserver((entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("in");
            io.unobserve(entry.target);
          }
        });
      }, { rootMargin: "0px 0px -8% 0px", threshold: 0.08 });
      nodes.forEach((n) => {
        if (n.getBoundingClientRect().top < window.innerHeight * 0.96) {
          n.classList.add("in");
        } else {
          io.observe(n);
        }
      });
      window.setTimeout(() => nodes.forEach((n) => n.classList.add("in")), 1600);
    }
    function initOccasionBar() {
      var _a;
      const bar2 = document.querySelector(".ws-occasion-bar");
      if (!bar2)
        return;
      const key = `ws-occasion-dismissed:${bar2.dataset.wsOccasion || ""}`;
      try {
        if (localStorage.getItem(key)) {
          bar2.remove();
          return;
        }
      } catch (e) {
      }
      (_a = bar2.querySelector("[data-ws-occasion-close]")) == null ? void 0 : _a.addEventListener("click", () => {
        bar2.remove();
        try {
          localStorage.setItem(key, "1");
        } catch (e) {
        }
      });
    }
    const STORE_PATH = /^\/(?:webstore\/)?(?:(?:[a-z0-9][a-z0-9-]*\/)?(?:store|cart|wishlist)(?:\/.*)?|portal(?:\/.*)?|signup)\/?$/;
    const pages = /* @__PURE__ */ new Map();
    const inflight = /* @__PURE__ */ new Map();
    const keyOf = (href) => {
      const u = new URL(href, location.href);
      u.hash = "";
      return u.href;
    };
    const fetchPage = (href) => {
      const key = keyOf(href);
      const running = inflight.get(key);
      if (running)
        return running;
      const get = () => fetch(key, { credentials: "same-origin", headers: { Accept: "text/html" } });
      const page = get().then((res) => res.status >= 500 ? new Promise((ok) => setTimeout(() => ok(get()), 200)) : res).then(async (res) => {
        if (!res.ok || !(res.headers.get("Content-Type") || "").includes("text/html"))
          return null;
        const got = { url: res.url, html: await res.text(), at: Date.now() };
        pages.set(key, got);
        return got;
      }).catch(() => null).finally(() => inflight.delete(key));
      inflight.set(key, page);
      return page;
    };
    const load = (href) => {
      const hit = pages.get(keyOf(href));
      return hit && Date.now() - hit.at < 2e4 ? Promise.resolve(hit) : fetchPage(href);
    };
    const forget = () => {
      pages.clear();
      warmLater();
    };
    let warmTimer = 0;
    const warmLater = () => {
      clearTimeout(warmTimer);
      warmTimer = window.setTimeout(async () => {
        const links = [...document.querySelectorAll(".ws-navbar a[href], .ws-side-link[href], a.ws-side-gear[href]")];
        const seen = /* @__PURE__ */ new Set();
        for (const a of links) {
          const url = new URL(a.href, location.href);
          const key = keyOf(url.href);
          if (!routable(url) || seen.has(key) || pages.has(key))
            continue;
          seen.add(key);
          await fetchPage(key);
        }
      }, 400);
    };
    const routable = (url) => url.origin === location.origin && STORE_PATH.test(url.pathname);
    const bar = () => {
      let el = document.getElementById("ws-route-bar");
      if (!el) {
        el = document.createElement("div");
        el.id = "ws-route-bar";
        document.body.appendChild(el);
      }
      return el;
    };
    let ticket = 0;
    const dropPageListeners = () => {
      const kept = window.__wsListeners || [];
      kept.splice(0).forEach(([target, type, fn, opts]) => target.removeEventListener(type, fn, opts));
    };
    const runScripts = (root) => {
      const w = window;
      w.__wsTrack = true;
      root.querySelectorAll("script").forEach((old) => {
        const fresh = document.createElement("script");
        [...old.attributes].forEach((attr) => fresh.setAttribute(attr.name, attr.value));
        if (!old.src)
          fresh.textContent = "{\n" + old.textContent + "\n}";
        old.replaceWith(fresh);
      });
      w.__wsTrack = false;
    };
    const assetsOf = (d) => [...d.querySelectorAll('link[rel="stylesheet"][href*="/assets/"], script[src*="/assets/"]')].map((e) => e.href || e.src).filter((u) => /\.bundle\.|\/dist\//.test(u)).map((u) => u.replace(/^https?:\/\/[^/]+/, "")).sort().join(" ");
    const show = (page, href, push, quiet = false) => {
      const view = document.getElementById("ws-view");
      const final = new URL(page.url);
      const doc = new DOMParser().parseFromString(page.html, "text/html");
      const next = doc.getElementById("ws-view");
      if (!view || !routable(final) || !next)
        return false;
      if (assetsOf(doc) !== assetsOf(document))
        return false;
      if (quiet && view.innerHTML === next.innerHTML)
        return true;
      const apply = () => {
        if (!quiet)
          document.querySelectorAll("dialog[open]").forEach((d) => d.close());
        if (!quiet)
          document.body.classList.remove("ws-drawer-open", "modal-open");
        dropPageListeners();
        if (push)
          history.pushState({ wsView: 1 }, "", final.pathname + final.search + new URL(href, location.href).hash);
        document.title = doc.title;
        const nav = document.querySelector(".ws-navbar");
        const nextNav = doc.querySelector(".ws-navbar");
        if (nav && nextNav)
          nav.replaceWith(nextNav);
        view.replaceWith(next);
        runScripts(next);
        const full = document.documentElement.classList.contains("ws-full");
        document.querySelectorAll("[data-ws-full-width]").forEach((b) => b.checked = full);
        initReveals();
        refreshCartBadge();
        if (quiet)
          return;
        const hash = new URL(href, location.href).hash;
        const anchor = hash && document.getElementById(hash.slice(1));
        if (anchor)
          anchor.scrollIntoView();
        else if (push)
          window.scrollTo({ top: 0 });
      };
      const vt = document.startViewTransition;
      if (vt && !quiet)
        vt.call(document, apply);
      else
        apply();
      return true;
    };
    const skeleton = (view, to) => {
      const line = (w, h = ".9rem") => `<div class="ws-skel" style="width:${w};height:${h};margin-bottom:.6rem"></div>`;
      const rows = (n) => Array.from({ length: n }, () => `<div class="ws-skel" style="height:3.2rem;margin-bottom:.6rem"></div>`).join("");
      const portalMain = view.querySelector(".ws-portal-main");
      if (portalMain && /\/portal(\/|$)/.test(to.pathname)) {
        const href = to.pathname.replace(/\/$/, "");
        view.querySelectorAll(".ws-side-link").forEach((a) => a.classList.toggle("on", new URL(a.href, location.href).pathname.replace(/\/$/, "") === href));
        portalMain.innerHTML = `<div class="ws-skel-page">${line("18%", ".7rem")}${line("45%", "2.2rem")}${line("30%")}<div style="height:1.5rem"></div>${rows(6)}</div>`;
        return;
      }
      const main = view.querySelector(".page_content") || view;
      const store = /\/store\/?$/.test(to.pathname);
      const product = /\/store\/[^/]+\/?$/.test(to.pathname);
      const card = '<div class="col-md-4 mb-4"><div class="ws-skel-card"><div class="ws-skel ws-skel-img"></div><div class="ws-skel ws-skel-line"></div><div class="ws-skel ws-skel-line short"></div></div></div>';
      view.querySelectorAll(".ws-hero2, .ws-storefront-band").forEach((el) => el !== main && !el.contains(main) && el.remove());
      if (product) {
        main.innerHTML = `<div class="ws-skel-page row"><div class="col-md-5"><div class="ws-skel" style="height:420px"></div></div><div class="col-md-7">${line("15%", ".7rem")}${line("40%", "2.2rem")}${line("70%")}${line("20%", "1.6rem")}<div style="height:1rem"></div>${line("35%", "2.4rem")}<div style="height:1rem"></div>${line("95%")}${line("90%")}${line("60%")}</div></div>`;
        window.scrollTo({ top: 0 });
        return;
      }
      main.innerHTML = `<div class="ws-skel-page">${line("35%", "2rem")}${line("22%")}<div style="height:1.25rem"></div>` + (store ? `<div class="row">${card.repeat(6)}</div>` : rows(5)) + "</div>";
      window.scrollTo({ top: 0 });
    };
    const navigate = async (href, push = true) => {
      var _a, _b;
      const view = document.getElementById("ws-view");
      if (!view)
        return void (location.href = href);
      const mine = ++ticket;
      const kept = pages.get(keyOf(href));
      if (kept) {
        if (!show(kept, href, push))
          return void (location.href = href);
        const fresh = Date.now() - kept.at < 3e3 ? null : await fetchPage(href);
        const typing = ((_b = (_a = document.activeElement) == null ? void 0 : _a.closest) == null ? void 0 : _b.call(_a, "#ws-view")) && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
        if (fresh && mine === ticket && !typing)
          show(fresh, href, false, true);
        warmLater();
        return;
      }
      const progress = bar();
      progress.className = "on";
      skeleton(view, new URL(href, location.href));
      const page = await load(href);
      if (mine !== ticket)
        return;
      if (!page || !show(page, href, push))
        return void (location.href = href);
      progress.className = "done";
      setTimeout(() => progress.className === "done" && (progress.className = ""), 300);
      warmLater();
    };
    const linkFor = (e) => {
      var _a, _b;
      const a = (_b = (_a = e.target) == null ? void 0 : _a.closest) == null ? void 0 : _b.call(_a, "a[href]");
      if (!a || a.target && a.target !== "_self" || a.hasAttribute("download") || a.dataset.wsReload !== void 0)
        return null;
      const url = new URL(a.href, location.href);
      if (!routable(url))
        return null;
      if (url.pathname === location.pathname && url.search === location.search && url.hash)
        return null;
      return { a, url };
    };
    window.addEventListener("click", (e) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey)
        return;
      const hit = linkFor(e);
      if (!hit)
        return;
      e.preventDefault();
      navigate(hit.url.href);
    });
    window.addEventListener("submit", (e) => {
      if (e.defaultPrevented)
        return;
      const form = e.target;
      if ((form.method || "get").toLowerCase() !== "get" || form.getAttribute("onsubmit"))
        return;
      const url = new URL(form.action || location.href, location.href);
      if (!routable(url))
        return;
      e.preventDefault();
      url.search = new URLSearchParams(new FormData(form)).toString();
      navigate(url.href);
    });
    const warm = (e) => {
      const hit = linkFor(e);
      if (hit && hit.url.pathname !== location.pathname)
        load(hit.url.href);
    };
    document.addEventListener("mouseover", warm, { passive: true });
    document.addEventListener("touchstart", warm, { passive: true });
    window.addEventListener("popstate", () => {
      var _a, _b;
      const shown = (_b = (_a = document.getElementById("ws-view")) == null ? void 0 : _a.dataset.wsPath) != null ? _b : "";
      const here = location.pathname.replace(/^\/(webstore\/)?/, "").replace(/\/$/, "");
      const kept = window.__wsListeners || [];
      if (here === shown.replace(/\/$/, "") && kept.some(([, type]) => type === "popstate"))
        return;
      navigate(location.href, false);
    });
    const avatarPop = (open) => {
      const avatar = document.querySelector("[data-ws-avatar]");
      const pop = document.querySelector(".ws-avatar-pop");
      if (!avatar || !pop)
        return;
      const show2 = open != null ? open : pop.hidden;
      pop.hidden = !show2;
      avatar.setAttribute("aria-expanded", show2 ? "true" : "false");
    };
    document.addEventListener("click", (e) => {
      const target = e.target;
      if (target.closest("[data-ws-avatar]")) {
        e.preventDefault();
        avatarPop();
      } else if (!target.closest(".ws-avatar-pop"))
        avatarPop(false);
      else if (target.closest("a.ws-avatar-pop-row"))
        avatarPop(false);
    });
    document.addEventListener("keydown", (e) => e.key === "Escape" && avatarPop(false));
    document.addEventListener("change", async (e) => {
      const box = e.target.closest("[data-ws-full-width]");
      if (!box)
        return;
      const on = box.checked;
      const apply = (value) => {
        document.documentElement.classList.toggle("ws-full", value);
        document.querySelectorAll("[data-ws-full-width]").forEach((b) => b.checked = value);
      };
      apply(on);
      if (box.closest(".ws-avatar-pop"))
        setTimeout(() => avatarPop(false), 180);
      try {
        await call("upande_webstore.api.account.set_full_width", { on: on ? 1 : 0 });
      } catch (err) {
        apply(!on);
        toast(err.message, true);
      }
    });
    window.__wsForget = forget;
    document.addEventListener("DOMContentLoaded", () => {
      refreshCartBadge();
      initReveals();
      initOccasionBar();
      warmLater();
    });
    window.webstore = { addToCart, toggleWishlist, refreshCartBadge, openCart, openPalette, call, toast };
  })();
})();
//# sourceMappingURL=webstore.bundle.HHAXPB5Z.js.map
