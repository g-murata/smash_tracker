let workerPromise;

async function loadWorker() {
  if (!window.Tesseract) {
    await new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://cdn.jsdelivr.net/npm/tesseract.js@6.0.1/dist/tesseract.min.js";
      script.onload = resolve;
      script.onerror = () => {
        script.remove();
        reject(new Error("認識ライブラリを読み込めませんでした。"));
      };
      document.head.append(script);
    });
  }
  const worker = await window.Tesseract.createWorker("eng");
  try {
    await worker.setParameters({
      tessedit_char_whitelist: "0123456789,",
      tessedit_pageseg_mode: "11"
    });
  } catch (error) {
    await worker.terminate();
    throw error;
  }
  return worker;
}

export function extractBattlePower(text) {
  const values = new Set();
  for (const match of text.matchAll(/[\d,]+/g)) {
    const token = match[0].replace(/^,+|,+$/g, "");
    if (!/^(?:[1-9]\d{0,2}(?:,\d{3}){1,2}|[1-9]\d{6,7})$/.test(token)) continue;
    const value = Number(token.replaceAll(",", ""));
    if (value >= 1000 && value < 100000000) values.add(value);
  }
  return values.size === 1 ? [...values][0] : null;
}

export async function readBattlePower(imageData, side) {
  const image = new Image();
  image.src = imageData;
  await image.decode();
  const scaleX = image.naturalWidth / 1920;
  const scaleY = image.naturalHeight / 1080;
  if (Math.abs(scaleX / scaleY - 1) > .03) throw new Error("16:9のゲームシーンを選んでください。");

  workerPromise ??= loadWorker().catch(error => {
    workerPromise = undefined;
    throw error;
  });
  const worker = await workerPromise;
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  // Crop to the player's result card first, then check the character-select display.
  const regions = [[side === 2 ? 1160 : 200, 250, 760, 250], [1300, 680, 550, 100]];
  const candidates = new Set();
  for (const [x, y, width, height] of regions) {
    canvas.width = width * 2;
    canvas.height = height * 2;
    ctx.drawImage(image, x * scaleX, y * scaleY, width * scaleX, height * scaleY, 0, 0, canvas.width, canvas.height);
    const {data} = await worker.recognize(canvas);
    const value = extractBattlePower(data.text);
    if (data.confidence >= 65 && value !== null) candidates.add(value);
  }
  return candidates.size === 1 ? [...candidates][0].toLocaleString("ja-JP") : null;
}
