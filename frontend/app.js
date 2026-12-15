// Voice loop: speak the coach's line, record one answer, upload it, repeat.
//
// Speaking uses the browser's speechSynthesis. Listening does NOT use the
// browser's SpeechRecognition: in testing, Chrome's recognizer kept stopping a
// moment after it started. Instead we record raw audio from the microphone,
// decide when the answer is over by watching the volume, and upload a WAV file
// that the backend transcribes with Gemini.
//
// We never record while the coach is speaking, so its own voice isn't captured.

const SILENCE_MS = 3000;        // this much quiet after speech ends the answer
const LISTEN_WINDOW_MS = 12000; // give up if no speech starts within this time
const MAX_ANSWER_MS = 90000;    // hard cap on one answer
const MAX_EMPTY_TURNS = 2;      // after this many silent turns, pause until a tap
const TARGET_RATE = 16000;      // speech models need no more than 16 kHz mono

const $ = (id) => document.getElementById(id);

let sessionId = null;
let finished = false;
let emptyTurns = 0;
let submitNow = null; // set while recording; calling it ends the answer early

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
    const guard = setTimeout(resolve, 2000 + sentence.length * 90);
    u.onend = u.onerror = () => { clearTimeout(guard); resolve(); };
    speechSynthesis.speak(u);
  })), Promise.resolve());
}

// ---------- the microphone ----------

let audioCtx = null;
let onAudio = null; // receives each block of samples while recording

// Opened once, on the Start click (browsers only allow audio after a user gesture).
async function openMic() {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  });
  audioCtx = new AudioContext();
  await audioCtx.resume();
  const source = audioCtx.createMediaStreamSource(stream);
  // ScriptProcessorNode is deprecated but works in every browser without a
  // separate worklet file; 4096 samples is about 85 ms at 48 kHz.
  const processor = audioCtx.createScriptProcessor(4096, 1, 1);
  processor.onaudioprocess = (e) => { if (onAudio) onAudio(e.inputBuffer.getChannelData(0)); };
  source.connect(processor);
  processor.connect(audioCtx.destination); // Chrome only runs the processor when it is connected
}

function rms(samples) {
  let sum = 0;
  for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
  return Math.sqrt(sum / samples.length);
}

// Records one answer. Resolves with { wav } (a Blob, or null if nobody spoke)
// or { override } when a button answered instead ("repeat").
function record() {
  return new Promise((resolve) => {
    const startedAt = Date.now();
    const chunks = [];
    let noiseFloor = 0;
    let speechChunk = -1; // index of the first loud chunk
    let lastLoudAt = 0;
    let settled = false;

    const finish = (override) => {
      if (settled) return;
      settled = true;
      onAudio = null;
      submitNow = null;
      meter(0);
      if (typeof override === "string") return resolve({ override });
      if (speechChunk < 0) {
        debug(`no speech heard in ${Date.now() - startedAt} ms (noise floor ${noiseFloor.toFixed(3)})`);
        return resolve({ wav: null });
      }
      // Keep ~0.5 s before the first loud chunk so the first word isn't clipped.
      const kept = chunks.slice(Math.max(0, speechChunk - 6));
      const wav = encodeWav(kept, audioCtx.sampleRate);
      debug(`recorded ${((Date.now() - startedAt) / 1000).toFixed(1)} s, uploading ${(wav.size / 1024).toFixed(0)} KB`);
      resolve({ wav });
    };
    submitNow = finish;

    onAudio = (block) => {
      chunks.push(new Float32Array(block));
      const level = rms(block);
      const now = Date.now();
      // The first ~300 ms tell us how loud the room is when nobody is talking.
      if (now - startedAt < 300) { noiseFloor = Math.max(noiseFloor, level); return; }
      const threshold = Math.min(0.05, Math.max(0.012, noiseFloor * 2.5));
      meter(level / threshold);
      if (level > threshold) {
        if (speechChunk < 0) speechChunk = chunks.length - 1;
        lastLoudAt = now;
      }
      if (speechChunk < 0 && now - startedAt > LISTEN_WINDOW_MS) return finish();
      if (speechChunk >= 0 && now - lastLoudAt > SILENCE_MS) return finish();
      if (now - startedAt > MAX_ANSWER_MS) return finish();
    };

    $("live").textContent = "Listening… answer out loud";
    setState("Listening");
  });
}

// Float32 blocks at the mic's rate -> 16 kHz mono 16-bit WAV.
function encodeWav(chunks, inputRate) {
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const input = new Float32Array(total);
  let offset = 0;
  for (const c of chunks) { input.set(c, offset); offset += c.length; }

  const ratio = inputRate / TARGET_RATE;
  const outLength = Math.floor(total / ratio);
  const buffer = new ArrayBuffer(44 + outLength * 2);
  const view = new DataView(buffer);
  const writeStr = (pos, s) => [...s].forEach((ch, i) => view.setUint8(pos + i, ch.charCodeAt(0)));

  writeStr(0, "RIFF"); view.setUint32(4, 36 + outLength * 2, true); writeStr(8, "WAVE");
  writeStr(12, "fmt "); view.setUint32(16, 16, true); view.setUint16(20, 1, true); // PCM
  view.setUint16(22, 1, true); view.setUint32(24, TARGET_RATE, true);              // mono, rate
  view.setUint32(28, TARGET_RATE * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  writeStr(36, "data"); view.setUint32(40, outLength * 2, true);

  // Downsample by averaging each window of input samples.
  for (let i = 0; i < outLength; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(total, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = start; j < end; j++) sum += input[j];
    const sample = Math.max(-1, Math.min(1, sum / Math.max(1, end - start)));
    view.setInt16(44 + i * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
  }
  return new Blob([buffer], { type: "audio/wav" });
}

// ---------- the conversation loop ----------

async function turn(say) {
  addLog("coach", say);
  await speak(say);
  if (finished) return;
  // Let the last syllable leave the speakers before recording starts.
  await new Promise((r) => setTimeout(r, 400));

  const recorded = await record();
  if (finished) return;
  let reply;

  if (recorded.override) {
    addLog("you", recorded.override);
    reply = await sendText(recorded.override);
  } else if (!recorded.wav) {
    emptyTurns += 1;
    if (emptyTurns >= MAX_EMPTY_TURNS) {
      setState("Paused");
      $("live").textContent = "Didn't hear anything. Check your mic, then tap to answer.";
      $("tap-to-answer").hidden = false;
      return;
    }
    reply = await sendText("");
  } else {
    emptyTurns = 0;
    setState("Transcribing");
    $("live").textContent = "Got it, checking your answer…";
    reply = await sendAudio(recorded.wav);
    addLog("you", reply.transcript || "(couldn't make out any words)");
  }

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
  $("start").disabled = true;
  try {
    await openMic();
  } catch (err) {
    $("start").disabled = false;
    alert("WhyChain needs your microphone. Allow it for this site (and for Chrome in System Settings > Privacy > Microphone), then try again.");
    debug(`mic error: ${err.name}`);
    return;
  }
  const subjects = [...document.querySelectorAll("input[name=subject]:checked")].map((el) => el.value);
  const started = await postJson("/api/sessions", { subjects });
  sessionId = started.session_id;
  $("setup").hidden = true;
  $("session").hidden = false;
  showProgress(started.progress);
  turn(started.say);
}

// ---------- talking to the backend ----------

function sendText(transcript) {
  return postJson(`/api/sessions/${sessionId}/answer`, { transcript });
}

async function sendAudio(wav) {
  const form = new FormData();
  form.append("audio", wav, "answer.wav");
  const response = await fetch(`/api/sessions/${sessionId}/answer-audio`, { method: "POST", body: form });
  if (response.ok) return response.json();
  // Transcription failed or the recording was rejected: ask the same question again.
  debug(`upload failed: ${response.status}`);
  const reply = await sendText("");
  return { ...reply, transcript: "" };
}

async function postJson(path, body) {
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

// ---------- helpers ----------

function setState(text) { $("state").textContent = text; }

function meter(fraction) {
  $("meter-fill").style.width = `${Math.min(100, Math.round(fraction * 60))}%`;
}

function debug(message) {
  console.log("[whychain]", message);
  $("debug").textContent = message;
}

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

if (!navigator.mediaDevices || !window.speechSynthesis || !window.AudioContext) {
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
  const reply = await sendText("repeat");
  turn(reply.say);
};
$("end").onclick = () => {
  finished = true;
  speechSynthesis.cancel();
  if (submitNow) submitNow("");
  location.href = `/report/${sessionId}`;
};

fetch("/api/config").then((r) => r.json()).then((c) => {
  $("grader").textContent = `Grader: ${c.grader}`;
  if (!c.voice) {
    $("unsupported").textContent = "Voice answers need a Gemini key: add GEMINI_API_KEY to backend/.env and restart the server.";
    $("unsupported").hidden = false;
    $("start").disabled = true;
  }
});
