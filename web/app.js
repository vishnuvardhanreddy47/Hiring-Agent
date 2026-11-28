"use strict";
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const AGENTS = [
  { key: "parse", name: "Parser", what: "Reads each resume and drops protected details" },
  { key: "match", name: "Matcher", what: "Scores against numbered JD requirements" },
  { key: "rank", name: "Ranker", what: "Orders candidates, writes one-line rationales" },
  { key: "guard", name: "Bias-Guard", what: "Audits the ranking for protected attributes" },
  { key: "schedule", name: "Scheduler", what: "Books slots through the calendar tool" },
];

const state = { resumes: [], nextId: 1, running: false, last: null };

/* ---------------- pipeline rail ---------------- */
function renderRail(states = {}, sums = {}) {
  $("#rail").innerHTML = AGENTS.map((a) => `
    <li class="${states[a.key] || "idle"}">
      <span class="dot"></span>
      <h3>${a.name}</h3>
      <p class="what">${a.what}</p>
      <p class="sum">${esc(sums[a.key] || "")}</p>
    </li>`).join("");
}

function stageSummaries(data) {
  const sr = data.stage_results, rounds = data.result.bias_review.rounds, ok = data.result.bias_review.approved;
  const sums = {
    parse: `${sr.parse.parsed} parsed` + (sr.parse.failed ? `, ${sr.parse.failed} skipped` : ""),
    match: `${sr.match.requirements} requirements, ${sr.match.scored} scored`,
    rank: `${sr.rank.ranked} ranked`,
    guard: !ok ? "not approved: human review" : rounds.length > 1 ? `flagged, fixed in round ${rounds.length}` : "approved first time",
    schedule: `${sr.schedule.scheduled} booked` + (sr.schedule.waitlisted ? `, ${sr.schedule.waitlisted} without a slot` : ""),
  };
  const states = {
    parse: sr.parse.failed ? "flag" : "done", match: "done", rank: "done",
    guard: !ok ? "fail" : rounds.length > 1 ? "flag" : "done",
    schedule: sr.schedule.waitlisted ? "flag" : "done",
  };
  return { sums, states };
}

async function playRail(data) {
  const { sums, states } = stageSummaries(data);
  if (reduceMotion) return renderRail(states, sums);
  const cur = {}, curSums = {};
  for (const a of AGENTS) {
    cur[a.key] = "running"; renderRail(cur, curSums);
    await sleep(420);
    cur[a.key] = states[a.key]; curSums[a.key] = sums[a.key]; renderRail(cur, curSums);
  }
}

/* ---------------- resumes ---------------- */
function addResume(filename, text) {
  state.resumes.push({ id: state.nextId++, filename, text, open: false });
}
function renderResumes() {
  $("#resumeCount").textContent = state.resumes.length ? `(${state.resumes.length})` : "";
  $("#resumeList").innerHTML = state.resumes.map((r) => `
    <li data-id="${r.id}">
      <div class="row">
        <button type="button" class="name" data-act="toggle" aria-expanded="${r.open}" title="View or edit">${esc(r.filename)}</button>
        <span class="size">${r.text.length.toLocaleString()} chars</span>
        <button type="button" class="x" data-act="remove" aria-label="Remove ${esc(r.filename)}">Remove</button>
      </div>
      ${r.open ? `<input class="fname" data-act="fname" value="${esc(r.filename)}" aria-label="File name">
                  <textarea rows="9" data-act="text" spellcheck="false" aria-label="Resume text">${esc(r.text)}</textarea>` : ""}
    </li>`).join("");
}
$("#resumeList").addEventListener("click", (e) => {
  const b = e.target.closest("[data-act]"); if (!b) return;
  const r = state.resumes.find((x) => x.id === +b.closest("li").dataset.id);
  if (b.dataset.act === "remove") state.resumes = state.resumes.filter((x) => x !== r);
  else if (b.dataset.act === "toggle") r.open = !r.open;
  else return;
  renderResumes();
});
$("#resumeList").addEventListener("input", (e) => {
  const act = e.target.dataset.act; if (!act) return;
  const r = state.resumes.find((x) => x.id === +e.target.closest("li").dataset.id);
  if (act === "text") { r.text = e.target.value; e.target.closest("li").querySelector(".size").textContent = `${r.text.length.toLocaleString()} chars`; }
  if (act === "fname") r.filename = e.target.value;
});
async function readFiles(files) {
  const rejected = [];
  for (const f of files) {
    if (!/\.(txt|md)$/i.test(f.name)) { rejected.push(f.name); continue; }
    addResume(f.name, await f.text());
  }
  renderResumes();
  setStatus(rejected.length ? `Skipped ${rejected.join(", ")}: only .txt and .md files can be read in the browser. Paste the text instead.` : "", !!rejected.length);
}
$("#files").addEventListener("change", (e) => { readFiles([...e.target.files]); e.target.value = ""; });
const drop = $("#drop");
["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", (e) => readFiles([...e.dataTransfer.files]));
$("#btnPaste").addEventListener("click", () => {
  addResume(`pasted_resume_${state.nextId}.txt`, "Name: \nEmail: \nSkills: \nExperience:\n- Title, Company (Jan 2020 - Present): what you did\nEducation:\n- B.Sc. Computer Science, University, 2019\n");
  state.resumes[state.resumes.length - 1].open = true;
  renderResumes();
});

/* ---------------- sample data ---------------- */
async function loadSample() {
  try {
    const d = await (await fetch("/api/sample")).json();
    $("#jd").value = d.jd_text; $("#avail").value = d.availability_text;
    state.resumes = []; d.resumes.forEach((r) => addResume(r.filename, r.text));
    renderResumes(); setStatus("Sample loaded: 1 job description and " + d.resumes.length + " resumes (one deliberately corrupted).");
  } catch { setStatus("Could not reach the backend. Is server.py running?", true); }
}
$("#btnSample").addEventListener("click", loadSample);

/* ---------------- run ---------------- */
function setStatus(msg, isErr = false) { const s = $("#status"); s.textContent = msg; s.classList.toggle("err", isErr); }

$("#btnRun").addEventListener("click", async () => {
  if (state.running) return;
  state.running = true; $("#btnRun").disabled = true; $("#btnRun").textContent = "Agents are working...";
  setStatus(""); $("#results").hidden = true; $("#empty").hidden = true;
  renderRail({ parse: "running" });
  try {
    const res = await fetch("/api/run", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        jd_text: $("#jd").value, availability_text: $("#avail").value,
        top_k: +$("#topk").value || 5, interviews: +$("#interviews").value, demo_bias: $("#demoBias").checked,
        resumes: state.resumes.map((r) => ({ filename: r.filename, text: r.text })),
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Request failed");
    state.last = data;
    await playRail(data);
    renderResults(data);
    $("#results").hidden = false;
    $("#results").scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
  } catch (err) {
    renderRail(); $("#empty").hidden = false;
    setStatus(err.message || String(err), true);
  } finally {
    state.running = false; $("#btnRun").disabled = false; $("#btnRun").textContent = "Run the agents";
  }
});

/* ---------------- results ---------------- */
const fmtDate = (d) => new Date(d + "T00:00:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });

function strip(breakdown) {
  const total = breakdown.reduce((s, b) => s + b.weight, 0) || 1;
  return `<div class="strip" role="img" aria-label="Requirement coverage">` + breakdown.map((b) => {
    const cls = b.score >= 0.7 ? "ok" : b.score > 0 ? "part" : "none";
    return `<span class="seg ${cls}" style="flex:${(b.weight / total * 100).toFixed(2)} 1 0" title="${esc(b.requirement)}: ${b.score.toFixed(2)}"><i style="width:${Math.round(b.score * 100)}%"></i></span>`;
  }).join("") + `</div>`;
}

function breakdownTable(breakdown) {
  return `<p class="legend">Each segment above is one job requirement: width is its weight, fill is the score.</p>
  <div class="tablewrap"><table><thead><tr><th>Req</th><th>Requirement</th><th>Weight</th><th>Score</th><th>Why</th><th>Evidence from the resume</th></tr></thead><tbody>` +
    breakdown.map((b) => `<tr><td>${esc(b.requirement_id)}</td><td>${esc(b.requirement)}</td><td class="num">${b.weight}</td>
      <td class="num ${b.score >= 0.7 ? "state-ok" : b.score > 0 ? "state-warn" : "state-bad"}">${b.score.toFixed(2)}</td>
      <td>${esc(b.justification)}</td><td class="evid">${esc(b.evidence)}</td></tr>`).join("") + `</tbody></table></div>`;
}

function candidateRow(s) {
  const slot = s.interview_slot;
  const slotHtml = slot
    ? `<p class="slot">Interview: ${fmtDate(slot.date)}, ${esc(slot.start)} to ${esc(slot.end)} with ${esc(slot.interviewer)}</p>`
    : `<p class="slot warn">${esc(s.schedule_note || "No interview slot")}</p>`;
  return `<article class="cand">
    <div class="rank" aria-label="Rank ${s.rank}">${s.rank}</div>
    <div>
      <h3>${esc(s.name)}</h3><span class="mail">${esc(s.email)}</span>
      ${strip(s.requirement_breakdown)}
      <p class="why">${esc(s.rationale)}</p>
      ${slotHtml}
      <button type="button" class="more" aria-expanded="false">Show requirement evidence</button>
      <div class="detail" hidden>${breakdownTable(s.requirement_breakdown)}</div>
    </div>
    <div class="score"><b>${s.score.toFixed(1)}</b><span>/100</span></div>
  </article>`;
}

function biasSection(br) {
  const names = { feature_audit: "Features used", rationale_scan: "Rationale wording", rank_consistency: "Rank order", counterfactual_invariance: "Identity masked" };
  const rounds = br.rounds.map((r) => `<div class="round">
      <h3>Round ${r.round}: <span class="${r.approved ? "state-ok" : "state-bad"}">${r.approved ? "approved" : r.flags.length + " flag" + (r.flags.length > 1 ? "s" : "")}</span></h3>
      ${Object.entries(r.checks).map(([k, v]) => `<span class="pill ${v}">${names[k] || k}: ${v === "pass" ? "pass" : "fail"}</span>`).join("")}
      ${r.flags.length ? `<ul class="flags">${r.flags.map((f) => `<li>${esc(f.candidate_id)} (${esc(f.category.replace(/_/g, " "))}): ${esc(f.message)}</li>`).join("")}</ul>` : ""}
    </div>`).join("");
  const note = br.rounds.length > 1 && br.approved
    ? `The Ranker rewrote the flagged rationales from merit facts only and the Bias-Guard approved the result in round ${br.rounds.length}.` : "";
  return `<section class="sec"><h2>Bias-Guard review</h2>
    <p class="hint">Four independent checks on every run. Protected details (gender, age, marital status, religion, nationality, disability) are removed by the Parser, so scoring never sees them.</p>
    ${rounds}${note ? `<p class="hint">${note}</p>` : ""}</section>`;
}

function poolSection(pool) {
  const stageLabel = { scheduled: ["Scheduled", "state-ok"], waitlisted: ["No slot", "state-warn"], ranked: ["Ranked", ""], rejected_parse: ["Not readable", "state-bad"] };
  const rows = pool.map((c) => {
    const [lab, cls] = stageLabel[c.stage] || [c.stage, ""];
    return `<tr><td>${esc(c.candidate_id)}</td><td>${esc(c.name || c.file)}</td><td><span class="${cls}">${lab}</span>${c.errors.length ? `<br><small>${esc(c.errors.join("; "))}</small>` : ""}</td>
      <td class="num">${c.years ?? ""}</td><td>${esc(c.degree)}</td>
      <td>${c.skills.map((s) => `<span class="chip skill">${esc(s)}</span>`).join("")}</td>
      <td>${c.redacted.length ? c.redacted.map((s) => `<span class="chip priv">${esc(s.replace(/_/g, " "))}</span>`).join("") : "<small>nothing to remove</small>"}</td></tr>`;
  }).join("");
  return `<section class="sec"><h2>Every resume, as the Parser saw it</h2>
    <p class="hint">The last column lists protected details that were stripped before any scoring happened.</p>
    <div class="tablewrap"><table><thead><tr><th>ID</th><th>Candidate</th><th>Status</th><th>Years</th><th>Degree</th><th>Skills found</th><th>Removed for privacy</th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
}

function traceSection(data) {
  const ev = data.events.map((e) => `<div class="ev"><span class="t">${e.t}s</span><span class="a">${esc(e.agent)}</span><span>${esc(e.action)}</span><span class="d">${esc(e.detail)}</span></div>`).join("");
  const calls = data.tool_calls.map((c) => `<div class="ev"><span class="t">${c.ms}ms</span><span class="a">${esc(c.tool)}</span><span>${esc(c.mode)}</span><span class="d">${esc(JSON.stringify(c.args))}</span></div>`).join("");
  return `<section class="sec"><h2>What the agents did</h2>
    <details class="trace"><summary>Agent trace (${data.events.length} events)</summary>${ev}</details>
    <details class="trace"><summary>Tool calls (${data.tool_calls.length})</summary>${calls}</details></section>`;
}

function renderResults(data) {
  const r = data.result, short = r.ranked_shortlist;
  const booked = short.filter((s) => s.interview_slot).length;
  const skipped = r.unprocessed_resumes.length;
  $("#results").innerHTML = `
    <p class="summary"><b>${esc(r.job_title)}</b>: ${data.pool.length - skipped} of ${data.pool.length} resumes processed, ${short.length} shortlisted, ${booked} interview${booked === 1 ? "" : "s"} booked.</p>
    <div class="tools"><button class="link" type="button" id="dlMd">Download report (.md)</button><button class="link" type="button" id="dlJson">Download data (.json)</button></div>
    <section class="sec"><h2>Ranked shortlist</h2>${short.map(candidateRow).join("")}
      ${r.not_shortlisted.length ? `<p class="hint">Also ranked, outside the shortlist: ${r.not_shortlisted.map((x) => `#${x.rank} ${esc(x.name)} (${x.score})`).join(", ")}.</p>` : ""}
    </section>
    ${biasSection(r.bias_review)}
    ${poolSection(data.pool)}
    ${traceSection(data)}`;
  $("#dlMd").onclick = () => download("ranked_shortlist.md", data.markdown, "text/markdown");
  $("#dlJson").onclick = () => download("ranked_shortlist.json", JSON.stringify(r, null, 2), "application/json");
}
$("#results").addEventListener("click", (e) => {
  const b = e.target.closest(".more"); if (!b) return;
  const d = b.nextElementSibling, open = d.hidden;
  d.hidden = !open; b.setAttribute("aria-expanded", open);
  b.textContent = open ? "Hide requirement evidence" : "Show requirement evidence";
});
function download(name, text, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

/* ---------------- init ---------------- */
renderRail();
renderResumes();
loadSample();
