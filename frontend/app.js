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
  // Calling cancel() right before speak() can make Chrome drop the new utterance.
  if (speechSynthesis.speaking || speechSynthesis.pending) speechSynthesis.cancel();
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

const LISTEN_WINDOW_MS = 12000; // how long to wait for the first word before giving up
const FATAL_ERRORS = new Set(["not-allowed", "service-not-allowed", "audio-capture"]);

// Chrome's recognizer often ends by itself a moment after starting ("no-speech",
// "network", or no reason at all). If that happens before the user has said
// anything, start a fresh recognizer and keep waiting, up to LISTEN_WINDOW_MS.
function listen() {
  return new Promise((resolve) => {
    const startedAt = Date.now();
    let finalText = "";
    let interimText = "";
    let silenceTimer = null;
    let settled = false;
    let restarts = 0;

    // `override` lets a button answer for the user (e.g. "repeat").
    const finish = (override) => {
      if (settled) return;
      settled = true;
      clearTimeout(silenceTimer);
      submitNow = null;
      try { recognizer.stop(); } catch (_) {}
      // Words still marked "interim" are part of the answer too: the silence
      // timer can fire before Chrome has finalised the last phrase.
      const heard = (finalText + interimText).trim();
      debug(`answer ${heard ? `"${heard.slice(0, 40)}"` : "(empty)"} after ${Date.now() - startedAt}ms, restarts=${restarts}`);
      resolve(typeof override === "string" ? override : heard);
    };
    submitNow = finish;

    const startRecognizer = () => {
      recognizer = new Recognition();
      recognizer.lang = "en-IN";
      recognizer.continuous = true;      // keep listening through short pauses
      recognizer.interimResults = true;  // show words as they are recognised

      recognizer.onresult = (event) => {
        interimText = "";
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const piece = event.results[i][0].transcript;
          if (event.results[i].isFinal) finalText += piece + " ";
          else interimText += piece;
        }
        $("live").textContent = (finalText + interimText).trim();
        clearTimeout(silenceTimer);
        silenceTimer = setTimeout(finish, SILENCE_MS);
      };
      recognizer.onerror = (e) => {
        debug(`recognizer error: ${e.error}`);
        if (FATAL_ERRORS.has(e.error)) {
          alert("Chrome can't use the microphone (" + e.error + "). Allow the microphone for this site and reload.");
          finish();
        }
        // Other errors (no-speech, network, aborted) are followed by onend.
      };
      recognizer.onend = () => {
        if (settled) return;
        const heardSomething = (finalText + interimText).trim().length > 0;
        if (heardSomething) {
          // Ended mid-answer: keep what we have and let the silence timer, or
          // this, close the answer.
          finish();
        } else if (Date.now() - startedAt < LISTEN_WINDOW_MS) {
          restarts += 1;
          debug(`recognizer ended early, restarting (${restarts})`);
          setTimeout(() => { if (!settled) startRecognizer(); }, 250);
        } else {
          finish();
        }
      };
      recognizer.start();
    };

    $("live").textContent = "";
    setState("Listening");
    startRecognizer();
  });
}

function debug(message) {
  console.log("[whychain]", message);
  $("debug").textContent = message;
}

// ---------- the conversation loop ----------

async function turn(say) {
  addLog("coach", say);
  await speak(say);
  if (finished) return;
  // Let the last syllable leave the speakers before the mic opens, so the
  // coach doesn't hear itself.
  await new Promise((r) => setTimeout(r, 400));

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
