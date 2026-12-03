"use strict";

const els = {
  track: document.getElementById("track"),
  status: document.getElementById("status"),
  connection: document.getElementById("connection"),
  topic: document.getElementById("topic"),
  stats: document.getElementById("stats"),
  tabs: document.getElementById("phase-tabs"),
  publicFeed: document.getElementById("public-feed"),
  publicCount: document.getElementById("public-count"),
  errorBanner: document.getElementById("error-banner"),
  resultBanner: document.getElementById("result-banner"),
  agentPanels: [0, 1].map((index) => {
    const panel = document.getElementById(`agent-panel-${index}`);
    return {
      panel,
      name: panel.querySelector("[data-agent-name]"),
      meta: panel.querySelector("[data-agent-meta]"),
      system: panel.querySelector("[data-agent-system]"),
      systemPre: panel.querySelector("[data-agent-system] pre"),
      feed: panel.querySelector("[data-agent-feed]"),
    };
  }),
};

const state = {
  snap: null,
  active: null,
  es: null,
};

const stickiness = new WeakMap();
const URL_RE = /https?:\/\/[^\s<>"']+/g;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function formatNumber(value) {
  return new Intl.NumberFormat("en-US").format(Number(value) || 0);
}

function formatTokens(value) {
  const n = Number(value) || 0;
  if (n >= 1_000_000) return (n / 1_000_000).toFixed(1) + "M";
  if (n >= 1_000) return (n / 1_000).toFixed(1) + "k";
  return String(n);
}

function slug(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

function turnLabel(phase, index) {
  const prefix = phase === "consensus" ? "C" : "T";
  return prefix + String(index).padStart(2, "0");
}

function isHttpUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:";
  } catch {
    return false;
  }
}

function appendRichText(container, text) {
  const source = String(text || "");
  let lastIndex = 0;
  let match;
  URL_RE.lastIndex = 0;
  while ((match = URL_RE.exec(source)) !== null) {
    let raw = match[0];
    let trailing = "";
    while (/[.,;:!?\])]$/.test(raw)) {
      trailing = raw.slice(-1) + trailing;
      raw = raw.slice(0, -1);
    }
    if (match.index > lastIndex) {
      container.appendChild(
        document.createTextNode(source.slice(lastIndex, match.index))
      );
    }
    if (isHttpUrl(raw)) {
      const anchor = el("a", "", raw);
      anchor.href = raw;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      container.appendChild(anchor);
    } else {
      container.appendChild(document.createTextNode(raw));
    }
    if (trailing) container.appendChild(document.createTextNode(trailing));
    lastIndex = match.index + match[0].length;
  }
  if (lastIndex < source.length) {
    container.appendChild(document.createTextNode(source.slice(lastIndex)));
  }
}

function safeHref(value) {
  return isHttpUrl(value) ? String(value) : null;
}

function annotationItems(annotations) {
  const seen = new Set();
  const items = [];
  for (const annotation of annotations || []) {
    const citation = annotation && (annotation.url_citation || annotation);
    const url = citation && citation.url;
    if (!url || seen.has(url)) continue;
    seen.add(url);
    items.push({ title: citation.title || url, url });
  }
  return items;
}

function appendAnnotations(container, annotations) {
  for (const item of annotationItems(annotations)) {
    const href = safeHref(item.url);
    if (!href) continue;
    const anchor = el("a", "annotation", item.title);
    anchor.href = href;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    anchor.title = item.url;
    container.appendChild(anchor);
  }
}

function baseSnapshot() {
  return {
    meta: {},
    status: "idle",
    active_phase: null,
    phases: {},
    result: null,
    error: null,
    usage: {
      prompt_tokens: 0,
      completion_tokens: 0,
      total_tokens: 0,
      cached_tokens: 0,
      reasoning_tokens: 0,
      searches: 0,
      fetches: 0,
    },
    last_seq: 0,
  };
}

function agentNames() {
  const declared = state.snap && state.snap.meta && state.snap.meta.agents;
  const names = [];
  if (Array.isArray(declared)) {
    for (const agent of declared) {
      if (agent && agent.name) names.push(agent.name);
    }
  }
  const phase = currentPhase();
  if (names.length < 2 && phase && phase.agents) {
    for (const name of Object.keys(phase.agents)) {
      if (!names.includes(name)) names.push(name);
    }
  }
  const fallback = ["Auditor", "Red Team"];
  while (names.length < 2) names.push(fallback[names.length]);
  return names.slice(0, 2);
}

function agentIndex(name) {
  return agentNames().indexOf(name);
}

function phaseNames() {
  const existing = Object.keys((state.snap && state.snap.phases) || {});
  const order = ["debate", "consensus"];
  return order
    .filter((name) => existing.includes(name))
    .concat(existing.filter((name) => !order.includes(name)));
}

function currentPhase() {
  if (!state.snap || !state.active) return null;
  return state.snap.phases[state.active] || null;
}

function ensurePhase(name) {
  if (!state.snap) state.snap = baseSnapshot();
  if (!state.snap.phases[name]) {
    state.snap.phases[name] = {
      label: name === "consensus" ? "Consensus" : "Debate",
      max_turns: 0,
      status: "running",
      agents: {},
      public_turns: [],
    };
  }
  return state.snap.phases[name];
}

function ensureAgent(phaseName, name) {
  const phase = ensurePhase(phaseName);
  if (!phase.agents[name]) {
    phase.agents[name] = {
      name,
      model: "",
      thinking: false,
      system_prompt: "",
      timeline: [],
      turn_count: 0,
      tool_count: 0,
      search_count: 0,
      fetch_count: 0,
    };
  }
  return phase.agents[name];
}

function findAssistant(agent, index) {
  for (let i = agent.timeline.length - 1; i >= 0; i -= 1) {
    const entry = agent.timeline[i];
    if (entry.kind === "assistant" && entry.turn === index) return entry;
  }
  return null;
}

function findPublic(phase, index) {
  for (let i = phase.public_turns.length - 1; i >= 0; i -= 1) {
    if (phase.public_turns[i].index === index) return phase.public_turns[i];
  }
  return null;
}

function recountAgent(agent) {
  const tools = [];
  for (const entry of agent.timeline || []) {
    if (entry.kind === "assistant") {
      for (const tool of entry.tools || []) tools.push(tool);
    }
  }
  agent.tool_count = tools.length;
  agent.search_count = tools.filter(
    (tool) => tool.action && tool.action.type === "search"
  ).length;
  agent.fetch_count = tools.filter(
    (tool) =>
      tool.action &&
      ["open_page", "find_in_page", "read_link"].includes(tool.action.type)
  ).length;
  agent.code_count = tools.filter(
    (tool) => tool.action && tool.action.type === "run_python"
  ).length;
}

function computeToolTotals() {
  let searches = 0;
  let fetches = 0;
  let code = 0;
  for (const phase of Object.values((state.snap && state.snap.phases) || {})) {
    for (const agent of Object.values(phase.agents || {})) {
      searches += agent.search_count || 0;
      fetches += agent.fetch_count || 0;
      code += agent.code_count || 0;
    }
  }
  return { searches, fetches, code };
}

function isSticky(feed) {
  return stickiness.get(feed) !== false;
}

function settle(feed) {
  if (!feed) return;
  requestAnimationFrame(() => {
    if (isSticky(feed)) feed.scrollTop = feed.scrollHeight;
  });
}

function clearEmpty(feed) {
  const empty = feed.querySelector(".empty");
  if (empty) empty.remove();
}

function publicId(phase, index) {
  return `public-${phase}-${index}`;
}

function privateId(phase, agentName, index) {
  return `private-${phase}-${slug(agentName)}-${index}`;
}

function statusChip(status) {
  const value = String(status || "running");
  const cls =
    value === "streaming" || value === "running"
      ? "live"
      : value === "error"
        ? "error"
        : "";
  return el("span", `chip ${cls}`, value);
}

function markerChip(entry) {
  if (entry.marker) {
    return el(
      "span",
      `chip ${entry.marker === "AGREE" ? "agree" : "propose"}`,
      entry.marker
    );
  }
  if (entry.ready) return el("span", "chip ready", "ready");
  return null;
}

function renderPublicTurn(turn, phase) {
  const article = el(
    "article",
    `turn ${agentIndex(turn.agent) === 1 ? "b" : "a"}`
  );
  article.id = publicId(phase, turn.index);
  const head = el("div", "turn-head");
  head.appendChild(el("span", "turn-id", turnLabel(phase, turn.index)));
  head.appendChild(
    el(
      "span",
      `agent-badge ${agentIndex(turn.agent) === 1 ? "b" : "a"}`,
      turn.agent
    )
  );
  head.appendChild(statusChip(turn.status));
  const marker = markerChip(turn);
  if (marker) head.appendChild(marker);
  article.appendChild(head);

  const content = el("div", "turn-content");
  content.dataset.role = "content";
  if (turn.content) {
    appendRichText(content, turn.content);
  } else if (turn.status === "streaming") {
    content.classList.add("placeholder");
    content.dataset.placeholder = "1";
    content.appendChild(el("span", "working", "waiting for public reply"));
  } else {
    content.classList.add("placeholder");
    content.textContent = "(no public response)";
  }
  article.appendChild(content);

  const annotations = el("div", "annotations");
  annotations.dataset.role = "annotations";
  appendAnnotations(annotations, turn.annotations);
  article.appendChild(annotations);
  return article;
}

function renderInputEntry(entry, phase) {
  const details = el("details", "input-box");
  const summary = el(
    "summary",
    "",
    `Input for ${turnLabel(phase, entry.turn)} · ${formatNumber(
      (entry.text || "").length
    )} chars`
  );
  const pre = el("pre", "", entry.text || "");
  details.appendChild(summary);
  details.appendChild(pre);
  return details;
}

function toolLabel(tool) {
  const action = tool.action || {};
  if (action.type === "search") return "Web search";
  if (action.type === "open_page") return "Open page";
  if (action.type === "find_in_page") return "Find in page";
  if (action.type === "read_link") return "Read URL";
  if (action.type === "run_python") return "Python";
  return String(tool.kind || tool.type || "Web tool");
}

function toolActionText(tool) {
  const action = tool.action || {};
  if (action.type === "search") {
    return (action.queries || []).join(" · ");
  }
  if (action.type === "open_page" || action.type === "read_link") {
    return action.url || "";
  }
  if (action.type === "find_in_page") {
    return `${action.url || ""} · "${action.pattern || ""}"`;
  }
  if (action.type === "run_python") {
    const code = String(action.code || "");
    const first = code.split("\n")[0] || "";
    return `${first.slice(0, 100)}${code.length > 100 ? "…" : ""}`;
  }
  return String(tool.kind || "");
}

function toolStatusClass(status) {
  if (status === "completed") return "completed";
  if (status === "failed") return "failed";
  if (status === "running") return "running";
  return "";
}

function appendSource(container, source) {
  const href = safeHref(source.url);
  const block = el("div", "tool-source");
  if (href) {
    const anchor = el("a", "tool-source-title", source.title || source.url);
    anchor.href = href;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    block.appendChild(anchor);
  } else {
    block.appendChild(el("div", "tool-source-title", source.title || "Source"));
  }
  if (source.url) {
    block.appendChild(el("span", "tool-source-url", source.url));
  }
  if (source.site_name) {
    block.appendChild(el("span", "tool-source-url", source.site_name));
  }
  if (source.snippet) {
    block.appendChild(el("p", "tool-source-snippet", source.snippet));
  }
  container.appendChild(block);
}

function renderTool(tool) {
  const details = el("details", "tool-box");
  details.open = true;
  const summary = el("summary");
  summary.appendChild(el("span", "tool-kind", toolLabel(tool)));
  const actionText = toolActionText(tool);
  if (actionText) {
    summary.appendChild(el("span", "tool-action", actionText));
  }
  const status = String(tool.status || "running");
  summary.appendChild(
    el("span", `tool-status ${toolStatusClass(status)}`, status)
  );
  details.appendChild(summary);

  const body = el("div", "tool-body");
  const action = tool.action || {};
  if (action.code) {
    body.appendChild(el("pre", "tool-code", action.code));
  }
  if (tool.output) {
    body.appendChild(el("pre", "tool-output", tool.output));
  }
  if (Array.isArray(action.queries) && action.queries.length) {
    const queries = el("div", "tool-queries");
    for (const query of action.queries) {
      queries.appendChild(el("span", "query", query));
    }
    body.appendChild(queries);
  }

  if (tool.page) {
    const page = el("div", "tool-page");
    page.appendChild(document.createTextNode("Page: "));
    const href = safeHref(tool.page.url);
    if (href) {
      const anchor = el("a", "", tool.page.title || tool.page.url);
      anchor.href = href;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      page.appendChild(anchor);
    } else {
      page.appendChild(
        document.createTextNode(tool.page.title || tool.page.url || "")
      );
    }
    if (tool.page.published_at) {
      page.appendChild(
        document.createTextNode(` · ${tool.page.published_at}`)
      );
    }
    body.appendChild(page);
  }

  const sources = Array.isArray(tool.sources) ? tool.sources : [];
  const shown = sources.slice(0, 6);
  for (const source of shown) appendSource(body, source);
  if (sources.length > shown.length) {
    body.appendChild(
      el("div", "tool-page", `+${sources.length - shown.length} more sources`)
    );
  }

  if (tool.error) {
    const errorText =
      typeof tool.error === "string"
        ? tool.error
        : tool.error.code || JSON.stringify(tool.error);
    body.appendChild(el("div", "tool-error", `error: ${errorText}`));
  } else if (
    sources.length === 0 &&
    !tool.page &&
    (status === "completed" || status === "failed")
  ) {
    body.appendChild(el("div", "tool-page", "No results returned."));
  }

  if (body.childNodes.length) details.appendChild(body);
  return details;
}

function renderToolsInto(container, tools) {
  clear(container);
  for (const tool of tools || []) container.appendChild(renderTool(tool));
}

function renderAssistantEntry(agentName, entry, phase) {
  const article = el("article", "entry assistant");
  article.id = privateId(phase, agentName, entry.turn);

  const head = el("div", "entry-head");
  head.appendChild(el("span", "turn-id", turnLabel(phase, entry.turn)));
  head.appendChild(statusChip(entry.status));
  const marker = markerChip(entry);
  if (marker) head.appendChild(marker);
  article.appendChild(head);

  const reasoningBox = el("details", "reasoning-box");
  reasoningBox.dataset.role = "reasoning-box";
  reasoningBox.hidden = !entry.reasoning;
  reasoningBox.open = Boolean(entry.reasoning);
  const reasoningSummary = el("summary");
  reasoningSummary.appendChild(document.createTextNode("Internal reasoning "));
  const reasoningCount = el(
    "span",
    "muted",
    entry.reasoning ? `${formatNumber(entry.reasoning.length)} chars` : ""
  );
  reasoningCount.dataset.role = "reasoning-count";
  reasoningSummary.appendChild(reasoningCount);
  reasoningBox.appendChild(reasoningSummary);
  const reasoningText = el("div", "reasoning-text", entry.reasoning || "");
  reasoningText.dataset.role = "reasoning";
  reasoningBox.appendChild(reasoningText);
  article.appendChild(reasoningBox);

  const tools = el("div", "tools");
  tools.dataset.role = "tools";
  renderToolsInto(tools, entry.tools || []);
  article.appendChild(tools);

  const content = el("div", "entry-content");
  content.dataset.role = "content";
  if (entry.content) {
    appendRichText(content, entry.content);
  } else if (entry.status === "streaming") {
    content.classList.add("placeholder");
    content.dataset.placeholder = "1";
    content.appendChild(el("span", "working", "researching / reasoning"));
  } else {
    content.classList.add("placeholder");
    content.textContent = "(no public response)";
  }
  article.appendChild(content);

  const annotations = el("div", "annotations");
  annotations.dataset.role = "annotations";
  appendAnnotations(annotations, entry.annotations);
  article.appendChild(annotations);

  const metaChips = [];
  const usage = entry.usage || {};
  if (usage.prompt_tokens || usage.completion_tokens) {
    metaChips.push(
      el(
        "span",
        "usage-chip",
        `in ${formatTokens(usage.prompt_tokens)} · out ${formatTokens(
          usage.completion_tokens
        )}`
      )
    );
  }
  const reasoningTokens =
    usage.completion_tokens_details &&
    usage.completion_tokens_details.reasoning_tokens;
  if (reasoningTokens) {
    metaChips.push(
      el("span", "usage-chip", `reasoning ${formatTokens(reasoningTokens)}`)
    );
  }
  if (usage.server_tool_use) {
    metaChips.push(
      el(
        "span",
        "usage-chip",
        `search ${usage.server_tool_use.tool_search || 0} · fetch ${
          usage.server_tool_use.tool_fetch || 0
        }`
      )
    );
  }
  if (typeof entry.elapsed === "number") {
    metaChips.push(el("span", "usage-chip", `${entry.elapsed.toFixed(1)}s`));
  }
  if (entry.finish_reason && entry.finish_reason !== "stop") {
    metaChips.push(
      el("span", "usage-chip", `finish: ${entry.finish_reason}`)
    );
  }
  if (metaChips.length) {
    const meta = el("div", "entry-meta");
    for (const chip of metaChips) meta.appendChild(chip);
    article.appendChild(meta);
  }
  return article;
}

function renderAgentMeta(index) {
  const phase = currentPhase();
  const name = agentNames()[index];
  const agent = phase && phase.agents ? phase.agents[name] : null;
  const meta = els.agentPanels[index].meta;
  clear(meta);
  if (!agent) return;
  const chip = (label, value, cls) => {
    const node = el("span", `meta-chip ${cls || ""}`);
    node.appendChild(document.createTextNode(label + " "));
    node.appendChild(el("strong", "", value));
    return node;
  };
  meta.appendChild(chip("model", agent.model || "—"));
  meta.appendChild(
    chip(
      "thinking",
      agent.thinking ? "on" : "off",
      agent.thinking ? "thinking-on" : "thinking-off"
    )
  );
  meta.appendChild(chip("turns", agent.turn_count || 0));
  meta.appendChild(chip("tools", agent.tool_count || 0));
  meta.appendChild(chip("search", agent.search_count || 0));
  meta.appendChild(chip("fetch", agent.fetch_count || 0));
  meta.appendChild(chip("code", agent.code_count || 0));
}

function renderAgentPanel(index) {
  const phase = currentPhase();
  const panel = els.agentPanels[index];
  const names = agentNames();
  const name = names[index];
  panel.name.textContent = name || `Agent ${index + 1}`;
  if (!state.snap) return;
  if (!phase) {
    clear(panel.meta);
    panel.system.hidden = true;
    clear(panel.feed);
    panel.feed.appendChild(el("div", "empty", "Waiting for the run to start."));
    return;
  }
  const agent = phase.agents ? phase.agents[name] : null;
  if (!agent) {
    clear(panel.meta);
    panel.system.hidden = true;
    clear(panel.feed);
    panel.feed.appendChild(el("div", "empty", "Waiting for this agent."));
    return;
  }
  renderAgentMeta(index);
  panel.system.hidden = !agent.system_prompt;
  panel.systemPre.textContent = agent.system_prompt || "";
  clear(panel.feed);
  if (!agent.timeline || agent.timeline.length === 0) {
    panel.feed.appendChild(el("div", "empty", "No private context yet."));
  } else {
    for (const entry of agent.timeline) {
      if (entry.kind === "user") {
        panel.feed.appendChild(renderInputEntry(entry, state.active));
      } else {
        panel.feed.appendChild(
          renderAssistantEntry(name, entry, state.active)
        );
      }
    }
  }
  stickiness.set(panel.feed, true);
  settle(panel.feed);
}

function renderAgentHeaders() {
  const names = agentNames();
  els.agentPanels.forEach((panel, index) => {
    panel.name.textContent = names[index] || `Agent ${index + 1}`;
    renderAgentMeta(index);
  });
}

function renderPhase() {
  if (!state.snap) return;
  const names = phaseNames();
  if (!state.active || !state.snap.phases[state.active]) {
    state.active = names[0] || null;
  }
  const phase = currentPhase();
  renderAgentHeaders();
  if (!phase) {
    clear(els.publicFeed);
    els.publicFeed.appendChild(
      el("div", "empty", "Waiting for the run to start.")
    );
    els.publicCount.textContent = "";
    for (let i = 0; i < 2; i += 1) renderAgentPanel(i);
    return;
  }

  clear(els.publicFeed);
  if (!phase.public_turns || phase.public_turns.length === 0) {
    els.publicFeed.appendChild(
      el(
        "div",
        "empty",
        phase.status === "running"
          ? "Waiting for the first public turn."
          : "No public turns in this phase."
      )
    );
  } else {
    for (const turn of phase.public_turns) {
      els.publicFeed.appendChild(renderPublicTurn(turn, state.active));
    }
  }
  els.publicCount.textContent = `${phase.public_turns.length} public turn${
    phase.public_turns.length === 1 ? "" : "s"
  }`;
  stickiness.set(els.publicFeed, true);
  settle(els.publicFeed);
  for (let i = 0; i < 2; i += 1) renderAgentPanel(i);
}

function renderTabs() {
  clear(els.tabs);
  if (!state.snap) return;
  for (const name of phaseNames()) {
    const phase = state.snap.phases[name];
    const tab = el("button", "tab");
    tab.type = "button";
    tab.appendChild(el("span", `tab-dot ${phase.status || ""}`));
    tab.appendChild(el("span", "", phase.label || name));
    tab.appendChild(
      el(
        "span",
        "tab-count",
        `${phase.public_turns.length}/${phase.max_turns || "?"}`
      )
    );
    if (state.active === name) tab.classList.add("active");
    tab.addEventListener("click", () => {
      state.active = name;
      renderPhase();
      renderHeader();
      renderTabs();
    });
    els.tabs.appendChild(tab);
  }
}

function statChip(label, value, suffix) {
  const chip = el("span", "stat");
  chip.appendChild(document.createTextNode(label + " "));
  chip.appendChild(el("strong", "", value));
  if (suffix) chip.appendChild(document.createTextNode(" " + suffix));
  return chip;
}

function renderHeader() {
  if (!state.snap) return;
  const meta = state.snap.meta || {};
  els.track.textContent = meta.track_id || "waiting for run";
  els.topic.textContent = meta.topic || "No topic yet.";
  const status = state.snap.status || "idle";
  els.status.className = `status ${status}`;
  const statusText = els.status.querySelector(".status-text");
  if (statusText) statusText.textContent = status;

  const phase = currentPhase();
  const usage = state.snap.usage || {};
  const used = phase ? phase.public_turns.length : 0;
  const max = phase ? phase.max_turns : 0;
  clear(els.stats);
  if (phase) {
    els.stats.appendChild(
      statChip(
        "Phase",
        phase.label || state.active,
        `${used}/${max || "?"}`
      )
    );
  }
  els.stats.appendChild(statChip("Prompt", formatTokens(usage.prompt_tokens)));
  els.stats.appendChild(statChip("Output", formatTokens(usage.completion_tokens)));
  if (usage.reasoning_tokens) {
    els.stats.appendChild(
      statChip("Reasoning", formatTokens(usage.reasoning_tokens))
    );
  }
  const toolTotals = computeToolTotals();
  els.stats.appendChild(statChip("Search", toolTotals.searches));
  els.stats.appendChild(statChip("Fetch", toolTotals.fetches));
  if (toolTotals.code) {
    els.stats.appendChild(statChip("Code", toolTotals.code));
  }
}

function appendArtifacts(container, artifacts) {
  if (!artifacts) return;
  const entries = Object.entries(artifacts);
  if (!entries.length) return;
  for (const [key, value] of entries) {
    const line = el("div", "artifact", `${key}: ${value}`);
    container.appendChild(line);
  }
}

function renderBanners() {
  if (!state.snap) return;
  if (state.snap.error) {
    clear(els.errorBanner);
    els.errorBanner.appendChild(el("strong", "", "Run error"));
    els.errorBanner.appendChild(el("pre", "", state.snap.error));
    appendArtifacts(els.errorBanner, state.snap.error_artifacts);
    els.errorBanner.classList.remove("hidden");
  } else {
    els.errorBanner.classList.add("hidden");
  }

  const result = state.snap.result;
  if (result && !state.snap.error) {
    clear(els.resultBanner);
    els.resultBanner.appendChild(
      el("strong", "", result.agreed ? "Agreed conclusion" : "No agreement")
    );
    let summary = "";
    if (result.agreed) {
      summary = result.conclusion || "";
    } else if (result.final_proposal) {
      summary = `Last proposal (${result.final_proposal_author || "unknown"}):\n\n${result.final_proposal}`;
    } else {
      summary = "No proposal was produced.";
    }
    els.resultBanner.appendChild(el("pre", "", summary));
    appendArtifacts(els.resultBanner, result.artifacts);
    els.resultBanner.classList.remove("hidden");
  } else {
    els.resultBanner.classList.add("hidden");
  }
}

function renderAll() {
  if (!state.snap) return;
  renderHeader();
  renderTabs();
  renderPhase();
  renderBanners();
}

function setConnection(value) {
  els.connection.textContent = value;
  els.connection.className = `connection ${
    value === "live" ? "live" : value === "reconnecting" ? "reconnecting" : ""
  }`;
}

function closeStream() {
  if (state.es) {
    const es = state.es;
    state.es = null;
    es.close();
  }
  setConnection("offline");
}

function connect(after) {
  closeStream();
  if (!state.snap) return;
  if (state.snap.status !== "running" && state.snap.status !== "idle") return;
  const source = new EventSource(`/api/events?after=${Number(after) || 0}`);
  state.es = source;
  source.onopen = () => {
    if (state.es === source) setConnection("live");
  };
  source.onerror = () => {
    if (state.es !== source) return;
    if (source.readyState === EventSource.CLOSED) {
      setConnection("offline");
    } else {
      setConnection("reconnecting");
    }
  };
  source.onmessage = (event) => {
    let data;
    try {
      data = JSON.parse(event.data);
    } catch (error) {
      console.error("Invalid dashboard event", event.data);
      return;
    }
    applyEvent(data);
  };
}

function onRunStarted(payload) {
  const meta = (payload && payload.meta) || {};
  const previousSeq = state.snap ? state.snap.last_seq : 0;
  state.snap = baseSnapshot();
  state.snap.meta = meta;
  state.snap.status = "running";
  state.snap.last_seq = previousSeq;
  state.active = null;
  renderAll();
}

function onPhaseStarted(payload) {
  const phase = ensurePhase(payload.phase);
  phase.label = payload.label || phase.label;
  phase.max_turns = payload.max_turns || 0;
  phase.status = "running";
  state.snap.active_phase = payload.phase;
  if (state.snap.status !== "running") state.snap.status = "running";
  state.active = payload.phase;
  renderAll();
}

function onAgentReady(payload) {
  const agent = ensureAgent(payload.phase, payload.agent);
  agent.model = payload.model || "";
  agent.thinking = Boolean(payload.thinking);
  agent.system_prompt = payload.system_prompt || "";
  if (state.active === payload.phase) {
    const index = agentIndex(payload.agent);
    if (index >= 0) renderAgentPanel(index);
  }
}

function onTurnStarted(payload) {
  const phase = ensurePhase(payload.phase);
  const agent = ensureAgent(payload.phase, payload.agent);
  agent.turn_count = (agent.turn_count || 0) + 1;
  agent.timeline.push({
    kind: "user",
    turn: payload.index,
    text: payload.user_message || "",
  });
  const assistant = {
    kind: "assistant",
    turn: payload.index,
    content: "",
    reasoning: "",
    tools: [],
    annotations: [],
    usage: {},
    status: "streaming",
    marker: null,
    ready: false,
    finish_reason: null,
    elapsed: null,
  };
  agent.timeline.push(assistant);
  phase.public_turns.push({
    index: payload.index,
    agent: payload.agent,
    phase: payload.phase,
    content: "",
    annotations: [],
    status: "streaming",
    marker: null,
    ready: false,
  });

  if (state.active === payload.phase) {
    clearEmpty(els.publicFeed);
    const lastPublic = phase.public_turns[phase.public_turns.length - 1];
    els.publicFeed.appendChild(renderPublicTurn(lastPublic, payload.phase));
    settle(els.publicFeed);

    const index = agentIndex(payload.agent);
    if (index >= 0) {
      const feed = els.agentPanels[index].feed;
      clearEmpty(feed);
      feed.appendChild(
        renderInputEntry(
          agent.timeline[agent.timeline.length - 2],
          payload.phase
        )
      );
      feed.appendChild(renderAssistantEntry(payload.agent, assistant, payload.phase));
      settle(feed);
    }
  }
  renderHeader();
  renderTabs();
  renderAgentHeaders();
}

function onDelta(payload) {
  const phase = ensurePhase(payload.phase);
  const agent = ensureAgent(payload.phase, payload.agent);
  const entry = findAssistant(agent, payload.index);
  const pub = findPublic(phase, payload.index);
  const text = payload.text || "";
  if (!text) return;
  if (entry) entry[payload.kind] = (entry[payload.kind] || "") + text;
  if (payload.kind === "content" && pub) {
    pub.content = (pub.content || "") + text;
  }
  if (state.active !== payload.phase) return;

  const entryEl = document.getElementById(
    privateId(payload.phase, payload.agent, payload.index)
  );
  if (entryEl) {
    const feed = entryEl.closest(".feed");
    if (payload.kind === "reasoning") {
      const box = entryEl.querySelector('[data-role="reasoning-box"]');
      const target = entryEl.querySelector('[data-role="reasoning"]');
      if (box && target) {
        if (box.hidden) {
          box.hidden = false;
          box.open = true;
        }
        target.appendChild(document.createTextNode(text));
        const counter = entryEl.querySelector(
          '[data-role="reasoning-count"]'
        );
        if (counter) {
          counter.textContent = `${formatNumber(
            (entry && entry.reasoning ? entry.reasoning.length : 0)
          )} chars`;
        }
      }
    } else {
      const target = entryEl.querySelector('[data-role="content"]');
      if (target) {
        if (target.dataset.placeholder === "1") {
          target.textContent = "";
          target.classList.remove("placeholder");
          delete target.dataset.placeholder;
        }
        target.appendChild(document.createTextNode(text));
      }
    }
    settle(feed);
  }

  if (payload.kind === "content") {
    const pubEl = document.getElementById(
      publicId(payload.phase, payload.index)
    );
    if (pubEl) {
      const target = pubEl.querySelector('[data-role="content"]');
      if (target) {
        if (target.dataset.placeholder === "1") {
          target.textContent = "";
          target.classList.remove("placeholder");
          delete target.dataset.placeholder;
        }
        target.appendChild(document.createTextNode(text));
      }
      settle(pubEl.closest(".feed"));
    }
  }
}

function mergeTool(entry, tool) {
  const byId = entry.tools.findIndex(
    (item) => tool.id && item.id === tool.id
  );
  if (byId >= 0) {
    Object.assign(entry.tools[byId], tool);
    return;
  }
  const running = entry.tools.findIndex(
    (item) =>
      item.step === tool.step &&
      (!tool.action ||
        JSON.stringify(item.action || {}) === JSON.stringify(tool.action || {}))
  );
  if (running >= 0) {
    Object.assign(entry.tools[running], tool);
  } else {
    entry.tools.push(tool);
  }
}

function renderToolsForEntry(phase, agentName, entry) {
  if (!entry) return;
  const article = document.getElementById(
    privateId(phase, agentName, entry.turn)
  );
  if (!article) return;
  const tools = article.querySelector('[data-role="tools"]');
  if (tools) renderToolsInto(tools, entry.tools || []);
  settle(article.closest(".feed"));
}

function onToolEvent(event, started) {
  const phase = ensurePhase(event.phase);
  const agent = ensureAgent(event.phase, event.agent);
  const entry = findAssistant(agent, event.index);
  if (!entry) return;
  const tool = event.call || {};
  if (started) {
    tool.status = tool.status || "running";
  } else {
    tool.status = tool.status || "completed";
  }
  mergeTool(entry, tool);
  recountAgent(agent);
  if (state.active === event.phase) {
    renderToolsForEntry(event.phase, event.agent, entry);
  }
  renderAgentHeaders();
  renderHeader();
}

function replacePublicTurn(phase, turn) {
  const old = document.getElementById(publicId(phase, turn.index));
  const fresh = renderPublicTurn(turn, phase);
  if (old && old.parentNode) {
    old.replaceWith(fresh);
  } else {
    clearEmpty(els.publicFeed);
    els.publicFeed.appendChild(fresh);
  }
}

function replaceAssistantEntry(phase, agentName, entry) {
  if (!entry) return;
  const old = document.getElementById(privateId(phase, agentName, entry.turn));
  const fresh = renderAssistantEntry(agentName, entry, phase);
  if (old && old.parentNode) {
    old.replaceWith(fresh);
  } else {
    const index = agentIndex(agentName);
    if (index >= 0) {
      const feed = els.agentPanels[index].feed;
      clearEmpty(feed);
      feed.appendChild(fresh);
    }
  }
}

function onTurnCompleted(payload) {
  const phase = ensurePhase(payload.phase);
  const agent = ensureAgent(payload.phase, payload.agent);
  const entry = findAssistant(agent, payload.index);
  const pub = findPublic(phase, payload.index);
  if (entry) {
    entry.content = payload.content || "";
    entry.reasoning = payload.reasoning || entry.reasoning || "";
    entry.tools =
      payload.tools && payload.tools.length
        ? payload.tools
        : entry.tools || [];
    entry.annotations = payload.annotations || [];
    entry.usage = payload.usage || {};
    entry.finish_reason = payload.finish_reason || null;
    entry.elapsed = payload.elapsed;
    entry.marker = payload.marker || null;
    entry.ready = Boolean(payload.ready);
    entry.status = "done";
  }
  if (pub) {
    pub.content = payload.content || "";
    pub.annotations = payload.annotations || [];
    pub.status = "done";
    pub.marker = payload.marker || null;
    pub.ready = Boolean(payload.ready);
  }
  recountAgent(agent);
  if (state.active === payload.phase) {
    replaceAssistantEntry(payload.phase, payload.agent, entry);
    if (pub) replacePublicTurn(payload.phase, pub);
    settle(els.publicFeed);
    const index = agentIndex(payload.agent);
    if (index >= 0) settle(els.agentPanels[index].feed);
  }
  renderAgentHeaders();
  renderHeader();
  renderTabs();
}

function onPhaseCompleted(payload) {
  const phase = state.snap.phases[payload.phase];
  if (phase) phase.status = "completed";
  renderTabs();
  renderHeader();
}

function onRunCompleted(payload) {
  const result = payload.result || null;
  state.snap.status = "finished";
  state.snap.result = result;
  state.snap.error = null;
  if (result && result.usage) state.snap.usage = result.usage;
  closeStream();
  renderAll();
}

function onRunError(payload) {
  state.snap.status = "error";
  state.snap.error = payload.message || "Unknown error";
  state.snap.error_artifacts = payload.artifacts || {};
  closeStream();
  renderAll();
}

function applyEvent(event) {
  if (!event || !event.type) return;
  if (state.snap) state.snap.last_seq = event.seq || state.snap.last_seq;
  try {
    switch (event.type) {
      case "run_started":
        onRunStarted(event.payload);
        break;
      case "phase_started":
        onPhaseStarted(event.payload);
        break;
      case "agent_ready":
        onAgentReady(event.payload);
        break;
      case "turn_started":
        onTurnStarted(event.payload);
        break;
      case "delta":
        onDelta(event.payload);
        break;
      case "reasoning_done":
        break;
      case "tool_started":
        onToolEvent(event.payload, true);
        break;
      case "tool_completed":
        onToolEvent(event.payload, false);
        break;
      case "turn_completed":
        onTurnCompleted(event.payload);
        break;
      case "phase_completed":
        onPhaseCompleted(event.payload);
        break;
      case "run_completed":
        onRunCompleted(event.payload);
        break;
      case "run_error":
        onRunError(event.payload);
        break;
      default:
        break;
    }
  } catch (error) {
    console.error("Dashboard event failed", event, error);
  }
}

async function boot() {
  try {
    const response = await fetch("/api/state", { cache: "no-store" });
    if (!response.ok) throw new Error(`State request failed: ${response.status}`);
    const snapshot = await response.json();
    state.snap = snapshot;
    if (snapshot.result && snapshot.result.usage) {
      state.snap.usage = snapshot.result.usage;
    }
    state.active =
      snapshot.active_phase ||
      phaseNames()[0] ||
      null;
    renderAll();
    if (snapshot.status === "running" || snapshot.status === "idle") {
      connect(snapshot.last_seq || 0);
    } else {
      setConnection("offline");
    }
  } catch (error) {
    state.snap = baseSnapshot();
    state.snap.status = "error";
    state.snap.error = String(error && error.message ? error.message : error);
    renderAll();
    setConnection("offline");
  }
}

for (const feed of [
  els.publicFeed,
  els.agentPanels[0].feed,
  els.agentPanels[1].feed,
]) {
  feed.addEventListener("scroll", () => {
    stickiness.set(
      feed,
      feed.scrollHeight - feed.scrollTop - feed.clientHeight < 90
    );
  });
}

renderAll();
boot();
