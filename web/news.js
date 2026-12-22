(() => {
    const get = id => document.getElementById(id);
    const query = get("historyTopic"), source = get("publisher"), cards = get("cards");
    const message = get("feedStatus"), refresh = get("updateFeed"), more = get("moreStories");
    let snapshot, category = "", limit = 9, loading = false;
    let searchState = null;

    function card(story) {
        const node = element("article", "", "headline-card");
        const date = story.published_at
            ? new Date(story.published_at).toLocaleDateString(undefined, {dateStyle: "medium"})
            : "Date unavailable";
        node.append(element("span", story.category, "section-name"),
            element("h2", story.title), element("small", story.source + " · " + date));
        if (story.description) node.append(element("p", story.description));
        const actions = element("div", "", "event-actions");
        addSource(actions, story.url, "Read story ↗");
        const button = element("button", "Explore History", "further-btn");
        button.title = story.topic;
        button.onclick = async () => {
            if (busy) return;
            button.disabled = true;
            try {
                await exploreHistory(story.topic, story.id, "all");
            } finally {
                button.disabled = false;
            }
        };
        actions.append(button);
        node.append(actions);
        return node;
    }

    function render(reset = true) {
        if (!snapshot) return;
        if (reset) limit = 9;
        const words = query.value.trim().toLowerCase().split(/\s+/);
        const matches = snapshot.articles.filter(a => {
            if ((category && a.category !== category) || (source.value && a.source !== source.value)) return false;
            const text = [a.title, a.description, a.topic, a.source, ...a.keywords].join(" ").toLowerCase();
            return words.every(word => text.includes(word));
        });
        get("categories").replaceChildren(...["", ...snapshot.categories].map(name => {
            const button = element("button", name || "All");
            button.setAttribute("aria-pressed", String(category === name));
            button.onclick = () => {
                category = name;
                render();
                get("categories").querySelector("[aria-pressed=true]").focus({preventScroll:true});
            };
            return button;
        }));
        cards.replaceChildren(...matches.slice(0, limit).map(card));
        more.hidden = matches.length <= limit && !(searchState && searchState.hasMore);
        const count = matches.length ? Math.min(limit, matches.length) + " of " + matches.length + " stories"
            : "No matching headlines. Try clearing the filters.";
        const errors = Object.keys(snapshot.errors || {});
        message.textContent = count + " · Collected " + new Date(snapshot.collected_at).toLocaleString()
            + (snapshot.stale ? " · Showing saved headlines" : "")
            + (errors.length ? " · Unavailable feeds: " + errors.join(", ") : "");
    }

    async function load(manual = false) {
        if (loading) return;
        loading = refresh.disabled = true;
        message.textContent = "Checking for headlines…";
        try {
            const url = manual ? "/api/news/refresh" : "/api/news";
            const response = manual
                ? await fetch(url, {method:"POST"})
                : await fetch(url);
            if (!response.ok) throw new Error();
            const data = await response.json();
            const selected = source.value;
            const names = data.sources || [...new Set(data.articles.map(a => a.source))];
            source.replaceChildren(new Option("All sources", ""), ...names.map(name => new Option(name, name)));
            if (names.includes(selected)) source.value = selected;
            snapshot = data;
            searchState = null;
            render(false);
        } catch {
            message.textContent = snapshot ? "Refresh failed. Showing earlier headlines."
                : "News is unavailable. Try Refresh news or explore a topic below.";
        } finally {
            loading = refresh.disabled = false;
        }
    }

    async function loadMoreSearch() {
        if (loading || !searchState || !searchState.hasMore) return;
        loading = refresh.disabled = true;
        try {
            const offset = searchState.offset + 9;
            const response = await fetch(
                "/api/search",
                {
                    method: "POST",
                    headers: {"Content-Type": "application/json"},
                    body: JSON.stringify({
                        query: searchState.query,
                        scope: searchState.scope,
                        category: searchState.category,
                        source: searchState.source,
                        limit: 9,
                        offset: offset
                    })
                }
            );
            if (!response.ok) throw new Error();
            const data = await response.json();
            snapshot.articles.push(...data.news);
            searchState.offset = offset;
            searchState.hasMore = Boolean(data.has_more);
            limit += 9;
            render(false);
        } catch {
            message.textContent = "Couldn’t load more search results.";
        } finally {
            loading = refresh.disabled = false;
        }
    }

    function updateDate() {
        get("edition").textContent = new Date().toLocaleDateString(undefined, {dateStyle:"full"});
    }
    // Read the shared snapshot after a scheduled run, without forcing a new collection.
    async function checkSchedule() {
        if (document.hidden || loading || busy) return;
        updateDate();
        try {
            const response = await fetch("/api/news/status");
            if (!response.ok) return;
            const run = await response.json();
            if (run.next_run_at && (!snapshot || Date.parse(run.last_started_at) > Date.parse(snapshot.collected_at))) {
                await load();
            }
        } catch {
            // Keep the displayed stories during a temporary disconnection.
        }
    }
    updateDate();
    setInterval(checkSchedule, 60000);
    document.addEventListener("visibilitychange", checkSchedule);
    query.oninput = source.onchange = () => render();
    get("clearFilters").onclick = () => {
        query.value = source.value = category = "";
        searchState = null;
        load();
    };
    refresh.onclick = () => load(true);
    more.onclick = () => {
        if (searchState && searchState.hasMore && limit >= snapshot.articles.length) {
            loadMoreSearch();
        } else {
            limit += 9;
            render(false);
        }
    };
    window.addEventListener("historyhop:news", event => {
        const data = event.detail;
        const names = data.sources || [...new Set(data.news.map(a => a.source))];
        source.replaceChildren(new Option("All sources", ""), ...names.map(name => new Option(name, name)));
        snapshot = {
            ...data,
            articles: data.news,
            errors: {},
            collected_at: new Date().toISOString()
        };
        searchState = {
            query: data.query,
            scope: data.scope,
            category: data.category,
            source: data.source,
            offset: 0,
            hasMore: Boolean(data.has_more)
        };
        limit = 9;
        render(false);
    });
    load();
})();
