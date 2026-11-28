import {WIDTH, HEIGHT, makeTemplate, MatchDetector} from "./match-detector.js";

const video = document.querySelector("#match-video");
const side = document.querySelector("#match-side");
const start = document.querySelector("#match-start");
const stop = document.querySelector("#match-stop");
const undo = document.querySelector("#match-undo");
const status = document.querySelector("#match-status");
const canvas = document.createElement("canvas");
canvas.width = WIDTH;
canvas.height = HEIGHT;
const context = canvas.getContext("2d", {willReadFrequently: true});
const storageKey = "smash-tracker.match-results";
let results = [];
try {
  const saved = JSON.parse(localStorage.getItem(storageKey) || "[]");
  if (Array.isArray(saved)) results = saved.filter(result => result === "win" || result === "loss");
} catch {}

function renderCounts() {
  const wins = results.filter(result => result === "win").length;
  document.querySelector("#match-wins").textContent = wins;
  document.querySelector("#match-losses").textContent = results.length - wins;
  undo.disabled = results.length === 0;
}

function saveCounts() {
  renderCounts();
  try { localStorage.setItem(storageKey, JSON.stringify(results)); } catch {}
}

let stream;
let timer;
let templatePromise;
function loadTemplate() {
  templatePromise ??= (async () => {
    const image = new Image();
    image.src = "./gameset-template.png";
    await image.decode();
    const templateCanvas = document.createElement("canvas");
    templateCanvas.width = Math.round(image.width / 2);
    templateCanvas.height = Math.round(image.height / 2);
    const ctx = templateCanvas.getContext("2d");
    ctx.drawImage(image, 0, 0, templateCanvas.width, templateCanvas.height);
    return makeTemplate(ctx.getImageData(0, 0, templateCanvas.width, templateCanvas.height));
  })().catch(error => {
    templatePromise = null;
    throw error;
  });
  return templatePromise;
}

function stopCapture(message) {
  clearInterval(timer);
  const previous = stream;
  stream = undefined;
  previous?.getTracks().forEach(track => track.stop());
  video.srcObject = null;
  video.hidden = true;
  stop.disabled = true;
  start.disabled = false;
  side.disabled = false;
  status.textContent = message;
}

function monitor(template, ownSide) {
  const detector = new MatchDetector(template);
  let lastTime = -1;
  let lastState = "game";
  timer = setInterval(() => {
    if (video.readyState < 2 || video.currentTime === lastTime) return;
    lastTime = video.currentTime;
    const width = Math.min(video.videoWidth, video.videoHeight * WIDTH / HEIGHT);
    const height = Math.min(video.videoHeight, video.videoWidth * HEIGHT / WIDTH);
    context.drawImage(video, (video.videoWidth - width) / 2, (video.videoHeight - height) / 2,
      width, height, 0, 0, WIDTH, HEIGHT);
    const update = detector.update(context.getImageData(0, 0, WIDTH, HEIGHT).data, performance.now());
    if (update.side) {
      const won = update.side === ownSide;
      results.push(won ? "win" : "loss");
      saveCounts();
      status.textContent = won ? "勝ちを記録しました。監視を続けています。" : "負けを記録しました。監視を続けています。";
    } else if (update.missed) {
      status.textContent = "リザルトを判定できませんでした。次の試合を待っています。";
    } else if (update.state !== lastState && update.state === "result") {
      status.textContent = "GAMESETを検出しました。リザルトを待っています。";
    }
    lastState = update.state;
  }, 200);
}

start.addEventListener("click", async () => {
  start.disabled = true;
  side.disabled = true;
  status.textContent = "共有するウィンドウを選んでください。";
  let capture;
  try {
    capture = await navigator.mediaDevices.getDisplayMedia({video: {frameRate: {ideal: 15}}, audio: false});
    stream = capture;
    capture.getVideoTracks()[0].addEventListener("ended", () => {
      if (stream === capture) stopCapture("画面共有が終了しました。");
    }, {once: true});
    stop.disabled = false;
    video.srcObject = capture;
    video.hidden = false;
    await video.play();
    const template = await loadTemplate();
    if (stream !== capture) return;
    status.textContent = "監視中。GAMESETを待っています。";
    monitor(template, Number(side.value));
  } catch (error) {
    if (capture && stream !== capture) return;
    stopCapture(error.name === "NotAllowedError"
      ? "画面共有を開始できませんでした。もう一度押してウィンドウを選んでください。"
      : "映像または判定用画像を読み込めませんでした。画面共有をやり直してください。");
  }
});
stop.addEventListener("click", () => stopCapture("停止中"));
undo.addEventListener("click", () => {
  results.pop();
  saveCounts();
  status.textContent = "直前の判定を取り消しました。";
});
renderCounts();
if (!navigator.mediaDevices?.getDisplayMedia || !context) {
  start.disabled = true;
  status.textContent = "このブラウザでは画面共有を利用できません。WindowsのChromeまたはEdgeで開いてください。";
}
