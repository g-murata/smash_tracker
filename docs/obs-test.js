import {WIDTH, HEIGHT, makeTemplate, MatchDetector} from "./match-detector.js?v=match-gsp";
import {readBattlePower} from "./gsp-ocr.js?v=match-gsp";

const element = id => document.getElementById(id);
const form = element("connection");
const status = element("status");
const connect = element("connect");
const disconnect = element("disconnect");
const panel = element("capture-panel");
const scene = element("scene");
const capture = element("capture");
const preview = element("preview");
const playerSide = element("player-side");
const monitor = element("monitor");
const stopMonitorButton = element("stop-monitor");
const monitorStatus = element("monitor-status");
const undo = element("undo");
const readGsp = element("read-gsp");
const gspStatus = element("gsp-status");
const replayPanel = element("windows-replay");
const replayEnabled = element("replay-enabled");
const replayScene = element("replay-scene");
const fullReplay = element("full-replay");
const replayStatus = element("replay-status");
const bridgeKey = "smash-tracker.windows-bridge";
let bridge;
let bridgeReady = false;
let replayTransition = Promise.resolve();
let bridgeAddress = new URLSearchParams(location.hash.slice(1)).get("windows");
try {
  if (bridgeAddress) sessionStorage.setItem(bridgeKey, bridgeAddress);
  else bridgeAddress = sessionStorage.getItem(bridgeKey);
} catch {}
const bridgeParts = /^(\d{1,5})\.([a-f0-9]{64})$/.exec(bridgeAddress || "");
if (bridgeParts && Number(bridgeParts[1]) > 0 && Number(bridgeParts[1]) <= 65535) {
  bridge = {url: `http://127.0.0.1:${bridgeParts[1]}/api/replay`, token: bridgeParts[2]};
  if (location.hash) history.replaceState(null, "", location.pathname + location.search);
}

async function replayRequest(payload, options = {}) {
  const response = await fetch(bridge.url, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({...payload, token: bridge.token}),
    signal: AbortSignal.timeout(15000),
    ...options
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Windows版と通信できませんでした。");
  return data;
}

function queueReplay(action, current) {
  replayTransition = replayTransition.then(async () => {
    if (action === "start" && session !== current) return;
    try {
      await replayRequest(action === "start" ? {action, ...current.replaySettings} : {action});
      replayStatus.textContent = action === "start" ? "リプレイ保存を監視中です。" : "リプレイ監視を停止しました。";
    } catch (error) {
      replayStatus.textContent = `リプレイの${action === "start" ? "開始" : "停止"}に失敗しました。 ${error.message}`;
    }
  });
}

if (bridge) {
  replayPanel.hidden = false;
  replayEnabled.disabled = true;
  replayRequest({action: "status"}).then(data => {
    if (data.running && !session) return replayRequest({action: "stop"});
  }).then(() => {
    bridgeReady = true;
    replayEnabled.disabled = Boolean(session);
    replayStatus.textContent = "Windows版に接続しました。";
  }).catch(() => {
    replayEnabled.disabled = true;
    replayStatus.textContent = "Windows版に接続できません。SmashTracker.exeを開き直してください。";
  });
  window.addEventListener("pagehide", () => {
    if (session?.replaySettings) void replayRequest({action: "stop"}, {keepalive: true}).catch(() => {});
  });
}
let readingGsp = false;
let gspReadId = 0;
const overlayStatus = element("overlay-status");
const overlayUrl = element("overlay-url");
overlayUrl.value = new URL("./overlay.html", location.href).href;
const overlayPreview = element("overlay-preview");
const overlayFields = ["wins", "losses", "rate", "gsp", "style"];
const overlayKey = "smash-tracker.overlay-settings";
try {
  const saved = JSON.parse(localStorage.getItem(overlayKey) || "{}");
  for (const name of overlayFields) {
    const input = element("overlay-" + name);
    if (input.type === "checkbox" && typeof saved[name] === "boolean") input.checked = saved[name];
    if (name === "style" && saved.style === "transparent") input.value = saved.style;
  }
} catch {}

function overlayData() {
  const wins = results.filter(result => result === "win").length;
  const gsp = element("gsp-current").value.normalize("NFKC").replace(/[,\s]/g, "");
  const options = Object.fromEntries(overlayFields.map(name => {
    const input = element("overlay-" + name);
    return [name, input.type === "checkbox" ? input.checked : input.value];
  }));
  return {wins, losses: results.length - wins, gsp: options.gsp && /^\d{1,32}$/.test(gsp) ? gsp : "", options};
}

function updateOverlayPreview() {
  overlayPreview.contentWindow?.postMessage({type: "smashTrackerScore", ...overlayData()}, location.origin);
}

for (const name of overlayFields) {
  element("overlay-" + name).addEventListener("change", () => {
    try { localStorage.setItem(overlayKey, JSON.stringify(overlayData().options)); } catch {}
    updateOverlayPreview();
  });
}
overlayPreview.addEventListener("load", updateOverlayPreview);
element("overlay-settings").addEventListener("toggle", updateOverlayPreview);
element("gsp-current").addEventListener("input", updateOverlayPreview);
element("copy-overlay").addEventListener("click", async () => {
  const copyStatus = element("copy-status");
  try {
    await navigator.clipboard.writeText(overlayUrl.value);
    copyStatus.textContent = "オーバーレイURLをコピーしました。";
  } catch {
    overlayUrl.select();
    copyStatus.textContent = "URLを選択しました。Ctrl+Cでコピーできます。";
  }
});
const storageKey = "smash-tracker.obs-match-results";
let results = [];
try {
  const saved = JSON.parse(localStorage.getItem(storageKey) || "[]");
  if (Array.isArray(saved)) results = saved.filter(result => result === "win" || result === "loss");
} catch {}
function renderScore() {
  const wins = results.filter(result => result === "win").length;
  const losses = results.length - wins;
  element("wins").textContent = wins;
  element("losses").textContent = losses;
  element("win-minus").disabled = wins === 0;
  element("loss-minus").disabled = losses === 0;
  undo.disabled = results.length === 0;
  updateOverlayPreview();
}
function saveScore() {
  renderScore();
  try { localStorage.setItem(storageKey, JSON.stringify(results)); } catch {}
}
undo.addEventListener("click", () => {
  results.pop();
  saveScore();
});
for (const result of ["win", "loss"]) {
  element(result + "-plus").addEventListener("click", () => {
    results.push(result);
    saveScore();
  });
  element(result + "-minus").addEventListener("click", () => {
    const index = results.lastIndexOf(result);
    if (index === -1) return;
    results.splice(index, 1);
    saveScore();
  });
}
renderScore();

async function digest(text) {
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return btoa(String.fromCharCode(...new Uint8Array(hash)));
}

let connection;
let session;
let overlayTimer;
let requestId = 0;
const waiting = new Map();

function finish(socket, message) {
  if (connection !== socket) return;
  connection = undefined;
  readGsp.disabled = true;
  gspStatus.textContent = "自動読み取りにはOBS接続が必要です。";
  clearTimeout(overlayTimer);
  overlayStatus.textContent = "OBS接続後に表示内容を送信します。";
  stopMonitoring("監視停止");
  clearTimeout(socket.identifyTimer);
  for (const item of waiting.values()) {
    clearTimeout(item.timer);
    item.reject(new Error(message));
  }
  waiting.clear();
  if (socket.readyState < WebSocket.CLOSING) socket.close();
  connect.disabled = false;
  disconnect.disabled = true;
  panel.hidden = true;
  preview.hidden = true;
  preview.removeAttribute("src");
  status.textContent = message;
}

async function sendOverlay(socket) {
  if (connection !== socket) return;
  try {
    await request(socket, "CallVendorRequest", {
      vendorName: "obs-browser",
      requestType: "emit_event",
      requestData: {event_name: "smashTrackerScore", event_data: overlayData()}
    });
    if (connection !== socket) return;
    overlayStatus.textContent = "OBSと同期しています。";
    overlayTimer = setTimeout(() => sendOverlay(socket), 1000);
  } catch (error) {
    if (connection !== socket) return;
    overlayStatus.textContent = `OBSと同期できませんでした。(${error.message})`;
    overlayTimer = setTimeout(() => sendOverlay(socket), 5000);
  }
}

function request(socket, requestType, requestData = {}) {
  return new Promise((resolve, reject) => {
    if (connection !== socket || socket.readyState !== WebSocket.OPEN) {
      reject(new Error("OBSとの接続が切れています。"));
      return;
    }
    const id = String(++requestId);
    const timer = setTimeout(() => {
      waiting.delete(id);
      reject(new Error("OBSからの応答がタイムアウトしました。"));
    }, 5000);
    waiting.set(id, {resolve, reject, timer});
    socket.send(JSON.stringify({op: 6, d: {requestType, requestId: id, requestData}}));
  });
}

form.addEventListener("submit", event => {
  event.preventDefault();
  if (connection) return;
  connect.disabled = true;
  disconnect.disabled = false;
  status.textContent = "OBSへ接続しています…";
  const port = element("port").valueAsNumber;
  let password = element("password").value;
  let socket;
  try {
    socket = new WebSocket(`ws://127.0.0.1:${port}`, "obswebsocket.json");
  } catch {
    connect.disabled = false;
    disconnect.disabled = true;
    status.textContent = "このブラウザでは公開ページからOBSへ接続できませんでした。";
    return;
  }
  connection = socket;
  if (bridge) socket.replayOptions = {port, password};
  socket.identifyTimer = setTimeout(() => finish(socket,
    "接続がタイムアウトしました。OBSのポートと、ブラウザのローカルネットワーク接続許可を確認してください。"), 12000);
  socket.addEventListener("error", () => finish(socket,
    "OBSに接続できませんでした。OBSの起動、WebSocket設定、ブラウザのローカル接続許可を確認してください。"));
  socket.addEventListener("close", event => finish(socket, event.code === 4009
    ? "OBSの認証に失敗しました。パスワードを確認してください。"
    : "OBSとの接続が終了しました。"));
  socket.addEventListener("message", async event => {
    if (connection !== socket) return;
    try {
      const {op, d} = JSON.parse(event.data);
      if (op === 0) {
        const identify = {rpcVersion: 1, eventSubscriptions: 0};
        if (d.authentication) {
          const {salt, challenge} = d.authentication;
          identify.authentication = await digest(await digest(password + salt) + challenge);
        }
        password = "";
        if (connection === socket) socket.send(JSON.stringify({op: 1, d: identify}));
      } else if (op === 2) {
        clearTimeout(socket.identifyTimer);
        const {scenes, currentProgramSceneName} = await request(socket, "GetSceneList");
        if (connection !== socket) return;
        scene.replaceChildren(...scenes.map(({sceneName}) => new Option(sceneName, sceneName)));
        if (bridge) {
          replayScene.replaceChildren(...scenes.map(({sceneName}) => new Option(sceneName, sceneName)));
          if (scenes.some(item => item.sceneName === "Replay")) replayScene.value = "Replay";
        }
        if (currentProgramSceneName) scene.value = currentProgramSceneName;
        if (!scene.value && scene.options.length) scene.selectedIndex = 0;
        capture.disabled = monitor.disabled = !scene.value;
        readGsp.disabled = readingGsp || !scene.value;
        gspStatus.textContent = "リザルト画面かキャラ選択画面で読み取れます。";
        panel.hidden = false;
        status.textContent = "OBSに接続しました。シーンを選んで画像を取得できます。";
        sendOverlay(socket);
      } else if (op === 7) {
        const item = waiting.get(d.requestId);
        if (!item) return;
        waiting.delete(d.requestId);
        clearTimeout(item.timer);
        if (d.requestStatus.result) item.resolve(d.responseData);
        else item.reject(new Error(d.requestStatus.comment || "OBSがリクエストを拒否しました。"));
      }
    } catch (error) {
      finish(socket, error.message);
    }
  });
});

disconnect.addEventListener("click", () => finish(connection, "切断しました。"));

async function screenshot(socket, sourceName, width = WIDTH, height = HEIGHT) {
  const {imageData} = await request(socket, "GetSourceScreenshot",
    {sourceName, imageFormat: "jpeg", imageWidth: width, imageHeight: height, imageCompressionQuality: 80});
  if (!imageData?.startsWith("data:image/jpeg;base64,")) throw new Error("OBSからJPEG画像を取得できませんでした。");
  return imageData;
}

readGsp.addEventListener("click", () => {
  const socket = connection;
  if (!socket || !scene.value || readingGsp) return;
  measureGsp(socket, scene.value, Number(playerSide.value));
});

async function measureGsp(socket, sourceName, side, automatic = false) {
  const id = ++gspReadId;
  readingGsp = readGsp.disabled = true;
  const current = element("gsp-current");
  const previous = current.value;
  gspStatus.textContent = automatic ? "リザルトの戦闘力を読み取り中です。"
    : "読み取り中です。初回は認識モデルの読み込みに時間がかかります。";
  try {
    const imageData = await screenshot(socket, sourceName, 1920, 1080);
    if (connection !== socket || id !== gspReadId) return;
    const value = await readBattlePower(imageData, side, automatic);
    if (connection !== socket || id !== gspReadId) return;
    if (!value) {
      gspStatus.textContent = automatic ? "リザルトの戦闘力を判別できませんでした。"
        : "戦闘力を判別できませんでした。数字が表示されている画面で再試行してください。";
    } else if (current.value !== previous) {
      gspStatus.textContent = `読み取り結果は ${value} です。編集中の入力値を残しました。`;
    } else {
      current.value = value;
      current.dispatchEvent(new Event("input", {bubbles: true}));
      gspStatus.textContent = `戦闘力 ${value} を読み取りました。画面の値と照らし合わせてください。`;
    }
  } catch (error) {
    if (connection === socket && id === gspReadId) gspStatus.textContent = error.message || "戦闘力の読み取りに失敗しました。";
  } finally {
    if (id === gspReadId) {
      readingGsp = false;
      readGsp.disabled = !connection || !scene.value;
    }
  }
}

capture.addEventListener("click", async () => {
  const socket = connection;
  const sourceName = scene.value;
  capture.disabled = true;
  monitor.disabled = true;
  status.textContent = "シーンの画像を取得しています…";
  try {
    const imageData = await screenshot(socket, sourceName);
    if (connection !== socket) return;
    preview.src = imageData;
    await preview.decode();
    if (connection !== socket) return;
    preview.hidden = false;
    status.textContent = `「${sourceName}」の画像を取得しました。`;
  } catch (error) {
    if (connection === socket) status.textContent = error.message;
  } finally {
    if (connection === socket) capture.disabled = monitor.disabled = false;
  }
});

function stopMonitoring(message) {
  clearTimeout(session?.timer);
  if (session?.replaySettings) queueReplay("stop", session);
  session = undefined;
  stopMonitorButton.disabled = true;
  scene.disabled = playerSide.disabled = false;
  replayScene.disabled = fullReplay.disabled = false;
  if (bridge) replayEnabled.disabled = !bridgeReady;
  monitor.disabled = capture.disabled = !connection || !scene.value;
  monitorStatus.textContent = message;
}

let template;
async function loadTemplate() {
  if (template) return template;
  const image = new Image();
  image.src = "./gameset-template.png";
  await image.decode();
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(image.naturalWidth / 2);
  canvas.height = Math.round(image.naturalHeight / 2);
  const ctx = canvas.getContext("2d");
  ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
  template = makeTemplate(ctx.getImageData(0, 0, canvas.width, canvas.height));
  return template;
}

monitor.addEventListener("click", async () => {
  const socket = connection;
  if (!socket || session) return;
  const current = {sourceName: scene.value, side: Number(playerSide.value)};
  session = current;
  if (bridge && replayEnabled.checked && !replayEnabled.disabled) {
    current.replaySettings = {...socket.replayOptions, gameScene: scene.value,
      replayScene: replayScene.value, fullReplay: fullReplay.checked};
  }
  if (bridge) replayEnabled.disabled = replayScene.disabled = fullReplay.disabled = true;
  monitor.disabled = capture.disabled = scene.disabled = playerSide.disabled = true;
  stopMonitorButton.disabled = false;
  monitorStatus.textContent = "判定用画像を読み込んでいます…";
  try {
    const detector = new MatchDetector(await loadTemplate());
    if (session !== current) return;
    if (current.replaySettings) queueReplay("start", current);
    const canvas = document.createElement("canvas");
    canvas.width = WIDTH;
    canvas.height = HEIGHT;
    const ctx = canvas.getContext("2d", {willReadFrequently: true});
    const frame = new Image();
    monitorStatus.textContent = "監視中。GAMESETを待っています。";
    async function tick() {
      const started = performance.now();
      try {
        frame.src = await screenshot(socket, current.sourceName);
        await frame.decode();
        if (session !== current) return;
        if (Math.abs(frame.naturalWidth / frame.naturalHeight - WIDTH / HEIGHT) > .03) {
          stopMonitoring("16:9のゲームシーンを選んでください。");
          return;
        }
        ctx.drawImage(frame, 0, 0, WIDTH, HEIGHT);
        const decision = detector.update(ctx.getImageData(0, 0, WIDTH, HEIGHT).data, performance.now());
        if (decision.side) {
          const win = decision.side === current.side;
          results.push(win ? "win" : "loss");
          saveScore();
          monitorStatus.textContent = win ? "勝ちを記録しました。次の試合を待っています。" : "負けを記録しました。次の試合を待っています。";
          measureGsp(socket, current.sourceName, current.side, true);
        } else if (decision.missed) {
          monitorStatus.textContent = "リザルトを判定できませんでした。次の試合を待っています。";
        } else if (decision.state === "result") {
          const message = decision.secondsUntilResult > 0
            ? `GAME SET → リザルト判定まで ${decision.secondsUntilResult}`
            : "結果待ち…";
          if (monitorStatus.textContent !== message) monitorStatus.textContent = message;
        }
      } catch (error) {
        if (session === current) stopMonitoring(error.message || "画像の取得に失敗しました。");
        return;
      }
      current.timer = setTimeout(tick, Math.max(0, 200 - (performance.now() - started)));
    }
    tick();
  } catch (error) {
    if (session === current) stopMonitoring(error.message || "判定用画像を読み込めませんでした。");
  }
});
stopMonitorButton.addEventListener("click", () => stopMonitoring("監視停止"));
