// Upande Webstore storefront runtime (TypeScript, bundled by frappe esbuild)
declare global {
	interface Window {
		frappe?: { csrf_token?: string; session?: { user?: string } };
		webstore: {
			addToCart: (itemCode: string, qty?: number) => Promise<void>;
			toggleWishlist: (product: string, button?: Element | null) => Promise<void>;
			refreshCartBadge: () => Promise<void>;
			openCart: () => Promise<void>;
			openPalette: () => void;
			call: <T = unknown>(method: string, args?: Record<string, unknown>) => Promise<T>;
			toast: (message: string, error?: boolean) => void;
		};
	}
}

// the inline tracker in webstore_base.html keeps the page's own listeners; the bundle's are not the page's
(window as unknown as { __wsTrack?: boolean }).__wsTrack = false;

/** Every store link starts with this: "/webstore" when the site serves its store there, else "". */
const sitePath = (path: string): string =>
	(document.querySelector<HTMLElement>("[data-ws-prefix]")?.dataset.wsPrefix || "") + path;

interface PriceInfo { rate: number; currency: string; price_list: string; is_customer_price: boolean }
interface StockInfo { in_stock: boolean; qty: number | null; show_qty: boolean; low?: boolean }
interface VariantResult { item_code: string | null; price?: PriceInfo; stock?: StockInfo }
interface CartLine { item_code: string; item_name: string; web_title: string; route: string | null; qty: number; rate: number; amount: number; specification?: string | null }
interface Cart { name: string | null; items: CartLine[]; total: number; currency: string | null; count: number }
interface SearchHit { web_title: string; route: string; item: string; image: string | null; category: string | null; rate: number | null; currency: string | null; in_stock: boolean; has_variants: boolean }

(() => {
	const call = <T = unknown>(method: string, args?: Record<string, unknown>): Promise<T> =>
		fetch(`/api/method/${method}`, {
			method: "POST",
			headers: {
				"Content-Type": "application/json",
				"X-Frappe-CSRF-Token": window.frappe?.csrf_token || "",
			},
			body: JSON.stringify(args || {}),
		}).then(async (r) => {
			const data = await r.json();
			if (!r.ok) {
				const server = JSON.parse(data._server_messages || "[]").map((m: string) => {
					try { return JSON.parse(m).message; } catch { return m; }
				});
				throw new Error(server.join(" ") || "Request failed");
			}
			if (!/\.(get_|search|list_)|get_cart|get_wishlist/.test(method)) (window as unknown as { __wsForget?: () => void }).__wsForget?.();
			return data.message as T;
		});

	const isGuest = () => !window.frappe || window.frappe.session?.user === "Guest" || !window.frappe.csrf_token;
	const toLogin = () => (window.location.href = `/login?redirect-to=${encodeURIComponent(window.location.pathname)}`);
	const money = (amount: number, currency: string | null) =>
		`${currency || ""} ${Number(amount).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`.trim();
	const esc = (value: string) => value.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c] as string);

	/* ---------- toasts (shadcn/sonner style) ---------- */
	function toaster(): HTMLElement {
		let el = document.getElementById("ws-toaster");
		if (!el) {
			el = document.createElement("div");
			el.id = "ws-toaster";
			document.body.appendChild(el);
		}
		return el;
	}
	const toast = (message: string, error?: boolean): void => {
		const el = document.createElement("div");
		el.className = `ws-toast ${error ? "err" : "ok"}`;
		el.innerHTML = `<span class="ws-toast-ico">${error ? "✕" : "✓"}</span><span>${esc(message)}</span>`;
		toaster().appendChild(el);
		requestAnimationFrame(() => el.classList.add("show"));
		setTimeout(() => {
			el.classList.remove("show");
			setTimeout(() => el.remove(), 250);
		}, 3600);
	};

	/* ---------- cart badge ---------- */
	async function refreshCartBadge(): Promise<void> {
		const badge = document.getElementById("webstore-cart-badge");
		if (!badge || isGuest()) return;
		try {
			const count = await call<number>("upande_webstore.api.cart.get_cart_count");
			badge.textContent = count > 0 ? String(count) : "";
		} catch { /* silent */ }
	}

	/* ---------- cart drawer ---------- */
	const drawer = () => document.getElementById("ws-cart-drawer") as HTMLDialogElement | null;

	function renderCart(cart: Cart): void {
		const body = document.getElementById("ws-drawer-body");
		const foot = document.getElementById("ws-drawer-foot");
		if (!body || !foot) return;
		if (!cart.items.length) {
			body.innerHTML = `<div class="ws-drawer-empty">🧺<p>Your basket is empty.</p><a class="btn btn-primary btn-sm" href="${sitePath("/store")}">Browse the store</a></div>`;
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
					<button class="ws-step" data-ws-step="-1" aria-label="Decrease">−</button>
					<span class="ws-step-qty">${line.qty}</span>
					<button class="ws-step" data-ws-step="1" aria-label="Increase">+</button>
					<button class="ws-step ws-step-remove" data-ws-remove aria-label="Remove">✕</button>
				</div>
				<div class="ws-drawer-line-amount">${money(line.amount, cart.currency)}</div>
			</div>`).join("");
		foot.innerHTML = `
			<div class="ws-drawer-total"><span>Subtotal</span><strong>${money(cart.total, cart.currency)}</strong></div>
			<a href="${sitePath("/cart")}" class="ws-drawer-checkout">Checkout →</a>`;
	}

	async function openCart(): Promise<void> {
		if (isGuest()) return toLogin();
		const dialog = drawer();
		if (!dialog) return;
		if (!dialog.open) dialog.showModal();
		try {
			renderCart(await call<Cart>("upande_webstore.api.cart.get_cart"));
		} catch (e) { toast((e as Error).message, true); }
	}

	// a line is an item under one specification (or none), so both identify it
	async function stepQty(line: HTMLElement, delta: number): Promise<void> {
		const current = parseFloat(line.querySelector(".ws-step-qty")?.textContent || "0");
		try {
			const cart = await call<Cart>("upande_webstore.api.cart.update_qty", {
				item_code: line.getAttribute("data-item"),
				specification: line.getAttribute("data-spec") || null,
				qty: current + delta,
			});
			renderCart(cart);
			refreshCartBadge();
		} catch (e) { toast((e as Error).message, true); }
	}

	/* ---------- command palette (⌘K) ---------- */
	const palette = () => document.getElementById("ws-palette") as HTMLDialogElement | null;
	let debounceTimer: number | undefined;
	let activeIndex = -1;

	function openPalette(): void {
		const dialog = palette();
		if (!dialog) return;
		if (!dialog.open) dialog.showModal();
		const input = dialog.querySelector<HTMLInputElement>("#ws-palette-input");
		input?.focus();
		input?.select();
	}

	function renderHits(hits: SearchHit[]): void {
		const list = document.getElementById("ws-palette-results");
		if (!list) return;
		activeIndex = hits.length ? 0 : -1;
		if (!hits.length) {
			list.innerHTML = `<div class="ws-palette-empty">Nothing fresh under that name — try “roses” or “spray”.</div>`;
			return;
		}
		list.innerHTML = hits.map((hit, index) => `
			<a class="ws-palette-hit${index === 0 ? " active" : ""}" href="/${esc(hit.route)}" data-index="${index}">
				<span class="ws-palette-thumb">${hit.image ? `<img src="${esc(hit.image)}" alt="">` : "🌿"}</span>
				<span class="ws-palette-hit-main">
					<span class="ws-palette-hit-title">${esc(hit.web_title)}</span>
					<span class="ws-sku">${esc(hit.category || "")}</span>
				</span>
				<span class="ws-palette-hit-side">${hit.rate != null ? money(hit.rate, hit.currency) : ""}${hit.in_stock ? "" : `<em>out of stock</em>`}</span>
			</a>`).join("");
	}

	function movePalette(delta: number): void {
		const hits = [...document.querySelectorAll<HTMLElement>(".ws-palette-hit")];
		if (!hits.length) return;
		activeIndex = (activeIndex + delta + hits.length) % hits.length;
		hits.forEach((hit, index) => hit.classList.toggle("active", index === activeIndex));
		hits[activeIndex].scrollIntoView({ block: "nearest" });
	}

	/* ---------- shopping actions ---------- */
	type StockNow = { item_code: string; in_stock: boolean; qty: number | null; low: boolean; label: string; long_label: string };
	// what is left of a variety, shown at once on every card and product box selling it
	function showStock(s: StockNow): void {
		const most = Math.max(0, Math.floor(s.qty || 0));
		document.querySelectorAll<HTMLElement>(`[data-webstore-add-to-cart="${CSS.escape(s.item_code)}"]`).forEach((add) => {
			const scope = add.closest<HTMLElement>(".ws-card") || add.closest<HTMLElement>(".form-inline")?.parentElement || null;
			if (!scope) return;
			const flag = scope.querySelector<HTMLElement>(".ws-stock-flag");
			if (flag) {
				flag.classList.toggle("in", s.in_stock);
				flag.classList.toggle("out", !s.in_stock);
				flag.classList.toggle("low", !!s.low);
				flag.replaceChildren(Object.assign(document.createElement("span"), { className: "ws-led" }), document.createTextNode(s.label));
			}
			const badge = scope.querySelector<HTMLElement>(".ws-stock");
			if (badge && !flag) {
				badge.classList.toggle("in", s.in_stock);
				badge.classList.toggle("out", !s.in_stock);
				badge.replaceChildren(Object.assign(document.createElement("span"), { className: "ws-led" }), document.createTextNode(s.long_label));
			}
			const box = scope.querySelector<HTMLInputElement>("[data-webstore-qty], #webstore-qty");
			if (box && s.qty !== null) {
				if (most > 0) {
					box.max = String(most);
					const half = String(Math.max(Math.floor(most / 2), 1));
					box.defaultValue = half;
					// a box the buyer is typing in keeps their number, only held to what is left
					if (document.activeElement !== box) box.value = half;
					else if (parseInt(box.value || "0", 10) > most) box.value = String(most);
				}
				box.disabled = !s.in_stock;
			}
			if (s.in_stock && (add as HTMLButtonElement).disabled && add.getAttribute("aria-disabled") === "true") {
				(add as HTMLButtonElement).disabled = false;
				add.removeAttribute("aria-disabled");
			}
			if (!s.in_stock) {
				(add as HTMLButtonElement).disabled = true;
				add.setAttribute("aria-disabled", "true");
			}
		});
	}

	// other buyers' baskets and orders: every open window follows them as they happen
	const onPage = (): string[] => [...new Set([...document.querySelectorAll<HTMLElement>("[data-webstore-add-to-cart]")]
		.map((b) => b.getAttribute("data-webstore-add-to-cart") || "").filter(Boolean))];
	let pending = new Set<string>();
	let timer: number | undefined;
	function refreshStock(codes: string[]): void {
		const here = new Set(onPage());
		codes.filter((c) => here.has(c)).forEach((c) => pending.add(c));
		if (!pending.size || timer) return;
		timer = window.setTimeout(async () => {
			const ask = [...pending];
			pending = new Set();
			timer = undefined;
			try {
				const now = await call<StockNow[]>("upande_webstore.api.cart.stock_now", { item_codes: JSON.stringify(ask) });
				(now || []).forEach(showStock);
			} catch (_) { /* the page keeps what it shows */ }
		}, 300);
	}
	// the site opens its realtime socket once the page is ready: listen after that
	const listen = () => {
		const f = (window as any).frappe;
		if (!f?.realtime?.on) return;
		if (!f.realtime.socket) f.realtime.init?.((window as any).socketio_port, true);
		f.realtime.on("webstore_stock", (m: { items?: string[] }) => refreshStock(m?.items || []));
	};
	const f0 = (window as any).frappe;
	if (f0?.ready) f0.ready(() => setTimeout(listen, 0));
	else window.addEventListener("load", listen, { once: true });
	document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") refreshStock(onPage()); });

	async function addToCart(itemCode: string, qty?: number): Promise<void> {
		if (isGuest()) return toLogin();
		try {
			const cart = await call<{ capped?: { added: number; in_basket: number }; stock?: StockNow }>(
				"upande_webstore.api.cart.add_item", qty ? { item_code: itemCode, qty } : { item_code: itemCode });
			toast(cart?.capped ? `Only ${cart.capped.in_basket} in stock: ${cart.capped.added} added` : "Added to basket");
			if (cart?.stock) showStock(cart.stock);
			refreshCartBadge();
			if (drawer()?.open) openCart();
		} catch (e) { toast((e as Error).message, true); }
	}

	async function toggleWishlist(product: string, button?: Element | null): Promise<void> {
		if (isGuest()) return toLogin();
		try {
			const result = await call<{ wishlisted: boolean; count: number }>("upande_webstore.api.wishlist.toggle", { product });
			toast(result.wishlisted ? "Saved to wishlist" : "Removed from wishlist");
			if (button && document.getElementById("wishlist-grid")) {
				button.closest(".col-md-4")?.remove();
			}
		} catch (e) { toast((e as Error).message, true); }
	}

	/* ---------- variant picker ---------- */
	const productRoot = () => document.getElementById("webstore-product");
	async function onAttributeChange(): Promise<void> {
		const root = productRoot();
		if (!root || root.getAttribute("data-is-template") !== "1") return;
		const selects = [...document.querySelectorAll<HTMLSelectElement>("select.webstore-attribute")];
		const addBtn = document.getElementById("webstore-variant-add") as HTMLButtonElement | null;
		if (!addBtn) return;
		if (selects.some((s) => !s.value)) { addBtn.disabled = true; return; }
		const attributes = Object.fromEntries(selects.map((s) => [s.getAttribute("data-attribute") || "", s.value]));
		try {
			const result = await call<VariantResult>("upande_webstore.api.variants.resolve_variant", {
				template_item: root.getAttribute("data-item"), attributes,
			});
			const priceEl = document.getElementById("webstore-variant-price");
			const stockEl = document.getElementById("webstore-variant-stock");
			if (!priceEl || !stockEl) return;
			if (!result.item_code || !result.price || !result.stock) {
				priceEl.textContent = "";
				stockEl.textContent = "This combination is not available.";
				addBtn.disabled = true;
				return;
			}
			priceEl.textContent = money(result.price.rate, result.price.currency);
			stockEl.textContent = result.stock.in_stock
				? result.stock.low && result.stock.qty != null
					? `Only ${Math.floor(result.stock.qty)} left`
					: result.stock.qty != null ? `In stock: ${result.stock.qty}` : "In stock"
				: "Out of stock";
			addBtn.disabled = !result.stock.in_stock;
			addBtn.setAttribute("data-variant-item", result.item_code);
		} catch (e) { toast((e as Error).message, true); }
	}

	/* ---------- global listeners ---------- */
	/* ---------- stem and box quantities: whole numbers, digits only ---------- */
	const QTY_INPUTS = "[data-webstore-qty], #webstore-qty, .webstore-cart-qty, [data-spec-item], [data-spec-boxes]";
	const isQty = (el: EventTarget | null): el is HTMLInputElement =>
		el instanceof HTMLInputElement && el.matches(QTY_INPUTS);
	document.addEventListener("keydown", (e) => {
		if (!isQty(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
		// letters, signs, the decimal point and the exponent never reach the box
		if (e.key.length === 1 && !/[0-9]/.test(e.key)) e.preventDefault();
	});
	document.addEventListener("paste", (e) => {
		if (!isQty(e.target)) return;
		const text = e.clipboardData?.getData("text") || "";
		if (/[^0-9]/.test(text)) {
			e.preventDefault();
			const digits = text.replace(/[^0-9]/g, "");
			if (digits) document.execCommand("insertText", false, digits);
		}
	});
	// an add-to-basket box left empty (or at 0) goes back to half of what is in stock
	document.addEventListener("focusout", (e) => {
		const box = e.target;
		if (!(box instanceof HTMLInputElement) || !box.matches("[data-webstore-qty], #webstore-qty")) return;
		if (parseInt(box.value || "0", 10) > 0) return;
		const most = parseInt(box.max || "0", 10);
		box.value = String(most > 0 ? Math.max(Math.floor(most / 2), 1) : parseInt(box.defaultValue || "10", 10) || 10);
	});
	document.addEventListener("input", (e) => {
		if (!isQty(e.target)) return;
		// a browser that lets text into a number box (or a dropped value): keep the digits
		const box = e.target;
		if (box.validity.badInput) box.value = "";
		else if (/[^0-9]/.test(box.value)) box.value = box.value.replace(/[^0-9]/g, "");
	});

	document.addEventListener("click", async (event) => {
		const target = event.target as HTMLElement;
		const logout = target.closest("[data-webstore-logout]");
		if (logout) {
			event.preventDefault();
			try { await call("logout"); } catch { /* session already gone */ }
			window.location.href = sitePath("/store");
			return;
		}
		const cartTrigger = target.closest("[data-ws-cart-drawer]");
		if (cartTrigger) { event.preventDefault(); openCart(); return; }
		const searchTrigger = target.closest("[data-ws-palette]");
		if (searchTrigger) { event.preventDefault(); openPalette(); return; }
		const closeTrigger = target.closest("[data-ws-close]");
		if (closeTrigger) { closeTrigger.closest("dialog")?.close(); return; }
		const step = target.closest<HTMLElement>("[data-ws-step]");
		if (step) {
			const line = step.closest<HTMLElement>(".ws-drawer-line");
			if (line) stepQty(line, parseInt(step.getAttribute("data-ws-step") || "0", 10));
			return;
		}
		const remove = target.closest("[data-ws-remove]");
		if (remove) {
			const line = remove.closest<HTMLElement>(".ws-drawer-line");
			const item = line?.getAttribute("data-item");
			if (item) {
				// gone from the basket at once; the server's basket replaces it when it answers
				line?.classList.add("ws-removing");
				try {
					renderCart(await call<Cart>("upande_webstore.api.cart.remove_item", {
						item_code: item,
						specification: line?.getAttribute("data-spec") || null,
					}));
					refreshCartBadge();
				} catch (e) {
					line?.classList.remove("ws-removing");
					toast((e as Error).message, true);
				}
			}
			return;
		}
		const add = target.closest<HTMLElement>("[data-webstore-add-to-cart]");
		if (add) {
			// On a listing of many cards, a global #webstore-qty would always read
			// the first card's input. Look for a qty input scoped to this button's
			// own card first, and only fall back to the single-product page's
			// global input when the button has no card of its own.
			const card = add.closest<HTMLElement>(".ws-card");
			const qtyInput =
				card?.querySelector<HTMLInputElement>("[data-webstore-qty]") ||
				(document.getElementById("webstore-qty") as HTMLInputElement | null);
			addToCart(add.getAttribute("data-webstore-add-to-cart") || "", parseInt(qtyInput?.value || "1", 10));
			return;
		}
		const variantAdd = target.closest("#webstore-variant-add");
		if (variantAdd) {
			const code = variantAdd.getAttribute("data-variant-item");
			if (code) addToCart(code, 1);
			return;
		}
		const wish = target.closest<HTMLElement>("[data-webstore-wishlist-toggle]");
		if (wish) { toggleWishlist(wish.getAttribute("data-webstore-wishlist-toggle") || "", wish); return; }
		// click on the translucent backdrop area of a native dialog closes it
		if (target instanceof HTMLDialogElement) target.close();
	});

	/* ---------- currency picker ---------- */
	async function switchCurrency(select: HTMLSelectElement): Promise<void> {
		const priceList = select.value;
		select.disabled = true;
		try {
			const result = await call<{ price_list: string; dropped: string[] }>(
				"upande_webstore.api.pricing.set_price_list",
				{ price_list: priceList }
			);
			// Every price on the page must come from one fresh resolution
			// rather than being patched in place, so the switch always ends
			// in a reload — after a short pause when there is a dropped-item
			// message worth letting the visitor read first.
			if (result.dropped.length) {
				toast(`Removed from your basket — not priced in this currency: ${result.dropped.join(", ")}`, true);
				window.setTimeout(() => window.location.reload(), 1400);
			} else {
				window.location.reload();
			}
		} catch (e) {
			toast((e as Error).message, true);
			select.disabled = false;
		}
	}

	document.addEventListener("change", (event) => {
		const target = event.target as HTMLElement;
		if (target.matches("select.webstore-attribute")) { onAttributeChange(); return; }
		if (target.matches("[data-ws-currency-select]")) { switchCurrency(target as HTMLSelectElement); return; }
	});

	document.addEventListener("input", (event) => {
		const input = event.target as HTMLInputElement;
		if (input.id !== "ws-palette-input") return;
		window.clearTimeout(debounceTimer);
		debounceTimer = window.setTimeout(async () => {
			const q = input.value.trim();
			if (q.length < 2) { renderHits([]); return; }
			try {
				renderHits(await call<SearchHit[]>("upande_webstore.api.search.search_products", { q }));
			} catch { /* transient */ }
		}, 180);
	});

	document.addEventListener("keydown", (event) => {
		const inPalette = palette()?.open;
		if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
			event.preventDefault();
			openPalette();
			return;
		}
		if (event.key === "/" && !inPalette && !(event.target as HTMLElement).matches("input, textarea, select")) {
			event.preventDefault();
			openPalette();
			return;
		}
		if (inPalette) {
			if (event.key === "ArrowDown") { event.preventDefault(); movePalette(1); }
			if (event.key === "ArrowUp") { event.preventDefault(); movePalette(-1); }
			if (event.key === "Enter") {
				const active = document.querySelector<HTMLAnchorElement>(".ws-palette-hit.active");
				if (active) { event.preventDefault(); window.location.href = active.href; }
			}
		}
	});

	function initReveals(): void {
		const nodes = [...document.querySelectorAll<HTMLElement>(".rv:not(.in)")];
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
			// reveal immediately when already in the first viewport (no observer race)
			if (n.getBoundingClientRect().top < window.innerHeight * 0.96) {
				n.classList.add("in");
			} else {
				io.observe(n);
			}
		});
		// safety net: never leave content hidden (broken observer, prerender, print)
		window.setTimeout(() => nodes.forEach((n) => n.classList.add("in")), 1600);
	}

	// Dismissal is keyed by occasion, so closing Valentine's does not
	// pre-dismiss Mother's Day nine weeks later.
	function initOccasionBar(): void {
		const bar = document.querySelector<HTMLElement>(".ws-occasion-bar");
		if (!bar) return;
		const key = `ws-occasion-dismissed:${bar.dataset.wsOccasion || ""}`;
		try {
			if (localStorage.getItem(key)) {
				bar.remove();
				return;
			}
		} catch {
			// private browsing or storage disabled — show the banner rather than hide it
		}
		bar.querySelector("[data-ws-occasion-close]")?.addEventListener("click", () => {
			bar.remove();
			try {
				localStorage.setItem(key, "1");
			} catch {
				/* nothing to do; it reappears next load */
			}
		});
	}

	// ---- in-place page changes: a store link swaps the page body, it does not reload the whole page ----
	const STORE_PATH = /^\/(?:webstore\/)?(?:(?:[a-z0-9][a-z0-9-]*\/)?(?:store|cart|wishlist)(?:\/.*)?|portal(?:\/.*)?|signup)\/?$/;
	// pages already fetched: a click shows its copy at once, then the copy is refreshed from the server
	type Page = { url: string; html: string; at: number };
	const pages = new Map<string, Page>();
	const inflight = new Map<string, Promise<Page | null>>();
	const keyOf = (href: string) => { const u = new URL(href, location.href); u.hash = ""; return u.href; };
	const fetchPage = (href: string): Promise<Page | null> => {
		const key = keyOf(href);
		const running = inflight.get(key);
		if (running) return running;
		const get = () => fetch(key, { credentials: "same-origin", headers: { Accept: "text/html" } });
		// a busy server (508 lock wait, 5xx) is asked again before the page falls back to a full load
		const page = get()
			.then((res) => (res.status >= 500 ? new Promise<Response>((ok) => setTimeout(() => ok(get()), 200)) : res))
			.then(async (res) => {
				if (!res.ok || !(res.headers.get("Content-Type") || "").includes("text/html")) return null;
				const got = { url: res.url, html: await res.text(), at: Date.now() };
				pages.set(key, got);
				return got;
			})
			.catch(() => null)
			.finally(() => inflight.delete(key));
		inflight.set(key, page);
		return page;
	};
	const load = (href: string) => {
		const hit = pages.get(keyOf(href));
		return hit && Date.now() - hit.at < 20000 ? Promise.resolve(hit) : fetchPage(href);
	};
	// something changed on the server (basket, wishlist, an order): the kept copies are out of date
	const forget = () => {
		pages.clear();
		warmLater();
	};
	let warmTimer = 0;
	// the top bar's and the portal menu's pages are fetched in the background, one at a time, once the page is idle
	const warmLater = () => {
		clearTimeout(warmTimer);
		warmTimer = window.setTimeout(async () => {
			const links = [...document.querySelectorAll<HTMLAnchorElement>(".ws-navbar a[href], .ws-side-link[href], a.ws-side-gear[href]")];
			const seen = new Set<string>();
			for (const a of links) {
				const url = new URL(a.href, location.href);
				const key = keyOf(url.href);
				if (!routable(url) || seen.has(key) || pages.has(key)) continue;
				seen.add(key);
				await fetchPage(key);
			}
		}, 400);
	};
	const routable = (url: URL) => url.origin === location.origin && STORE_PATH.test(url.pathname);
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
		const kept = (window as unknown as { __wsListeners?: [EventTarget, string, EventListener, unknown][] }).__wsListeners || [];
		kept.splice(0).forEach(([target, type, fn, opts]) => target.removeEventListener(type, fn, opts as EventListenerOptions));
	};
	const runScripts = (root: HTMLElement) => {
		const w = window as unknown as { __wsTrack?: boolean };
		w.__wsTrack = true;
		root.querySelectorAll("script").forEach((old) => {
			const fresh = document.createElement("script");
			[...old.attributes].forEach((attr) => fresh.setAttribute(attr.name, attr.value));
			// a block of its own: a page's top-level const can be declared again on the next visit
			if (!old.src) fresh.textContent = "{\n" + old.textContent + "\n}";
			old.replaceWith(fresh);
		});
		w.__wsTrack = false;
	};
	// the site's own bundles: a page built with other ones needs a full load
	const assetsOf = (d: Document) =>
		[...d.querySelectorAll<HTMLLinkElement | HTMLScriptElement>('link[rel="stylesheet"][href*="/assets/"], script[src*="/assets/"]')]
			.map((e) => (e as HTMLLinkElement).href || (e as HTMLScriptElement).src)
			.filter((u) => /\.bundle\.|\/dist\//.test(u))
			.map((u) => u.replace(/^https?:\/\/[^/]+/, ""))
			.sort()
			.join(" ");
		const show = (page: Page, href: string, push: boolean, quiet = false) => {
		const view = document.getElementById("ws-view");
		const final = new URL(page.url);
		const doc = new DOMParser().parseFromString(page.html, "text/html");
		const next = doc.getElementById("ws-view");
		if (!view || !routable(final) || !next) return false;
		// a new build (after a deploy) is loaded with the page, not swapped into the old one
		if (assetsOf(doc) !== assetsOf(document)) return false;
		if (quiet && view.innerHTML === next.innerHTML) return true;
		const apply = () => {
			// the basket drawer or search palette the link was in closes with the page it was opened on
			if (!quiet) document.querySelectorAll<HTMLDialogElement>("dialog[open]").forEach((d) => d.close());
			if (!quiet) document.body.classList.remove("ws-drawer-open", "modal-open");
			dropPageListeners();
			if (push) history.pushState({ wsView: 1 }, "", final.pathname + final.search + new URL(href, location.href).hash);
			document.title = doc.title;
			const nav = document.querySelector(".ws-navbar");
			const nextNav = doc.querySelector(".ws-navbar");
			if (nav && nextNav) nav.replaceWith(nextNav);
			view.replaceWith(next);
			runScripts(next);
			// a kept copy may predate a full width change: its switches follow the page as it is now
			const full = document.documentElement.classList.contains("ws-full");
			document.querySelectorAll<HTMLInputElement>("[data-ws-full-width]").forEach((b) => (b.checked = full));
			initReveals();
			refreshCartBadge();
			if (quiet) return;
			const hash = new URL(href, location.href).hash;
			const anchor = hash && document.getElementById(hash.slice(1));
			if (anchor) anchor.scrollIntoView();
			else if (push) window.scrollTo({ top: 0 });
		};
		const vt = (document as Document & { startViewTransition?: (cb: () => void) => unknown }).startViewTransition;
		if (vt && !quiet) vt.call(document, apply);
		else apply();
		return true;
	};
	// while a page not yet fetched loads, its content area shows skeleton blocks; in the portal the menu stays
	const skeleton = (view: HTMLElement, to: URL) => {
		const line = (w: string, h = ".9rem") => `<div class="ws-skel" style="width:${w};height:${h};margin-bottom:.6rem"></div>`;
		const rows = (n: number) => Array.from({ length: n }, () => `<div class="ws-skel" style="height:3.2rem;margin-bottom:.6rem"></div>`).join("");
		const portalMain = view.querySelector<HTMLElement>(".ws-portal-main");
		if (portalMain && /\/portal(\/|$)/.test(to.pathname)) {
			const href = to.pathname.replace(/\/$/, "");
			view.querySelectorAll<HTMLAnchorElement>(".ws-side-link").forEach((a) =>
				a.classList.toggle("on", new URL(a.href, location.href).pathname.replace(/\/$/, "") === href));
			portalMain.innerHTML = `<div class="ws-skel-page">${line("18%", ".7rem")}${line("45%", "2.2rem")}${line("30%")}<div style="height:1.5rem"></div>${rows(6)}</div>`;
			return;
		}
		const main = view.querySelector<HTMLElement>(".page_content") || view;
		const store = /\/store\/?$/.test(to.pathname);
		const product = /\/store\/[^/]+\/?$/.test(to.pathname);
		const card = '<div class="col-md-4 mb-4"><div class="ws-skel-card"><div class="ws-skel ws-skel-img"></div>'
			+ '<div class="ws-skel ws-skel-line"></div><div class="ws-skel ws-skel-line short"></div></div></div>';
		view.querySelectorAll(".ws-hero2, .ws-storefront-band").forEach((el) => el !== main && !el.contains(main) && el.remove());
		if (product) {
			main.innerHTML = `<div class="ws-skel-page row"><div class="col-md-5"><div class="ws-skel" style="height:420px"></div></div>`
				+ `<div class="col-md-7">${line("15%", ".7rem")}${line("40%", "2.2rem")}${line("70%")}${line("20%", "1.6rem")}`
				+ `<div style="height:1rem"></div>${line("35%", "2.4rem")}<div style="height:1rem"></div>${line("95%")}${line("90%")}${line("60%")}</div></div>`;
			window.scrollTo({ top: 0 });
			return;
		}
		main.innerHTML = `<div class="ws-skel-page">${line("35%", "2rem")}${line("22%")}<div style="height:1.25rem"></div>`
			+ (store ? `<div class="row">${card.repeat(6)}</div>` : rows(5)) + "</div>";
		window.scrollTo({ top: 0 });
	};
	const navigate = async (href: string, push = true) => {
		const view = document.getElementById("ws-view");
		if (!view) return void (location.href = href);
		const mine = ++ticket;
		const kept = pages.get(keyOf(href));
		if (kept) {
			// shown at once from the copy; the server's answer replaces it if anything changed since
			if (!show(kept, href, push)) return void (location.href = href);
			const fresh = Date.now() - kept.at < 3000 ? null : await fetchPage(href);
			const typing = document.activeElement?.closest?.("#ws-view") && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
			if (fresh && mine === ticket && !typing) show(fresh, href, false, true);
			warmLater();
			return;
		}
		const progress = bar();
		progress.className = "on";
		skeleton(view, new URL(href, location.href));
		const page = await load(href);
		if (mine !== ticket) return;
		if (!page || !show(page, href, push)) return void (location.href = href);
		progress.className = "done";
		setTimeout(() => progress.className === "done" && (progress.className = ""), 300);
		warmLater();
	};
	const linkFor = (e: Event) => {
		const a = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
		if (!a || a.target && a.target !== "_self" || a.hasAttribute("download") || a.dataset.wsReload !== undefined) return null;
		const url = new URL(a.href, location.href);
		if (!routable(url)) return null;
		if (url.pathname === location.pathname && url.search === location.search && url.hash) return null;
		return { a, url };
	};
	// listen on window: a page's own handler (the store's filters) runs first and keeps its in-place swap
	window.addEventListener("click", (e) => {
		if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
		const hit = linkFor(e);
		if (!hit) return;
		e.preventDefault();
		navigate(hit.url.href);
	});
	window.addEventListener("submit", (e) => {
		if (e.defaultPrevented) return;
		const form = e.target as HTMLFormElement;
		if ((form.method || "get").toLowerCase() !== "get" || form.getAttribute("onsubmit")) return;
		const url = new URL(form.action || location.href, location.href);
		if (!routable(url)) return;
		e.preventDefault();
		url.search = new URLSearchParams(new FormData(form) as unknown as Record<string, string>).toString();
		navigate(url.href);
	});
	// the next page starts loading as soon as the pointer is over its link
	const warm = (e: Event) => {
		const hit = linkFor(e);
		if (hit && hit.url.pathname !== location.pathname) load(hit.url.href);
	};
	document.addEventListener("mouseover", warm, { passive: true });
	document.addEventListener("touchstart", warm, { passive: true });
	window.addEventListener("popstate", () => {
		const shown = document.getElementById("ws-view")?.dataset.wsPath ?? "";
		const here = location.pathname.replace(/^\/(webstore\/)?/, "").replace(/\/$/, "");
		// the same page with another query, on a page that follows it itself (the store's filters)
		const kept = (window as unknown as { __wsListeners?: [EventTarget, string][] }).__wsListeners || [];
		if (here === shown.replace(/\/$/, "") && kept.some(([, type]) => type === "popstate")) return;
		navigate(location.href, false);
	});

	// the avatar's menu: the full width switch (also on Account) and the way to Account
	const avatarPop = (open?: boolean) => {
		const avatar = document.querySelector<HTMLElement>("[data-ws-avatar]");
		const pop = document.querySelector<HTMLElement>(".ws-avatar-pop");
		if (!avatar || !pop) return;
		const show = open ?? pop.hidden;
		pop.hidden = !show;
		avatar.setAttribute("aria-expanded", show ? "true" : "false");
	};
	document.addEventListener("click", (e) => {
		const target = e.target as Element;
		if (target.closest("[data-ws-avatar]")) {
			e.preventDefault();
			avatarPop();
		} else if (!target.closest(".ws-avatar-pop")) avatarPop(false);
		else if (target.closest("a.ws-avatar-pop-row")) avatarPop(false);
	});
	document.addEventListener("keydown", (e) => e.key === "Escape" && avatarPop(false));
	document.addEventListener("change", async (e) => {
		const box = (e.target as Element).closest<HTMLInputElement>("[data-ws-full-width]");
		if (!box) return;
		const on = box.checked;
		const apply = (value: boolean) => {
			document.documentElement.classList.toggle("ws-full", value);
			document.querySelectorAll<HTMLInputElement>("[data-ws-full-width]").forEach((b) => (b.checked = value));
		};
		apply(on);
		if (box.closest(".ws-avatar-pop")) setTimeout(() => avatarPop(false), 180);
		try {
			await call("upande_webstore.api.account.set_full_width", { on: on ? 1 : 0 });
		} catch (err) {
			apply(!on);
			toast((err as Error).message, true);
		}
	});
	(window as unknown as { __wsForget?: () => void }).__wsForget = forget;
	document.addEventListener("DOMContentLoaded", () => {
		refreshCartBadge();
		initReveals();
		initOccasionBar();
		warmLater();
	});
	window.webstore = { addToCart, toggleWishlist, refreshCartBadge, openCart, openPalette, call, toast };
})();

export {};
