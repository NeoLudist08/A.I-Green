"use strict";
const $ = id => document.getElementById(id);
// Everything from a person, a file or a model goes in as text, never as HTML.
function el(tag, props = {}, ...kids) {
  const n = Object.assign(document.createElement(tag), props);
  n.append(...kids.filter(k => k != null));
  return n;
}
async function api(path, method = "GET", body) {
  let r;
  try {
    r = await fetch(path, { method, headers: body ? { "content-type": "application/json" } : {}, body: body && JSON.stringify(body) });
  } catch { throw new Error("AI GREEN isn't running. Start it again with: python -m ai_green --chat"); }
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "That didn't work. Try again.");
  return r.json();
}
const oops = e => { $("oops").textContent = e ? e.message || e : ""; };
const run = fn => async (...a) => { oops(); try { return await fn(...a); } catch (e) { oops(e); } };

let chat = null, files = [], stop = null, tab = "work", projects = [], model = {};
const HOME = "Everyday";
const project = () => chat ? chat.project : $("project").value || HOME;

// ---- a small, safe slice of markdown ----
function inline(text) {
  return text.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/).map(s =>
    /^`.+`$/.test(s) ? el("code", {}, s.slice(1, -1)) : /^\*\*.+\*\*$/.test(s) ? el("strong", {}, s.slice(2, -2)) : s);
}
function rich(text) {
  const out = document.createDocumentFragment();
  text.split(/(```[\s\S]*?(?:```|$))/).forEach(part => {
    if (part.startsWith("```")) {
      out.append(el("pre", {}, el("code", {}, part.replace(/^```[^\n]*\n?/, "").replace(/\n?```$/, ""))));
      return;
    }
    let list = null, para = [];
    const flush = () => { if (para.length) out.append(el("p", {}, ...inline(para.join("\n")))); para = []; };
    for (const line of part.split("\n")) {
      const m = line.match(/^\s*(?:([-*•])|(\d+)[.)])\s+(.*)/), h = line.match(/^#{1,6}\s+(.*)/);
      if (m) {
        flush();
        const kind = m[1] ? "UL" : "OL";
        if (!list || list.tagName !== kind) { list = el(kind); if (m[2]) list.start = +m[2]; out.append(list); }
        list.append(el("li", {}, ...inline(m[3])));
      } else if (h) { flush(); list = null; out.append(el("h2", {}, ...inline(h[1]))); }
      else if (!line.trim()) { flush(); }
      else { list = null; para.push(line); }
    }
    flush();
  });
  return out;
}

// ---- the conversation ----
const STEPS = { memory: 1, rules: 2, blocked: 2, none: 2, model: 3 };
function origin(t) {
  const label = t.rung === "memory" ? `From memory: ${t.source}. No model used.`
    : t.rung === "rules" ? "No model used."
    : t.rung === "blocked" ? "Stopped. A person has to do this one."
    : t.rung === "none" ? "No model connected."
    : `${t.model}, ${t.tokens_in + t.tokens_out ? (t.tokens_in + t.tokens_out).toLocaleString() + " tokens" : "token count unknown"}`;
  const steps = el("span", { className: "steps" });
  steps.setAttribute("aria-hidden", "true");
  for (let n = 1; n < 4; n++) steps.append(el("i", { className: n <= STEPS[t.rung] ? "on" : "" }));
  const row = el("div", { className: "from" }, steps, el("span", {}, label));
  if (t.stopped) row.append(el("span", { className: "tag" }, "Cut off"));
  else if (t.rung === "model") {
    if (t.checked) row.append(el("span", {}, `Checked: ${t.source}`));
    else row.append(el("span", { className: "tag" }, "Not checked yet"), el("button", { className: "link", onclick: ev => askHow(ev.target, src => api(`/turns/${t.id}/confirm`, "POST", { source: src }).then(n => { row.closest(".green").replaceWith(bubble(n)); refresh(); })) }, "I checked this"));
  }
  if (t.rung === "model") row.append(el("button", { className: "link", onclick: ev => navigator.clipboard.writeText(t.text).then(() => { ev.target.textContent = "Copied"; }, () => oops("Copying was blocked by the browser. Select the text instead.")) }, "Copy"));
  return row;
}
function askHow(btn, done) {
  const box = el("input", { placeholder: "How did you check it?" });
  box.setAttribute("aria-label", "How did you check it?");
  const form = el("form", { className: "check", onsubmit: run(async ev => { ev.preventDefault(); await done(box.value); }) }, box, el("button", { className: "main" }, "Save"));
  btn.closest(".from, .row").after(form);
  btn.remove();
  box.focus();
}
function bubble(t) {
  if (t.who === "you") return el("div", { className: "you" }, ...t.files.map(f => el("span", { className: "file" }, f.name)), el("div", { className: "text" }, t.text));
  const n = el("div", { className: "green" }, el("div", { className: "text" }, rich(t.text)));
  if (t.items.length) n.append(el("ul", { className: "turnitems" }, ...t.items.map(i => el("li", {}, i.text, el("p", { className: "quiet" }, `${i.project || "No project yet"}. ${i.note || say(i.status)}`)))));
  if (t.rung) n.append(origin(t));
  return n;
}
const say = s => ({ ready: "Ready to do", deferred: "Saved for later", running: "Running", verify: "Waiting for you to check", needs_input: "Needs you", complete: "Done" })[s];
const bottom = () => { $("log").scrollTop = $("log").scrollHeight; };

function start() {
  const tries = ["Remember that the wifi name is Oak Street", "Remind me to call the printer about the flyers", "Help me write a thank-you note to a new customer"];
  const n = el("div", { className: "start" }, el("h2", {}, "What are we working on?"),
    el("p", { className: "quiet" }, "I check your memory and your list first, and only call a model when I have to."),
    el("ul", {}, ...tries.map(t => el("li", {}, el("button", { onclick: () => { $("box").value = t; grow(); $("box").focus(); } }, t)))));
  if (!model.name) n.append(el("div", { className: "setup" }, el("p", {}, el("strong", {}, "Connect a model to have full conversations")),
    el("ol", {}, el("li", {}, "Install Ollama from ollama.com. It's free and runs on this computer."), el("li", {}, "In a terminal, run ", el("code", {}, "ollama pull llama3.2")), el("li", {}, "Reload this page and pick it under Model."))));
  return n;
}
function draw(turns = []) {
  $("title").textContent = chat ? chat.title : "New chat";
  $("inproject").textContent = `Project: ${project()}`;
  $("log").replaceChildren(...(turns.length ? turns.map(bubble) : [start()]));
  bottom();
}
async function open(id) {
  if (stop) stop.abort();
  const c = id ? await api(`/chats/${id}`) : null;
  chat = c;
  if (c) $("project").value = c.project;
  draw(c ? c.turns : []);
  side(false);
  await refresh();
}
async function refresh() {
  const all = await api("/chats");
  $("chats").replaceChildren(...all.map(c => {
    const li = el("li", { className: chat && c.id === chat.id ? "on" : "" },
      el("button", { className: "open", title: `${c.title} (${c.project})`, onclick: run(() => open(c.id)) }, c.title));
    const del = el("button", { className: "del", onclick: run(async () => {
      if (del.dataset.sure) { await api(`/chats/${c.id}`, "DELETE"); if (chat && chat.id === c.id) { await open(null); } else await refresh(); }
      else { del.dataset.sure = 1; del.textContent = "Delete for good?"; setTimeout(() => { delete del.dataset.sure; del.textContent = "Delete"; }, 4000); }
    }) }, "Delete");
    li.append(del);
    return li;
  }));
  if (!$("panel").hidden) await pane();
}

async function send(ev) {
  ev.preventDefault();
  if (stop) { stop.abort(); return; }
  const text = $("box").value.trim();
  oops();
  if (!text) return oops("Type something first.");
  const sent = files, me = stop = new AbortController();
  $("send").textContent = "Stop"; $("sort").disabled = true;
  let you, reply, body, got = "", ok = false, here = chat;
  try {
    if (!chat) here = chat = await api("/chats", "POST", { project: $("project").value || null });
    if (!$("log").querySelector(".you")) $("log").replaceChildren();
    you = bubble({ who: "you", text, files: sent });
    body = el("div", { className: "text wait" });
    reply = el("div", { className: "green" }, body);
    $("log").append(you, reply);
    $("box").value = ""; files = []; showFiles(); grow(); bottom();
    const r = await fetch(`/chats/${here.id}/send`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ message: text, files: sent }), signal: me.signal });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "That didn't send. Try again.");
    const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
    let rest = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      const lines = (rest + value).split("\n");
      rest = lines.pop();
      for (const line of lines) {
        const e = JSON.parse(line);
        if (e.type === "error") throw new Error(e.error);
        if (e.type === "text") {
          const low = $("log").scrollHeight - $("log").scrollTop - $("log").clientHeight < 80;
          got += e.text;
          body.replaceChildren(rich(got));
          if (low) bottom();
        }
        if (e.type === "done") {
          ok = true;
          reply.replaceWith(bubble(e.turn));
          if (chat && chat.id === here.id) { chat = e.chat; $("title").textContent = chat.title; }
        }
      }
    }
    if (!ok) throw new Error("The reply stopped early. Send it again.");
  } catch (e) {
    const stopped = e.name === "AbortError";
    if (body) body.classList.remove("wait");
    if (stopped && got) reply.append(el("div", { className: "from" }, el("span", { className: "tag" }, "Stopped")));
    else {
      if (reply) { reply.remove(); you.remove(); }
      if (chat === here) { $("box").value = text; files = sent; showFiles(); grow(); }  // give the message back so it isn't lost
      if (!stopped) oops(e instanceof TypeError ? "AI GREEN isn't running. Start it again with: python -m ai_green --chat" : e);
    }
  } finally {
    if (stop === me) { stop = null; $("send").textContent = "Send"; $("sort").disabled = false; }
    refresh().catch(oops);
  }
}
async function sortIt() {
  const text = $("box").value.trim();
  if (!text) return oops("Type or paste everything on your mind, then press Sort into work.");
  await api("/message", "POST", { message: text, project: chat || project() !== HOME ? project() : null });
  $("box").value = ""; grow();
  await show("work");
}

// ---- files ----
function showFiles() {
  $("files").replaceChildren(...files.map((f, n) => el("span", { className: "file" }, f.name, el("button", { type: "button", className: "link", onclick: () => { files = files.filter((_, k) => k !== n); showFiles(); } }, "Remove"))));
}
async function pick(ev) {
  const picked = [...ev.target.files];
  ev.target.value = "";
  for (const f of picked) {
    if (f.size > 120000) throw new Error(`${f.name} is too long to read at once. Attach a shorter piece of it.`);
    const text = await f.text();
    if (text.includes("\u0000") || text.includes("\uFFFD")) throw new Error(`${f.name} isn't a plain text file. Text, CSV, code and Markdown files work. PDF and Word files don't yet.`);
    if (files.concat({ text }).reduce((n, x) => n + x.text.length, 0) > 30000) throw new Error("Those files are too long to read at once. Keep them under 30,000 characters together.");
    files.push({ name: f.name, text });
  }
  showFiles();
}

// ---- work, memory, cost ----
async function show(which) {
  tab = which;
  $("panel").hidden = false;
  $("openpanel").setAttribute("aria-expanded", "true");
  document.querySelectorAll("[role=tab]").forEach(b => b.setAttribute("aria-selected", b.dataset.tab === tab));
  await pane();
  bottom();
}
const act = fn => run(async (...a) => { await fn(...a); await pane(); });
async function pane() {
  const now = tab, kids = await ({ work, memory, cost, train })[now]();
  if (now === tab) $("pane").replaceChildren(...kids);
}
async function work() {
  const all = await api("/items");
  if (!all.length) return [el("p", { className: "quiet" }, "Nothing on your list. Type everything on your mind in one go, then press Sort into work.")];
  return all.map(i => {
    const row = el("div", { className: "row" }), money = i.intent === "money", post = (what, body = {}) => api(`/items/${i.id}/${what}`, "POST", body);
    const box = el("div", { className: "item" }, el("p", {}, i.text), el("p", { className: "quiet" }, `${i.project || "No project yet"}. ${say(i.status)}${i.note ? ". " + i.note : ""}`), row);
    if (i.project && money && i.status !== "verify") row.append(el("button", { onclick: ev => {
      const name = el("input", { placeholder: "Your name" });
      name.setAttribute("aria-label", "Your name");
      row.after(el("form", { className: "check", onsubmit: act(async e => { e.preventDefault(); if (!name.value.trim()) throw new Error("Type your name to approve it."); await post("run", { approved_by: name.value.trim() }); }) }, name, el("button", { className: "main" }, "Approve")));
      ev.target.remove(); name.focus();
    } }, "Approve"));
    if (i.project && !money && i.status !== "verify") row.append(el("button", { onclick: run(async ev => {
      ev.target.disabled = true; ev.target.textContent = "Working";
      const a = await post("run");
      await pane();
      $("pane").prepend(el("div", { className: "item" }, el("p", {}, i.text), el("p", { className: "result" }, a.text)));
    }) }, "Have AI GREEN try"));
    if (i.project && (!money || i.status === "verify")) row.append(el("button", { onclick: act(() => post("finish")) }, "Done"));
    const move = el("select", { onchange: act(ev => post("move", { project: ev.target.value })) }, el("option", { value: "" }, i.project ? "Move to" : "Pick a project"), ...projects.filter(p => p !== i.project).map(p => el("option", { value: p }, p)));
    move.setAttribute("aria-label", "Move to project");
    if (move.options.length > 1) row.append(move);
    return box;
  });
}
async function memory() {
  let all = [];
  if (projects.includes(project())) all = await api(`/memory?project=${encodeURIComponent(project())}`);
  const head = el("p", { className: "quiet" }, `What I know in ${project()}. Other projects can't see this.`);
  if (!all.length) return [el("p", { className: "quiet" }, `Nothing saved in ${project()} yet. Say "remember that..." in a chat.`)];
  return [head, ...all.map(m => el("div", { className: "item" }, el("p", {}, m.text), el("p", { className: "quiet" }, `${m.topic !== m.text.toLowerCase() ? `Kept under "${m.topic}". ` : ""}Source: ${m.source || "none, so it's never used"}${m.access === "everyone" ? ". Used in every project" : ""}`),
    el("div", { className: "row" }, el("button", { onclick: act(() => api(`/memory/${m.id}`, "DELETE")) }, "Delete"))))];
}
async function cost() {
  const c = await api("/cost"), n = v => v.toLocaleString();
  const rows = [["Times a model was called", n(c.model_calls)], ["Answers that needed no model", n(c.calls_avoided)], ["Tokens used", n(c.tokens_in + c.tokens_out)], ["Tokens saved (estimate)", n(c.tokens_saved_estimate)],
    ["Known cost", "$" + c.cost_usd.toFixed(4)], ["Calls with unknown cost", n(c.calls_with_unknown_cost)]];
  return [el("dl", { className: "numbers" }, ...rows.flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)])),
    el("p", { className: "quiet" }, "Counts every project since you started. Saved tokens are worked out from what your own model calls have used on average, so it stays at zero until a model has been called.")];
}

async function train() {
  const all = await api(`/examples?project=${encodeURIComponent(project())}`), ready = all.filter(x => !x.left_out);
  const q = el("input", { placeholder: "What you'd ask" }), a = el("textarea", { rows: 3, placeholder: "The answer you'd want, in your own words" });
  q.setAttribute("aria-label", "Question"); a.setAttribute("aria-label", "Answer");
  const add = el("form", { className: "add", onsubmit: act(async e => { e.preventDefault(); await api("/examples", "POST", { question: q.value, answer: a.value, project: project() }); setTimeout(() => $("pane").querySelector("input").focus(), 150); }) }, q, a, el("button", { className: "main" }, "Add example"));
  const link = part => { const n = ready.filter(x => x.part === part).length; return n ? el("a", { className: "button", href: `/examples/${part}.jsonl?project=${encodeURIComponent(project())}`, download: `${part}.jsonl` }, part === "train" ? `Download training file (${n})` : `Download test file (${n})`) : null; };
  return [el("p", {}, el("strong", {}, `${ready.length} of 100 examples`), ready.length < 100 ? ` in ${project()}. 100 is the least to train with, and 1,000 is better.` : ` in ${project()}. That's enough for a first run. More is better.`),
    add, el("div", { className: "row files" }, link("train"), link("test")),
    el("p", { className: "quiet" }, "About 1 in 5 is held back for testing. Leave out passwords, codes, addresses and anything about kids: a trained model can repeat what it learned."),
    ...all.map(x => el("div", { className: "item" }, el("p", {}, el("strong", {}, x.question)), el("p", {}, x.answer.length > 240 ? x.answer.slice(0, 240) + "..." : x.answer),
      el("p", { className: "quiet" }, `From: ${x.from}`), x.left_out ? el("span", { className: "tag" }, `Left out: ${x.left_out}`) : null,
      x.from === "you wrote it" ? el("div", { className: "row" }, el("button", { onclick: act(() => api(`/examples/${x.id}`, "DELETE")) }, "Delete")) : null))];
}

// ---- setup ----
async function loadProjects(pickThis) {
  projects = (await api("/projects")).map(p => p.name);
  const names = [HOME, ...projects.filter(p => p !== HOME)], was = pickThis || $("project").value || HOME;
  $("project").replaceChildren(...names.map(p => el("option", { value: p }, p)), el("option", { value: "+" }, "Add a project"));
  $("project").value = names.includes(was) ? was : HOME;
}
function showModel(m) {
  model = m;
  $("model").replaceChildren(...(m.choices.length ? [] : [el("option", { value: "" }, "None connected")]), ...m.choices.map(c => el("option", { value: c }, c)));
  $("model").value = m.name || "";
  $("model").disabled = !m.choices.length;
  $("where").textContent = !m.name ? "Lists and memory work without one." : m.local ? "Runs in Ollama. No charge per message." : "Your messages and matching memory go to this provider.";
}
const side = on => { $("side").classList.toggle("show", on); $("shade").hidden = !on; };
const grow = () => { $("box").style.height = "auto"; $("box").style.height = $("box").scrollHeight + 2 + "px"; };

$("composer").onsubmit = send;
$("sort").onclick = run(sortIt);
$("attach").onclick = () => $("picker").click();
$("picker").onchange = run(pick);
$("box").oninput = grow;
$("box").onkeydown = e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!stop) $("composer").requestSubmit(); } };
$("new").onclick = run(() => open(null));
$("openside").onclick = () => side(true);
$("shade").onclick = () => side(false);
$("openpanel").onclick = run(async () => $("panel").hidden ? show(tab) : $("closepanel").click());
$("closepanel").onclick = () => { $("panel").hidden = true; $("openpanel").setAttribute("aria-expanded", "false"); };
document.querySelectorAll("[role=tab]").forEach(b => { b.onclick = run(() => show(b.dataset.tab)); });
let lastProject = HOME;
$("project").onchange = run(async () => {
  if ($("project").value === "+") { $("project").value = lastProject; $("addproject").hidden = false; $("pname").focus(); return; }
  lastProject = $("project").value;
  await open(null);  // a chat belongs to one project, so a new project means a new chat
});
$("pcancel").onclick = () => { $("addproject").hidden = true; };
$("addproject").onsubmit = run(async e => {
  e.preventDefault();
  const name = $("pname").value.trim();
  await api("/projects", "POST", { name, keywords: $("pwords").value.split(",").map(w => w.trim()).filter(Boolean) });
  $("addproject").reset(); $("addproject").hidden = true;
  await loadProjects(name);
  lastProject = name;
  await open(null);
});
$("model").onchange = run(async () => { try { showModel(await api("/model", "POST", { name: $("model").value })); } catch (e) { showModel(await api("/model")); throw e; } });
run(async () => { showModel(await api("/model")); await loadProjects(); await open(null); })();
