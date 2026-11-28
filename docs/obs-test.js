const element = id => document.getElementById(id);
const form = element("connection");
const status = element("status");
const connect = element("connect");
const disconnect = element("disconnect");
const panel = element("capture-panel");
const scene = element("scene");
const capture = element("capture");
const preview = element("preview");

async function digest(text) {
  const hash = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return btoa(String.fromCharCode(...new Uint8Array(hash)));
}

let connection;
let requestId = 0;
const waiting = new Map();

function finish(socket, message) {
  if (connection !== socket) return;
  connection = undefined;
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
        if (currentProgramSceneName) scene.value = currentProgramSceneName;
        if (!scene.value && scene.options.length) scene.selectedIndex = 0;
        capture.disabled = !scene.value;
        panel.hidden = false;
        status.textContent = "OBSに接続しました。シーンを選んで画像を取得できます。";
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
capture.addEventListener("click", async () => {
  const socket = connection;
  const sourceName = scene.value;
  capture.disabled = true;
  status.textContent = "シーンの画像を取得しています…";
  try {
    const {imageData} = await request(socket, "GetSourceScreenshot",
      {sourceName, imageFormat: "jpeg", imageWidth: 960, imageHeight: 540, imageCompressionQuality: 70});
    if (connection !== socket) return;
    if (!imageData?.startsWith("data:image/jpeg;base64,")) throw new Error("OBSからJPEG画像を取得できませんでした。");
    preview.src = imageData;
    await preview.decode();
    if (connection !== socket) return;
    preview.hidden = false;
    status.textContent = `「${sourceName}」の画像を取得しました。`;
  } catch (error) {
    if (connection === socket) status.textContent = error.message;
  } finally {
    if (connection === socket) capture.disabled = false;
  }
});
