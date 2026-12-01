/* Powerwise front end - vanilla JS single-page app (hash routing) talking to the Flask API. */
"use strict";

// ------------------------------------------------------------------ helpers
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = v => (v === "" || v == null || isNaN(Number(v)) ? null : Number(v));
const bdt = n => Math.round(n).toLocaleString("en-US").replace(/,/g, n >= 10000 ? "," : "");
const f2 = n => Number(n).toFixed(2);
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const monthName = ym => { const [y, m] = ym.split("-"); return `${MONTHS[+m - 1]} ${y}`; };
const nextMonth = ym => { let [y, m] = ym.split("-").map(Number); m++; if (m > 12) { m = 1; y++; } return `${y}-${String(m).padStart(2, "0")}`; };
const niceDate = iso => { const [y, m, d] = iso.split("-"); return `${+d} ${MONTHS[+m - 1]} ${y}`; };

async function api(path, method = "GET", data) {
  const res = await fetch(path, { method, credentials: "same-origin",
    headers: data !== undefined ? { "Content-Type": "application/json" } : {},
    body: data !== undefined ? JSON.stringify(data) : undefined });
  let json = {};
  try { json = await res.json(); } catch (_) { /* empty body */ }
  if (!res.ok) { const e = new Error(json.error || `Request failed (${res.status})`); e.status = res.status; throw e; }
  return json;
}

let toastTimer;
function toast(msg, bad = false) {
  const t = $("#toast"); t.textContent = msg; t.className = "show" + (bad ? " bad" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.className = ""), 3800);
}

// icons (24x24 stroke paths)
const P = {
  pencil: "M17 3a2.85 2.85 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z", trash: "M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v6M14 11v6",
  check: "M20 6 9 17l-5-5", chev: "m6 9 6 6 6-6", arrow: "M5 12h14M12 5l7 7-7 7",
  eye: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12ZM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z",
  eyeoff: "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12ZM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6ZM3 3l18 18",
  cal: "M8 2v4M16 2v4M3 8h18M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2ZM8 14h.01M12 14h.01M16 14h.01M8 18h.01M12 18h.01",
  plug: "M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0V8ZM12 18v4", leaf: "M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.48 19 2c1 2 2 4.18 2 8 0 5.5-4.78 10-10 10ZM2 21c0-3 1.85-5.36 5.08-6C9.5 14.52 12 13 13 12",
  shield: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10ZM9 12l2 2 4-4", lock: "M5 11h14v10H5zM8 11V7a4 4 0 0 1 8 0v4",
  info: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20ZM12 16v-4M12 8h.01", card: "M2 5h20v14H2zM2 10h20", gauge: "M12 14l4-4M3.34 19a10 10 0 1 1 17.32 0",
  "TV": "M3 7h18v13H3zM8 3l4 4 4-4", "AC": "M3 4h18v8H3zM7 16c0 2 2 2 2 4M12 16c0 2 2 2 2 4M17 16c0 2 2 2 2 4",
  "Energy-saving light": "M9 18h6M10 22h4M12 2a7 7 0 0 0-4 12.7V17h8v-2.3A7 7 0 0 0 12 2Z", "Tube light": "M2 12h20M5 9v6M19 9v6M8 7h8v10H8z",
  "Fan": "M12 10C12 5 9 3 7 4s-1 5 5 6M14 12c5 0 7 3 6 5s-5 1-6-5M12 14c0 5 3 7 5 6s1-5-5-6M10 12C5 12 3 9 4 7s5-1 6 5M12 11.2a.8.8 0 1 0 0 1.6.8.8 0 0 0 0-1.6",
  "Microwave": "M3 5h18v14H3zM15 8v8M18 9h.01M18 12h.01M18 15h.01M6 8h6v8H6z", "Fridge": "M6 2h12v20H6zM6 10h12M9 5v2M9 13v3",
};
const ic = (k, cls = "") => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${P[k] || ""}"/></svg>`;

// ------------------------------------------------------------------ state
const S = { loaded: false, user: null, h: null, billsDraft: null, appsDraft: null, duty: 0.3333, rateDraft: null, model: null };

async function loadSession() {
  try { const d = await api("/api/auth/me"); setHousehold(d.user ? d : null); } catch (_) { setHousehold(null); }
  S.loaded = true;
}
function setHousehold(h) {
  S.h = h && h.user ? h : null; S.user = S.h ? S.h.user : null;
  S.billsDraft = S.appsDraft = S.rateDraft = null;
}

// ------------------------------------------------------------------ layout
function publicHeader() {
  const logged = !!S.user;
  return `<header class="topbar"><div class="wrap">
    <nav class="nav"><a href="#/" data-scroll="how">How it works</a><a href="#/" data-scroll="insights">Your insights</a><a href="#/" data-scroll="why">Why Powerwise</a></nav>
    <div class="top-actions">${logged
      ? `<a class="btn primary" href="#/forecast">Open my forecast</a>`
      : `<a href="#/login" style="color:var(--ink);font-weight:600;font-size:17px">Log in</a><a class="btn primary" href="#/signup">Create account</a>`}</div>
  </div></header>`;
}
function appHeader(active) {
  const u = S.user, init = esc((u.name || "?").trim()[0].toUpperCase());
  const tab = (id, href, label) => `<a href="${href}" class="${active === id ? "active" : ""}">${label}</a>`;
  return `<header class="topbar"><div class="wrap">
    <nav class="nav">${tab("forecast", "#/forecast", "Forecast")}${tab("insights", "#/insights", "Appliance insights")}${tab("setup", "#/setup/bills", "Household setup")}</nav>
    <div class="top-actions">${u.is_demo ? '<span class="pill">Sample data</span>' : ""}
      <div class="user"><button id="userbtn" aria-haspopup="true"><span class="avatar">${init}</span><span class="nm">${esc(u.name)}</span>${ic("chev")}</button>
        <div class="menu" id="usermenu"><div class="who">${esc(u.email)}</div><button id="logout">Log out</button></div></div>
    </div></div></header>`;
}
function bindHeader() {
  const b = $("#userbtn"), m = $("#usermenu");
  if (b) {
    b.onclick = e => { e.stopPropagation(); m.classList.toggle("open"); };
    document.onclick = () => m.classList.remove("open");
    $("#logout").onclick = async () => { await api("/api/auth/logout", "POST", {}); setHousehold(null); location.hash = "#/"; };
  }
  $$("[data-scroll]").forEach(a => a.addEventListener("click", e => {
    const id = a.dataset.scroll;
    if (location.hash === "#/" || location.hash === "" || location.hash === "#") { e.preventDefault(); document.getElementById(id)?.scrollIntoView(); }
    else setTimeout(() => document.getElementById(id)?.scrollIntoView(), 80);
  }));
}
function shell(inner, header) { $("#app").innerHTML = header + inner; bindHeader(); window.scrollTo(0, 0); }

// ------------------------------------------------------------------ landing
async function landing() {
  const doc = `<section class="hero"><div class="wrap">
      <div><span class="tag">A little insight. A lighter bill.</span>
        <h1>Machine Learning Models for Efficient Power Consumption Forecasting</h1>
        <p class="lead">Understand what your home uses today. Plan for next week’s and next month’s electricity costs with more confidence.</p>
        <div class="cta-row"><a class="btn primary lg" href="${S.user ? "#/forecast" : "#/signup"}">Plan my electricity bill ${ic("arrow")}</a>
          <button class="btn lg" id="demo">Explore a sample</button></div>
        <div class="assure"><span>${ic("check")} No smart meter needed</span><span>${ic("check")} Your data stays yours</span></div></div>
      <div class="hero-card"><img src="/img/hero-house.jpg" alt="Cutaway illustration of a home">
        <div class="est"><div><small>Your next month, made clearer</small><strong>1500 BDT</strong><small>Illustrative estimate · Sample data</small></div>
          <div class="mini-bars" aria-hidden="true"><i style="height:22px"></i><i style="height:34px"></i><i style="height:30px"></i><i style="height:48px"></i><i style="height:44px"></i><i style="height:58px"></i><i style="height:46px"></i></div></div></div>
    </div></section>
    <section class="features"><div class="wrap">
      <div class="feat">${ic("cal")}<div><b>Two useful time horizons</b><span>A week ahead. A month ahead.</span></div></div>
      <div class="feat">${ic("plug")}<div><b>Built around your household</b><span>Your appliances + your bill history.</span></div></div>
      <div class="feat">${ic("leaf")}<div><b>Small changes, visible impact</b><span>Practical ways to use a little less.</span></div></div></div></section>
    <section class="section" id="how"><div class="wrap"><div class="eyebrow">How it works</div><h2>Three short steps to a clearer month.</h2>
      <p class="sub">No utility login and no smart meter. Just what you already know about your home.</p>
      <div class="steps3">
        <div class="tile"><div class="num">1</div><h3>Add previous bills</h3><p>Enter 3–6 months of bills (amount, kWh, or both). They show what is normal for your home.</p></div>
        <div class="tile"><div class="num">2</div><h3>Describe a typical day</h3><p>Tell us which appliances you use, their wattage and daily hours. We calculate your household load.</p></div>
        <div class="tile"><div class="num">3</div><h3>See your forecast</h3><p>A gradient-boosting model predicts next week’s and next month’s consumption, priced with the Bangladesh LT-A tariff.</p></div></div></div></section>
    <section class="section alt" id="insights"><div class="wrap"><div class="eyebrow">Your insights</div><h2>Find the habits that make a difference.</h2>
      <p class="sub">See which appliances drive your bill and what an hour less would save.</p>
      <div class="steps3">
        <div class="tile"><h3>Appliance breakdown</h3><p>Monthly kWh, cost and share for every appliance you listed.</p></div>
        <div class="tile"><h3>Compared with your own history</h3><p>High or low is judged against your own six-month average, not a neighbourhood benchmark.</p></div>
        <div class="tile"><h3>Saving tips</h3><p>Concrete “use it one hour less” estimates in kWh and BDT.</p></div></div></div></section>
    <section class="section" id="why"><div class="wrap"><div class="eyebrow">Why Powerwise</div><h2>Honest numbers, not magic.</h2>
      <p class="sub">The forecasting models were compared with simple baselines and scored on households they had never seen.</p>
      <div class="stats" id="stats"></div>
      <p class="fineprint">The models are trained on synthetic households, so high scores show the model learns the simulated patterns, not that it is proven on real meters. Forecasts include a likely range; your actual bill depends on weather and habits. Bills use the Bangladesh LT-A residential slab tariff with demand charge and an assumed 5% VAT.</p>
    </div></section>
    <footer class="footer"><div class="wrap">Powerwise · TEAM 5 (ULAB) · AI Electricity Bill Prediction</div></footer>`;
  shell(doc, publicHeader());
  $("#demo").onclick = startDemo;
  try {
    S.model ||= await api("/api/model-info");
    const m = S.model, card = (l, v, s) => `<div class="stat"><span>${l}</span><b>${v}</b><span>${s}</span></div>`;
    $("#stats").innerHTML = card("Next month · R²", m.next_month.r2_evaluation.toFixed(3), "on 50 unseen households")
      + card("Next month · MAE", bdt(m.next_month.mae_bdt_evaluation) + " BDT", "average bill error")
      + card("Next week · R²", m.next_week.r2_evaluation.toFixed(3), "on 50 unseen households")
      + card("Next week · MAE", bdt(m.next_week.mae_bdt_evaluation) + " BDT", "average bill error");
  } catch (_) { $("#stats").remove(); }
}
async function startDemo() {
  const b = $("#demo"); if (b) b.disabled = true;
  try { setHousehold(await api("/api/auth/demo", "POST", {})); location.hash = "#/forecast"; }
  catch (e) { toast(e.message, true); if (b) b.disabled = false; }
}

// ------------------------------------------------------------------ auth pages
function authPanel(extra = "") {
  return `<aside><div class="panel"><span class="tag">A calmer way to plan</span><h2>A little clarity for the place you call home.</h2>
    <img src="/img/living-room.jpg" alt="A bright living room"><p>Bring your bills and everyday appliance habits together. Discover what drives your costs — and what you can change.</p>
    <div class="ok">${ic("shield")} No utility login. No payment permissions.</div></div>${extra}</aside>`;
}
const pwField = (id, ph, ac) => `<div class="in"><input id="${id}" type="password" placeholder="${ph}" autocomplete="${ac}"><button type="button" class="eye" data-eye="${id}" aria-label="Show password">${ic("eye")}</button></div>`;
function bindEyes() {
  $$("[data-eye]").forEach(b => b.onclick = () => { const i = $("#" + b.dataset.eye), show = i.type === "password"; i.type = show ? "text" : "password"; b.innerHTML = ic(show ? "eyeoff" : "eye"); });
}

function loginPage() {
  shell(`<div class="auth">${authPanel()}<section><div class="eyebrow">Welcome back</div><h1>Your home. Your next chapter.</h1>
    <p class="lead">Log in to revisit your household’s forecasts and discover simple ways to save.</p>
    <form id="f" novalidate><div id="err"></div>
      <label class="label" for="email">Email address</label><div class="in"><input id="email" type="email" placeholder="you@example.com" autocomplete="email"></div>
      <label class="label" for="pw">Password</label>${pwField("pw", "Enter your password", "current-password")}
      <div class="row-between"><label class="chk"><input type="checkbox" id="remember"> Keep me signed in</label><button type="button" class="link" id="forgot">Forgot password?</button></div>
      <button class="btn primary lg block" id="go">Log in</button></form>
    <div class="alt-line">New to Powerwise? <a href="#/signup" style="font-weight:600">Create your account →</a></div>
    <div class="divider"></div><div class="secure">${ic("lock")}<span>Your account keeps your household details in one place. We never ask for your utility password.</span></div></section></div>`, publicHeader());
  bindEyes();
  $("#forgot").onclick = () => toast("Password reset by email isn’t available in this version.");
  $("#f").onsubmit = async e => {
    e.preventDefault(); $("#err").innerHTML = ""; $("#go").disabled = true;
    try { setHousehold(await api("/api/auth/login", "POST", { email: $("#email").value, password: $("#pw").value, remember: $("#remember").checked })); location.hash = "#/forecast"; }
    catch (err) { $("#err").innerHTML = `<div class="err">${esc(err.message)}</div>`; $("#go").disabled = false; }
  };
}

function signupPage() {
  let meter = "prepaid";
  shell(`<div class="auth">${authPanel(`<div class="note">${ic("info")}<span>What happens next? Add previous bills, tell us about your appliances, then explore your forecast.</span></div>`)}
    <section><div class="eyebrow">Let’s start with your home</div><h1>Create your account</h1>
    <p class="lead">A few details now. A clearer picture of your electricity costs next.</p>
    <form id="f" novalidate><div id="err"></div>
      <label class="label" for="name" style="margin-top:0">Full name</label><div class="in"><input id="name" placeholder="Your name" autocomplete="name"></div>
      <label class="label" for="email">Email address</label><div class="in"><input id="email" type="email" placeholder="you@example.com" autocomplete="email"></div>
      <label class="label" for="pw">Create password</label>${pwField("pw", "At least 8 characters", "new-password")}
      <div class="help">Use a mix of letters, numbers and symbols.</div>
      <label class="label">How is your household metered?</label>
      <div class="radios" id="radios">
        <label class="radio on" data-v="prepaid"><input type="radio" name="m" checked>${ic("card")}<span class="dot"></span><b>Prepaid meter card</b><span>I top up with a card</span></label>
        <label class="radio" data-v="postpaid"><input type="radio" name="m">${ic("gauge")}<span class="dot"></span><b>Regular meter number</b><span>I don’t have a prepaid card</span></label></div>
      <label class="label" id="mlabel" for="mnum">Prepaid meter card number</label><div class="in"><input id="mnum" placeholder="Enter the number on your card" inputmode="numeric"></div>
      <div class="help" id="mhelp">Use your card’s identifier, not a recharge PIN or payment code. (Optional)</div>
      <button class="btn primary lg block" id="go" style="margin-top:30px">Create account</button></form>
    <div class="alt-line">Already have an account? <a href="#/login" style="font-weight:600">Log in →</a></div></section></div>`, publicHeader());
  bindEyes();
  $$(".radio").forEach(r => r.onclick = () => {
    meter = r.dataset.v; $$(".radio").forEach(x => x.classList.toggle("on", x === r));
    const pre = meter === "prepaid";
    $("#mlabel").textContent = pre ? "Prepaid meter card number" : "Regular meter number";
    $("#mnum").placeholder = pre ? "Enter the number on your card" : "Enter your meter number";
    $("#mhelp").textContent = pre ? "Use your card’s identifier, not a recharge PIN or payment code. (Optional)" : "Printed on your meter or your bill. (Optional)";
  });
  $("#f").onsubmit = async e => {
    e.preventDefault(); $("#err").innerHTML = ""; $("#go").disabled = true;
    try {
      setHousehold(await api("/api/auth/register", "POST", { name: $("#name").value, email: $("#email").value, password: $("#pw").value, meter_type: meter, meter_number: $("#mnum").value }));
      location.hash = "#/setup/bills";
    } catch (err) { $("#err").innerHTML = `<div class="err">${esc(err.message)}</div>`; $("#go").disabled = false; }
  };
}

// ------------------------------------------------------------------ setup: shared
function stepper(cur) {
  const names = ["Your account", "Previous bills", "Appliance usage", "Your forecast"];
  return `<div class="stepper">${names.map((n, i) => { const k = i + 1, cls = k < cur ? "done" : k === cur ? "cur" : "";
    return `<div class="s ${cls}"><span class="n">${k < cur ? ic("check") : k}</span>${n}</div>`; }).join("")}</div>`;
}
const pen = '<svg class="i pen" viewBox="0 0 24 24"><path d="' + P.pencil + '"/></svg>';

// ------------------------------------------------------------------ setup step 2: bills
function billsPage() {
  const h = S.h;
  S.billsDraft ||= h.bills.length ? h.bills.map(b => ({ month: b.month, amount: b.amount_bdt ?? "", kwh: b.kwh ?? "" })) : blankMonths();
  S.rateDraft ??= h.settings.rate_per_kwh;
  const d = S.billsDraft;

  shell(`<main class="page"><div class="wrap">${stepper(2)}
    <div class="eyebrow">Household setup · Step 2 of 4</div><h1>Let’s give your forecast some history.</h1>
    <p class="lead">Add your previous monthly electricity bills. A few months help us understand what’s normal for your home.</p>
    <div class="grid"><section class="card"><div class="card-head"><h2>Your bill history</h2><span class="pill" id="count"></span></div>
      <div class="brow head"><span class="th">Billing month</span><span class="th">Billed amount (BDT)</span><span class="th">Energy (kWh) · optional</span><span></span></div>
      <div id="rows"></div>
      <div class="actions"><button class="btn sm" id="add">+ Add a month</button><button class="btn sm" id="upload">Upload a bill</button>
        <input type="file" id="file" accept=".csv,.txt" hidden></div>
      <p class="help">Enter the billed amount, the kWh, or both — we fill in the rest. Upload accepts a CSV with columns <i>month, amount, kWh</i> (e.g. 2026-04, 2400, 240).</p>
      <div id="err"></div>
      <div class="actions" style="justify-content:flex-end;margin-top:34px"><button class="btn primary lg" id="next">Continue to appliances ${ic("arrow")}</button></div>
    </section>
    <aside class="side"><div class="card pad-s"><h3>Your example tariff</h3><label class="label" for="rate" style="margin-top:0;font-size:16px">Energy rate per kWh</label>
        <div class="field"><input id="rate" type="number" step="0.01" min="0.5" value="${esc(S.rateDraft)}" style="padding-right:70px"><span style="position:absolute;right:16px;top:17px;color:var(--muted)">BDT</span></div>
        <p class="help">Illustrative flat rate, not a location-based tariff. You can replace it with your utility’s rate. It is used for the appliance cost estimates; forecasts use the Bangladesh LT-A slab tariff.</p></div>
      <div class="mintcard"><h4>Your six-month baseline</h4><div class="big" id="base"></div><p class="help" id="basesub" style="margin-top:34px"></p></div></aside></div></div></main>`, appHeader("setup"));

  function rowsHtml() {
    return d.map((r, i) => `<div class="brow" data-i="${i}">
      <div class="field"><input type="month" data-f="month" value="${esc(r.month)}" placeholder="YYYY-MM" aria-label="Billing month"></div>
      <div class="field"><input type="number" min="0" step="any" data-f="amount" value="${esc(r.amount)}" placeholder="Amount" aria-label="Billed amount">${pen}</div>
      <div class="field"><input type="number" min="0" step="any" data-f="kwh" value="${esc(r.kwh)}" placeholder="kWh" aria-label="Energy kWh">${pen}</div>
      <button class="icon-btn" data-del="${i}" aria-label="Remove month">${ic("trash")}</button></div>`).join("");
  }
  function summary() {
    const rate = num($("#rate").value) || h.settings.rate_per_kwh;
    const valid = d.filter(r => /^\d{4}-\d{2}$/.test(r.month) && (num(r.kwh) || num(r.amount)));
    $("#count").textContent = `${valid.length} month${valid.length === 1 ? "" : "s"} added`;
    if (!valid.length) { $("#base").innerHTML = "—"; $("#basesub").textContent = "Add at least 3 months to build your baseline."; return; }
    const kwhOf = r => num(r.kwh) || num(r.amount) / rate, billOf = r => num(r.amount) || num(r.kwh) * rate;
    const sorted = [...valid].sort((a, b) => a.month.localeCompare(b.month)), last = sorted[sorted.length - 1];
    const avgKwh = sorted.reduce((s, r) => s + kwhOf(r), 0) / sorted.length, avgBill = sorted.reduce((s, r) => s + billOf(r), 0) / sorted.length;
    $("#base").innerHTML = `${bdt(avgBill)} BDT <small>/ month</small>`;
    $("#basesub").textContent = `${f2(avgKwh)} kWh average · ${monthName(sorted[0].month).replace(" ", " ")} – ${monthName(last.month)}. Latest bill: ${bdt(billOf(last))} BDT for ${Math.round(kwhOf(last))} kWh. Blank amounts are estimated at your flat rate.`;
  }
  function draw() { $("#rows").innerHTML = rowsHtml(); summary(); }
  draw();

  $("#rows").addEventListener("input", e => { const row = e.target.closest(".brow"); if (!row || !e.target.dataset.f) return; d[row.dataset.i][e.target.dataset.f] = e.target.value; summary(); });
  $("#rows").addEventListener("click", e => { const b = e.target.closest("[data-del]"); if (b) { d.splice(+b.dataset.del, 1); draw(); } });
  $("#rate").oninput = () => { S.rateDraft = $("#rate").value; summary(); };
  $("#add").onclick = () => {
    const last = d.map(r => r.month).filter(Boolean).sort().pop();
    const now = new Date(), fallback = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
    if (d.length >= 24) return toast("You can add up to 24 months.", true);
    d.push({ month: last ? nextMonth(last) : fallback, amount: "", kwh: "" }); draw();
  };
  $("#upload").onclick = () => $("#file").click();
  $("#file").onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    const rows = parseCsv(await f.text());
    if (!rows.length) return toast("Couldn’t read any months. Use a CSV with: month, amount, kWh.", true);
    const by = Object.fromEntries(d.map(r => [r.month, r])); rows.forEach(r => (by[r.month] = r));
    S.billsDraft = Object.values(by).sort((a, b) => a.month.localeCompare(b.month)); d.length = 0; d.push(...S.billsDraft); draw();
    toast(`Added ${rows.length} month${rows.length === 1 ? "" : "s"} from ${f.name}.`); e.target.value = "";
  };
  $("#next").onclick = async () => {
    $("#err").innerHTML = ""; const btn = $("#next");
    const rows = d.filter(r => r.month || r.amount !== "" || r.kwh !== "").map(r => ({ month: r.month, amount_bdt: num(r.amount), kwh: num(r.kwh) }));
    if (rows.length < 3) { $("#err").innerHTML = `<div class="err">Please add at least 3 months of bills.</div>`; return; }
    btn.disabled = true;
    try {
      await api("/api/household/settings", "PUT", { rate_per_kwh: num($("#rate").value) ?? 10.63 });
      setHousehold(await api("/api/household/bills", "PUT", { bills: rows }));
      location.hash = "#/setup/appliances";
    } catch (err) { $("#err").innerHTML = `<div class="err">${esc(err.message)}</div>`; btn.disabled = false; }
  };
}
function blankMonths() {            // new account: six empty rows ending last calendar month
  const n = new Date(); let y = n.getFullYear(), m = n.getMonth();        // getMonth() is 0-based = previous month in 1-based terms
  if (m === 0) { y--; m = 12; }
  const out = []; for (let i = 0; i < 6; i++) { out.unshift({ month: `${y}-${String(m).padStart(2, "0")}`, amount: "", kwh: "" }); m--; if (m === 0) { m = 12; y--; } }
  return out;
}
function parseCsv(text) {
  const out = [];
  for (const line of text.split(/\r?\n/)) {
    const c = line.split(/[,;\t]/).map(s => s.trim().replace(/^"|"$/g, "")); if (c.length < 2) continue;
    let m = c[0], mm;
    if ((mm = m.match(/^(\d{4})[-/](\d{1,2})$/))) m = `${mm[1]}-${mm[2].padStart(2, "0")}`;
    else if ((mm = m.match(/^([A-Za-z]{3})[a-z]*\.?\s+(\d{4})$/)) && MONTHS.findIndex(x => x.toLowerCase() === mm[1].toLowerCase()) >= 0)
      m = `${mm[2]}-${String(MONTHS.findIndex(x => x.toLowerCase() === mm[1].toLowerCase()) + 1).padStart(2, "0")}`;
    else continue;
    if (+m.slice(5) < 1 || +m.slice(5) > 12) continue;
    const amount = num(c[1]), kwh = num(c[2]);
    if (amount || kwh) out.push({ month: m, amount: amount ?? "", kwh: kwh ?? "" });
  }
  return out;
}

// ------------------------------------------------------------------ setup step 3: appliances
const POWER = { "TV": [32, 50, 75, 100, 150, 200], "AC": [800, 1000, 1200, 1500, 2000, 2500], "Energy-saving light": [5, 7, 9, 10, 12, 15, 18, 20],
  "Tube light": [18, 20, 36, 40], "Fan": [30, 50, 60, 75, 100], "Microwave": [700, 800, 1000, 1200, 1500], "Fridge": [100, 150, 200, 250, 300] };
const HOURS = [0.25, 0.5, 1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 24];
const ORDER = ["TV", "AC", "Energy-saving light", "Tube light", "Fan", "Microwave", "Fridge"];
const DUTY = [[0.25, "25% of the day"], [0.3, "30% of the day"], [0.3333, "33⅓% of the day"], [0.4, "40% of the day"], [0.5, "50% of the day"]];
const DEFAULT_APP = { "TV": [1, 100, 4], "AC": [1, 1000, 6], "Energy-saving light": [3, 10, 6], "Tube light": [1, 20, 6], "Fan": [1, 60, 10], "Microwave": [1, 1200, 0.25], "Fridge": [1, 150, 24] };

function appliancesPage() {
  const h = S.h;
  S.appsDraft ||= h.appliances.length ? h.appliances.map(a => ({ ...a }))
    : ORDER.map(n => ({ name: n, units: DEFAULT_APP[n][0], watt: DEFAULT_APP[n][1], hours: DEFAULT_APP[n][2] }));
  S.duty = h.settings.fridge_duty ?? 0.3333;
  const draft = () => S.appsDraft;
  const kwhDay = a => a.units * a.watt / 1000 * a.hours * (a.name === "Fridge" ? S.duty : 1);
  const opts = (list, cur, fmt) => { const vals = [...new Set([...list, cur])].sort((a, b) => a - b);
    return vals.map(v => `<option value="${v}" ${+v === +cur ? "selected" : ""}>${fmt(v)}</option>`).join("") + `<option value="__other">Other…</option>`; };

  function draw() {
    const apps = draft(), rate = h.settings.rate_per_kwh;
    const daily = apps.reduce((s, a) => s + kwhDay(a), 0), month = daily * 30;
    const units = apps.reduce((s, a) => s + a.units, 0), cats = apps.filter(a => a.units > 0).length;
    const fridge = apps.find(a => a.name === "Fridge");
    const missing = ORDER.filter(n => !apps.some(a => a.name === n));
    shell(`<main class="page"><div class="wrap">${stepper(3)}
      <div class="eyebrow">Household setup · Step 3 of 4</div><h1>What does a typical day at home look like?</h1>
      <p class="lead">Add the appliances you use, how many you have and how long they’re usually on. Start with your best estimate.</p>
      <div class="metaline"><span>${esc(S.user.name)}’s household · BDT · Flat energy tariff: ${rate} BDT per unit · 30-day month</span><span>No taxes or fixed charges included</span></div>
      <div class="grid"><section class="card"><div class="card-head"><h2>Your household appliances</h2><button class="link" id="wattbtn">Where do I find wattage?</button></div>
        <div class="infobox" id="wattinfo" style="display:none;margin-bottom:24px">${ic("info")}<span>Look for a sticker on the back or underside of the appliance, or in its manual — it shows watts (W) or kilowatts (kW; 1 kW = 1000 W). For fridges and ACs the energy label is the best source.</span></div>
        <div class="arow head"><span class="th">Appliance</span><span class="th">Units</span><span class="th">Rated power</span><span class="th">Daily use</span><span class="th">kWh / day</span><span></span></div>
        ${apps.map((a, i) => `<div class="arow" data-i="${i}"><div class="aname">${ic(a.name)}${esc(a.name)}</div>
          <div class="field sel"><select data-f="units" aria-label="${esc(a.name)} units">${opts(Array.from({ length: 11 }, (_, k) => k), a.units, v => v)}</select></div>
          <div class="field sel"><select data-f="watt" aria-label="${esc(a.name)} power">${opts(POWER[a.name], a.watt, v => v + " W")}</select></div>
          <div class="field sel"><select data-f="hours" aria-label="${esc(a.name)} daily use" ${a.name === "Fridge" ? "disabled" : ""}>${opts(HOURS, a.hours, v => v + " h / day")}</select></div>
          <div class="kwhv">${f2(kwhDay(a))}</div><button class="icon-btn" data-del="${i}" aria-label="Remove ${esc(a.name)}">${ic("trash")}</button></div>`).join("")}
        ${missing.length ? `<div class="addrow"><select id="addapp"><option value="">+ Add an appliance</option>${missing.map(n => `<option>${n}</option>`).join("")}</select></div>` : ""}
        ${fridge ? `<div class="duty"><div class="top"><h4>Fridge compressor duty cycle</h4><div class="field sel"><select id="duty">${DUTY.map(([v, l]) => `<option value="${v}" ${Math.abs(v - S.duty) < 0.001 ? "selected" : ""}>${l}</option>`).join("")}</select></div></div>
          <p>Your fridge stays plugged in for 24 hours, but its compressor cycles on and off. At ${fridge.watt} W and ${DUTY.find(d => Math.abs(d[0] - S.duty) < 0.001)?.[1].replace(" of the day", "") ?? Math.round(S.duty * 100) + "%"} duty cycle, it uses ${f2(kwhDay(fridge))} kWh/day — not ${f2(fridge.units * fridge.watt * 24 / 1000)}. Replace this assumption with measured use or the energy label if available.</p></div>` : ""}
        <p class="formula">Daily kWh = units × watts ÷ 1,000 × hours (× duty cycle for fridge). Microwave: 0.25 hours = 15 minutes. Other devices assume the entered average rated load.</p>
        <div id="err"></div>
        <div class="actions" style="justify-content:space-between;margin-top:30px"><a class="btn" href="#/setup/bills">← Back</a><button class="btn primary lg" id="next">See my forecast ${ic("arrow")}</button></div>
      </section>
      <aside class="side"><div class="deep"><h3>Your household, calculated</h3><div class="big">${f2(daily)} <small>kWh/day</small></div>
          <p>Across ${units} unit${units === 1 ? "" : "s"} in ${cats} categor${cats === 1 ? "y" : "ies"}</p><hr>
          <div class="kv"><span>30-day consumption</span><b>${f2(month)} kWh</b></div><div class="kv"><span>Energy cost</span><b>${bdt(month * rate)} BDT</b></div>
          <div class="kv"><span>Previous month’s bill</span><b>${S.h.summary?.previous_bill_bdt != null ? bdt(S.h.summary.previous_bill_bdt) + " BDT" : "—"}</b></div>
          <p class="small">Your ${h.bills.length} monthly bills and this usage profile will inform the forecast.</p></div>
        <div class="infobox">${ic("info")}<span>Start with average habits, not your busiest day. AC draw varies with temperature; rated power and hours are simplified assumptions. Update your inputs as your routine changes.</span></div></aside></div></div></main>`, appHeader("setup"));
    bind();
  }
  function bind() {
    $("#wattbtn").onclick = () => { const b = $("#wattinfo"); b.style.display = b.style.display === "none" ? "flex" : "none"; };
    $$(".arow select").forEach(sel => sel.onchange = () => {
      const a = draft()[+sel.closest(".arow").dataset.i], f = sel.dataset.f; let v = sel.value;
      if (v === "__other") {
        const label = { units: "number of units (0–50)", watt: "rated power in watts", hours: "hours of daily use (0–24)" }[f];
        v = num(prompt(`Enter ${label}:`));
        if (v == null || v < 0 || (f === "hours" && v > 24) || (f === "units" && v > 50)) { if (v != null) toast("That value is out of range.", true); return draw(); }
      }
      a[f] = f === "units" ? Math.round(+v) : +v; draw();
    });
    $$("[data-del]").forEach(b => b.onclick = () => { draft().splice(+b.dataset.del, 1); draw(); });
    const add = $("#addapp"); if (add) add.onchange = () => { if (!add.value) return; const [u, w, hr] = DEFAULT_APP[add.value]; draft().push({ name: add.value, units: u, watt: w, hours: hr }); draft().sort((a, b) => ORDER.indexOf(a.name) - ORDER.indexOf(b.name)); draw(); };
    const duty = $("#duty"); if (duty) duty.onchange = () => { S.duty = +duty.value; draw(); };
    $("#next").onclick = async () => {
      const btn = $("#next"); btn.disabled = true;
      try {
        setHousehold(await api("/api/household/appliances", "PUT", { appliances: draft(), fridge_duty: S.duty }));
        location.hash = "#/forecast";
      } catch (err) { $("#err").innerHTML = `<div class="err">${esc(err.message)}</div>`; btn.disabled = false; }
    };
  }
  draw();
}

// ------------------------------------------------------------------ forecast
async function forecastPage() {
  shell(`<main class="page"><div class="wrap"><div class="skeleton">Calculating your forecast…</div></div></main>`, appHeader("forecast"));
  let f;
  try { f = await api("/api/me/forecast"); }
  catch (e) {
    $(".wrap", $("main")).innerHTML = `<div class="card empty"><h2>Let’s finish your household setup</h2><p>${esc(e.message)}</p><a class="btn primary lg" href="#/setup/bills">Go to household setup</a></div>`; return;
  }
  const nm = f.next_month, nw = f.next_week, c = f.comparison, demo = S.user.is_demo;
  const sign = n => (n > 0 ? "+" : n < 0 ? "−" : "") + Math.abs(n).toFixed(1);
  const pillCls = { high: "red", slightly_high: "amber", normal: "ok", slightly_low: "ok", low: "ok" }[c.level];
  const max = Math.max(...f.chart.map(x => x.high || x.bill_bdt)) * 1.12, H = 230;
  const pos = v => (v / max) * H;
  const bars = f.chart.map(x => {
    if (x.kind === "actual") return `<div class="ccol"><div class="plot"><span class="vlab" style="bottom:${pos(x.bill_bdt) + 6}px">${bdt(x.bill_bdt)} BDT</span><div class="bar" style="height:${pos(x.bill_bdt)}px"></div></div><div class="lab">${x.label}</div></div>`;
    return `<div class="ccol"><div class="plot"><span class="vlab" style="bottom:${pos(x.high) + 8}px">${bdt(x.bill_bdt)} BDT</span>
      <div class="bar est" style="height:${pos(x.bill_bdt)}px"></div><div class="whisk" style="bottom:${pos(x.low)}px;height:${pos(x.high) - pos(x.low)}px"></div></div><div class="lab">${x.label}</div></div>`;
  }).join("");
  const tip = demo ? "Sample data · " : "";

  $("main .wrap").innerHTML = `<div class="head-row"><div><div class="eyebrow">Your household outlook${demo ? " · Sample data" : ""}</div><h1>A little more clarity for the month ahead.</h1>
      <p class="lead">${esc(S.user.name.split(" ")[0])}’s home · Planning from ${niceDate(f.planning_from)} · Based on ${f.basis.months} monthly bills and ${f.basis.categories} appliance categories.</p></div>
      <a class="btn" href="#/setup/bills">Edit household inputs</a></div>
    <div class="kpis">
      <div class="kpi deep"><div class="t">Next month · 30-day outlook ${ic("cal")}</div><div class="v">${bdt(nm.predicted_bill_bdt)} BDT</div>
        <div class="r">Estimated range: ${bdt(nm.likely_range_bdt[0])}–${bdt(nm.likely_range_bdt[1])} BDT</div><div class="g">${f2(nm.predicted_kwh)} kWh projected · ${sign(nm.vs_last_pct)}% vs ${nm.vs_last_label}</div></div>
      <div class="kpi"><div class="t">Next week · 7-day outlook ${ic("cal")}</div><div class="v">${bdt(nw.predicted_bill_bdt)} BDT</div>
        <div class="r">Estimated range: ${bdt(nw.likely_range_bdt[0])}–${bdt(nw.likely_range_bdt[1])} BDT</div><div class="g">${f2(nw.predicted_kwh)} kWh projected</div></div>
      <div class="kpi compare"><span class="pill ${pillCls}">${esc(c.label)}</span><div class="pct">${sign(c.pct)}% <small>vs your average</small></div>
        <p>${bdt(c.predicted_bill_bdt)} BDT is ${bdt(Math.abs(c.diff_bdt))} BDT ${c.diff_bdt >= 0 ? "above" : "below"} your ${f.basis.months}-month average of ${bdt(c.avg_bill_bdt)} BDT.</p>
        <p style="font-size:14px">High / low is relative to your own history, not a neighbourhood benchmark.</p></div></div>
    <div class="grid2"><section class="card"><div class="card-head" style="margin-bottom:20px"><h2>Your bills, with a look ahead</h2><span class="pill">${monthName(f.history[0].month).split(" ")[0]}–${monthName(f.target_month).split(" ")[0]} ${f.target_month.slice(0, 4)}</span></div>
        <div class="legend"><span><i style="background:var(--primary)"></i>Actual bills</span><span><i style="border:2px dashed var(--primary)"></i>Estimate + range</span></div>
        <div class="chart" style="grid-template-columns:repeat(${f.chart.length},1fr)">${bars}</div>
        <p class="foot">BDT per month · ${monthName(f.target_month).split(" ")[0]} estimate range ${bdt(nm.likely_range_bdt[0])}–${bdt(nm.likely_range_bdt[1])} BDT. Bills where you entered only kWh are priced with the Bangladesh LT-A tariff (demand charge and 5% VAT included).</p></section>
      <aside class="card"><div class="card-head" style="margin-bottom:20px"><h2>Billing history</h2><a href="#/setup/bills" style="font-weight:600">Edit →</a></div>
        <table class="t"><thead><tr><th>MONTH</th><th>ACTUAL kWh</th><th>BILL (BDT)</th></tr></thead><tbody>
        ${f.history.map(x => `<tr><td>${monthName(x.month)}</td><td>${Math.round(x.kwh)}</td><td class="b">${bdt(x.bill_bdt)}</td></tr>`).join("")}</tbody></table>
        <p class="foot">${f.basis.months}-month average: ${f2(f.avg_kwh)} kWh · ${bdt(f.avg_bill_bdt)} BDT</p></aside></div>
    ${f.season_note ? `<div class="infobox" style="margin-top:30px">${ic("info")}<span>${esc(f.season_note)}</span></div>` : ""}
    <div class="infobox" style="margin-top:20px">${ic("info")}<span>${esc(f.tip)} <a href="#/insights" style="font-weight:600">See appliance insights →</a></span></div>`;
}

// ------------------------------------------------------------------ insights
async function insightsPage() {
  shell(`<main class="page"><div class="wrap"><div class="skeleton">Loading your insights…</div></div></main>`, appHeader("insights"));
  let d;
  try { d = await api("/api/me/insights"); } catch (e) { $("main .wrap").innerHTML = `<div class="card empty"><h2>No insights yet</h2><p>${esc(e.message)}</p></div>`; return; }
  if (!d.rows.length) { $("main .wrap").innerHTML = `<div class="card empty"><h2>No appliances yet</h2><p>Add your appliances to see where your electricity goes.</p><a class="btn primary lg" href="#/setup/appliances">Add appliances</a></div>`; return; }
  const demo = S.user.is_demo, rows = [...d.rows].sort((a, b) => b.monthly_kwh - a.monthly_kwh), max = (rows[0].monthly_kwh || 1) * 1.1;
  $("main .wrap").innerHTML = `<div class="head-row"><div><div class="eyebrow">Monthly appliance insights${demo ? " · Sample data" : ""}</div><h1>Find the habits that make a difference.</h1>
      <p class="lead">A 30-day view of your household’s estimated consumption, plus practical ways to use a little less.</p></div><a class="btn" href="#/setup/appliances">Edit appliance usage</a></div>
    <div class="grid3"><section class="card"><div class="card-head"><h2>Where your electricity goes</h2><span class="pill">Monthly kWh</span></div>
        ${rows.map((r, i) => `<div class="hbar"><span>${esc(r.name)}</span><div class="track"><i class="${i === 0 ? "top" : ""}" style="width:${r.monthly_kwh / max * 100}%"></i></div><b>${r.monthly_kwh.toFixed(1)} kWh</b></div>`).join("")}
        <p class="foot">Same scale for all appliances · Calculated from your ${demo ? "sample " : ""}usage inputs</p></section>
      <aside class="side"><div class="deep"><h3>Your projected monthly total</h3><div class="big">${f2(d.totals.month_kwh)} <small>kWh</small></div>
          <div style="font-size:34px;color:#d7efb5;margin:16px 0 28px">Cost: ${bdt(d.totals.month_cost_bdt)} BDT</div>
          <div style="font-size:15px">${d.totals.units} units · ${d.totals.categories} categories · ${f2(d.totals.daily_kwh)} kWh per day</div></div>
        <div class="infobox">${ic("info")}<span>${esc(d.tips[0] || "")}</span></div></aside></div>
    <section class="card"><div class="card-head"><h2>Every appliance, accounted for</h2><span class="muted">30 days · ${d.rate_per_kwh} BDT/kWh</span></div>
      <div style="overflow-x:auto"><table class="ins"><thead><tr><th>Appliance</th><th>Units</th><th>Daily use</th><th>Monthly kWh</th><th>Cost (BDT)</th><th>Share</th></tr></thead><tbody>
      ${d.rows.map(r => `<tr><td class="n">${ic(r.name)}${esc(r.name)}</td><td>${r.units}</td><td>${r.hours} h / day</td><td>${r.monthly_kwh.toFixed(2)}</td><td class="b">${r.cost_bdt.toFixed(2)}</td><td>${r.share_pct}%</td></tr>`).join("")}
      </tbody></table></div></section>
    ${d.tips.length > 1 || d.note ? `<section class="card" style="margin-top:30px"><div class="card-head" style="margin-bottom:20px"><h2>Practical ways to use a little less</h2></div>
      <ul class="tips">${d.tips.slice(1).map(t => `<li>${ic("leaf")}<span>${esc(t)}</span></li>`).join("")}${d.note ? `<li>${ic("info")}<span>${esc(d.note)}</span></li>` : ""}</ul></section>` : ""}`;
}

// ------------------------------------------------------------------ router
const ROUTES = {
  "": { fn: landing }, "login": { fn: loginPage, guest: true }, "signup": { fn: signupPage, guest: true },
  "setup/bills": { fn: billsPage, auth: true }, "setup/appliances": { fn: appliancesPage, auth: true },
  "forecast": { fn: forecastPage, auth: true }, "insights": { fn: insightsPage, auth: true },
};
async function route() {
  if (!S.loaded) await loadSession();
  const key = location.hash.replace(/^#\/?/, "").split("?")[0];
  const r = ROUTES[key];
  if (!r) { location.hash = "#/"; return; }
  if (r.auth && !S.user) { location.hash = "#/login"; return; }
  if (r.guest && S.user) { location.hash = "#/forecast"; return; }
  document.title = "Powerwise · " + ({ "": "Electricity forecasting", login: "Log in", signup: "Create account", forecast: "Forecast", insights: "Appliance insights" }[key] || "Household setup");
  try { await r.fn(); } catch (e) { console.error(e); toast(e.message || "Something went wrong.", true); }
}
window.addEventListener("hashchange", route);
route();
