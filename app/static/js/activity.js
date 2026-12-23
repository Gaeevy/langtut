(() => {
    const panel = document.querySelector(".activity");
    const history = JSON.parse(panel.dataset.history);
    const grid = panel.querySelector(".activity-grid");
    function localToday() {
        const now = new Date();
        return Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
    }
    // Use UTC arithmetic on local calendar dates so DST never skips a square.
    let today = localToday();
    const dateAt = offset => new Date(today + offset * 86400000);
    const key = offset => dateAt(offset).toISOString().slice(0, 10);
    const sum = counts => Object.values(counts).reduce((a, b) => a + b, 0);
    const count = offset => sum(history[key(offset)] || {});
    const total = days => Array.from({length: days}, (_, i) => count(-i)).reduce((a, b) => a + b);
    function updateTotals() {
        const allTime = Object.values(history).reduce((n, counts) => n + sum(counts), 0);
        const totals = [count(0), total(7), total(30), allTime];
        panel.querySelectorAll("dd").forEach((el, i) => {
            el.textContent = totals[i].toLocaleString();
            el.title = "Exercises";
        });

        let streak = 0;
        for (let i = count(0) ? 0 : -1; count(i); i--) streak++;
        panel.querySelector(".activity-streak").textContent = streak ? streak + "-day streak" : "";
    }

    function intensity({study = 0, review = 0, verbs = 0, listen = 0}) {
        // Integer tenths keep exact boundaries for mixed practice.
        const tenths = 10 * study + 5 * (review + verbs) + listen;
        return [1, 100, 250, 500].filter(limit => tenths >= limit).length;
    }

    const details = panel.querySelector(".activity-sessions");
    const cache = new Map();
    function loadDay(day) {
        if (!cache.has(day)) {
            const result = fetch("/api/cards/activity/" + day).then(async response => {
                if (!response.ok) throw new Error("Could not load practice");
                return (await response.json()).sessions;
            });
            cache.set(day, result);
        }
        return cache.get(day);
    }

    function sessionRow({mode, name, items, cards, correct}) {
        const row = document.createElement("div");
        const label = document.createElement("span");
        const result = document.createElement("span");
        const title = {study: "Study", review: "Review", verbs: "Verbs", listen: "Listen"}[mode];
        label.textContent = name ? title + " · " + name : title;
        const size = cards == null ? "" : cards + (cards === 1 ? " card" : " cards");
        if (mode === "listen") {
            result.textContent = items === cards ? size : size + " · " + items + " plays";
        } else if (mode === "verbs") {
            result.textContent = "1 verb";
        } else {
            const score = correct + "/" + items + (mode === "study" ? " correct" : " remembered");
            result.textContent = [size, score].filter(Boolean).join(" · ");
        }
        row.append(label, result);
        return row;
    }

    const fullDate = new Intl.DateTimeFormat("en-US", {dateStyle: "long", timeZone: "UTC"});
    const month = new Intl.DateTimeFormat("en-US", {month: "short", timeZone: "UTC"});

    let selected = 0;
    function selectDay(offset) {
        selected = offset;
        const old = grid.querySelector('[aria-pressed="true"]');
        if (old) {
            old.setAttribute("aria-pressed", "false");
            old.tabIndex = -1;
        }
        const button = grid.querySelector(`[data-offset="${offset}"]`);
        button.tabIndex = 0;
        button.setAttribute("aria-pressed", "true");
        panel.querySelector(".activity-detail strong").textContent = fullDate.format(dateAt(offset));
        details.textContent = count(offset) ? "Loading…" : "No logged practice";
        if (!count(offset)) return;
        const day = key(offset);
        loadDay(day).then(rows => {
            if (key(selected) === day && rows.length) details.replaceChildren(...rows.map(sessionRow));
        }).catch(() => {
            cache.delete(day);
            if (key(selected) === day) details.textContent = "Could not load sessions";
        });
    }

    document.addEventListener("practice-updated", async event => {
        const day = event.detail;
        cache.delete(day);
        try {
            const rows = await loadDay(day);
            const counts = {};
            for (const row of rows) counts[row.mode] = (counts[row.mode] || 0) + row.items;
            history[day] = counts;
            today = localToday();
            updateTotals();
            weeks = undefined;
            render();
        } catch {
            cache.delete(day);
        }
    });

    let weeks;
    function render() {
        const width = grid.clientWidth;
        const columns = width >= 720 ? 52 : Math.max(8, Math.floor((width - 34) / 18));
        if (columns === weeks) return;
        weeks = columns;
        grid.replaceChildren();
        grid.style.setProperty("--weeks", weeks);
        function place(el, x, y, label) {
            el.style.gridColumn = x;
            el.style.gridRow = y;
            if (label) el.textContent = label;
            grid.append(el);
        }
        ["Mon", "Wed", "Fri"].forEach((label, i) => place(document.createElement("span"), 1, 2 + i * 2, label));
        const weekday = (dateAt(0).getUTCDay() + 6) % 7;
        const first = -weekday - 7 * (weeks - 1);
        let lastLabel = -3;
        for (let i = first; i <= 0; i++) {
            const date = dateAt(i);
            const x = Math.floor((i - first) / 7) + 2;
            const y = (i - first) % 7 + 2;
            if (y === 2 && (date.getUTCDate() <= 7 || (i === first && date.getUTCDate() <= 14)) && x - lastLabel >= 3 && x <= weeks) {
                place(document.createElement("span"), x, 1, month.format(date));
                lastLabel = x;
            }
            const n = count(i);
            const cell = document.createElement("button");
            cell.type = "button";
            cell.tabIndex = -1;
            cell.dataset.offset = i;
            cell.dataset.level = intensity(history[key(i)] || {});
            cell.title = `${fullDate.format(date)} · ${n} exercise${n === 1 ? "" : "s"}`;
            cell.setAttribute("aria-label", cell.title);
            cell.setAttribute("aria-pressed", "false");
            if (!i) cell.setAttribute("aria-current", "date");
            cell.onclick = () => selectDay(i);
            place(cell, x, y);
        }
        selectDay(selected < first ? 0 : selected);
    }
    grid.addEventListener("keydown", event => {
        const delta = {ArrowLeft: -7, ArrowRight: 7, ArrowUp: -1, ArrowDown: 1}[event.key];
        if (!delta) return;
        event.preventDefault();
        const next = selected + delta;
        const button = grid.querySelector(`[data-offset="${next}"]`);
        if (button) {
            selectDay(next);
            button.focus();
        }
    });
    updateTotals();
    panel.hidden = false;
    new ResizeObserver(render).observe(grid);
})();
