(() => {
    const get = id => document.getElementById(id);
    const panel = get("scout"), launcher = get("askScout"), log = get("scoutLog");
    const form = get("scoutForm"), field = get("scoutQuestion"), mode = get("scoutMode");
    const turns = [];
    let pending = false;
    function display(open) {
        panel.hidden = !open;
        launcher.hidden = open;
        launcher.setAttribute("aria-expanded", String(open));
        (open ? field : launcher).focus();
    }
    launcher.onclick = () => display(true);
    get("closeScout").onclick = () => display(false);
    panel.onkeydown = e => { if (e.key === "Escape") display(false); };
    function bubble(text, mine = false) {
        const node = document.createElement("div");
        node.textContent = text;
        if (mine) node.className = "mine";
        log.append(node);
        log.scrollTop = log.scrollHeight;
        return node;
    }
    function clear() {
        turns.length = 0;
        log.replaceChildren();
        bubble("Hi, I’m AgentScout. What would you like to know?");
    }
    get("clearScout").onclick = clear;
    clear();
    function setMode(ai) {
        mode.textContent = ai ? ai + " · Recent chat and the open timeline are sent to " + (ai === "Groq" ? "Groq." : "Google.")
            : "Reference mode · Topic lookups use Wikipedia. General AI chat requires Groq or Gemini.";
    }
    fetch("/api/chat").then(r => r.json()).then(d => setMode(d.provider)).catch(() => setMode(false));
    function context() {
        if (get("results").hidden) return "";
        return [get("resultTopic").textContent, ...Array.from(
            document.querySelectorAll("#timeline article:not([hidden])"),
            card => card.querySelector(".event-year").textContent + " — " + card.querySelector("p").textContent
        )].join("\n").slice(0, 6000);
    }
    panel.querySelectorAll("[data-ask]").forEach(btn => btn.onclick = () => {
        field.value = btn.dataset.ask;
        form.requestSubmit();
    });
    form.onsubmit = async e => {
        e.preventDefault();
        const question = field.value.trim();
        if (!question || pending) return;
        pending = true;
        field.value = "";
        const controls = panel.querySelectorAll("button:not(#closeScout)");
        controls.forEach(btn => btn.disabled = true);
        bubble(question, true);
        const reply = bubble("Thinking…");
        try {
            const response = await fetch("/api/chat", {
                method: "POST", headers: {"Content-Type":"application/json"},
                body: JSON.stringify({question, history: turns.slice(-8), timeline: context()}),
                signal: AbortSignal.timeout(45000)
            });
            if (!response.ok) throw new Error();
            const data = await response.json();
            reply.textContent = data.answer;
            setMode(data.mode === "Reference mode" ? null : data.mode);
            if (data.url && /^https?:\/\//i.test(data.url)) {
                const link = document.createElement("a");
                link.href = data.url;
                link.textContent = data.source + " ↗";
                link.target = "_blank";
                link.rel = "noopener noreferrer";
                reply.append(link);
            }
            turns.push({role:"user", text:question}, {role:"model", text:data.answer.slice(0,4000)});
        } catch {
            reply.textContent = "I couldn’t reach the chat service. Please try again.";
            if (!field.value) field.value = question;
        } finally {
            pending = false;
            controls.forEach(btn => btn.disabled = false);
            log.scrollTop = log.scrollHeight;
            if (!panel.hidden) field.focus();
        }
    };
})();
