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
  // The result number is a single line to the right of the gold icon.
  const regions = [
    {rect: [side === 2 ? 1465 : 665, 265, 210, 43], mode: "7"},
    {rect: [1300, 680, 550, 100], mode: "11"}
  ];
  for (const {rect: [x, y, width, height], mode} of regions) {
    const pad = 12;
    canvas.width = width * 3 + pad * 2;
    canvas.height = height * 3 + pad * 2;
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, x * scaleX, y * scaleY, width * scaleX, height * scaleY, pad, pad, width * 3, height * 3);
    await worker.setParameters({tessedit_pageseg_mode: mode});
    const {data} = await worker.recognize(canvas);
    const value = extractBattlePower(data.text);
    if (data.confidence >= 65 && value !== null) return value.toLocaleString("ja-JP");
  }
  return null;
}
