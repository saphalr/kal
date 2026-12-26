const $ = (id) => document.getElementById(id);
const wait = (ms) => new Promise((done) => setTimeout(done, ms));

/** Build an element. Strings become text nodes, never HTML: transcripts are untrusted. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k in node ? (node[k] = v) : node.setAttribute(k, v);
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

/* ---------- two languages: every piece of text carries both, so switching works in the middle of anything ---------- */
const memory = { // blocked storage only means nothing is remembered
  get(key) { try { return localStorage[key]; } catch { return undefined; } },
  set(key, value) { try { localStorage[key] = value; } catch { /* nothing to do */ } },
};
let lang = memory.get("lang") === "hi" ? "hi" : "en";
function put(node, hi, en) {
  node.dataset.hi = hi;
  node.dataset.en = en || hi;
  node.textContent = node.dataset[lang];
  return node;
}
const t = (hi, en) => put(el("span"), hi, en);
const icon = (css, hi, en, onclick) => el("button", { className: `icon ${css}`, type: "button", onclick }, el("span", { className: "sr" }, t(hi, en)));
const pick = (hi, en) => (lang === "hi" ? hi : en || hi);
const announce = (hi, en) => ($("status").textContent = pick(hi, en));
const HINTS = [["type-text", "या लिखिए: केक, कल शाम", "Or type: cake, tomorrow evening"], ["plea-text", "या लिखिए", "Or type your excuse"], ["reply-text", "या लिखिए", "Or type it"],
  ["talk-text", "1200 लगेंगे, कल 11 बजे", "1200, tomorrow at 11"], ["remind-text", "या लिखिए: पानी, हर घंटे", "Or type: water, every hour"]];
const upper = (s) => s && s[0].toUpperCase() + s.slice(1);
function speakLanguage(to) {
  lang = to;
  memory.set("lang", to);
  document.documentElement.lang = to;
  for (const node of document.querySelectorAll("[data-hi]")) node.textContent = node.dataset[to];
  for (const [id, hi, en] of HINTS) $(id).placeholder = pick(hi, en);
  document.title = pick("कल: जो टल रहा है, उसके लिए", "Kal, for the thing you keep putting off");
}

/* ---------- screens and messages ---------- */
const SCREENS = ["home", "court", "card", "calls", "done", "shop", "remind", "me"];
function show(name) {
  for (const s of SCREENS) $(s).hidden = s !== name;
  document.body.dataset.screen = name;
  $("notice").hidden = true;
  scrollTo(0, 0);
  sit();
  $(name).querySelector("h1,h2").focus({ preventScroll: true });
}
const ERRORS = {
  budget: ["आज के पैसे ख़त्म, इसलिए लाइव बंद है। पुराना किस्सा अब भी चलेगा।", "I’ve used up today’s money, so no live calls. The one I did earlier still plays."],
  limit: ["एक घंटे में इतना ही। थोड़ी देर बाद आइए।", "That’s all I can do in an hour. Come back in a bit."],
  silence: ["कुछ सुनाई नहीं दिया। एक बार और?", "Didn’t catch a word of that. Again?"],
  empty: ["कुछ तो बताइए।", "You’ll have to give me something."],
  "too big": ["बहुत लंबा हो गया। छोटा करके बोलिए।", "Too long. Give me the short version."],
  mic: ["माइक नहीं मिला। लिख दीजिए।", "I can’t get to your microphone. Type it instead."],
  busy: ["सारी लाइनें व्यस्त हैं। एक मिनट में फिर आइए।", "All lines are busy. Try me in a minute."],
  "not your turn": ["एक पल, अभी मैं बोल रहा हूँ।", "Hang on, I’m still talking."],
  far: ["एक हफ़्ते से आगे का मुझे याद नहीं रहता।", "I can’t remember anything past a week."],
  "phone off": ["अभी मैं असली फ़ोन नहीं कर सकता।", "I can’t make real calls right now."],
  "phone list": ["यह नंबर मेरी लिस्ट में नहीं है। देश का कोड भी लिखिए, जैसे +91।", "That number isn’t on my list. Try it with the country code, like +91."],
  "phone limit": ["आज के फ़ोन पूरे हो गए। कल फिर।", "That’s all my calls for today."],
  "phone failed": ["फ़ोन नहीं लगा।", "The call didn’t go through."],
  "bad number": ["यह फ़ोन नंबर नहीं लगता। देश का कोड भी लिखिए, जैसे +91।", "That doesn’t look like a phone number. Try it with the country code, like +91."],
  "not found": ["यह याद अब मेरे पास नहीं है। फिर से बता दीजिए।", "I’ve lost that one. Tell me again."],
  other: ["कुछ गड़बड़ हो गई। एक बार और कोशिश कीजिए।", "Something broke on my end. Try that again."],
};
function notice(kind) {
  put($("notice"), ...(ERRORS[kind] || ERRORS.other));
  $("notice").hidden = false;
  $("notice").scrollIntoView({ block: "nearest" });
}
async function api(path, options) {
  const res = await fetch(path, options);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "other");
  return body;
}
const post = (path, data) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
/** Audio or typed text, as the form every "heard" route takes. */
function words({ audio, text }, extra = {}) {
  const body = new FormData();
  if (audio) body.append("audio", audio, "note");
  else body.append("text", text);
  for (const [k, v] of Object.entries(extra)) body.append(k, v);
  return { method: "POST", body };
}

/* ---------- sound: one player, unlocked by the visitor's first tap ---------- */
const player = new Audio();
let playing = 0;
const audioUrl = (line) => (run?.recorded ? `/static/recorded/${line}.mp3` : `/api/audio/${line}`);
const toMe = (line) => audioUrl(lang === "hi" ? line.line : line.line_en); // Kal talking to the customer, not to a shop
let endClip = () => {}, speaking = false; // player.paused stays false after a clip fails to load
function playUrl(url, isKal) {
  endClip(); // a clip that is replaced gets no "pause" event, so end it here
  return new Promise((finished) => {
    const hush = isKal ? kalSays(url) : () => {};
    let over = false;
    speaking = true;
    const done = (endClip = () => { if (!over) { over = true; speaking = false; hush(); finished(); } });
    player.onended = player.onerror = player.onpause = () => done();
    player.src = url;
    player.play().catch(done);
  });
}
// iPhones let a player speak later only if a tap has already started it once.
document.addEventListener("click", () => { player.src = "/static/silence.mp3"; player.play().catch(() => {}); }, { once: true, capture: true });
function stopSound() { playing++; player.pause(); }
let bell = null;
function ringBell(rings) { // an Indian ringback: 0.4 on, 0.2 off, 0.4 on, 2 off
  const ctx = new AudioContext(), volume = ctx.createGain();
  volume.gain.value = 0;
  volume.connect(ctx.destination);
  for (const hz of [400, 450]) { const o = ctx.createOscillator(); o.frequency.value = hz; o.connect(volume); o.start(); }
  for (let n = 0; n < rings; n++) for (const [at, v] of [[0, 0.12], [0.4, 0], [0.6, 0.12], [1, 0]]) volume.gain.setValueAtTime(v, ctx.currentTime + n * 3 + at);
  bell = () => { bell = null; ctx.close(); };
}

/* ---------- Kal, the telephone: there is one of him, and he sits wherever the screen has a seat ---------- */
const kal = $("kal");
let resting = ""; // what he goes back to after talking
const mood = (name = resting) => (kal.dataset.mood = name);
function rest(name) { resting = name; mood(); }
function sit() {
  if (!$("visit").hidden) return;
  const seats = [...$(document.body.dataset.screen).querySelectorAll(".seat")].filter((s) => !s.parentElement.closest("[hidden]"));
  const close = seats.find((s) => s.closest(".mic, .incoming"));
  ((!matchMedia("(min-width:860px)").matches && close) || seats[0]).append(kal);
}
/** How loud the clip is, 50 times a second, 0 to 1. Read from a copy, so the sound itself never depends on the drawing. */
async function loudness(url) {
  const data = await (await fetch(url)).arrayBuffer();
  const sound = (await new OfflineAudioContext(1, 1, 24000).decodeAudioData(data)).getChannelData(0);
  const steps = Array.from({ length: Math.ceil(sound.length / 480) }, (_, i) => Math.sqrt(sound.subarray(i * 480, i * 480 + 480).reduce((sum, x) => sum + x * x, 0) / 480));
  const loud = steps.toSorted((a, b) => a - b)[Math.floor(steps.length * 0.92)] || 1;
  return steps.map((x) => Math.min(1, x / loud));
}
/** Move his mouth with the clip in `player`. Returns the function that ends it. */
function kalSays(url) {
  let steps = null, open = 0, frame;
  loudness(url).then((s) => (steps = s), () => (steps = [])); // no loudness: just flap
  const box = kal.getBoundingClientRect();
  if ($("visit").hidden && (box.bottom < 90 || box.top > innerHeight - 60)) visit(true); // his seat is off screen
  mood("talk");
  const draw = () => {
    const now = player.currentTime;
    const target = !steps || !now || player.paused ? 0 : steps.length ? steps[Math.floor(now * 50)] || 0 : Math.abs(Math.sin(now * 14));
    open += (target - open) * 0.45;
    kal.style.setProperty("--open", open.toFixed(3));
    frame = requestAnimationFrame(draw);
  };
  draw();
  return () => {
    cancelAnimationFrame(frame);
    kal.style.setProperty("--open", 0);
    mood();
    if ($("visit").classList.contains("quiet")) leave();
  };
}
function visit(quiet) {
  $("visit").classList.toggle("quiet", quiet);
  $("visit-says").hidden = quiet;
  $("visit-seat").append(kal);
  $("visit").hidden = false;
}
function leave() {
  $("visit").hidden = true;
  sit();
}

/* ---------- microphone ---------- */
let recorder = null;
function setupMic(button, onAudio) {
  const label = button.querySelector("[data-mic-label]");
  const idle = [label.dataset.hi, label.dataset.en];
  const reset = () => { put(label, ...idle); button.classList.remove("on"); button.disabled = false; if (kal.dataset.mood !== "talk") mood(); };
  button.onclick = async () => {
    if (recorder) return recorder.stop();
    stopSound();
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch { return notice("mic"); }
    const type = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"].find((x) => MediaRecorder.isTypeSupported(x));
    recorder = new MediaRecorder(stream, type ? { mimeType: type, audioBitsPerSecond: 48000 } : {});
    const parts = [];
    recorder.ondataavailable = (e) => parts.push(e.data);
    let left = 25;
    const tick = () => put(label, `हो जाए तो दबाइए, ${left}`, `Tap when done, ${left}`);
    const timer = setInterval(() => (--left <= 0 ? recorder.stop() : tick()), 1000);
    recorder.onstop = async () => {
      clearInterval(timer);
      stream.getTracks().forEach((track) => track.stop());
      const blob = new Blob(parts, { type: (recorder.mimeType || "audio/webm").split(";")[0] });
      recorder = null;
      button.classList.remove("on");
      button.disabled = true;
      mood("think");
      put(label, "एक सेकंड", "One second");
      let locked;
      try { locked = await onAudio(blob); } finally { reset(); }
      if (locked) button.disabled = true;
    };
    button.classList.add("on");
    mood("listen");
    tick();
    recorder.start();
  };
}

/* ---------- understanding the task ---------- */
let current = null; // {job_id, task, said}
async function understand({ audio, text, reply }) {
  mood("think");
  try {
    current = await api("/api/understand", words({ audio, text }, reply ? { job_id: current.job_id } : {}));
  } catch (e) { return notice(e.message); } finally { mood(); }
  if (!reply && /याद\s*(दिल|कर)|yaa?d\s*(dil|kar)|\bremind/i.test(current.said)) {
    return nagAboutIt();
  }
  if (!current.task.job || (reply && !onlyYou())) showCard();
  else showCourt();
}

/** Nobody can be paid to write their assignment or call their mom. Those get nagging instead of phone calls. */
const onlyYou = () => current.task.who === "user";
function nagAboutIt() {
  openReminders();
  return remindMe({ text: current.said });
}

/* ---------- excuse court ---------- */
function showCourt() {
  const { days_postponed: days, job, job_en } = current.task;
  $("plea").hidden = false;
  $("verdict").hidden = true;
  put($("court-title"), "तो बहाना क्या है?", "So what’s your excuse?");
  show("court");
  $("plea-text").value = "";
  put($("skip-court"), ...(onlyYou() ? ["बस याद दिलाना", "Just nag me"] : ["सीधे फ़ोन लगाओ", "Just ring them"]));
  put($("charge"), days ? `${job}, ${days} दिन से टल रहा है।` : `${job}। अब तक क्यों टला?`,
    days ? `${job_en}. ${days} ${days === 1 ? "day" : "days"} late.` : `${job_en}. Why is it still not done?`);
}
async function plead(answer) {
  let v;
  mood("think");
  try { v = await api("/api/court", words(answer, { job_id: current.job_id })); } catch (e) { return notice(e.message); } finally { mood(); }
  const joke = v.kind === "joke";
  $("notice").hidden = true;
  $("plea").hidden = true;
  $("verdict").hidden = false;
  $("dial").hidden = !joke;
  $("plea-said").textContent = v.said;
  put($("court-title"), ...(!joke ? ["कोई बात नहीं", "That’s all right"] : v.genuine < 0.5 ? ["अच्छी कोशिश थी", "Nice try"] : ["चलिए, मान लिया", "Fair enough"]));
  put($("after-court"), ...(onlyYou() ? ["ठीक है, याद दिलाना", joke ? "Fine, nag me" : "Remind me gently"] : joke ? ["ठीक है, फ़ोन लगाओ", "Fine, ring them"] : ["फ़ोन लगाओ", "Ring them for me"]));
  put($("verdict-line"), v.line.hi, v.line.en);
  if (joke) $("genuine").textContent = Math.round(v.genuine * 100);
  sit();
  announce(v.line.hi, v.line.en);
  $("after-court").focus({ preventScroll: true });
  run = null;
  playUrl(toMe(v.line), !joke); // the judge has his own voice
}

function showCard() {
  const task = current.task;
  $("question").hidden = !task.missing_question_hi;
  if (task.missing_question_hi) put($("question-text"), task.missing_question_hi, task.missing_question_en);
  put($("card-title"), ...(task.missing_question_hi ? ["एक बात बताइए", "One question"] : ["फ़ोन लगाऊँ?", "Shall I ring around?"]));
  show("card");
  $("said").textContent = current.said;
  $("said").hidden = !task.missing_question_hi; // once it is all clear, the facts below say it better
  const fact = (css, hi, en, value) => value && el("div", { className: css }, put(el("dt", { className: "sr" }), hi, en), el("dd", {}, value));
  const days = task.days_postponed;
  $("facts").replaceChildren(...[
    fact("job", "काम", "Job", task.job && t(task.job, task.job_en)),
    fact("i-note", "क्या", "Details", task.need_hi && t(task.need_hi.replace(/^एक ग्राहक को /, ""), upper(task.need_en.replace(/^A customer (wants|needs) (to )?/, "")))),
    fact("i-pin", "कहाँ", "Where", task.area),
    fact("i-clock", "कब", "When", task.window_hi && t(task.window_hi, upper(task.window_en))),
    fact("i-late", "कब से", "Overdue", days && t(`${days} दिन से टल रहा है`, `${days} ${days === 1 ? "day" : "days"} late`)),
  ].filter(Boolean));
  $("go-form").hidden = !task.job;
  $("budget").value = task.budget_inr ?? "";
  $("name").value ||= profile?.name || "";
  consent();
}
function consent() {
  const budget = Number($("budget").value);
  const task = current.task;
  put($("consent"), ...(budget
    ? [`₹${budget} तक, ${task.window_hi || "किसी भी समय"}: मैं ख़ुद बुक कर दूँगा।`, `Up to ₹${budget}, ${task.window_en || "any time"}: I’ll book it without asking.`]
    : ["बजट नहीं? तो बुक करने से पहले पूछूँगा।", "No budget? I’ll ask before I book."]));
}

/* ---------- a run: live or recorded ---------- */
let run = null; // {id, recorded, calls, lanes, barrier, over, first}
const MOVES = {
  accept: ["ले लो", "Take it"], haggle: ["मोलभाव", "Haggle"], next_shop: ["छोड़ो", "Walk away"],
  ask_user: ["आपसे पूछो", "Ask you"], clarify: ["साफ़ पूछो", "Ask again"],
};
const REASONS = {
  "Prism": ["Prism का फ़ैसला", "Prism’s call"],
  "Prism is unsure": ["Prism 60% से कम पक्का था", "Prism was under 60% sure"],
  "no budget was given": ["बजट नहीं बताया गया", "you didn’t give a budget"],
  "over budget": ["बजट से ऊपर है", "it’s over budget"],
  "over budget or wrong time": ["बजट से ऊपर या ग़लत समय", "over budget, or the wrong time"],
  "haggle limit reached": ["दो बार मोलभाव हो चुका", "I’ve haggled twice already"],
  "price or time not known yet": ["दाम या समय साफ़ नहीं", "no clear price or time yet"],
  "still unclear after asking": ["पूछने पर भी साफ़ नहीं हुआ", "asked, and it’s still not clear"],
  "nothing added to the agreed price": ["दाम वही रहा", "the price held"],
};
const STATES = {
  ringing: ["घंटी जा रही है", "Ringing"], talking: ["बात चल रही है", "Talking"], shortlisted: ["पसंद आई", "Still in it"],
  dropped: ["छोड़ दी", "Walked away"], failed: ["लाइन कट गई", "Line dropped"], no_answer: ["जवाब नहीं", "Went quiet"],
  booked: ["पक्की", "Booked"], not_confirmed: ["पक्का नहीं हुआ", "Fell through"],
};
function startRun(id, recorded) {
  stopSound();
  run = { id, recorded, calls: {}, lanes: {}, barrier: Promise.resolve(), over: false, first: {} };
  $("phones").replaceChildren();
  $("back-calls").replaceChildren();
  show("calls");
  rest("listen");
  title(...(recorded ? ["यह मैंने पहले किया था", "One I did earlier"] : ["फ़ोन लगा रहा हूँ", "Dialling"]));
}
function title(hi, en) {
  put($("calls-title"), hi, en);
  announce(hi, en);
}

/** Each call shows its events in order at reading speed; job-wide events wait for every call to catch up. */
function enqueue(e) {
  const me = run;
  const step = async () => {
    if (me !== run) return;
    render(e);
    await wait(e.type === "line" ? 1300 : e.type === "decision" ? 900 : e.type === "call_start" ? 700 : 0);
  };
  if (e.call) run.lanes[e.call] = (run.lanes[e.call] || run.barrier).then(step);
  else {
    run.barrier = Promise.all([run.barrier, ...Object.values(run.lanes)]).then(step);
    run.lanes = {};
  }
}
async function follow() {
  const me = run;
  let after = 0, misses = 0;
  while (me === run) {
    try {
      const job = await api(`/api/jobs/${me.id}?after=${after}`);
      misses = 0;
      for (const e of job.events) { after = e.seq; enqueue(e); }
      if (job.events.some((e) => e.type === "done")) return;
      if (!job.running && !job.events.length) throw new Error("other");
    } catch (e) {
      if (++misses > 4) return notice(e.message);
    }
    await wait(1000);
  }
}
async function replay() {
  const saved = await api("/static/recorded/run.json").catch(() => null);
  if (!saved) return notice("other");
  current = { job_id: null, said: saved.text, task: saved.task };
  startRun(null, true);
  saved.events.forEach(enqueue);
}

function phone(e) {
  const state = el("p", { className: "state" }, t(...STATES.ringing));
  const price = el("output", { className: "led" }, "---");
  const lines = el("div", { className: "lines", tabIndex: 0, role: "group", ariaLabel: e.shop_en });
  const mind = el("div", { className: "mind" });
  const listen = icon("i-sound", "सुनिए", "Listen in");
  const more = el("button", { type: "button", ariaExpanded: "false", onclick: () => {
    const open = root.classList.toggle("open");
    more.ariaExpanded = String(open);
    more.replaceChildren(open ? t("कम दिखाओ", "Less") : t("पूरी बातचीत", "Full call"));
    down(call);
  } }, t("पूरी बातचीत", "Full call"));
  const root = el("article", {},
    put(el("h3"), e.back ? `${e.shop}, पक्का करने के लिए` : e.shop, e.back ? `${e.shop_en}, calling back` : e.shop_en),
    el("div", { className: "meter" }, price, state), lines, el("div", { className: "row" }, more, listen), mind);
  const call = (run.calls[e.call] = { css: `phone ${e.call.replace("-back", "")}`, root, state, price, lines, mind, listen, more, said: [], shop: [e.shop, e.shop_en] });
  root.classList.add(...call.css.split(" "), "ringing");
  if (e.back) price.textContent = run.best.total;
  listen.onclick = () => (call.playing ? stopSound() : listenTo(call));
  $(e.back ? "back-calls" : "phones").append(root);
  if (e.back) root.scrollIntoView({ block: "nearest", behavior: "smooth" });
}
async function listenTo(call) {
  stopSound();
  const mine = playing;
  call.playing = true;
  call.listen.classList.add("on");
  put(call.listen.firstChild.firstChild, "रोकिए", "Stop");
  for (let i = 0; mine === playing; i++) {
    while (!call.said[i] && !call.over && mine === playing) await wait(300);
    if (!call.said[i] || mine !== playing) break;
    const { node, line, who } = call.said[i];
    node.classList.add("speaking");
    call.lines.scrollTop = node.offsetTop - call.lines.offsetTop - 40;
    await playUrl(audioUrl(line), who === "kal");
    node.classList.remove("speaking");
  }
  call.playing = false;
  call.listen.classList.remove("on");
  put(call.listen.firstChild.firstChild, "सुनिए", "Listen in");
}
function setState(call, name, css) {
  call.root.className = `${call.css} ${css || name}${call.root.classList.contains("open") ? " open" : ""}`;
  call.state.replaceChildren(t(...STATES[name]));
}
const bubble = (who, name, hi, en) => el("div", { className: `line ${who}-line` }, el("b", {}, name), t(hi, en));

function bars(e, showPrice) {
  const q = e.quote;
  const [hi, en] = REASONS[e.reason] || [e.reason, e.reason];
  const rows = Object.entries(e.probs || {}).map(([move, p]) => {
    const fill = el("i");
    fill.style.width = `${Math.round(p * 100)}%`;
    return el("div", { className: `bar${move === e.move ? " chosen" : ""}` }, t(...MOVES[move]), el("span", { className: "track" }, fill), el("output", {}, `${Math.round(p * 100)}%`));
  });
  const total = showPrice && q.total ? `₹${q.total}, ` : "";
  return el("div", { className: e.move },
    put(el("p", { className: "slot" }), q.slot ? total + q.slot : "समय अभी पता नहीं", q.slot ? upper(total + q.slot_en) : "No time agreed yet"),
    rows,
    e.overridden ? put(el("p", { className: "why rule" }), `Prism को रोका: ${hi}। अब ${MOVES[e.move][0]}।`, `Overruled Prism: ${en}. Going with “${MOVES[e.move][1].toLowerCase()}”.`)
      : put(el("p", { className: "why" }), `${MOVES[e.move][0]}: ${hi}`, `${MOVES[e.move][1]}: ${en}`));
}

const down = (call) => { if (!call.playing) call.lines.scrollTop = call.lines.scrollHeight; };
function render(e) {
  const call = run.calls[e.call];
  if (e.type === "status" && e.status === "queued") return title("आपसे पहले कोई और है, रुकिए", `Someone’s ahead of you. ${e.ahead} to go`);
  if (e.type === "status") return run.recorded || title("तीनों से एक साथ बात चल रही है", "Talking to all three");
  if (e.type === "call_start") return phone(e);
  if (e.type === "line") {
    if (call.root.classList.contains("ringing")) setState(call, "talking");
    const node = bubble(e.who, e.who === "kal" ? t("कल", "Kal") : t(...call.shop), e.text, e.en);
    call.said.push({ node, line: e.line, who: e.who });
    call.lines.append(node);
    return down(call);
  }
  if (e.type === "subtitle") {
    const text = call.said.at(-1).node.lastChild;
    return put(text, text.dataset.hi, e.en);
  }
  if (e.type === "decision") {
    if (e.quote.total) {
      run.first[e.call] ||= e.quote.total;
      call.price.textContent = e.quote.total;
    }
    call.mind.replaceChildren(bars(e));
    call.lines.append(put(el("p", { className: "took" }), ...MOVES[e.move]));
    return down(call);
  }
  if (e.type === "ask") {
    const choose = (move) => async () => {
      box.querySelectorAll("button").forEach((b) => (b.disabled = true));
      if (!run.recorded) await post(`/api/jobs/${run.id}/answer`, { call: e.call, move }).catch(() => {});
    };
    const choice = (css, move, hi, en) => put(el("button", { className: css, type: "button", onclick: choose(move) }), hi, en);
    const limit = current.task.budget_inr, over = limit && e.quote.total > limit;
    const box = el("div", { className: "ask" },
      put(el("p"), `₹${e.quote.total}, ${e.quote.slot}।${e.quote.slot_ok ? "" : " समय थोड़ा अलग है।"}${over ? ` आपके ₹${limit} से ज़्यादा है।` : ""} ले लूँ? ${e.seconds} सेकंड हैं।`,
        `₹${e.quote.total}, ${e.quote.slot_en}.${e.quote.slot_ok ? "" : " Not quite your time."}${over ? ` Over your ₹${limit}.` : ""} Take it? You’ve got ${e.seconds} seconds.`),
      el("div", {}, choice("green", "accept", "ले लो", "Take it"), e.can_haggle && choice("", "haggle", "और कम कराओ", "Haggle more"), choice("quiet-button", "next_shop", "छोड़ो", "Leave it")));
    call.ask = box;
    call.root.append(box);
    if (document.querySelectorAll(".ask").length === 1) box.scrollIntoView({ block: "nearest", behavior: "smooth" });
    $("status").textContent = box.firstChild.textContent;
    return;
  }
  if (e.type === "answer") {
    call.ask?.remove();
    return call.lines.append(put(el("p", { className: "took" }), e.timed_out ? "आपका जवाब नहीं आया, आगे बढ़ा" : `आपने कहा: ${MOVES[e.move][0]}`, e.timed_out ? "No answer from you, so I moved on" : `You said: ${MOVES[e.move][1].toLowerCase()}`));
  }
  if (e.type === "confirm") {
    const p = Math.round(e.p * 100);
    return call.mind.replaceChildren(put(el("p", { className: "why" }), `Prism ${p}% पक्का है कि दुकान ने साफ़ हाँ कहा। बुकिंग के लिए 80% चाहिए।`, `Prism is ${p}% sure that was a clear yes. I need 80% to book.`));
  }
  if (e.type === "call_end") {
    call.over = true;
    return setState(call, e.result, { shortlisted: "liked", booked: "booked" }[e.result] || "dropped");
  }
  if (e.type === "choice") {
    const best = run.calls[e.order[0]];
    run.best = { total: best.price.textContent };
    return title(`${best.shop[0]} सबसे ठीक। वापस फ़ोन कर रहा हूँ`, `${best.shop[1]} it is. Ringing them back`);
  }
  if (e.type === "done") return wait(1600).then(() => finish(e));
}

/* ---------- the end: a printed bill ---------- */
const took = (s) => (s < 60 ? [`${s} सेकंड`, `${s} seconds`] : [`${Math.round(s / 60)} मिनट`, `${Math.round(s / 60)} min`]);
function tally(e) {
  const [hi, en] = took(e.seconds), days = e.days_postponed;
  return days ? [`${days} दिन टाला। ${hi} में हो गया।`, `${days} ${days === 1 ? "day" : "days"} late. Done in ${en}.`] : [`${hi} में हो गया।`, `Done in ${en}.`];
}
function finish(e) {
  stopSound();
  run.over = true;
  rest("");
  const action = (css, hi, en, onclick) => put(el("button", { className: css, type: "button", onclick }), hi, en);
  const again = action("tile i-plus", "नया काम", "New", () => { stopSound(); run = null; show("home"); });
  const listen = action("tile i-sound", "सुनिए", "Hear it", () => { stopSound(); playUrl(toMe(e.summary), true); });
  const look = action("tile i-calls", "बातचीत", "Calls", () => { show("calls"); for (const c of Object.values(run.calls)) if (!c.root.classList.contains("open")) c.more.click(); });
  show("done");
  if (!e.booked) {
    put($("done-title"), "बात नहीं बनी", "No deal");
    $("done-body").replaceChildren(put(el("p", { className: "none" }), ...(e.error ? ERRORS[e.error === "budget" ? "budget" : "other"] : [e.summary.hi, e.summary.en])));
    return $("done-actions").replaceChildren(look, again);
  }
  const b = e.booked, first = run.first[b.shop_id], task = current.task;
  put($("done-title"), "लीजिए, हो गया", "There. Done.");
  const row = (hi, en, value) => el("div", {}, put(el("dt"), hi, en), el("dd", {}, value));
  $("done-body").replaceChildren(el("div", { className: "bill" },
    put(el("h3"), b.shop, b.shop_en),
    put(el("p"), task.job, task.job_en),
    el("dl", {},
      row("कब", "When", t(b.slot, b.slot_en)),
      first > b.total && row("पहला दाम", "They said", `₹${first}`),
      first > b.total && row("कम करवाए", "I argued off", `₹${first - b.total}`)),
    put(el("p"), "कुल, सब मिलाकर", "You pay, all in"),
    el("p", { className: "total" }, `₹${b.total}`),
    put(el("p", { className: "late" }), ...tally(e)),
    put(el("p"), "नक़ली दुकान, नमूने का बिल", "Pretend shop, sample bill")));
  const ics = !run.recorded && put(el("a", { className: "button tile i-date", href: `/api/jobs/${run.id}/booking.ics` }), "कैलेंडर", "Calendar");
  $("done-actions").replaceChildren(...[action("red", "सबको दिखाओ", "Share it", () => poster(e).then(share)), ics, listen, look, again].filter(Boolean));
  announce(e.summary.hi, e.summary.en);
  playUrl(toMe(e.summary), true);
}

/* ---------- you run the shop ---------- */
const SHOP_JOBS = [ // in the order of GAME_JOBS in app/calls.py
  ["आप केक बनाते हैं। यह ₹500 का पड़ेगा।", "You bake cakes. This one costs you ₹500."],
  ["आप सोफ़े साफ़ करते हैं। ख़र्चा ₹500।", "You clean sofas. This one costs you ₹500."],
  ["आप मेहंदी लगाते हैं। ख़र्चा ₹500।", "You do mehndi. This one costs you ₹500."],
];
let game = null, shopJob = -1;
function part(name) {
  for (const id of ["brief", "incoming", "talk", "reveal"]) $(id).hidden = id !== name;
  sit();
}
function shopTitle(hi, en) {
  put($("shop-title"), hi, en);
  announce(hi, en);
}
function openShop() {
  stopSound();
  run = game = null;
  rest("");
  show("shop");
  part("brief");
  shopJob = (shopJob + 1) % SHOP_JOBS.length;
  put($("shop-job"), ...SHOP_JOBS[shopJob]);
  shopTitle("दुकानदार आप बनिए", "You run the shop");
}
function ring() {
  part("incoming");
  shopTitle("फ़ोन बज रहा है", "Your phone’s ringing");
  ringBell(15);
  rest("ring");
  $("pick-up").focus({ preventScroll: true });
}
async function pickUp() {
  bell?.();
  rest("");
  let id;
  try { id = (await post("/api/game", { kind: shopJob })).job_id; } catch (e) { return notice(e.message); }
  const me = (game = { id });
  part("talk");
  $("talk-lines").replaceChildren();
  yourTurn(false);
  let after = 0, misses = 0;
  while (me === game) {
    try {
      const news = await api(`/api/game/${id}?after=${after}`);
      misses = 0;
      if (news.over) return reveal(me, news.events.filter((e) => e.seq > after));
      for (const e of news.events) { after = e.seq; await hear(me, e); }
    } catch (e) {
      if (++misses > 4) return me === game && notice(e.message);
    }
    await wait(700);
  }
}
async function hear(me, e) {
  if (me !== game) return;
  if (e.type === "turn") return yourTurn(true);
  if (e.type !== "line") return;
  $("talk-lines").append(bubble(e.who, e.who === "kal" ? t("कल", "Kal") : t("आप", "You"), e.text, e.en));
  $("talk-lines").scrollTop = $("talk-lines").scrollHeight;
  if (e.who !== "kal") return;
  shopTitle("कल बोल रहा है", "Kal’s talking");
  run = null;
  await playUrl(audioUrl(e.line), true);
}
function yourTurn(yes) {
  for (const id of ["talk-mic", "talk-text", "talk-send"]) $(id).disabled = !yes;
  rest(yes ? "" : "think");
  if (yes) { shopTitle("आपकी बारी", "Your turn. Price and time?"); $("talk-mic").focus({ preventScroll: true }); }
  else shopTitle("हम्म…", "Hmm, let me think");
}
async function answerKal(answer) {
  try {
    await api(`/api/game/${game.id}/speak`, words(answer));
    $("talk-text").value = "";
    $("notice").hidden = true;
  } catch (e) { return notice(e.message); }
  yourTurn(false);
  return true; // keep the mic locked until Kal has answered
}
const WINNERS = {
  you: ["आप जीते! मुझे चूना लगा दिया", "You win. You robbed me"], kal: ["मैं जीता!", "I win. Better luck next time"],
  tie: ["बराबरी!", "Dead even"], nobody: ["सौदा नहीं हुआ", "No deal"],
};
async function reveal(me, fresh) {
  for (const e of fresh) await hear(me, e);
  if (me !== game) return;
  rest("");
  const { events } = await api(`/api/game/${me.id}`);
  const end = events.at(-1);
  const again = (hi, en) => put(el("button", { className: "red", type: "button", onclick: openShop }), hi, en);
  if (end.error) { part("reveal"); $("reveal").replaceChildren(again("फिर से", "Try again")); return notice(end.error); }
  shopTitle(...WINNERS[end.winner]);
  const row = (hi, en, amount, css) => el("div", {}, put(el("dt"), hi, en), el("dd", { className: css || "" }, `₹${amount}`));
  const room = end.budget - end.cost, yours = end.total - end.cost, mine = end.budget - end.total;
  const scale = el("div", { className: "split" }, el("i"));
  if (end.total) scale.firstChild.style.width = `${Math.max(0, Math.min(100, (yours / room) * 100))}%`;
  const thoughts = events.filter((e) => e.type === "decision").map((e) => el("div", { className: "phone" }, el("div", { className: "mind" }, bars(e, true))));
  $("reveal").replaceChildren(
    el("dl", { className: "facts tally" },
      row("मेरा राज़: बजट", "What I could have paid", end.budget, "secret"),
      end.total && row("आपका सौदा", "What you got", end.total),
      row("आपका ख़र्चा", "What it cost you", end.cost)),
    end.total ? el("div", { className: "share" }, scale, yours < 0
      ? put(el("p"), `घाटे का सौदा! आपके ₹${-yours} गए।`, `You sold it below cost and lost ₹${-yours}. Bold.`)
      : put(el("p"), `₹${room} दाँव पर थे: ₹${yours} आपके, ₹${mine} मेरे।`, `₹${room} was up for grabs. You kept ₹${yours}, I saved ₹${mine}.`))
      : put(el("p", { className: "none" }), "मैं दूसरी दुकान पर चला गया।", "I took my business elsewhere."),
    el("div", { className: "actions" }, again("एक बार और", "Go again")),
    ...(thoughts.length ? [el("details", {}, put(el("summary"), "मैं क्या सोच रहा था", "What I was thinking"), el("div", { className: "phones" }, thoughts))] : []));
  part("reveal");
  scrollTo(0, 0);
  game = null;
}

/* ---------- the profile: kept on the server, opened by a cookie this page cannot read ---------- */
let profile = null;
function meet(p) {
  profile = p;
  if (p) speakLanguage(p.lang);
  const first = p?.name.split(" ")[0];
  $("me-first").textContent = first || "";
  $("forget-me").hidden = !p;
}
const saveMe = async (details) => meet((await api("/api/profile", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(details) })).profile);
function openMe() {
  stopSound();
  run = game = null;
  for (const k of ["name", "number", "area"]) $(`me-${k}`).value = profile?.[k] || "";
  $("me-lang").value = lang;
  show("me");
}
$("open-me").onclick = openMe;
$("privacy").onclick = () => { openMe(); $("keeps").open = true; $("keeps").scrollIntoView(); };
$("me-form").onsubmit = (e) => {
  e.preventDefault();
  busy(e.submitter, async () => {
    try { await saveMe({ name: $("me-name").value, number: $("me-number").value, area: $("me-area").value, lang: $("me-lang").value }); } catch (err) { return notice(err.message); }
    $("name").value = $("phone-number").value = ""; // filled from the new details next time
    show("home");
    announce("याद रख लिया।", "Got it, I’ll remember.");
  });
};
$("forget-me").onclick = (e) => {
  if (!confirm(pick("आपकी जानकारी, काम और याद दिलाने वाली सारी बातें मिटा दूँ? यह वापस नहीं आएगा। प्रोफ़ाइल बनाने से पहले के काम एक दिन में मिटेंगे।", "Delete your details, your jobs and all your reminders? This can’t be undone. Jobs from before you made a profile go within a day."))) return;
  busy(e.currentTarget, async () => {
    try {
      for (const r of [...reminders]) await forget(r); // also those made before there was a profile
      await api("/api/profile", { method: "DELETE" });
    } catch (err) { return notice(err.message); }
    current = null;
    $("name").value = $("phone-number").value = "";
    meet(null);
    show("home");
    announce("सब मिटा दिया।", "All gone.");
  });
};

/* ---------- reminders: the list and the clock live in this browser ---------- */
const MINUTE = 60e3;
let reminders = [];
try { reminders = JSON.parse(memory.get("reminders") || "[]").filter((r) => r.until > Date.now()); } catch { /* unreadable: start fresh */ }
let due = null; // the reminder Kal is standing there with
let visits = 0;
function keepReminders() {
  memory.set("reminders", JSON.stringify(reminders));
  $("reminders").replaceChildren(...reminders.map((r) => {
    const at = new Date(r.next).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
    const how = r.phone ? [`${at}, ${r.phone} पर फ़ोन`, `I’ll ring ${r.phone} at ${at}`] : [`अगली बार ${at}`, `Next: ${at}`];
    const act = (hi, en, onclick) => put(el("button", { className: "quiet-button", type: "button", onclick }), hi, en);
    return el("li", {},
      el("div", {}, put(el("b"), r.label.hi, r.label.en), t(`${r.when.hi}। ${how[0]}`, `${upper(r.when.en)}. ${how[1]}`)),
      r.phone ? act("अभी फ़ोन करो", "Ring me now", (e) => busy(e.currentTarget, () => phoneMe(r, true))) : icon("i-play", "अभी सुनाओ", "Try it now", () => comeWith(r)), icon("i-bin", "हटाओ", "Forget it", () => forget(r)));
  }));
  $("phone-number").value ||= profile?.number || "";
  $("phone-form").hidden = !reminders.some((r) => r.canPhone && !r.phone);
  $("keep-open").hidden = reminders.every((r) => r.phone);
  $("ideas").hidden = reminders.length > 0;
}
/** From here on the server rings the phone and this page stays quiet about it. */
async function phoneMe(r, now) {
  try {
    const { number } = await post(`/api/remind/${r.id}/phone`, { number: r.phone ? "" : $("phone-number").value, lang, now });
    r.phone = number;
    $("notice").hidden = true;
  } catch (e) { notice(e.message); }
  keepReminders();
}
function forget(r) {
  const gone = r.id && fetch(`/api/remind/${r.id}`, { method: "DELETE" });
  reminders = reminders.filter((x) => x !== r);
  if (due === r) goBack();
  keepReminders();
  return gone;
}
function openReminders() {
  stopSound();
  run = game = null;
  $("when").hidden = true;
  show("remind");
  keepReminders();
}
async function remindMe(asked) {
  mood("think");
  let r;
  try { r = await api("/api/remind", words(asked, { utc_offset: -new Date().getTimezoneOffset() })); } catch (e) { return notice(e.message); } finally { mood(); }
  $("notice").hidden = true;
  $("when").hidden = Boolean(r.when);
  $("remind-text").value = r.when ? "" : r.said;
  if (!r.when) {
    $("when-chips").replaceChildren(...IDEAS.when.map((idea) => chip(...idea, ...idea, (when) => remindMe({ text: `${r.said}, ${when}` }))));
    return $("when-chips").firstChild.focus();
  }
  const now = Date.now();
  reminders.push({ id: r.id, canPhone: r.can_phone, label: r.label, when: r.when, lines: r.lines, every: r.every, next: now + r.first_in * 1000, until: now + r.until_in * 1000, turn: 0 });
  keepReminders();
  announce(r.okay.hi, r.okay.en);
  if (window.Notification?.permission === "default") Notification.requestPermission();
  run = null;
  playUrl(toMe(r.okay), true);
}
/** Kal walks in, rings, and says it. Until it is answered he comes again, and complains a little. */
async function comeWith(r, ignored) {
  stopSound();
  bell?.();
  run = null;
  due = r;
  const mine = ++visits, still = () => mine === visits && due === r;
  const line = r.lines[ignored ? 2 : r.turn++ % 2];
  put($("visit-line"), line.hi, line.en);
  announce(line.hi, line.en);
  const arriving = $("visit").hidden || $("visit").classList.contains("quiet");
  visit(false);
  if (document.hidden && window.Notification?.permission === "granted") {
    try { new Notification(pick(line.hi, line.en), { icon: "/static/icon.svg", tag: "kal" }).onclick = () => window.focus(); } catch { /* Android has no page notifications */ }
  }
  if (arriving) {
    mood("walk");
    await wait(1300);
    if (!still()) return;
  }
  mood("ring");
  ringBell(1);
  await wait(1200);
  bell?.();
  if (still()) playUrl(toMe(line), true);
}
function goBack() {
  due = null;
  stopSound();
  leave();
  mood();
}
function checkReminders() {
  const now = Date.now();
  const rung = reminders.filter((x) => x.phone && x.next <= now);
  if (rung.length) {
    for (const x of rung) do x.next += (x.every || Infinity) * MINUTE; while (x.next <= now);
    reminders = reminders.filter((x) => !x.phone || x.next <= x.until);
    keepReminders();
  }
  const r = reminders.find((x) => !x.phone && x.next <= now && x.next <= x.until);
  if (!r || recorder || game || bell || (due && due !== r) || speaking) return;
  const ignored = due === r || r.late;
  if (r.every) while (r.next <= now) r.next += r.every * MINUTE; // counted from the plan, so it doesn't drift past the end
  else r.next = now + 10 * MINUTE; // a one-off comes back too, until somebody taps "done"
  r.late = false;
  r.fired = true;
  comeWith(r, ignored);
  keepReminders();
}
$("visit-done").onclick = () => {
  const r = due;
  goBack();
  if (r.fired && (!r.every || r.next > r.until)) forget(r);
};
$("visit-later").onclick = () => {
  due.next = Date.now() + 10 * MINUTE;
  due.until = Math.max(due.until, due.next);
  due.late = true;
  goBack();
  keepReminders();
};
const IDEAS = {
  chores: [["हेयरकट", "Haircut", "हेयरकट, कल शाम 6 बजे, 400 तक", "Haircut, tomorrow at 6 pm, under ₹400"], ["केक", "Cake", "एक किलो का चॉकलेट केक, कल शाम, 900 तक", "1 kg chocolate cake, tomorrow evening, ₹900"],
    ["असाइनमेंट", "Assignment", "असाइनमेंट पूरा करना है, हर घंटे", "Finish my assignment, every hour"], ["जिम", "Gym", "सुबह 7 बजे जिम जाना है", "Go to the gym at 7 am"]],
  when: [["5 मिनट बाद", "In 5 minutes"], ["हर घंटे", "Every hour"], ["30 मिनट बाद", "In 30 minutes"], ["शाम 6 बजे", "At 6 pm"]],
  what: [["पानी", "Water", "हर घंटे पानी पीना है", "Drink water every hour"], ["गैस", "Gas stove", "10 मिनट बाद गैस बंद करनी है", "Turn off the gas in 10 minutes"], ["माँ", "Mom", "रात 9 बजे माँ को फ़ोन", "Call mom at 9 pm"]],
};
const chip = (hi, en, sayHi, sayEn, go) => put(el("button", { type: "button", onclick: (e) => busy(e.currentTarget, () => go(pick(sayHi, sayEn))) }), hi, en); // a short label, a full sentence behind it

/* ---------- share card: the real numbers of this run, drawn as a picture ---------- */
async function poster(e) {
  await document.fonts.ready;
  const c = el("canvas", { width: 1080, height: 1350 });
  const g = c.getContext("2d");
  const text = (words_, x, y, size, color, width = 940, font = "Yatra") => {
    g.fillStyle = color;
    do g.font = `${size}px ${font}, Mukta, sans-serif`; while (g.measureText(words_).width > width && (size -= 4) > 20);
    g.fillText(words_, x, y);
  };
  const box = (color, ...at) => { g.fillStyle = color; g.fillRect(...at); };
  box("#FFC61A", 0, 0, 1080, 1350);
  box("#123A86", 0, 1120, 1080, 230);
  box("#D2231A", 0, 1104, 1080, 20);
  const days = e.days_postponed, [hi, en] = took(e.seconds);
  text(days ? pick(`${days} दिन टाला।`, `${days} ${days === 1 ? "day" : "days"} late.`) : pick("मुझसे फ़ोन नहीं होता।", "I hate phone calls."), 70, 220, 170, "#1C1410");
  text(pick(`${hi} में हो गया।`, `Done in ${en}.`), 70, 390, 170, "#D2231A");
  text(`${pick(current.task.job, current.task.job_en)}, ₹${e.booked.total}`, 70, 510, 72, "#1C1410");
  const figure = kal.cloneNode(true);
  figure.querySelectorAll(".rings,.smile").forEach((part_) => part_.remove());
  for (const [k, v] of Object.entries({ xmlns: "http://www.w3.org/2000/svg", width: 520, height: 574 })) figure.setAttribute(k, v);
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(figure)], { type: "image/svg+xml" }));
  const picture = new Image();
  picture.src = url;
  await picture.decode();
  g.drawImage(picture, 500, 538, 520, 574);
  URL.revokeObjectURL(url);
  text(pick("कल: फ़ोन मैं कर देता हूँ", "Kal makes the call"), 70, 1230, 76, "#FFC61A");
  text(pick("नमूना, दुकानें असली नहीं हैं", "A demo. The shops aren’t real"), 70, 1296, 38, "#FFFFFF", 940, "Mukta");
  const blob = await new Promise((done) => c.toBlob(done, "image/png"));
  return new File([blob], "kal.png", { type: "image/png" });
}
async function share(file) {
  if (navigator.canShare?.({ files: [file] })) return navigator.share({ files: [file] }).catch(() => {});
  const link = el("a", { href: URL.createObjectURL(file), download: "kal.png" });
  link.click();
  URL.revokeObjectURL(link.href);
}

/* ---------- wiring ---------- */
for (const node of document.querySelectorAll("[data-hi]")) node.dataset.en = node.textContent.trim();
speakLanguage(lang);
$("lang").onclick = () => {
  speakLanguage(lang === "hi" ? "en" : "hi");
  if (profile) saveMe({ ...profile, lang }).catch(() => {}); // the page has switched either way
};
meet(null);
api("/api/profile").then((r) => r.profile && meet(r.profile)).catch(() => {});
async function busy(button, work) {
  button.disabled = true;
  try { await work(); } finally { button.disabled = false; }
}
const onMic = { note: (audio) => understand({ audio }), reply: (audio) => understand({ audio, reply: true }), plea: (audio) => plead({ audio }),
  talk: (audio) => answerKal({ audio }), remind: (audio) => remindMe({ audio }) };
for (const button of document.querySelectorAll("[data-mic]")) setupMic(button, onMic[button.dataset.mic]);
const onType = (form, input, work) => ($(form).onsubmit = (e) => { e.preventDefault(); busy(e.submitter, () => work($(input).value)); });
onType("type-form", "type-text", (text) => understand({ text }));
onType("plea-form", "plea-text", (text) => plead({ text }));
onType("reply-form", "reply-text", (text) => understand({ text, reply: true }));
onType("remind-form", "remind-text", (text) => remindMe({ text }));
$("phone-form").onsubmit = (e) => {
  e.preventDefault();
  busy(e.submitter, async () => { for (const r of reminders) if (r.canPhone && !r.phone) await phoneMe(r, false); });
};
$("talk-form").onsubmit = (e) => { e.preventDefault(); answerKal({ text: $("talk-text").value }); };
$("skip-court").onclick = $("after-court").onclick = () => { stopSound(); onlyYou() ? nagAboutIt() : showCard(); };
$("do-it-myself").onclick = nagAboutIt;
$("go-home").onclick = () => { stopSound(); bell?.(); recorder?.stop(); run = game = null; rest(""); show("home"); };
$("be-shop").onclick = openShop;
$("ready").onclick = ring;
$("pick-up").onclick = (e) => busy(e.currentTarget, pickUp);
$("decline").onclick = () => { bell?.(); rest(""); show("home"); };
$("play-recorded").onclick = (e) => busy(e.currentTarget, replay);
$("open-remind").onclick = openReminders;
$("chores").append(...IDEAS.chores.map((idea) => chip(...idea, (text) => understand({ text }))));
$("ideas").append(...IDEAS.what.map((idea) => chip(...idea, (text) => remindMe({ text }))));
matchMedia("(min-width:860px)").onchange = sit;
setInterval(checkReminders, 1000);
$("budget").oninput = consent;
$("go-form").onsubmit = (e) => {
  e.preventDefault();
  busy(e.submitter, async () => {
    const budget = Number($("budget").value) || null;
    try { await post(`/api/jobs/${current.job_id}/start`, { budget_inr: budget, name: $("name").value }); } catch (err) { return notice(err.message); }
    current.task.budget_inr = budget;
    startRun(current.job_id, false);
    follow();
  });
};
