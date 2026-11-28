let workerPromise;
let recognitionQueue = Promise.resolve();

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

export function readBattlePower(imageData, side, resultOnly = false) {
  const reading = recognitionQueue.then(() => recognizeBattlePower(imageData, side, resultOnly));
  recognitionQueue = reading.catch(() => {});
  return reading;
}

async function recognizeBattlePower(imageData, side, resultOnly) {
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
  // The result number is a single line to the right of the gold icon.
  const regions = [{rect: [side === 2 ? 1468 : 668, 269, 184, 31], mode: "7"}];
  if (!resultOnly) regions.push({rect: [1300, 680, 550, 100], mode: "11"});
  for (const {rect: [x, y, width, height], mode} of regions) {
    const pad = 12;
    canvas.width = width * 3 + pad * 2;
    canvas.height = height * 3 + pad * 2;
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, x * scaleX, y * scaleY, width * scaleX, height * scaleY, pad, pad, width * 3, height * 3);
    if (mode === "7") {
      const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height);
      for (let i = 0; i < pixels.data.length; i += 4) {
        const r = pixels.data[i], g = pixels.data[i + 1], b = pixels.data[i + 2];
        const shade = Math.max(r, g, b) < 185 && g < 120 ? 0 : 255;
        pixels.data[i] = pixels.data[i + 1] = pixels.data[i + 2] = shade;
      }
      ctx.putImageData(pixels, 0, 0);
    }
    await worker.setParameters({tessedit_pageseg_mode: mode});
    const {data} = await worker.recognize(canvas);
    const value = extractBattlePower(data.text);
    if (data.confidence >= 65 && value !== null) return value.toLocaleString("ja-JP");
  }
  return null;
}
