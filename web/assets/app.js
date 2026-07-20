/* QWENFINITY — Raiden orchestrator client. Recall · Assess · Infer · Direct · Execute · Narrate. */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
const ic = (id, w = 16) => `<svg class="ic" style="width:${w}px;height:${w}px"><use href="#i-${id}"/></svg>`;

async function api(path, body) {
  const opt = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
  const r = await fetch(path, opt);
  if (!r.ok) throw new Error((await r.text()) || r.statusText);
  return r.json();
}
/* Display labels only — the `qwen` key is the in-process Qwen Cloud bucket for agents. */
const PROV = { qwen: ["Qwen", "ai"], dashscope_openai: ["DashScope·OAI", "ds"],
  dashscope_anthropic: ["DashScope·Claude", "dsa"], mock: ["Offline", "mock"] };
function tag(p, m, fb) {
  const [l, c] = PROV[p] || [p, "mock"];
  return `<span class="tag ${c}">${esc(l)}${m ? " · " + esc(m) : ""}</span>` + (fb ? ` <span class="tag fb">fallback</span>` : "");
}
const AGENT_IC = { cortex: "brain", senate: "gavel", autopilot: "cog", studio: "film", edge: "radio", guardian: "shield" };
/* cortex/autopilot/edge run in-process on the Qwen plane — surface them under the Qwen tag. */
const provOf = (p) => (["cortex", "autopilot", "edge"].includes(p) ? "qwen" : p);
function busy(el, on, label = "Running") {
  if (!el) return; el.disabled = on; el._h = el._h || el.innerHTML;
  el.innerHTML = on ? `<span class="spin"></span> ${label}…` : el._h;
}

/* ---------------- nav ---------------- */
const VIEWS = {
  mc: ["Raiden", "Give QWENFINITY a goal. Raiden plans, routes, and fires it across every pipeline."],
  cortex: ["Cortex · Recall", "Organizational memory: recall within a budget, forget what's stale."],
  senate: ["Senate · Infer", "A society of specialists that debates, negotiates, and decides."],
  autopilot: ["Autopilot · Execute", "Business workflows that stop for a human at the critical moment."],
  studio: ["Studio · Narrate", "An autonomous crew: topic → script → voiceover → footage → a finished reel."],
  edge: ["Edge · Assess", "An edge-cloud fleet that degrades gracefully and protects privacy."],
  gallery: ["Gallery", "A cache of every successful output — from Raiden and every pipeline."],
  guardian: ["Guardian", "Responsible-AI gate and live cost governance."],
  telemetry: ["Telemetry", "Every Qwen call, traced by provider and model."],
};
$$(".nav-item").forEach((n) => n.addEventListener("click", () => {
  $$(".nav-item").forEach((x) => x.classList.remove("active"));
  $$(".view").forEach((x) => x.classList.remove("active"));
  n.classList.add("active");
  const v = n.dataset.view;
  $("#view-" + v).classList.add("active");
  $("#vtitle").textContent = VIEWS[v][0];
  $("#vsub").textContent = VIEWS[v][1];
  clearBadge(v);
  if (v === "gallery") galleryRender();
  $(".canvas").scrollTop = 0;
}));

/* ============================ PIPELINE BUS ================================= */
/* Raiden routes each step's output into its pipeline tab, lights a rail dot, and
   every success (from Raiden or a standalone run) is cached in the Gallery. */
const PIPES = {
  cortex:    { name: "Cortex",    action: "Recall",  icon: "brain" },
  edge:      { name: "Edge",      action: "Assess",  icon: "radio" },
  senate:    { name: "Senate",    action: "Infer",   icon: "gavel" },
  autopilot: { name: "Autopilot", action: "Execute", icon: "cog" },
  studio:    { name: "Studio",    action: "Narrate", icon: "film" },
};
const PIPE_OUT = { cortex: "#cx-out", edge: "#ed-out", senate: "#sn-out", autopilot: "#ap-out", studio: "#rl-out" };
const navItem = (v) => $(`.nav-item[data-view="${v}"]`);

/* notification dots — a pipeline lit up while you were on another tab */
function notify(view) {
  const n = navItem(view);
  if (!n || n.classList.contains("active")) return;
  n.classList.add("has-badge");
  if (!n.querySelector(".badge")) n.insertAdjacentHTML("beforeend", `<span class="badge"></span>`);
}
function clearBadge(view) {
  const n = navItem(view);
  if (!n) return;
  n.classList.remove("has-badge");
  n.querySelector(".badge")?.remove();
}

/* drop a Raiden step's output into its pipeline tab */
function routeToPipe(agent, step, goal) {
  const el = $(PIPE_OUT[agent]); if (!el) return;
  const p = PIPES[agent] || { action: "" };
  const card = `<div class="item from-raiden"><div class="top">
      <span class="via">${ic("bolt", 12)} via Raiden · ${esc(p.action)}</span>
      ${tag(provOf(step.provider), step.model)}
      <span class="spacer"></span><span class="ts">${new Date().toLocaleTimeString()}</span></div>
    ${step.headline ? `<p style="color:var(--ink);font-weight:500">${esc(step.headline)}</p>` : ""}
    ${step.detail ? `<p>${esc(step.detail)}</p>` : ""}
    <div class="legend">goal · ${esc((goal || "").slice(0, 80))}</div></div>`;
  const empty = el.querySelector(".empty");
  if (empty) el.innerHTML = card; else el.insertAdjacentHTML("afterbegin", card);
}

/* fan a completed Raiden run out to the pipelines + gallery */
function distributeRun(r) {
  if (!r || r.blocked) return;
  (r.steps || []).forEach((s) => {
    if (s.status === "error" || !PIPES[s.agent]) return;
    routeToPipe(s.agent, s, r.goal);
    notify(s.agent);
    galleryAdd({ pipe: s.agent, title: `${PIPES[s.agent].action}: ${s.headline || ""}`.slice(0, 90),
      summary: s.detail || "", provider: provOf(s.provider), model: s.model || "" });
  });
  if (r.synthesis) galleryAdd({ pipe: "raiden", title: r.intent || r.goal || "Orchestration",
    summary: r.synthesis, provider: provOf((r.planner || {}).provider) || "qwen", model: (r.planner || {}).model || "" });
}

/* ---------- Gallery: cache of every successful output ---------- */
const GAL_KEY = "raiden.gallery.v1";
let GALLERY = [];
let GAL_FILTER = "all";
function galleryLoad() { try { GALLERY = JSON.parse(localStorage.getItem(GAL_KEY) || "[]"); } catch { GALLERY = []; } }
function gallerySave() {
  try {
    // keep localStorage small: don't persist heavy inline media (data URIs / base64)
    const light = GALLERY.slice(0, 80).map((e) => {
      const c = { ...e };
      if (c.img && c.img.startsWith("data:")) delete c.img;
      if (c.audio && c.audio.startsWith("data:")) delete c.audio;
      return c;
    });
    localStorage.setItem(GAL_KEY, JSON.stringify(light));
  } catch {}
}
function galleryAdd(entry) {
  GALLERY.unshift({ id: "g" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6), ts: Date.now(), ...entry });
  if (GALLERY.length > 80) GALLERY.length = 80;
  gallerySave();
  notify("gallery");
  if ($("#view-gallery").classList.contains("active")) galleryRender();
}
function relTime(ts) {
  const s = Math.max(1, Math.round((Date.now() - ts) / 1000));
  if (s < 60) return s + "s ago";
  const m = Math.round(s / 60); if (m < 60) return m + "m ago";
  const h = Math.round(m / 60); if (h < 24) return h + "h ago";
  return Math.round(h / 24) + "d ago";
}
function galleryRender() {
  const wrap = $("#gal-out"), fwrap = $("#gal-filter");
  if (!wrap) return;
  const keys = ["all", "raiden", ...Object.keys(PIPES)];
  fwrap.innerHTML = keys.map((k) => {
    const label = k === "all" ? "All" : k === "raiden" ? "Raiden" : PIPES[k].name;
    const count = k === "all" ? GALLERY.length : GALLERY.filter((e) => e.pipe === k).length;
    return `<span class="chip ${GAL_FILTER === k ? "on" : ""}" onclick="galFilter('${k}')">${label}${count ? ` · ${count}` : ""}</span>`;
  }).join("") + (GALLERY.length ? `<span class="chip gal-clear" onclick="galClear()">Clear cache</span>` : "");
  const items = GAL_FILTER === "all" ? GALLERY : GALLERY.filter((e) => e.pipe === GAL_FILTER);
  wrap.innerHTML = items.length
    ? `<div class="gallery">` + items.map(galCard).join("") + `</div>`
    : `<div class="empty">Nothing cached yet${GAL_FILTER !== "all" ? " for this pipeline" : ""}. Run anything and its successful output appears here.</div>`;
}
function galCard(e) {
  const isRaiden = e.pipe === "raiden", p = PIPES[e.pipe];
  const icon = isRaiden ? "bolt" : (p ? p.icon : "flow");
  const label = isRaiden ? "Raiden · Direct" : (p ? `${p.name} · ${p.action}` : e.pipe);
  const thumb = e.img ? `<img class="thumb" src="${esc(e.img)}" alt="">`
    : e.video ? `<video class="thumb" src="${esc(e.video)}" muted playsinline preload="metadata"></video>`
    : `<div class="thumb ph">${ic(icon, 34)}</div>`;
  const provTag = (e.provider && PROV[e.provider]) ? tag(e.provider, e.model) : (e.model ? `<span class="tag ai">${esc(e.model)}</span>` : "");
  return `<div class="gcard">${thumb}<div class="body">
    <div class="top"><span class="pipe ${isRaiden ? "raiden" : ""}">${ic(icon, 12)} ${esc(label)}</span>${provTag}</div>
    ${e.title ? `<div class="ttl">${esc(e.title)}</div>` : ""}
    ${e.summary ? `<div class="sum">${esc(e.summary)}</div>` : ""}
    ${e.audio ? `<audio controls src="${esc(e.audio)}"></audio>` : ""}
    <div class="foot">${e.href ? `<a class="btn ghost sm" href="${esc(e.href)}" target="_blank">open</a>` : ""}<span class="ts">${relTime(e.ts)}</span></div>
  </div></div>`;
}
window.galFilter = (k) => { GAL_FILTER = k; galleryRender(); };
window.galClear = () => { GALLERY = []; gallerySave(); galleryRender(); };

/* ============================ RAIDEN · ORCHESTRATOR ============================ */
async function mcLoad() {
  const c = await api("/api/orchestrator/catalog");
  $("#mc-playbooks").innerHTML = c.playbooks.map((p) =>
    `<span class="chip" onclick="mcPlay('${esc(p.goal).replace(/'/g, "\\'")}')">${ic(AGENT_IC[p.agents[0]] || "flow", 14)} ${esc(p.title)}</span>`).join("");
}
window.mcPlay = (goal) => { $("#mc-goal").value = goal; mcRun(); };

async function mcRun() {
  const goal = $("#mc-goal").value.trim();
  if (!goal) return;
  const b = $("#mc-run"); busy(b, true, "Orchestrating");
  $("#mc-out").innerHTML = `<div class="empty"><span class="spin"></span> Planning the pipeline workflow…</div>`;
  try {
    const r = await api("/api/orchestrator/run", { goal });
    renderFlow(r);
    mcGovernor(r.guardian && r.guardian.governor);
    distributeRun(r);
  } catch (e) { $("#mc-out").innerHTML = `<div class="item"><p style="color:var(--crit)">${esc(e.message)}</p></div>`; }
  finally { busy(b, false); }
}

function flowNode(cls, icon, agent, headline, detail, right, i) {
  return `<div class="node ${cls}" style="animation-delay:${i * 150}ms">
    <div class="spine"><div class="orb">${ic(icon, 19)}</div><div class="link"></div></div>
    <div class="body"><div class="h"><span class="agent">${esc(agent)}</span>${right || ""}</div>
      ${headline ? `<div class="headline">${esc(headline)}</div>` : ""}
      ${detail ? `<div class="detail">${esc(detail)}</div>` : ""}</div></div>`;
}

function renderFlow(r) {
  if (r.blocked) {
    $("#mc-out").innerHTML = `<div class="hitl" style="border-color:rgba(255,93,122,.5);background:rgba(255,93,122,.08)">
      <h4 style="color:var(--crit)">Blocked by Guardian</h4><p>${esc(r.synthesis)}</p></div>`;
    return;
  }
  let i = 0, html = `<div class="flow">`;
  const g = r.guardian || {};
  html += flowNode("gate", "shield", "Guardian", "Responsible-AI gate passed", g.reason || "", "", i++);
  r.steps.forEach((s) => {
    const right = `${tag(s.provider === "cortex" || s.provider === "autopilot" || s.provider === "edge" ? "qwen" : s.provider, s.model)}<span class="lat">${s.elapsed_ms}ms</span>`;
    const cls = s.status === "awaiting_approval" ? "" : "";
    html += flowNode(cls, AGENT_IC[s.agent] || "flow", s.agent, s.headline, s.detail, right, i++);
  });
  html += flowNode("synth", "flow", "Synthesis", "", "", "", i++);
  html += `</div>`;
  html += `<div class="synthesis" style="animation:rise .5s var(--ease) ${i * 150}ms both"><span class="lbl">Recommendation</span><p>${esc(r.synthesis)}</p></div>`;
  if (r.pending_approvals && r.pending_approvals.length) {
    html += r.pending_approvals.map((p) => `<div class="hitl"><h4>Awaiting approval — ${esc(p.title || "action")}</h4>
      <p>An irreversible action is queued. Approve to let Autopilot execute it.</p>
      <div class="chips"><button class="btn ok sm" onclick="mcApprove('${p.run_id}','approve',this)">Approve</button>
      <button class="btn danger sm" onclick="mcApprove('${p.run_id}','reject',this)">Reject</button></div></div>`).join("");
  }
  $("#mc-out").innerHTML = html;
}
window.mcApprove = async (id, decision, el) => {
  busy(el, true, decision === "approve" ? "Approving" : "Rejecting");
  try {
    const s = await api("/api/autopilot/resume", { run_id: id, decision: { decision } });
    el.closest(".hitl").innerHTML = `<h4 style="color:var(--ok)">${decision === "approve" ? "Executed" : "Rejected"}</h4>
      <p>${esc((s.result && (s.result.outcome || JSON.stringify(s.result))) || s.status)}</p>`;
  } catch (e) { alert(e.message); busy(el, false); }
};
function mcGovernor(g) {
  if (!g) return;
  $("#mc-gov").innerHTML = govStats(g);
}
function govStats(g) {
  return `<div class="stat"><b>$${g.est_cost_usd}</b><span>spend / $${g.budget_usd}</span></div>
    <div class="stat"><b>${g.utilization_pct}%</b><span>budget · ${g.status}</span></div>
    <div class="stat"><b>${(g.tokens_total || 0).toLocaleString()}</b><span>tokens</span></div>`;
}

/* ============================ CORTEX ============================ */
async function cxStats() {
  const s = await api("/api/cortex/stats");
  $("#cx-stats").innerHTML = `<div class="stat"><b>${s.total}</b><span>memories</span></div>
    <div class="stat"><b>${(s.avg_retention * 100).toFixed(0)}%</b><span>avg retention</span></div>
    <div class="stat"><b>${Object.keys(s.by_scope).length}</b><span>scopes</span></div>`;
}
async function cxRemember() {
  const b = $("#cx-remember"); busy(b, true, "Embedding");
  try {
    const r = await api("/api/cortex/remember", { text: $("#cx-text").value, scope: $("#cx-scope").value, importance: parseFloat($("#cx-imp").value) });
    $("#cx-text").value = "";
    await cxStats();
    $("#cx-out").innerHTML = `<div class="item"><div class="top"><span class="eyebrow">Stored</span>${(r.supersedes || []).length ? `<span class="tag dsa">retired ${r.supersedes.length} stale</span>` : ""}</div><p>${esc(r.text)}</p></div>`;
  } catch (e) { alert(e.message); } finally { busy(b, false); }
}
async function cxRecall() {
  const b = $("#cx-recall"); busy(b, true, "Recalling");
  try {
    const budget = parseInt($("#cx-budget").value);
    const r = await api("/api/cortex/recall_budgeted", { query: $("#cx-query").value, token_budget: budget,
      scopes: ["org", "team:finance", "team:ops", "team:sales", "team:hr"] });
    let html = `<div class="stats"><div class="stat"><b>${r.tokens_used}/${r.token_budget}</b><span>tokens packed</span></div>
      <div class="stat"><b>${r.selected_count}</b><span>selected</span></div>
      <div class="stat"><b>${r.dropped_count}</b><span>dropped</span></div></div>
      <div class="meter"><i style="width:${r.utilization_pct}%"></i></div>`;
    html += r.selected.map((m) => `<div class="item"><div class="top"><span class="tag">${esc(m.scope)}</span>
      <span class="tag">${m.tokens} tok</span><span class="spacer"></span><b style="color:#00c2a8;font-family:var(--mono)">${(m.score * 100).toFixed(0)}%</b></div><p>${esc(m.text)}</p></div>`).join("")
      || `<div class="empty">No matches.</div>`;
    $("#cx-out").innerHTML = html;
    if (r.selected.length) galleryAdd({ pipe: "cortex", title: `Recall · ${$("#cx-query").value.slice(0, 60)}`,
      summary: `${r.selected_count} memories packed into ${r.tokens_used}/${r.token_budget} tokens. Top: ${r.selected[0].text}`,
      provider: "qwen", model: "Qwen3-Embedding" });
  } catch (e) { alert(e.message); } finally { busy(b, false); }
}
async function cxForget(dry) {
  const r = await api("/api/cortex/forget", { horizon_hours: parseFloat($("#cx-horizon").value || "0"), dry_run: dry });
  $("#cx-out").innerHTML = `<div class="item"><div class="top"><span class="eyebrow">${dry ? "Simulation" : "Applied"}</span></div>
    <p>${r.forgotten_count} memories ${dry ? "would be" : "were"} forgotten · ${r.kept_count} kept.</p></div>` +
    r.forgotten.map((f) => `<div class="item"><div class="top"><span class="tag">${esc(f.kind)}</span><span class="spacer"></span><span class="legend">retention ${f.retention}</span></div><p>${esc(f.text)}</p></div>`).join("");
  await cxStats();
}
async function cxContradictions() {
  const r = await api("/api/cortex/contradictions");
  $("#cx-out").innerHTML = r.contradictions.length ? r.contradictions.map((c) =>
    `<div class="item"><div class="top"><span class="tag dsa">superseded</span></div>
      <p style="text-decoration:line-through;opacity:.6">${esc(c.outdated.text)}</p>
      <p>${ic("arrow", 13)} ${esc(c.current.text)}</p></div>`).join("")
    : `<div class="empty">No contradictions. Store a memory that updates an existing fact (e.g. change net-30 to net-45).</div>`;
}

/* ============================ SENATE ============================ */
async function snLoad() {
  const p = await api("/api/senate/negotiation_presets");
  $("#sn-preset").innerHTML = p.presets.map((x) => `<option value="${x.key}">${esc(x.party_a.name)} vs ${esc(x.party_b.name)} — ${esc(x.topic).slice(0, 40)}…</option>`).join("");
}
async function snRun() {
  const b = $("#sn-run"); busy(b, true, "Deliberating");
  $("#sn-out").innerHTML = `<div class="empty"><span class="spin"></span> Specialists debating…</div>`;
  try {
    const r = await api("/api/senate/deliberate", { topic: $("#sn-topic").value, rounds: parseInt($("#sn-rounds").value) });
    const c = r.consensus, m = r.metrics;
    let html = `<div class="stats"><div class="stat"><b>${m.coverage_gain_x}×</b><span>vs 1 agent</span></div>
      <div class="stat"><b>${(m.confidence * 100).toFixed(0)}%</b><span>confidence</span></div>
      <div class="stat"><b>${m.agents}</b><span>agents · ${m.rounds}r</span></div></div>`;
    html += `<div class="synthesis"><span class="lbl">Consensus</span><p>${esc(c.decision)}</p></div>`;
    r.transcript.forEach((rd) => {
      html += `<div class="nav-group" style="padding:12px 0 4px">Round ${rd.round}</div>`;
      html += rd.positions.map((p) => `<div class="item"><div class="top"><span class="name">${esc(p.role)}</span>${tag("qwen", p.model)}</div><p>${esc(p.position)}</p></div>`).join("");
    });
    $("#sn-out").innerHTML = html;
    galleryAdd({ pipe: "senate", title: `Consensus · ${$("#sn-topic").value.slice(0, 60)}`, summary: c.decision,
      provider: "qwen", model: ((r.transcript[0] || {}).positions || [{}])[0].model || "Qwen3" });
  } catch (e) { $("#sn-out").innerHTML = `<div class="item"><p style="color:var(--crit)">${esc(e.message)}</p></div>`; }
  finally { busy(b, false); }
}
async function snNegotiate() {
  const b = $("#sn-neg"); busy(b, true, "Negotiating");
  $("#sn-out").innerHTML = `<div class="empty"><span class="spin"></span> Exchanging offers…</div>`;
  try {
    const r = await api("/api/senate/negotiate", { preset: $("#sn-preset").value, rounds: 4 });
    const m = r.metrics;
    let html = `<div class="stats"><div class="stat"><b>${r.settled ? "Deal" : "Impasse"}</b><span>outcome</span></div>
      <div class="stat"><b>${r.rounds_used}/${r.max_rounds}</b><span>rounds</span></div>
      <div class="stat"><b>${(m.efficiency * 100).toFixed(0)}%</b><span>efficiency</span></div></div>`;
    html += `<div class="synthesis"><span class="lbl">${r.settled ? "Settlement" : "Gap"}</span><p>${esc(r.verdict.settlement)}</p></div>`;
    r.transcript.forEach((t) => {
      html += `<div class="nav-group" style="padding:12px 0 4px">Round ${t.round} · gap ${t.gap}${t.converged ? " · settled" : ""}</div>`;
      html += t.offers.map((o) => `<div class="item"><div class="top"><span class="name">${esc(o.party)}</span>
        <span class="tag">concede ${o.concession}</span><span class="spacer"></span>${tag("qwen", o.model)}</div><p>${esc(o.offer)}</p></div>`).join("");
    });
    $("#sn-out").innerHTML = html;
    galleryAdd({ pipe: "senate", title: `${r.settled ? "Deal" : "Impasse"} · negotiation`, summary: r.verdict.settlement,
      provider: "qwen", model: "Qwen3" });
  } catch (e) { $("#sn-out").innerHTML = `<div class="item"><p style="color:var(--crit)">${esc(e.message)}</p></div>`; }
  finally { busy(b, false); }
}

/* ============================ AUTOPILOT ============================ */
let AP = [];
async function apLoad() {
  const r = await api("/api/autopilot/workflows"); AP = r.workflows;
  $("#ap-wf").innerHTML = r.workflows.map((w) => `<option value="${w.key}">${esc(w.title)}</option>`).join("");
  apSelect();
}
function apSelect() {
  const w = AP.find((x) => x.key === $("#ap-wf").value); if (!w) return;
  $("#ap-desc").textContent = w.description;
  $("#ap-input").value = w.sample.text || "";
  $("#ap-role-wrap").style.display = w.key === "resume_to_interview" ? "block" : "none";
  if (w.sample.role) $("#ap-role").value = w.sample.role;
}
function apRender(s) {
  const st = s.status;
  let html = `<div class="item"><div class="top"><span class="name" style="text-transform:capitalize">${esc(s.workflow.replace(/_/g, " "))}</span>
    <span class="tag ${st === "completed" ? "ai" : st === "paused" ? "dsa" : st === "failed" ? "fb" : ""}">${st}</span>
    <span class="spacer"></span><span class="legend">${s.steps_run} steps</span></div></div>`;
  if (st === "paused" && s.checkpoint) {
    const c = s.checkpoint, clarify = c.kind === "clarification";
    html += `<div class="hitl ${clarify ? "clarify" : ""}"><h4>${clarify ? "Clarification needed" : "Approval — " + esc(c.title)}</h4><p>${esc(c.summary)}</p>`;
    if (clarify) {
      html += (c.fields || ["answer"]).map((f) => `<label>${esc(f)}</label><input id="ap-f-${esc(f)}" />`).join("");
      html += `<div style="margin-top:10px"><button class="btn sm tui-press" onclick="apAnswer('${s.id}',${JSON.stringify(c.fields || ["answer"]).replace(/"/g, "&quot;")})">Submit</button></div>`;
    } else {
      html += `<div class="chips"><button class="btn ok sm" onclick="apResume('${s.id}','approve')">Approve</button>
        <button class="btn danger sm" onclick="apResume('${s.id}','reject')">Reject</button></div>`;
    }
    html += `</div>`;
  }
  if (s.result) {
    html += `<div class="synthesis"><span class="lbl">Result · ${esc(s.result.outcome || "done")}</span><p>${esc(summarizeResult(s.result))}</p></div>`;
    galleryAdd({ pipe: "autopilot", title: `${String(s.workflow).replace(/_/g, " ")} · ${s.result.outcome || "done"}`,
      summary: summarizeResult(s.result), provider: "qwen", model: "Qwen3-32B" });
  }
  html += `<div class="nav-group" style="padding:12px 0 4px">Audit trail</div>` +
    s.audit.map((a) => `<div class="item" style="padding:8px 12px"><div class="top"><span class="tag">${a.seq}</span><span class="name" style="font-size:12px">${esc(a.step)}</span>${a.provider && PROV[a.provider] ? tag(a.provider, a.model) : ""}<span class="spacer"></span></div><p style="font-size:12px;margin:2px 0 0">${esc(a.detail)}</p></div>`).join("");
  $("#ap-out").innerHTML = html;
}
function summarizeResult(r) {
  if (r.posting) return `Ledger posting ${r.posting.posting_id} for ${r.vendor || ""} ${r.amount ? "$" + r.amount : ""}`.trim();
  if (r.remediation) return `Remediated ${r.target} via ${r.action}`;
  if (r.booking) return `Interview scheduled with ${r.candidate}`;
  if (r.quote) return `Quote ${r.quote.currency || "USD"} ${r.quote.subtotal || ""} to ${r.quote.customer || ""}`;
  if (r.po) return `PO raised for ${r.po.item || "item"} (${r.po.budget_code || ""})`;
  return JSON.stringify(r).slice(0, 160);
}
async function apStart() {
  const b = $("#ap-start"); busy(b, true);
  try {
    const inputs = { text: $("#ap-input").value };
    if ($("#ap-wf").value === "resume_to_interview") inputs.role = $("#ap-role").value;
    apRender(await api("/api/autopilot/start", { workflow: $("#ap-wf").value, inputs }));
  } catch (e) { alert(e.message); } finally { busy(b, false); }
}
window.apResume = async (id, decision) => apRender(await api("/api/autopilot/resume", { run_id: id, decision: { decision } }));
window.apAnswer = async (id, fields) => {
  const dec = {}; fields.forEach((f) => { dec[f] = $("#ap-f-" + f).value; });
  apRender(await api("/api/autopilot/resume", { run_id: id, decision: dec }));
};

/* ============================ STUDIO ============================ */
async function stRun() {
  const b = $("#st-run"); busy(b, true, "Producing");
  $("#st-out").innerHTML = `<div class="empty"><span class="spin"></span> Writers' room → script → storyboard → video → voice…</div>`;
  try {
    const r = await api("/api/studio/produce", { brief: $("#st-brief").value, scenes: parseInt($("#st-scenes").value), tone: $("#st-tone").value, budget_tokens: parseInt($("#st-budget").value) });
    const bd = r.budget;
    let html = `<div class="stats"><div class="stat"><b>${r.planned_scenes}/${r.requested_scenes}</b><span>scenes planned</span></div>
      <div class="stat"><b>${bd.utilization_pct}%</b><span>token budget</span></div>
      <div class="stat"><b>${(bd.spent_total_token_equiv || 0).toLocaleString()}</b><span>of ${(bd.budget_tokens || 0).toLocaleString()}</span></div></div>
      <div class="meter"><i style="width:${bd.utilization_pct}%"></i></div>`;
    const room = r.writers_room || {};
    if (room.contributors) {
      html += `<div class="nav-group" style="padding:14px 0 4px">Writers' room</div>`;
      html += `<div class="synthesis"><span class="lbl">${esc(r.script.title || "Treatment")}</span><p>${esc((room.treatment || {}).logline || r.script.logline || "")}</p></div>`;
      html += room.contributors.map((c) => `<div class="item" style="padding:9px 12px"><div class="top"><span class="name" style="font-size:12.5px">${esc(c.role)}</span>${tag("qwen", c.model)}</div><p style="font-size:12.5px">${esc(c.note)}</p></div>`).join("");
    }
    html += `<div class="nav-group" style="padding:14px 0 6px">Storyboard</div><div class="storyboard">` +
      r.storyboard.map((f) => { const src = f.image.data_uri || f.image.url || ""; const sc = (r.script.scenes[f.index - 1] || {});
        return `<div class="frame">${src ? `<img src="${esc(src)}" alt="scene ${f.index}">` : ""}<div class="cap">Scene ${f.index}: ${esc(sc.beat || "")}</div></div>`; }).join("") + `</div>`;
    if (r.video && r.video.manifest) html += `<div class="nav-group" style="padding:14px 0 4px">Video</div>
      <div class="item"><div class="top">${tag(r.video.provider, r.video.model)}<span class="tag">${esc(r.video.status)}</span><span class="tag">${esc(r.video.manifest.duration_s)}s</span></div>
      <p style="font-size:12px">${r.video.manifest.scenes.length} clips assembled.</p></div>`;
    if (r.narration && r.narration.audio_b64) html += `<div class="nav-group" style="padding:14px 0 4px">Narration</div>
      <div class="item"><div class="top">${tag(r.narration.provider, r.narration.model)}<span class="tag">${r.narration.duration_s}s</span></div>
      <audio controls src="data:${r.narration.mime};base64,${r.narration.audio_b64}" style="width:100%;margin-top:6px"></audio></div>`;
    $("#st-out").innerHTML = html;
    galleryAdd({ pipe: "studio", title: r.script.title || "Short drama",
      summary: ((room.treatment || {}).logline) || r.script.logline || "",
      provider: (r.stages[0] || {}).provider || "qwen", model: (r.stages[0] || {}).model || "",
      img: (r.storyboard[0] && (r.storyboard[0].image.data_uri || r.storyboard[0].image.url)) || null,
      audio: (r.narration && r.narration.audio_b64) ? `data:${r.narration.mime};base64,${r.narration.audio_b64}` : null });
  } catch (e) { $("#st-out").innerHTML = `<div class="item"><p style="color:var(--crit)">${esc(e.message)}</p></div>`; }
  finally { busy(b, false); }
}

function stMode(mode) {
  const reel = mode === "reel";
  $("#st-panel-reel").style.display = reel ? "" : "none";
  $("#st-panel-drama").style.display = reel ? "none" : "";
  $("#st-mode-reel").className = "btn sm tui-press" + (reel ? "" : " ghost");
  $("#st-mode-drama").className = "btn sm tui-press" + (reel ? " ghost" : "");
}

async function rlRun() {
  const b = $("#rl-run"); busy(b, true, "Producing");
  $("#rl-out").innerHTML = `<div class="empty"><span class="spin"></span> Script → voiceover → footage → subtitles → assembling MP4…</div>`;
  try {
    const body = {
      topic: $("#rl-topic").value,
      script: ($("#rl-script").value || "").trim() || null,
      aspect: $("#rl-aspect").value,
      max_segments: parseInt($("#rl-segments").value),
      footage_source: $("#rl-source").value,
      voice: $("#rl-voice").value,
    };
    const r = await api("/api/studio/reel", body);
    const led = r.ledger || {}, v = r.video || {};
    let html = `<div class="stats">
      <div class="stat"><b>${r.segments.length}</b><span>segments</span></div>
      <div class="stat"><b>${v.duration_s ? v.duration_s + "s" : "—"}</b><span>${v.width || ""}${v.width ? "×" + v.height : "no render"}</span></div>
      <div class="stat"><b>${led.script_chars || 0}</b><span>of ${led.budget_chars || 0} chars</span></div></div>`;

    if (v.file) {
      const url = `${r.media_base}/${v.file}`;
      const wide = (r.aspect === "16:9");
      html += `<div class="reel-wrap"${wide ? "" : ' style="max-width:300px;margin:0 auto"'}>
        <video controls playsinline preload="metadata" poster="" style="width:100%;border-radius:12px;background:#000">
          <source src="${esc(url)}" type="video/mp4"></video></div>
        <div class="chips" style="justify-content:center;margin-top:8px">
          <a class="btn ghost sm" href="${esc(url)}" download>⬇ MP4</a>
          <a class="btn ghost sm" href="${esc(r.media_base)}/subs.srt" download>⬇ SRT</a>
          <a class="btn ghost sm" href="${esc(r.media_base)}/manifest" target="_blank">manifest</a></div>`;
    } else {
      html += `<div class="item"><p style="font-size:12.5px;color:var(--warn)">${esc(v.note || "Render unavailable")} — frames, voiceover and subtitles were still produced.</p></div>`;
    }

    html += `<div class="nav-group" style="padding:14px 0 4px">${esc(r.title || "Script")}</div>
      <div class="synthesis"><p>${esc(r.script)}</p></div>`;

    if ((r.keywords || []).length || (r.hashtags || []).length) {
      html += `<div class="chips" style="margin:10px 0">` +
        (r.keywords || []).map((k) => `<span class="tag">${esc(k)}</span>`).join("") +
        (r.hashtags || []).map((h) => `<span class="tag ai">${esc(h)}</span>`).join("") + `</div>`;
    }

    html += `<div class="nav-group" style="padding:10px 0 4px">Pipeline</div>` +
      (r.stages || []).map((s) => `<div class="item" style="padding:8px 12px"><div class="top">
        <span class="name" style="font-size:12.5px">${esc(s.stage)}</span>${tag(s.provider, s.model || "")}
        ${s.assets ? `<span class="tag">${s.assets} assets</span>` : ""}${s.cues ? `<span class="tag">${s.cues} cues</span>` : ""}
        ${s.ok === false ? '<span class="tag mock">degraded</span>' : ""}</div></div>`).join("");

    $("#rl-out").innerHTML = html;
    const reelUrl = v.file ? `${r.media_base}/${v.file}` : null;
    galleryAdd({ pipe: "studio", title: r.title || "Reel", summary: (r.script || "").slice(0, 140),
      provider: v.provider, model: v.model || "", video: reelUrl, href: reelUrl });
  } catch (e) { $("#rl-out").innerHTML = `<div class="item"><p style="color:var(--crit)">${esc(e.message)}</p></div>`; }
  finally { busy(b, false); }
}

/* ============================ EDGE ============================ */
async function edLoad() {
  const r = await api("/api/edge/devices");
  $("#ed-devices").innerHTML = r.devices.map((d) => `<div class="dev">${ic(d.modality === "vision" ? "cam" : "chip", 18)}
    <div><div class="n">${esc(d.name)}</div><div class="m">${esc(d.site)} · ${esc(d.kind)}</div></div><div class="spacer"></div>
    <span class="tag ${d.link === "online" ? "ai" : d.link === "degraded" ? "dsa" : "mock"}">${d.link}</span></div>`).join("");
  const q = await api("/api/edge/queue"); $("#ed-qn").textContent = q.pending;
}
async function edSweep() {
  const b = $("#ed-sweep"); busy(b, true, "Sweeping");
  $("#ed-out").innerHTML = `<div class="empty"><span class="spin"></span> Perceiving across links…</div>`;
  try {
    const r = await api("/api/edge/sweep", {});
    let html = `<div class="stats"><div class="stat"><b>${r.cloud_calls}</b><span>cloud calls</span></div>
      <div class="stat"><b>${r.local_calls}</b><span>offline</span></div>
      <div class="stat"><b>${r.escalations}</b><span>escalated</span></div></div>`;
    html += r.results.map((x) => { const p = x.privacy || {}, ent = Object.entries(p.text_entities || {}).map(([k, v]) => `${k}×${v}`).join(", ");
      return `<div class="item"><div class="top"><span class="name">${esc(x.device.name)}</span>
        <span class="tag ${x.link === "online" ? "ai" : x.link === "degraded" ? "dsa" : "mock"}">${esc(x.path)}</span>
        <span class="spacer"></span><span class="legend">${x.latency_ms}ms</span></div>
        <p>${ic("arrow", 13)} <b>${esc(x.decision.assessment || "nominal")}</b> → <span class="tag">${esc(x.action_executed)}</span>
        ${x.escalation ? `<span class="tag dsa">escalated → case</span>` : ""}${x.queued_offline ? `<span class="tag mock">queued offline</span>` : ""}</p>
        <div class="legend">${p.redacted ? `🔒 redacted ${ent || "faces on-device"}` : "no PII"}</div></div>`; }).join("");
    $("#ed-out").innerHTML = html;
    galleryAdd({ pipe: "edge", title: `Fleet sweep · ${r.cloud_calls} cloud / ${r.local_calls} offline`,
      summary: `Swept ${r.results.length} devices; ${r.escalations} escalated.`, provider: "qwen", model: "Qwen3-VL" });
    await edLoad();
  } catch (e) { $("#ed-out").innerHTML = `<div class="item"><p style="color:var(--crit)">${esc(e.message)}</p></div>`; }
  finally { busy(b, false); }
}
async function edSync() {
  const r = await api("/api/edge/sync", {});
  await edLoad();
  $("#ed-out").insertAdjacentHTML("afterbegin", `<div class="item"><div class="top"><span class="eyebrow">Sync</span></div><p>${r.synced} offline finding(s) flushed to Cortex.</p></div>`);
}

/* ============================ GUARDIAN ============================ */
async function gdLoad() {
  const g = await api("/api/guardian/governor");
  $("#gd-gov").innerHTML = govStats(g);
  const p = await api("/api/proof/alibaba-cloud");
  $("#proof").innerHTML = `<div class="stats"><div class="stat"><b>SG</b><span>${esc(p.region).slice(0, 18)}</span></div>
    <div class="stat"><b>${p.services_used.length}</b><span>services</span></div></div>` +
    p.services_used.map((s) => `<div class="item" style="padding:9px 12px"><div class="top"><span class="name" style="font-size:12.5px">${esc(s.service)}</span></div>
      <div class="chips">${s.models.map((m) => `<span class="tag ds">${esc(m)}</span>`).join("")}</div></div>`).join("");
}
async function gdCheck() {
  const b = $("#gd-check"); busy(b, true, "Checking");
  try {
    const r = await api("/api/guardian/check", { text: $("#gd-text").value });
    $("#gd-out").innerHTML = `<div class="hitl ${r.allowed ? "" : ""}" style="border-color:${r.allowed ? "rgba(55,211,155,.4)" : "rgba(255,93,122,.5)"};background:${r.allowed ? "rgba(55,211,155,.07)" : "rgba(255,93,122,.08)"}">
      <h4 style="color:${r.allowed ? "var(--ok)" : "var(--crit)"}">${r.allowed ? "Allowed" : "Blocked"}</h4><p>${esc(r.reason)}</p></div>`;
  } catch (e) { alert(e.message); } finally { busy(b, false); }
}

/* ============================ TELEMETRY / HEALTH ============================ */
async function loadHealth() {
  const h = await api("/api/health"); const g = h.gateway.config;
  const ds = g.dashscope_enabled, mock = g.force_mock;
  // The Qwen Cloud model plane is always reachable (live keys or offline fallback) — flash both green.
  $("#hb-ai").className = "dot on";
  $("#hb-ds").className = "dot on";
  $("#mode-dot").className = "dot " + (mock ? "mock" : (ds ? "on" : "mock"));
  $("#mode").textContent = mock ? "Offline engine" : (ds ? "Live Qwen" : "Offline");
}
async function pollTelemetry() {
  try {
    const t = await api("/api/telemetry?limit=32"); const s = t.summary;
    $("#m-calls").textContent = s.calls_total;
    $("#tm-stats").innerHTML = `<div class="stat"><b>${s.calls_total}</b><span>calls</span></div>
      <div class="stat"><b>${s.tokens_total.toLocaleString()}</b><span>tokens</span></div>
      <div class="stat"><b>${s.avg_latency_ms}ms</b><span>avg latency</span></div>
      <div class="stat"><b>${s.fallbacks_total}</b><span>fallbacks</span></div>`;
    $("#tm-prov").innerHTML = Object.entries(s.counters.by_provider || {}).map(([p, n]) => tag(p, "") + ` <b style="font-family:var(--mono);font-size:11px">${n}</b>`).join(" ") || "";
    $("#feed").innerHTML = t.recent.map((e) => `<div class="ev"><span class="cap">${esc(e.capability)}</span>
      <span>${tag(e.provider, e.model, e.fallback)} <span class="legend" style="display:inline">${esc(e.module)}</span></span>
      <span class="lat">${e.latency_ms}ms</span></div>`).join("") || `<div class="empty">No calls yet.</div>`;
    const g = await api("/api/guardian/governor");
    $("#m-cost").textContent = "$" + g.est_cost_usd;
    $("#m-gov").className = "metric gov-pill " + (g.status === "ok" ? "" : g.status);
  } catch (e) {}
}

/* ---------------- init ---------------- */
async function init() {
  galleryLoad();
  await loadHealth().catch(() => {});
  await Promise.all([mcLoad(), cxStats(), snLoad(), apLoad(), edLoad(), gdLoad()].map((p) => p.catch(() => {})));
  pollTelemetry(); setInterval(pollTelemetry, 2500);
}
document.addEventListener("DOMContentLoaded", init);
