/* ==========================================================================
   Invio — client behaviour
   ========================================================================== */
(function () {
    'use strict';

    const root = document.documentElement;
    const DESKTOP = 992;

    /* ---------- CSRF: send the token with every same-origin write ---------- */
    (function () {
        const meta = document.querySelector('meta[name="csrf-token"]');
        if (!meta || !window.fetch) return;
        const token = meta.getAttribute('content');
        const nativeFetch = window.fetch.bind(window);
        window.fetch = function (input, init) {
            init = init || {};
            const method = (init.method || (input && input.method) || 'GET').toUpperCase();
            const url = typeof input === 'string' ? input : (input && input.url) || '';
            const sameOrigin = url.startsWith('/') || url.startsWith(window.location.origin);
            if (sameOrigin && !['GET', 'HEAD', 'OPTIONS'].includes(method)) {
                const headers = new Headers(init.headers || (input && input.headers) || {});
                if (!headers.has('X-CSRFToken')) headers.set('X-CSRFToken', token);
                init = Object.assign({}, init, { headers: headers });
            }
            return nativeFetch(input, init);
        };
    })();

    /* ---------- Theme ---------------------------------------------------- */
    const Theme = {
        get() { return root.getAttribute('data-bs-theme') || 'light'; },
        set(t) {
            root.setAttribute('data-bs-theme', t);
            try { localStorage.setItem('invio-theme', t); } catch (e) {}
            document.dispatchEvent(new CustomEvent('invio:theme', { detail: t }));
        },
        toggle() { this.set(this.get() === 'dark' ? 'light' : 'dark'); }
    };
    window.InvioTheme = Theme;

    /* Chart.js defaults that follow the theme */
    function cssVar(name) { return getComputedStyle(root).getPropertyValue(name).trim(); }
    function applyChartDefaults() {
        if (!window.Chart) return;
        const C = window.Chart;
        C.defaults.font.family = cssVar('--font-sans') || 'Geist, system-ui, sans-serif';
        C.defaults.font.size = 12;
        C.defaults.color = cssVar('--muted');
        C.defaults.borderColor = cssVar('--border');
        C.defaults.plugins.legend.labels.usePointStyle = true;
        C.defaults.plugins.legend.labels.pointStyle = 'rectRounded';
        C.defaults.plugins.legend.labels.boxWidth = 8;
        C.defaults.plugins.legend.labels.boxHeight = 8;
        C.defaults.plugins.tooltip.backgroundColor = cssVar('--ink');
        C.defaults.plugins.tooltip.titleColor = cssVar('--bg');
        C.defaults.plugins.tooltip.bodyColor = cssVar('--bg');
        C.defaults.plugins.tooltip.padding = 10;
        C.defaults.plugins.tooltip.cornerRadius = 8;
        C.defaults.plugins.tooltip.boxPadding = 4;
        C.defaults.elements.bar.borderRadius = 6;
        C.defaults.elements.line.borderWidth = 2;
        C.defaults.elements.point.radius = 0;
        C.defaults.elements.point.hoverRadius = 4;
    }
    /* Palette helper for page scripts */
    window.InvioPalette = function () {
        return {
            brand: cssVar('--brand'),
            ink: cssVar('--ink'),
            muted: cssVar('--muted'),
            border: cssVar('--border'),
            surface: cssVar('--surface'),
            success: cssVar('--success'),
            warning: cssVar('--warning'),
            danger: cssVar('--danger'),
            info: cssVar('--info'),
            lime: '#d4f25a',
            series: [cssVar('--brand'), cssVar('--warning'), cssVar('--info'), cssVar('--danger'), '#8b6fd6', '#3aa6a0']
        };
    };
    window.InvioAlpha = function (hex, a) {
        const h = (hex || '').replace('#', '');
        if (h.length !== 6) return hex;
        const n = parseInt(h, 16);
        return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
    };
    applyChartDefaults();

    /* ---------- Toasts --------------------------------------------------- */
    const ICONS = {
        success: 'fa-solid fa-circle-check',
        warning: 'fa-solid fa-triangle-exclamation',
        error: 'fa-solid fa-circle-xmark',
        info: 'fa-solid fa-circle-info'
    };
    function escapeHtml(s) {
        return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    }
    const toast = {
        stack() {
            let s = document.querySelector('.toast-stack');
            if (!s) {
                s = document.createElement('div');
                s.className = 'toast-stack';
                s.setAttribute('aria-live', 'polite');
                document.body.appendChild(s);
            }
            return s;
        },
        show(message, title, type, duration) {
            type = type || 'info';
            duration = duration || 4500;
            const el = document.createElement('div');
            el.className = 'toast-item ' + type;
            el.setAttribute('role', 'status');
            el.innerHTML =
                `<i class="toast-icon ${ICONS[type] || ICONS.info}"></i>` +
                `<div><div class="toast-title">${escapeHtml(title || 'Notice')}</div>` +
                `<div class="toast-msg">${escapeHtml(message)}</div></div>` +
                `<button class="toast-close" type="button" aria-label="Dismiss"><i class="fa-solid fa-xmark"></i></button>`;
            this.stack().appendChild(el);
            const close = () => { el.classList.add('leaving'); setTimeout(() => el.remove(), 200); };
            el.querySelector('.toast-close').addEventListener('click', close);
            setTimeout(close, duration);
        }
    };
    window.toast = toast;

    /* ---------- Number animation ---------------------------------------- */
    function animateValue(el, start, end, duration) {
        if (!el || isNaN(end)) return;
        const isMoney = el.dataset.isMonetary === 'true';
        const decimals = isMoney ? 2 : (String(end).split('.')[1] || '').length;
        const t0 = performance.now();
        function frame(now) {
            const p = Math.min((now - t0) / duration, 1);
            const eased = 1 - Math.pow(1 - p, 3);
            const v = start + (end - start) * eased;
            const txt = v.toLocaleString(undefined, { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
            el.textContent = (isMoney ? '₹' : '') + txt;
            if (p < 1) requestAnimationFrame(frame);
        }
        requestAnimationFrame(frame);
    }
    window.animateValue = animateValue;

    /* ---------- Shared helpers exposed to templates --------------------- */
    window.markNotificationAsRead = function (id) {
        return fetch('/notifications/' + id + '/mark-read', {
            method: 'POST',
            headers: { 'X-Requested-With': 'XMLHttpRequest' }
        })
            .then(r => r.json())
            .then(data => {
                if (data.status !== 'success' && !data.success) return;
                const item = document.getElementById('notification-' + id);
                if (item) item.classList.remove('unread');
                document.querySelectorAll('.notification-badge, .nav-count').forEach(b => {
                    const n = parseInt(b.textContent, 10) - 1;
                    if (n > 0) b.textContent = n; else b.remove();
                });
            })
            .catch(err => console.error(err));
    };

    window.updateProductInfo = function (productId) {
        if (!productId) return;
        fetch('/inventory/api/products/' + productId)
            .then(r => r.json())
            .then(data => {
                const product = data.product || data;
                const q = product.quantity ?? product.quantity_in_stock;
                const cur = document.getElementById('current_quantity');
                const disp = document.getElementById('current_quantity_display');
                const max = document.getElementById('max_quantity');
                if (cur) cur.value = q;
                if (disp) disp.textContent = q;
                if (max) max.value = q;
            })
            .catch(err => console.error(err));
    };

    window.exportTableToCSV = function (tableId, filename) {
        const table = document.getElementById(tableId);
        if (!table) return;
        const csv = [];
        table.querySelectorAll('tr').forEach(tr => {
            const cells = [];
            tr.querySelectorAll('th, td').forEach(c => {
                if (c.querySelector('.btn, .btn-group')) return;
                cells.push('"' + c.textContent.trim().replace(/\s+/g, ' ').replace(/"/g, '""') + '"');
            });
            csv.push(cells.join(','));
        });
        const blob = new Blob([csv.join('\n')], { type: 'text/csv;charset=utf-8;' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = filename || 'export.csv';
        document.body.appendChild(a);
        a.click();
        a.remove();
    };

    window.createChart = function (id, config) {
        const el = document.getElementById(id);
        return el && window.Chart ? new Chart(el, config) : null;
    };

    window.showProgress = function (message) {
        const o = document.createElement('div');
        o.className = 'progress-overlay';
        o.innerHTML = `<div class="progress-spinner"><div class="spinner-border text-primary" role="status"></div><div class="mt-2">${escapeHtml(message || 'Loading…')}</div></div>`;
        document.body.appendChild(o);
        return { hide() { o.classList.add('fade-out'); setTimeout(() => o.remove(), 300); } };
    };

    /* ---------- Shell: sidebar, theme, search, shortcuts ---------------- */
    function initShell() {
        const toggle = document.getElementById('menu-toggle');
        const backdrop = document.getElementById('sidebar-backdrop');
        if (toggle) {
            toggle.addEventListener('click', () => {
                if (window.innerWidth >= DESKTOP) {
                    const collapsed = root.classList.toggle('sidebar-collapsed');
                    try { localStorage.setItem('invio-sidebar', collapsed ? 'collapsed' : 'open'); } catch (e) {}
                } else {
                    root.classList.toggle('sidebar-open');
                }
            });
        }
        if (backdrop) backdrop.addEventListener('click', () => root.classList.remove('sidebar-open'));
        window.addEventListener('resize', () => { if (window.innerWidth >= DESKTOP) root.classList.remove('sidebar-open'); });

        // Collapsed rail tooltips
        document.querySelectorAll('.nav-link-item').forEach(a => {
            if (!window.bootstrap) return;
            const tip = new bootstrap.Tooltip(a, { title: a.dataset.label, placement: 'right', trigger: 'hover' });
            a.addEventListener('show.bs.tooltip', e => { if (!root.classList.contains('sidebar-collapsed')) e.preventDefault(); });
            a.addEventListener('click', () => tip.hide());
        });

        const themeBtn = document.getElementById('theme-toggle');
        if (themeBtn) themeBtn.addEventListener('click', () => Theme.toggle());

        // Page search: filters rows of tables / list items on the current page
        const search = document.getElementById('global-search');
        if (search) {
            search.addEventListener('input', () => {
                const q = search.value.trim().toLowerCase();
                document.querySelectorAll('.main-content table tbody tr, .main-content .searchable-item').forEach(r => {
                    r.style.display = !q || r.textContent.toLowerCase().includes(q) ? '' : 'none';
                });
            });
            search.addEventListener('keydown', e => { if (e.key === 'Escape') { search.value = ''; search.dispatchEvent(new Event('input')); search.blur(); } });
        }

        document.addEventListener('keydown', e => {
            const typing = /input|textarea|select/i.test(e.target.tagName) || e.target.isContentEditable;
            if (e.key === '/' && !typing && search) { e.preventDefault(); search.focus(); return; }
            if (!e.altKey) return;
            const k = e.key.toLowerCase();
            if (k === 'n') {
                const add = document.querySelector('.main-content a.btn-primary:not(.disabled)');
                if (add) { e.preventDefault(); add.click(); }
            } else if (k === 's') {
                const sub = document.querySelector('.main-content button[type="submit"]:not(.disabled), .main-content input[type="submit"]');
                if (sub) { e.preventDefault(); sub.click(); }
            } else if (k === 'h') {
                e.preventDefault(); window.location.href = '/';
            } else if (k === 't') {
                e.preventDefault(); Theme.toggle();
            }
        });
    }

    function initBootstrapBits() {
        if (!window.bootstrap) return;
        document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(el => bootstrap.Tooltip.getOrCreateInstance(el));
    }

    /* Flash messages → toasts (in-app only; auth pages keep inline alerts) */
    function initFlashes() {
        if (!document.querySelector('.app-shell')) return;
        document.querySelectorAll('.flash-stack .alert').forEach(a => {
            const type = a.classList.contains('alert-success') ? 'success'
                : a.classList.contains('alert-warning') ? 'warning'
                : (a.classList.contains('alert-danger') || a.classList.contains('alert-error')) ? 'error' : 'info';
            const titles = { success: 'Done', warning: 'Heads up', error: 'Something went wrong', info: 'Notice' };
            toast.show(a.textContent.trim(), titles[type], type);
            a.remove();
        });
        document.querySelectorAll('.flash-stack:empty').forEach(s => s.remove());
    }

    /* Animated KPI numbers */
    function initStats() {
        document.querySelectorAll('[data-count]').forEach(el => {
            const end = parseFloat(el.dataset.count);
            if (isNaN(end)) return;
            el.dataset.isMonetary = el.dataset.money === 'true' ? 'true' : 'false';
            animateValue(el, 0, end, 900);
        });
    }

    /* ---------- Barcode camera (product form) --------------------------- */
    function initCamera() {
        const modalEl = document.getElementById('cameraModal');
        const openBtn = document.getElementById('open-camera-btn');
        if (!modalEl || !openBtn) return;

        const cancelBtn = document.getElementById('cancel-camera-btn');
        const captureBtn = document.getElementById('capture-btn');
        const retryBtn = document.getElementById('retry-btn');
        const useBtn = document.getElementById('use-image-btn');
        const video = document.getElementById('cameraVideo');
        const preview = document.getElementById('previewImage');
        const hidden = document.getElementById('barcodeImageData');
        const skuInput = document.getElementById('sku-input');
        let stream = null;
        let modal = null;

        function show(el, on) { if (el) el.style.display = on ? '' : 'none'; }
        function stop() {
            if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; }
            if (video) video.srcObject = null;
        }
        function reset() {
            show(preview, false);
            if (preview) { preview.removeAttribute('src'); delete preview.dataset.capturedData; }
            show(video, false);
            show(captureBtn, true); show(retryBtn, false); show(useBtn, false);
        }
        function start() {
            navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } })
                .then(s => {
                    stream = s;
                    video.srcObject = s;
                    show(video, true); show(preview, false);
                    show(captureBtn, true); show(retryBtn, false); show(useBtn, false);
                    video.play();
                })
                .catch(err => {
                    if (modal) modal.hide();
                    toast.show('Unable to access camera: ' + err.message, 'Camera', 'error');
                });
        }
        function decode(dataURL) {
            if (!window.Quagga) return;
            Quagga.decodeSingle({
                src: dataURL, numOfWorkers: 0, locate: true,
                inputStream: { size: 800 },
                locator: { patchSize: 'medium', halfSample: false },
                decoder: { readers: ['code_128_reader', 'ean_reader', 'ean_8_reader', 'upc_reader', 'code_39_reader'] }
            }, result => {
                if (result && result.codeResult && result.codeResult.code) {
                    if (skuInput) skuInput.value = result.codeResult.code.trim();
                    toast.show('Barcode ' + result.codeResult.code.trim() + ' detected.', 'Scanned', 'success');
                } else {
                    toast.show('No barcode detected. Try again with better lighting.', 'Scan', 'warning');
                }
            });
        }

        openBtn.addEventListener('click', () => {
            modal = modal || new bootstrap.Modal(modalEl, { backdrop: 'static', keyboard: false });
            modal.show();
            start();
        });
        if (cancelBtn) cancelBtn.addEventListener('click', () => { stop(); reset(); if (modal) modal.hide(); });
        if (captureBtn) captureBtn.addEventListener('click', () => {
            if (!stream) return;
            const c = document.createElement('canvas');
            c.width = video.videoWidth; c.height = video.videoHeight;
            c.getContext('2d').drawImage(video, 0, 0, c.width, c.height);
            const url = c.toDataURL('image/png');
            preview.src = url; preview.dataset.capturedData = url;
            show(preview, true); show(video, false);
            stop();
            show(captureBtn, false); show(retryBtn, true); show(useBtn, true);
            decode(url);
        });
        if (retryBtn) retryBtn.addEventListener('click', () => { reset(); start(); });
        if (useBtn) useBtn.addEventListener('click', () => {
            if (hidden && preview.dataset.capturedData) hidden.value = preview.dataset.capturedData;
            reset();
            if (modal) modal.hide();
        });
        modalEl.addEventListener('hidden.bs.modal', () => { stop(); reset(); });
    }

    /* ---------- Analytics page ------------------------------------------ */
    let analyticsCharts = [];
    function initAnalyticsCharts() {
        if (!window.Chart || !Array.isArray(window.mlResults)) return;
        analyticsCharts.forEach(c => c.destroy());
        analyticsCharts = [];
        const P = window.InvioPalette();
        const data = window.mlResults;
        const names = data.map(r => r.product_name);
        const days = data.map(r => r.predicted_days_until_reorder);
        const immediate = data.filter(r => r.predicted_days_until_reorder === 0).length;
        const safe = data.length - immediate;
        const pop = [1, 2, 3].map(i => data.filter(r => r.popularity_index === i).length);
        const grid = { color: P.border, drawTicks: false };
        const axes = {
            x: { grid: { display: false }, border: { display: false } },
            y: { beginAtZero: true, grid, border: { display: false }, ticks: { precision: 0, padding: 8 } }
        };

        const popEl = document.getElementById('popularityBarChartSmall');
        if (popEl) analyticsCharts.push(new Chart(popEl, {
            type: 'bar',
            data: { labels: ['Low', 'Medium', 'High'], datasets: [{ data: pop, backgroundColor: [P.border, InvioAlpha(P.brand, .55), P.brand], maxBarThickness: 56 }] },
            options: { maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: axes }
        }));

        const barEl = document.getElementById('barChartSmall');
        if (barEl) analyticsCharts.push(new Chart(barEl, {
            type: 'bar',
            data: { labels: names, datasets: [{ label: 'Days', data: days, backgroundColor: days.map(d => d === 0 ? P.danger : d < 7 ? P.warning : InvioAlpha(P.brand, .8)), maxBarThickness: 28 }] },
            options: { maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: axes }
        }));

        const pieEl = document.getElementById('pieChartSmall');
        if (pieEl) analyticsCharts.push(new Chart(pieEl, {
            type: 'doughnut',
            data: { labels: ['Restock now', 'Healthy'], datasets: [{ data: [immediate, safe], backgroundColor: [P.danger, P.brand], borderColor: P.surface, borderWidth: 3 }] },
            options: { maintainAspectRatio: false, cutout: '72%', plugins: { legend: { position: 'bottom' } } }
        }));
    }

    function initAnalyticsActions() {
        const analyse = document.getElementById('analyseBtn');
        if (analyse && window.analysisRunUrl) {
            const label = analyse.innerHTML;
            analyse.addEventListener('click', () => {
                analyse.disabled = true;
                analyse.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Running analysis';
                fetch(window.analysisRunUrl, { method: 'POST', headers: { 'Content-Type': 'application/json' } })
                    .then(r => r.json().catch(() => ({})).then(d => { if (!r.ok) throw new Error(d.error || 'Server returned ' + r.status); return d; }))
                    .then(d => { if (!d.success) throw new Error(d.error || 'Analysis failed'); window.location.reload(); })
                    .catch(err => {
                        console.error(err);
                        toast.show(err.message || 'Analysis failed. Check the server logs for details.', 'Analysis', 'error');
                        analyse.disabled = false;
                        analyse.innerHTML = label;
                    });
            });
        }
        const email = document.getElementById('emailBtn');
        if (email && window.analysisEmailUrl) {
            const label = email.innerHTML;
            email.addEventListener('click', () => {
                email.disabled = true;
                email.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Sending';
                fetch(window.analysisEmailUrl, { method: 'POST' })
                    .then(r => r.json())
                    .then(d => {
                        if (!d.success) throw new Error(d.error || 'Unknown error');
                        toast.show('Report emailed to all users.', 'Sent', 'success');
                    })
                    .catch(err => { console.error(err); toast.show(err.message || 'Failed to send the report email.', 'Email', 'error'); })
                    .finally(() => { email.disabled = false; email.innerHTML = label; });
            });
        }
    }

    /* ---------- Boot ---------------------------------------------------- */
    document.addEventListener('DOMContentLoaded', () => {
        applyChartDefaults();
        initShell();
        initBootstrapBits();
        initFlashes();
        initStats();
        initCamera();
        initAnalyticsCharts();
        initAnalyticsActions();
    });

    // Re-skin all charts when the theme changes
    document.addEventListener('invio:theme', () => {
        applyChartDefaults();
        if (!window.Chart) return;
        initAnalyticsCharts();
        Object.values(Chart.instances || {}).forEach(c => {
            c.update('none');
        });
    });
})();
