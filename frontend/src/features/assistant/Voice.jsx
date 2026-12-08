import {useEffect, useRef, useState} from "react";
import {Mic, Volume2} from "lucide-react";
import {assistantVoice} from "../../services/api";

const rate = 16000;
const seconds = 20;
const requestVoice = (path, options) => assistantVoice(path, options);
const errors = {
  VOICE_MODEL_UNAVAILABLE: "Local speech model unavailable. Check the voice model setup.",
  VOICE_BUSY: "The speech model is busy. Try again.",
  NO_SPEECH_DETECTED: "No speech detected. Try again.",
  NO_SPEAKABLE_TEXT: "This text has no words the selected voice can read.",
  INVALID_VOICE_CLIP: "Record between a quarter of a second and 20 seconds.",
  VOICE_TEXT_TOO_LONG: "This answer is too long for local playback.",
};
function message(error) {
  return errors[error.code] || (error.name === "NotAllowedError" ? "Microphone access was denied." : error.message);
}

async function encodeClip(blob) {
  const context = new OfflineAudioContext(1, 1, rate);
  const decoded = await context.decodeAudioData(await blob.arrayBuffer());
  const mono = new OfflineAudioContext(1, Math.min(decoded.length, seconds * rate), rate);
  const source = mono.createBufferSource();
  source.buffer = decoded;
  source.connect(mono.destination);
  source.start();
  const samples = (await mono.startRendering()).getChannelData(0);
  const bytes = new ArrayBuffer(samples.length * 2);
  const view = new DataView(bytes);
  samples.forEach((sample, i) => view.setInt16(i * 2, Math.round(Math.max(-1, Math.min(1, sample)) * 32767), true));
  return new Blob([bytes], {type:"application/octet-stream"});
}

function releaseMic(job) {
  clearTimeout(job.timer);
  if (job.recorder?.state === "recording") job.recorder.stop();
  job.stream?.getTracks().forEach(track => track.stop());
}

export function VoiceInput({language="en", draft, setDraft, limit, call=requestVoice}) {
  const active = useRef(null), latest = useRef(draft);
  const [phase, setPhase] = useState("idle"), [status, setStatus] = useState("");
  useEffect(() => {latest.current = draft;}, [draft]);
  useEffect(() => () => {
    const job = active.current;
    active.current = null;
    if (job) {job.controller.abort(); releaseMic(job);}
  }, []);

  async function start() {
    if (active.current) return;
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder || !window.OfflineAudioContext) {
      setStatus("Microphone recording needs a supported browser on localhost or HTTPS."); return;
    }
    const job = {controller:new AbortController()};
    active.current = job;
    setPhase("starting"); setStatus("Waiting for microphone…");
    const finish = () => { if (active.current === job) {active.current = null; setPhase("idle");} };
    try {
      job.stream = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1}, video:false});
      if (active.current !== job) {releaseMic(job); return;}
      const recorder = new MediaRecorder(job.stream), chunks = [];
      job.recorder = recorder;
      recorder.ondataavailable = event => {if (event.data.size) chunks.push(event.data);};
      recorder.onerror = () => {
        if (active.current === job) {setStatus("Recording failed. Try again."); finish(); releaseMic(job);}
      };
      recorder.onstop = async () => {
        releaseMic(job);
        if (active.current !== job) return;
        setPhase("processing"); setStatus("Transcribing on this machine…");
        try {
          const body = await encodeClip(new Blob(chunks, {type:recorder.mimeType}));
          if (active.current !== job) return;
          const result = await call("voice/"+language+"/transcribe", {body, signal:job.controller.signal});
          if (active.current !== job) return;
          const text = [latest.current.trimEnd(), result.text.trim()].filter(Boolean).join(" ");
          if (text.length > limit) throw new Error("Question too long. Shorten the draft or record a shorter question.");
          setDraft(text); setStatus("Review the transcript, then send your question.");
        } catch (e) {if (active.current === job) setStatus(message(e));}
        finally {finish();}
      };
      recorder.start();
      job.timer = setTimeout(() => releaseMic(job), seconds * 1000);
      setPhase("recording"); setStatus("Listening · 20-second limit");
    } catch (e) {
      if (active.current === job) setStatus(message(e));
      releaseMic(job); finish();
    }
  }
  return <div className="assistant-voice">
    <button type="button" className="button" disabled={phase==="starting" || phase==="processing"}
      onClick={() => phase==="recording" ? releaseMic(active.current) : start()}>
      <Mic size={15} aria-hidden="true"/> {phase==="recording" ? "Stop recording" : "Record question"}
    </button> <small role="status">{status}</small>
  </div>;
}

export function VoiceReply({text, language="en", call=requestVoice}) {
  const current = useRef(null);
  const [busy, setBusy] = useState(false), [status, setStatus] = useState("");
  function dispose() {
    const job = current.current;
    current.current = null;
    if (!job) return;
    job.controller.abort();
    job.player?.pause();
    if (job.url) URL.revokeObjectURL(job.url);
  }
  useEffect(() => dispose, [text, language]);
  async function play() {
    if (current.current) {dispose(); setBusy(false); setStatus(""); return;}
    const job = {controller:new AbortController()};
    current.current = job; setBusy(true); setStatus("Preparing audio…");
    try {
      // Break at words so even a long answer can be heard in full.
      const chunks = text.match(/.{1,350}(?:\s+|$)|\S{1,350}/gs) || [];
      for (const chunk of chunks) {
        const audio = await call("voice/"+language+"/speak", {body:{text:chunk.trim()}, audio:true, signal:job.controller.signal});
        if (current.current !== job) return;
        job.url = URL.createObjectURL(audio);
        const player = new Audio(job.url);
        job.player = player;
        await new Promise((resolve, reject) => {
          player.onended = resolve;
          player.onerror = () => reject(new Error("Audio playback failed."));
          job.controller.signal.addEventListener("abort", resolve, {once:true});
          player.play().then(() => {if (current.current === job) setStatus("");}).catch(reject);
        });
        if (current.current !== job) return;
        URL.revokeObjectURL(job.url); job.url = null;
      }
    } catch (e) {if (current.current === job) setStatus(message(e));}
    finally {if (current.current === job) {dispose(); setBusy(false);}}
  }
  return <div className="assistant-voice"><button type="button" className="button" onClick={play}>
    <Volume2 size={15} aria-hidden="true"/> {busy ? "Stop playback" : "Listen to answer"}</button> <small role="status">{status}</small></div>;
}
