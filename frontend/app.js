// Voice loop: speak the coach's line, then listen for one answer, send it, repeat.
// The browser does both directions: speechSynthesis talks, SpeechRecognition listens.
// We never listen while speaking, so the coach's own voice is not transcribed.

const SILENCE_MS = 3000;      // a pause this long ends the answer
const MAX_EMPTY_TURNS = 2;    // after this many silent turns, stop and wait for a tap

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const $ = (id) => document.getElementById(id);

let sessionId = null;
let recognizer = null;
let finished = false;
let emptyTurns = 0;
let submitNow = null; // set while listening; calling it ends the answer early

// ---------- speaking ----------

function pickVoice() {
  const voices = speechSynthesis.getVoices();
  return voices.find((v) => v.lang === "en-IN")
      || voices.find((v) => v.lang.startsWith("en-"))
      || null;
}

// Chrome can cut off long utterances and sometimes never fires `onend`,
// so we speak sentence by sentence with a timeout per sentence.
function speak(text) {
  speechSynthesis.cancel();
  const sentences = text.match(/[^.?!]+[.?!]*/g) || [text];
  const voice = pickVoice();
  setState("Speaking");
  return sentences.reduce((chain, sentence) => chain.then(() => new Promise((resolve) => {
    const u = new SpeechSynthesisUtterance(sentence.trim());
    if (voice) u.voice = voice;
    u.lang = voice ? voice.lang : "en-IN";
    u.rate = 1.0;
    const guard = setTimeout(resolve, 2000 + sentence.length * 90);
    u.onend = u.onerror = () => { clearTimeout(guard); resolve(); };
    speechSynthesis.speak(u);
  })), Promise.resolve());
}

// ---------- listening ----------

function listen() {
  return new Promise((resolve) => {
    let finalText = "";
    let silenceTimer = null;
    let settled = false;

    recognizer = new Recognition();
    recognizer.lang = "en-IN";
    recognizer.continuous = true;      // keep listening through short pauses
    recognizer.interimResults = true;  // show words as they are recognised

    // `override` lets a button answer for the user (e.g. "repeat").
    const finish = (override) => {
      if (settled) return;
      settled = true;
      clearTimeout(silenceTimer);
      submitNow = null;
      try { recognizer.stop(); } catch (_) {}
      resolve(typeof override === "string" ? override : finalText.trim());
    };
    submitNow = finish;

    recognizer.onresult = (event) => {
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const piece = event.results[i][0].transcript;
        if (event.results[i].isFinal) finalText += piece + " ";
        else interim += piece;
      }
      $("live").textContent = (finalText + interim).trim();
      clearTimeout(silenceTimer);
      silenceTimer = setTimeout(finish, SILENCE_MS);
    };
    // Chrome ends recognition by itself after long silence or a network blip.
    recognizer.onend = () => finish();
    recognizer.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        alert("Microphone permission was denied. Allow the microphone for this site and reload.");
      }
      finish();
    };

    $("live").textContent = "";
    setState("Listening");
    recognizer.start();
  });
}

// ---------- the conversation loop ----------

async function turn(say) {
  addLog("coach", say);
  await speak(say);
  if (finished) return;

  const answer = await listen();
  if (!answer) {
    emptyTurns += 1;
    if (emptyTurns >= MAX_EMPTY_TURNS) {
      setState("Paused");
      $("tap-to-answer").hidden = false;
      return;
    }
  } else {
    emptyTurns = 0;
    addLog("you", answer);
  }

  setState("Thinking");
  const reply = await api(`/api/sessions/${sessionId}/answer`, { transcript: answer });
  showProgress(reply.progress);
  if (reply.done) {
    finished = true;
    addLog("coach", reply.say);
    await speak(reply.say);
    location.href = `/report/${sessionId}`;
    return;
  }
  return turn(reply.say);
}

async function start() {
  const subjects = [...document.querySelectorAll("input[name=subject]:checked")].map((el) => el.value);
  $("start").disabled = true;
  const started = await api("/api/sessions", { subjects });
  sessionId = started.session_id;
  $("setup").hidden = true;
  $("session").hidden = false;
  showProgress(started.progress);
  turn(started.say);
}

// ---------- helpers ----------

async function api(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    setState("Error");
    throw new Error(`${path} failed: ${response.status}`);
  }
  return response.json();
}

function setState(text) { $("state").textContent = text; }

function showProgress(p) {
  $("progress").textContent = `Question ${p.question} of ${p.of} · ${p.topic} · depth ${p.level}/${p.max_level}`;
}

function addLog(who, text) {
  const li = document.createElement("li");
  li.className = who;
  li.textContent = text;
  $("log").prepend(li);
}

// ---------- wiring ----------

if (!Recognition || !window.speechSynthesis) {
  $("unsupported").hidden = false;
  $("start").disabled = true;
}
speechSynthesis.getVoices(); // voices load asynchronously; ask early

$("start").onclick = start;
$("done-answering").onclick = () => submitNow && submitNow();
$("repeat").onclick = () => submitNow && submitNow("repeat");
$("tap-to-answer").onclick = async () => {
  $("tap-to-answer").hidden = true;
  emptyTurns = 0;
  const reply = await api(`/api/sessions/${sessionId}/answer`, { transcript: "repeat" });
  turn(reply.say);
};
$("end").onclick = () => {
  finished = true;
  speechSynthesis.cancel();
  if (recognizer) recognizer.abort();
  location.href = `/report/${sessionId}`;
};

fetch("/api/config").then((r) => r.json()).then((c) => { $("grader").textContent = `Grader: ${c.grader}`; });
