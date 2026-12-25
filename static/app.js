const $ = (id) => document.getElementById(id);
const wait = (ms) => new Promise((done) => setTimeout(done, ms));
const SAMPLE = "मेरा AC तीन हफ़्ते से ठंडा नहीं कर रहा, बजट 800 रुपये, कल सुबह किसी को बुला दो।";

/** Build an element. Strings become text nodes, never HTML: transcripts are untrusted. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k in node ? (node[k] = v) : node.setAttribute(k, v);
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}
/** Hindi text with a small English line under it. */
const two = (hi, en) => [hi, el("small", { lang: "en" }, en)];
const dev = (n) => String(n).replace(/\d/g, (d) => "०१२३४५६७८९"[d]);

/* ---------- calendar ---------- */
function paintCalendar() {
  const india = (d, opts) => d.toLocaleDateString("hi-IN-u-nu-deva", { timeZone: "Asia/Kolkata", ...opts });
  for (const [name, date] of [["today", new Date()], ["tomorrow", new Date(Date.now() + 864e5)]]) {
    const put = (key, opts) => (document.querySelector(`[data-${key}=${name}]`).textContent = india(date, opts));
    put("month", { month: "long" }); put("year", { year: "numeric" });
    put("date", { day: "numeric" }); put("day", { weekday: "long" });
  }
}

/* ---------- screens and messages ---------- */
const SCREENS = ["home", "court", "card", "calls", "done", "shop", "remind"];
function show(name) {
  for (const s of SCREENS) if ($(s)) $(s).hidden = s !== name;
  document.body.dataset.screen = name;
  $("notice").hidden = true;
  if (name !== "done") $("pad").classList.remove("torn");
  scrollTo(0, 0);
  $(name).querySelector("h1,h2").focus({ preventScroll: true });
}
const ERRORS = {
  budget: ["आज का खर्चा पूरा हो गया, इसलिए लाइव बंद है। उदाहरण अब भी चलेगा।", "Today's spending cap is reached, so live runs are off. The recorded run still works."],
  limit: ["एक घंटे में इतने ही लाइव। थोड़ी देर बाद आइए, तब तक उदाहरण देखिए।", "Hourly limit reached. Please try the recorded run meanwhile."],
  silence: ["कुछ सुनाई नहीं दिया। फिर से बोलिए।", "I couldn't hear anything. Please try again."],
  empty: ["कुछ तो बताइए।", "Please say or type something."],
  "too big": ["रिकॉर्डिंग बहुत बड़ी है। छोटा करके बोलिए।", "That recording is too large. Keep it shorter."],
  mic: ["माइक नहीं मिला। नीचे लिख दीजिए।", "No microphone access. You can type instead."],
  busy: ["सारी लाइनें व्यस्त हैं। एक मिनट में फिर आइए।", "All lines are busy. Try again in a minute."],
  "not your turn": ["अभी कल बोल रहा है। एक पल रुकिए।", "Kal is still talking. One moment."],
  far: ["मैं अगले 24 घंटे तक का ही याद रख पाता हूँ।", "I can only remember reminders for the next 24 hours."],
  other: ["कुछ गड़बड़ हो गई। फिर से कोशिश कीजिए।", "Something went wrong. Please try again."],
};
function notice(kind) {
  $("notice").replaceChildren(...two(...(ERRORS[kind] || ERRORS.other)));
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

/* ---------- sound: one player, unlocked by the visitor's first tap ---------- */
const player = new Audio();
let playing = 0;
const audioUrl = (line) => (run?.recorded ? `/static/recorded/${line}.mp3` : `/api/audio/${line}`);
let endClip = () => {}, speaking = false; // player.paused stays false after a clip fails to load
function playUrl(url, isKal) {
  endClip(); // a clip that is replaced gets no "pause" event, so end it here
  return new Promise((finished) => {
    const hush = isKal ? parrotSays(url) : () => {};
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

/* ---------- the parrot: one bird, on the calendar or visiting the corner ---------- */
const bird = $("bird");
const mood = (name) => (bird.dataset.mood = name || "");
/** How loud the clip is, 50 times a second, 0 to 1. Read from a copy, so the sound itself never depends on the bird. */
async function loudness(url) {
  const data = await (await fetch(url)).arrayBuffer();
  const sound = (await new OfflineAudioContext(1, 1, 24000).decodeAudioData(data)).getChannelData(0);
  const steps = Array.from({ length: Math.ceil(sound.length / 480) }, (_, i) => Math.sqrt(sound.subarray(i * 480, i * 480 + 480).reduce((sum, x) => sum + x * x, 0) / 480));
  const loud = steps.toSorted((a, b) => a - b)[Math.floor(steps.length * 0.92)] || 1;
  return steps.map((x) => Math.min(1, x / loud));
}
/** Move the beak with the clip in `player`. Returns the function that ends it. */
function parrotSays(url) {
  let steps = null, open = 0, frame;
  loudness(url).then((s) => (steps = s), () => (steps = [])); // no loudness: just flap
  if ($("visit").hidden && $("perch").getBoundingClientRect().top < 0) visit(true); // his perch is scrolled away
  mood("talk");
  const draw = () => {
    const t = player.currentTime;
    const target = !steps || !t || player.paused ? 0 : steps.length ? steps[Math.floor(t * 50)] || 0 : Math.abs(Math.sin(t * 14));
    open += (target - open) * 0.45;
    bird.style.setProperty("--open", open.toFixed(3));
    frame = requestAnimationFrame(draw);
  };
  draw();
  return () => {
    cancelAnimationFrame(frame);
    bird.style.setProperty("--open", 0);
    mood();
    if ($("visit").classList.contains("quiet")) leave();
  };
}
function visit(quiet) {
  $("visit").classList.toggle("quiet", quiet);
  $("visit-bubble").hidden = quiet;
  $("visit").prepend(bird);
  $("visit").hidden = false;
}
function leave() {
  $("visit").hidden = true;
  $("perch").append(bird);
}

/* ---------- microphone ---------- */
const LABELS = {};
let recorder = null;
function setupMic(button, onAudio) {
  const label = document.querySelector(`[data-mic-label="${button.dataset.mic}"]`);
  LABELS[button.dataset.mic] = [...label.childNodes];
  button.setAttribute("aria-label", label.textContent);
  const reset = () => { label.replaceChildren(...LABELS[button.dataset.mic]); button.classList.remove("on"); button.disabled = false; if (bird.dataset.mood !== "talk") mood(); };
  button.onclick = async () => {
    if (recorder) return recorder.stop();
    stopSound();
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch { return notice("mic"); }
    const type = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"].find((t) => MediaRecorder.isTypeSupported(t));
    recorder = new MediaRecorder(stream, type ? { mimeType: type, audioBitsPerSecond: 48000 } : {});
    const parts = [];
    recorder.ondataavailable = (e) => parts.push(e.data);
    let left = 25;
    const tick = () => label.replaceChildren(...two(`सुन रहा हूँ… ${left}`, "Listening. Tap again when done."));
    const timer = setInterval(() => (--left <= 0 ? recorder.stop() : tick()), 1000);
    recorder.onstop = async () => {
      clearInterval(timer);
      stream.getTracks().forEach((t) => t.stop());
      const blob = new Blob(parts, { type: (recorder.mimeType || "audio/webm").split(";")[0] });
      recorder = null;
      button.classList.remove("on");
      button.disabled = true;
      mood("think");
      label.replaceChildren(...two("समझ रहा हूँ…", "Working it out"));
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
  const form = new FormData();
  if (audio) form.append("audio", audio, "note");
  else form.append("text", text);
  if (reply) form.append("job_id", current.job_id);
  try {
    current = await api("/api/understand", { method: "POST", body: form });
  } catch (e) { return notice(e.message); }
  if (!reply && /याद\s*(दिल|कर)|yaa?d\s*(dil|kar)|\bremind/i.test(current.said)) {
    openReminders();
    return remindMe({ text: current.said });
  }
  if (reply || !current.task.job) showCard();
  else showCourt();
}

/* ---------- excuse court ---------- */
function showCourt() {
  const days = current.task.days_postponed;
  show("court");
  $("plea").hidden = false;
  $("verdict").hidden = true;
  $("plea-text").value = "";
  $("charge").replaceChildren(...(days ? two(`${current.task.job}: ${dev(days)} दिन से टल रहा है। क्यों?`, `${current.task.job_en}: put off for ${days} days. Why?`)
    : two(`${current.task.job}: अब तक क्यों टला?`, `${current.task.job_en}: why has it waited this long?`)));
}
async function plead({ audio, text }) {
  const form = new FormData();
  form.append("job_id", current.job_id);
  if (audio) form.append("audio", audio, "plea");
  else form.append("text", text);
  let v;
  try { v = await api("/api/court", { method: "POST", body: form }); } catch (e) { return notice(e.message); }
  const joke = v.kind === "joke";
  $("notice").hidden = true;
  $("plea").hidden = true;
  $("verdict").hidden = false;
  $("dial").hidden = !joke;
  $("plea-said").textContent = `“${v.said}”`;
  $("verdict-line").replaceChildren(...two(v.line.hi, v.line.en));
  if (joke) {
    const p = Math.round(v.genuine * 100);
    $("genuine").textContent = `${p}%`;
    $("needle").style.transform = "rotate(-90deg)";
    requestAnimationFrame(() => requestAnimationFrame(() => ($("needle").style.transform = `rotate(${p * 1.8 - 90}deg)`)));
  }
  $("status").textContent = `${v.line.hi} ${v.line.en}`;
  $("after-court").focus({ preventScroll: true });
  run = null;
  playUrl(audioUrl(v.line_id), !joke); // the judge has his own voice
}

function showCard() {
  const t = current.task;
  show("card");
  $("said").textContent = `“${current.said}”`;
  const asks = Boolean(t.missing_question_hi);
  $("question").hidden = !asks;
  if (asks) $("question-text").replaceChildren(...two(t.missing_question_hi, "One question before I call"));
  const fact = (hi, en, value, sub) => value && el("div", {}, el("dt", {}, ...two(hi, en)), el("dd", {}, value, sub && el("small", { lang: "en" }, sub)));
  $("facts").replaceChildren(...[
    fact("काम", "Job", t.job, t.job_en),
    fact("दिक्कत", "Problem", t.problem),
    fact("इलाका", "Area", t.area),
    fact("कब", "When", t.window_hi, t.window_en),
    fact("टाला", "Put off", t.days_postponed && `${dev(t.days_postponed)} दिन`, t.days_postponed && `${t.days_postponed} days`),
  ].filter(Boolean));
  $("go-form").hidden = !t.job;
  $("budget").value = t.budget_inr ?? "";
  consent();
}
function consent() {
  const budget = Number($("budget").value);
  const t = current.task;
  const [hi, en] = budget
    ? [`यह बटन आपकी इजाज़त है: ₹${budget} तक, ${t.window_hi ? `${t.window_hi} के लिए` : "जो भी समय मिले"}, मैं खुद बुकिंग पक्की कर दूँगा।`,
       `This tap lets Kal call and book on its own, up to ₹${budget}, ${t.window_en || "at any time offered"}.`]
    : ["बजट नहीं दिया, तो कोई भी दाम पक्का करने से पहले आपसे पूछूँगा।", "With no budget, Kal will ask you before taking any price."];
  $("consent").replaceChildren(...two(hi, en));
}

/* ---------- a run: live or recorded ---------- */
let run = null; // {id, recorded, calls, lines, barrier, over}
const MOVES = {
  accept: ["ले लो", "accept"], haggle: ["मोलभाव", "haggle"], next_shop: ["अगली दुकान", "next shop"],
  ask_user: ["आपसे पूछो", "ask me"], clarify: ["साफ़ पूछो", "clarify"],
};
const REASONS = {
  "Prism": ["Prism का फ़ैसला", "Prism's decision"],
  "Prism is unsure": ["Prism 60% से कम पक्का था", "Prism was under 60% sure"],
  "no budget was given": ["बजट नहीं दिया गया", "no budget was given"],
  "over budget": ["दाम बजट से ऊपर है", "over budget"],
  "over budget or wrong time": ["बजट से ऊपर या गलत समय", "over budget or wrong time"],
  "haggle limit reached": ["दो बार मोलभाव हो चुका", "haggle limit reached"],
  "price or time not known yet": ["दाम या समय अभी साफ़ नहीं", "price or time not known yet"],
  "still unclear after asking": ["पूछने पर भी साफ़ नहीं हुआ", "still unclear after asking"],
  "nothing added to the agreed price": ["दाम वही रहा, कुछ नहीं जुड़ा", "nothing was added to the price"],
};
const STATES = {
  ringing: ["घंटी जा रही है", "ringing"], talking: ["बात चल रही है", "talking"], shortlisted: ["पसंद आई", "shortlisted"],
  dropped: ["छोड़ दी", "dropped"], failed: ["लाइन कट गई", "call failed"], no_answer: ["जवाब नहीं", "no answer"],
  booked: ["पक्की", "booked"], not_confirmed: ["पक्का नहीं हुआ", "not confirmed"],
};

function startRun(id, recorded) {
  stopSound();
  run = { id, recorded, calls: {}, lanes: {}, barrier: Promise.resolve(), over: false, first: {} };
  $("phones").replaceChildren();
  $("back-calls").replaceChildren();
  show("calls");
  title(recorded ? ["रिकॉर्डेड उदाहरण", "Recorded run: a real run, saved earlier"] : ["कॉल लगा रहा हूँ", "Calling"]);
}
function title([hi, en]) {
  $("calls-title").textContent = hi;
  $("calls-title-en").textContent = en;
  $("status").textContent = `${hi}. ${en}`;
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
  const state = el("p", { className: "state" }, ...two(...STATES.ringing));
  const lines = el("div", { className: "lines", tabIndex: 0, role: "group", ariaLabel: e.shop });
  const mind = el("div", { className: "mind" });
  const listen = el("button", { className: "listen", type: "button" }, "सुनिए · Listen");
  const root = el("article", { className: "phone ringing" },
    el("header", {}, el("h3", {}, ...two(e.back ? `${e.shop}: पक्का करने की कॉल` : e.shop, e.back ? `${e.shop_en}: calling back to confirm` : e.shop_en)), state),
    lines, listen, mind);
  const call = (run.calls[e.call] = { root, state, lines, mind, listen, said: [], shop: e.shop });
  listen.onclick = () => (call.playing ? stopSound() : listenTo(call));
  $(e.back ? "back-calls" : "phones").append(root);
  if (e.back) root.scrollIntoView({ block: "nearest", behavior: "smooth" });
}
async function listenTo(call) {
  stopSound();
  const mine = playing;
  call.playing = true;
  call.listen.textContent = "रोकिए · Stop";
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
  call.listen.textContent = "सुनिए · Listen";
}
function setState(call, name, css) {
  call.root.className = `phone ${css || name}`;
  call.state.replaceChildren(...two(...STATES[name]));
}

function bars(e) {
  const q = e.quote;
  const [hi, en] = REASONS[e.reason] || [e.reason, e.reason];
  const rows = Object.entries(e.probs || {}).map(([move, p]) => {
    const fill = el("i");
    fill.style.width = `${Math.round(p * 100)}%`;
    return el("div", { className: `bar${move === e.move ? " chosen" : ""}` },
      el("span", {}, ...two(...MOVES[move])), el("span", { className: "track" }, fill), el("output", {}, `${Math.round(p * 100)}%`));
  });
  return el("div", { className: e.move },
    el("div", { className: "price" },
      el("b", {}, q.total ? `₹${dev(q.total)}` : "₹ ?"),
      el("span", {}, ...(q.slot ? two(q.slot, `${q.total ? `₹${q.total} total, ` : ""}${q.slot_en}`) : two("समय पूछ रहा हूँ", "asking for a time")))),
    rows,
    el("p", { className: `why${e.overridden ? " rule" : ""}` }, ...(e.overridden
      ? two(`नियम ने Prism को रोका: ${hi}`, `A rule overrode Prism: ${en}. Going with “${MOVES[e.move][1]}”.`)
      : two(`${MOVES[e.move][0]}: ${hi}`, `${MOVES[e.move][1]}: ${en}`))));
}

function render(e) {
  const call = run.calls[e.call];
  if (e.type === "status" && e.status === "queued") return title(["आपसे पहले कोई और है, रुकिए", `Waiting: ${e.ahead} run ahead of you`]);
  if (e.type === "status") return run.recorded || title(["तीनों से एक साथ बात चल रही है", "On the phone with all three at once"]);
  if (e.type === "call_start") return phone(e);
  if (e.type === "line") {
    if (call.root.classList.contains("ringing")) setState(call, "talking");
    const node = el("div", { className: `line ${e.who}` }, el("b", {}, e.who === "kal" ? "कल" : call.shop), e.text, el("small", { lang: "en" }, e.en || ""));
    call.said.push({ node, line: e.line, who: e.who });
    call.lines.append(node);
    if (!call.playing) call.lines.scrollTop = call.lines.scrollHeight;
    return;
  }
  if (e.type === "subtitle") return (call.said.at(-1).node.querySelector("small").textContent = e.en);
  if (e.type === "decision") {
    if (e.quote.total && !run.first[e.call]) run.first[e.call] = e.quote.total;
    call.mind.replaceChildren(bars(e));
    call.lines.append(el("p", { className: "took" }, ...two(`→ ${MOVES[e.move][0]}`, MOVES[e.move][1])));
    if (!call.playing) call.lines.scrollTop = call.lines.scrollHeight;
    return;
  }
  if (e.type === "ask") {
    const choose = (move) => async () => {
      box.querySelectorAll("button").forEach((b) => (b.disabled = true));
      if (!run.recorded) await post(`/api/jobs/${run.id}/answer`, { call: e.call, move }).catch(() => {});
    };
    const box = el("div", { className: "ask" },
      el("p", {}, ...two(`₹${e.quote.total}, ${e.quote.slot}। क्या करूँ?`, `₹${e.quote.total}, ${e.quote.slot_en}. Your call, ${e.seconds} seconds.`)),
      el("div", {},
        el("button", { className: "green", type: "button", onclick: choose("accept") }, "ले लो · Take it"),
        e.can_haggle && el("button", { className: "plain", type: "button", onclick: choose("haggle") }, "और कम कराओ · Haggle"),
        el("button", { className: "plain", type: "button", onclick: choose("next_shop") }, "छोड़ो · Skip")));
    call.ask = box;
    call.root.append(box);
    if (document.querySelectorAll(".ask").length === 1) box.scrollIntoView({ block: "nearest", behavior: "smooth" });
    $("status").textContent = box.textContent;
    return;
  }
  if (e.type === "answer") {
    call.ask?.remove();
    call.lines.append(el("p", { className: "took" }, ...two(e.timed_out ? "आपका जवाब नहीं आया, आगे बढ़ा" : `आपने कहा: ${MOVES[e.move][0]}`, e.timed_out ? "No answer in time, moving on" : `You chose: ${MOVES[e.move][1]}`)));
    return;
  }
  if (e.type === "confirm") {
    call.mind.replaceChildren(el("p", { className: "why" }, ...two(`साफ़ हाँ? ${Math.round(e.p * 100)}%`,
      `Prism: ${Math.round(e.p * 100)}% sure the shop said a clear yes. Booking needs 80% and no new amount.`)));
    return;
  }
  if (e.type === "call_end") {
    call.over = true;
    return setState(call, e.result, { shortlisted: "liked", booked: "booked" }[e.result] || "dropped");
  }
  if (e.type === "choice") {
    const best = run.calls[e.order[0]];
    return title([`सबसे अच्छी: ${best.shop}। वापस फ़ोन कर रहा हूँ`, "Best quote picked. Calling back to confirm."]);
  }
  if (e.type === "done") return wait(1600).then(() => finish(e));
}

/* ---------- the end ---------- */
const took = (s) => (s < 60 ? [`${dev(s)} सेकंड`, `${s} seconds`] : [`${dev(Math.round(s / 60))} मिनट`, `${Math.round(s / 60)} min`]);
function finish(e) {
  stopSound();
  run.over = true;
  const again = el("button", { className: "plain", type: "button", onclick: () => { stopSound(); run = null; show("home"); } }, ...two("नया काम", "Another chore"));
  const listen = el("button", { className: "plain", type: "button", onclick: () => { stopSound(); playUrl(audioUrl(e.summary.line), true); } }, ...two("सुनिए", "Hear the summary"));
  const look = el("button", { className: "plain", type: "button", onclick: () => { document.body.dataset.screen = "calls"; $("done").hidden = true; $("calls").hidden = false; } }, ...two("बातचीत देखिए", "Read the calls"));
  show("done");
  if (!e.booked) {
    $("done-title").textContent = "बात नहीं बनी";
    $("done-title-en").textContent = "Nothing was booked";
    $("done-body").replaceChildren(el("p", { className: "none" }, ...(e.error ? two(...ERRORS[e.error === "budget" ? "budget" : "other"]) : two(e.summary.hi, e.summary.en))));
    $("done-actions").replaceChildren(look, again);
    return;
  }
  const b = e.booked;
  const saved = run.first[b.shop_id] - b.total;
  $("pad").classList.add("torn");
  $("done-title").textContent = "हो गया। आज ही।";
  $("done-title-en").textContent = "Done. Today, not tomorrow.";
  $("done-body").replaceChildren(el("div", { className: "ticket" },
    el("p", { className: "total" }, `₹${dev(b.total)}`),
    el("h3", {}, ...two(b.shop, `${b.shop_en}, ₹${b.total} in total`)),
    el("p", {}, ...two(b.slot, b.slot_en)),
    saved > 0 && el("p", { className: "saved" }, ...two(`पहले दाम से ₹${saved} कम`, `₹${saved} below this shop's first price`)),
    el("p", { className: "saved" }, ...two(...tally(e)))),
    el("p", { className: "simulated" }, ...two("यह demo booking है। दुकान असली नहीं है।", "This is a demo booking with a simulated shop.")));
  const ics = !run.recorded && el("a", { className: "button green", href: `/api/jobs/${run.id}/booking.ics` }, ...two("कैलेंडर में डालो", "Add to calendar"));
  $("done-actions").replaceChildren(...[ics, listen, look, again].filter(Boolean));
  poster(e).then((file) => {
    const src = URL.createObjectURL(file);
    $("done-body").append(el("img", { className: "poster", src, alt: tally(e)[0], width: 300, height: 375 }));
    $("done-actions").prepend(el("button", { className: "ink", type: "button", onclick: () => share(file) }, ...two("शेयर करो", "Share this card")));
  });
  $("status").textContent = `${e.summary.hi} ${e.summary.en}`;
  playUrl(audioUrl(e.summary.line), true);
}
function tally(e) {
  const [hi, en] = took(e.seconds);
  return e.days_postponed ? [`${dev(e.days_postponed)} दिन टाला। ${hi} में हो गया।`, `Put off for ${e.days_postponed} days. Done in ${en}.`]
    : [`${hi} में हो गया।`, `Done in ${en}.`];
}

/* ---------- you be the shopkeeper ---------- */
let game = null;
const part = (name) => { for (const id of ["brief", "incoming", "talk", "reveal"]) $(id).hidden = id !== name; };
function shopTitle(hi, en) {
  $("shop-title").textContent = hi;
  $("shop-title-en").textContent = en;
  $("status").textContent = `${hi}. ${en}`;
}
function openShop() {
  stopSound();
  run = game = null;
  show("shop");
  part("brief");
  shopTitle("दुकानदार आप बनिए", "You be the shopkeeper");
}
let bell = null;
function ringBell() { // an Indian ringback: 0.4 on, 0.2 off, 0.4 on, 2 off
  const ctx = new AudioContext(), volume = ctx.createGain();
  volume.gain.value = 0;
  volume.connect(ctx.destination);
  for (const hz of [400, 450]) { const o = ctx.createOscillator(); o.frequency.value = hz; o.connect(volume); o.start(); }
  for (let t = 0; t < 45; t += 3) for (const [at, v] of [[0, 0.12], [0.4, 0], [0.6, 0.12], [1, 0]]) volume.gain.setValueAtTime(v, ctx.currentTime + t + at);
  bell = () => { bell = null; ctx.close(); };
}
function ring() {
  part("incoming");
  shopTitle("फ़ोन बज रहा है", "Your phone is ringing");
  ringBell();
  $("pick-up").focus({ preventScroll: true });
}
async function pickUp() {
  bell?.();
  let id;
  try { id = (await post("/api/game", {})).job_id; } catch (e) { return notice(e.message); }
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
  $("talk-lines").append(el("div", { className: `line ${e.who}` }, el("b", {}, e.who === "kal" ? "कल" : "आप"), e.text, e.en && el("small", { lang: "en" }, e.en)));
  $("talk-lines").scrollTop = $("talk-lines").scrollHeight;
  if (e.who !== "kal") return;
  shopTitle("कल बोल रहा है", "Kal is talking");
  run = null;
  await playUrl(audioUrl(e.line), true);
}
function yourTurn(yes) {
  for (const id of ["talk-mic", "talk-text", "talk-send"]) $(id).disabled = !yes;
  if (yes) { shopTitle("अब आप बोलिए", "Your turn: price and time"); $("talk-mic").focus({ preventScroll: true }); }
  else shopTitle("कल सोच रहा है", "Kal is thinking");
}
async function answerKal({ audio, text }) {
  const form = new FormData();
  if (audio) form.append("audio", audio, "answer");
  else form.append("text", text);
  try {
    await api(`/api/game/${game.id}/speak`, { method: "POST", body: form });
    $("talk-text").value = "";
    $("notice").hidden = true;
  } catch (e) { return notice(e.message); }
  yourTurn(false);
  return true; // keep the mic locked until Kal has answered
}
const WINNERS = {
  you: ["आप जीते!", "You won the haggle"], kal: ["कल जीत गया!", "Kal won the haggle"],
  tie: ["बराबरी!", "A perfect tie"], nobody: ["सौदा नहीं हुआ", "No deal, so nobody won"],
};
async function reveal(me, fresh) {
  for (const e of fresh) await hear(me, e);
  if (me !== game) return;
  const { events } = await api(`/api/game/${me.id}`);
  const end = events.at(-1);
  if (end.error) { part("reveal"); $("reveal").replaceChildren(el("button", { className: "plain", type: "button", onclick: openShop }, ...two("फिर से", "Try again"))); return notice(end.error); }
  shopTitle(...WINNERS[end.winner]);
  const row = (hi, en, amount, css) => el("div", {}, el("dt", {}, ...two(hi, en)), el("dd", { className: css || "" }, `₹${dev(amount)}`));
  const room = end.budget - end.cost;
  const pct = (n) => `${Math.max(0, Math.min(100, (n / room) * 100))}%`;
  const scale = el("div", { className: "split" }, el("i"));
  if (end.total) scale.firstChild.style.width = pct(end.total - end.cost);
  const thoughts = events.filter((e) => e.type === "decision").map((e) => el("div", { className: "phone" }, el("div", { className: "mind" }, bars(e))));
  $("reveal").replaceChildren(
    el("dl", { className: "facts tally" },
      row("कल का राज़: बजट", "Kal's secret budget", end.budget, "secret"),
      end.total && row("आपका सौदा", "Your deal", end.total),
      row("आपका ख़र्चा", "Your cost", end.cost)),
    end.total ? el("div", { className: "share" }, scale, el("p", {}, ...two(
      end.total < end.cost ? `घाटे का सौदा! आपके ₹${end.cost - end.total} गए।` : `₹${room} में से ₹${end.total - end.cost} आपके, ₹${end.budget - end.total} कल के।`,
      end.total < end.cost ? `You sold below cost and lost ₹${end.cost - end.total}.` : `Of the ₹${room} in play, you kept ₹${end.total - end.cost} and Kal saved ₹${end.budget - end.total}.`)))
      : el("p", { className: "none" }, ...two("कल दूसरी दुकान पर चला गया।", "Kal went to another shop.")),
    el("div", { className: "actions" },
      el("button", { className: "red", type: "button", onclick: openShop }, ...two("एक बार और", "Play again")),
      el("button", { className: "plain", type: "button", onclick: () => { game = null; stopSound(); show("home"); } }, ...two("मेरा काम करवाओ", "Get my own chore done"))),
    thoughts.length && el("h3", { className: "inside" }, ...two("कल क्या सोच रहा था", "What Kal was thinking, turn by turn")),
    ...(thoughts.length ? [el("div", { className: "phones" }, thoughts)] : []));
  part("reveal");
  scrollTo(0, 0);
  game = null;
}

/* ---------- reminders: the list and the clock live in this browser ---------- */
const MINUTE = 60e3;
let reminders = [];
try { reminders = JSON.parse(localStorage.reminders || "[]").filter((r) => r.until > Date.now()); } catch { /* storage is blocked: they last until the page closes */ }
let due = null; // the reminder Kal is standing there with
function keepReminders() {
  try { localStorage.reminders = JSON.stringify(reminders); } catch { /* same */ }
  const clock = (t) => new Date(t).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
  $("reminders").replaceChildren(...reminders.map((r) => el("li", {},
    el("span", {}, ...two(`${r.label.hi}: ${r.when.hi}`, `${r.label.en}, ${r.when.en}. Next at ${clock(r.next)}`)),
    el("button", { className: "plain", type: "button", onclick: () => comeWith(r) }, ...two("अभी सुनाओ", "Hear it now")),
    el("button", { className: "plain", type: "button", onclick: () => forget(r) }, ...two("हटाओ", "Remove")))));
}
function forget(r) {
  reminders = reminders.filter((x) => x !== r);
  if (due === r) goBack();
  keepReminders();
}
function openReminders() {
  stopSound();
  run = game = null;
  show("remind");
  $("when").hidden = true;
  keepReminders();
}
async function remindMe({ audio, text }) {
  const form = new FormData();
  if (audio) form.append("audio", audio, "reminder");
  else form.append("text", text);
  mood("think");
  let r;
  try { r = await api("/api/remind", { method: "POST", body: form }); } catch (e) { return notice(e.message); } finally { mood(); }
  $("notice").hidden = true;
  $("when").hidden = Boolean(r.when);
  $("remind-text").value = r.when ? "" : r.said;
  if (!r.when) {
    $("when-chips").replaceChildren(...IDEAS.when.map(([hi, en]) => chip(hi, en, `${r.said}, ${hi}`)));
    return $("when-chips").firstChild.focus();
  }
  const now = Date.now();
  reminders.push({ label: r.label, when: r.when, lines: r.lines, every: r.every, next: now + r.first_in * 1000, until: now + r.until_in * 1000, turn: 0 });
  keepReminders();
  $("status").textContent = `${r.okay.hi} ${r.okay.en}`;
  if (window.Notification?.permission === "default") Notification.requestPermission();
  run = null;
  playUrl(audioUrl(r.okay.line), true);
}
/** Kal turns up with a reminder. Until it is answered he comes again, and complains a little. */
function comeWith(r, ignored) {
  stopSound();
  due = r;
  const line = r.lines[ignored ? 2 : r.turn++ % 2];
  $("visit-line").replaceChildren(...two(line.hi, line.en));
  $("status").textContent = `${line.hi} ${line.en}`;
  visit(false);
  if (document.hidden && window.Notification?.permission === "granted") {
    try { new Notification(line.hi, { body: line.en, icon: "/static/icon.svg", tag: "kal" }).onclick = () => window.focus(); } catch { /* Android has no page notifications */ }
  }
  playUrl(`/api/audio/${line.line}`, true);
}
function goBack() {
  due = null;
  stopSound();
  leave();
}
function checkReminders() {
  const now = Date.now();
  const r = reminders.find((x) => x.next <= now && x.next <= x.until);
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
  when: [["हर घंटे", "every hour"], ["30 मिनट बाद", "in 30 minutes"], ["शाम 6 बजे", "at 6 pm"]],
  what: [["हर घंटे पानी पीना है", "Water, every hour"], ["10 मिनट बाद गैस बंद करनी है", "Gas off, in 10 minutes"], ["रात 9 बजे माँ को फ़ोन", "Call Mum at 9 pm"]],
};
const chip = (hi, en, text) => el("button", { className: "plain", type: "button", onclick: (e) => busy(e.currentTarget, () => remindMe({ text })) }, ...two(hi, en));

/* ---------- share card: the real numbers of this run, drawn as a picture ---------- */
async function poster(e) {
  await document.fonts.ready;
  const c = el("canvas", { width: 1080, height: 1350 });
  const g = c.getContext("2d");
  const text = (t, x, y, size, color, weight = 800, align = "center", font = "Baloo 2") => {
    g.textAlign = align; g.fillStyle = color;
    do g.font = `${weight} ${size}px "${font}", Mukta, sans-serif`; while (g.measureText(t).width > 920 && (size -= 4) > 20);
    g.fillText(t, x, y);
  };
  g.fillStyle = "#F6F6F1"; g.fillRect(0, 0, 1080, 1350);
  g.fillStyle = "#FFF"; g.fillRect(50, 50, 980, 1130);
  g.fillStyle = "#0B7A3B"; g.fillRect(50, 50, 980, 130);
  const day = (key) => document.querySelector(`[data-${key}=today]`).textContent;
  text(day("month"), 90, 138, 64, "#FFF", 700, "left");
  text(day("year"), 990, 138, 64, "#FFF", 700, "right");
  text("आज", 540, 540, 330, "#0B7A3B");
  const [hi] = took(e.seconds);
  const days = e.days_postponed;
  text(days ? `${dev(days)} दिन टाला।` : "आज नहीं टाला।", 540, 760, 104, "#1A1A1A");
  text(`${hi} में हो गया।`, 540, 890, 104, "#D3231B");
  text(`${current.task.job} · ₹${dev(e.booked.total)}`, 540, 1010, 60, "#1A1A1A", 700);
  text(`${days ? `Put off ${days} days. ` : ""}Done in ${took(e.seconds)[1]}.`, 540, 1090, 38, "#5C5C56", 400, "center", "Mukta");
  g.strokeStyle = "#1A1A1A"; g.lineWidth = 4; g.strokeRect(50, 50, 980, 1130);
  text("कल करेंगे? कल कर देगा।", 540, 1262, 60, "#1A1A1A");
  text("Kal, demo with simulated shops", 540, 1314, 32, "#5C5C56", 400, "center", "Mukta");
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
paintCalendar();
setupMic(document.querySelector('[data-mic="note"]'), (audio) => understand({ audio }));
setupMic(document.querySelector('[data-mic="reply"]'), (audio) => understand({ audio, reply: true }));
setupMic(document.querySelector('[data-mic="plea"]'), (audio) => plead({ audio }));
$("skip-court").onclick = $("after-court").onclick = () => { stopSound(); showCard(); };
setupMic($("talk-mic"), (audio) => answerKal({ audio }));
$("talk-form").onsubmit = (e) => { e.preventDefault(); answerKal({ text: $("talk-text").value }); };
setupMic(document.querySelector('[data-mic="remind"]'), (audio) => remindMe({ audio }));
$("remind-form").onsubmit = (e) => { e.preventDefault(); busy(e.submitter, () => remindMe({ text: $("remind-text").value })); };
$("ideas").append(...IDEAS.what.map(([hi, en]) => chip(hi, en, hi)));
$("open-remind").onclick = openReminders;
$("leave-remind").onclick = () => { stopSound(); show("home"); };
setInterval(checkReminders, 1000);
$("be-shop").onclick = openShop;
$("ready").onclick = ring;
$("pick-up").onclick = (e) => busy(e.currentTarget, pickUp);
$("decline").onclick = () => { bell?.(); show("home"); };
async function busy(button, work) {
  button.disabled = true;
  try { await work(); } finally { button.disabled = false; }
}
$("type-form").onsubmit = (e) => { e.preventDefault(); busy(e.submitter, () => understand({ text: $("type-text").value })); };
$("plea-form").onsubmit = (e) => { e.preventDefault(); busy(e.submitter, () => plead({ text: $("plea-text").value })); };
$("reply-form").onsubmit = (e) => { e.preventDefault(); busy(e.submitter, () => understand({ text: $("reply-text").value, reply: true })); };
$("run-sample").onclick = (e) => busy(e.currentTarget, () => understand({ text: SAMPLE }));
$("play-recorded").onclick = (e) => busy(e.currentTarget, replay);
$("budget").oninput = consent;
$("go-form").onsubmit = (e) => {
  e.preventDefault();
  busy(e.submitter, async () => {
    const budget = Number($("budget").value) || null;
    try { await post(`/api/jobs/${current.job_id}/start`, { budget_inr: budget, name: $("name").value }); } catch (err) { return notice(err.message); }
    startRun(current.job_id, false);
    follow();
  });
};
