export const WIDTH = 960;
export const HEIGHT = 540;
const luma = (rgba, i) => (rgba[i] * 77 + rgba[i + 1] * 150 + rgba[i + 2] * 29) / 256;

export function makeTemplate({data, width, height}) {
  const samples = [];
  let sum = 0;
  for (let y = 0; y < height; y += 8) {
    for (let x = 0; x < width; x += 8) {
      const value = luma(data, (y * width + x) * 4);
      samples.push({offset: y * WIDTH + x, value});
      sum += value;
    }
  }
  const mean = sum / samples.length;
  let variance = 0;
  for (const sample of samples) {
    sample.value -= mean;
    variance += sample.value ** 2;
  }
  return {width, height, samples, variance};
}

export function gameSetScore(rgba, template) {
  const gray = new Float32Array(WIDTH * HEIGHT);
  for (let y = 150; y < 375; y++) {
    for (let x = 225; x < 725; x++) {
      const index = y * WIDTH + x;
      gray[index] = luma(rgba, index * 4);
    }
  }
  let best = 0;
  for (let y = 150; y <= 375 - template.height; y += 3) {
    for (let x = 225; x <= 725 - template.width; x += 3) {
      const start = y * WIDTH + x;
      let sum = 0, squareSum = 0, product = 0;
      for (const sample of template.samples) {
        const pixel = gray[start + sample.offset];
        sum += pixel;
        squareSum += pixel * pixel;
        product += pixel * sample.value;
      }
      const variance = squareSum - sum * sum / template.samples.length;
      if (variance > 0 && template.variance > 0) {
        best = Math.max(best, product / Math.sqrt(variance * template.variance));
      }
    }
  }
  return best;
}

function countColor(rgba, x0, y0, x1, y1, color) {
  let count = 0;
  for (let y = y0; y < y1; y++) {
    for (let x = x0; x < x1; x++) {
      const i = (y * WIDTH + x) * 4;
      const r = rgba[i], g = rgba[i + 1], b = rgba[i + 2];
      const max = Math.max(r, g, b);
      const delta = max - Math.min(r, g, b);
      const isYellow = color === "yellow";
      if (max < (isYellow ? 150 : 100) || delta * 255 < (isYellow ? 150 : 100) * max) continue;
      const hue = (max === r ? (g - b) / delta + 6 : max === g ? (b - r) / delta + 2 : (r - g) / delta + 4) % 6 * 60;
      if (isYellow ? hue >= 40 && hue <= 70 : color === "red" ? hue <= 20 || hue >= 340 : hue >= 200 && hue <= 260) count++;
    }
  }
  return count;
}

export function winnerSide(rgba) {
  if (countColor(rgba, 100, 150, 400, 400, "red") < 1250 ||
      countColor(rgba, 550, 150, 850, 400, "blue") < 1250) return 0;
  const left = countColor(rgba, 300, 0, 410, 150, "yellow");
  const right = countColor(rgba, 700, 0, 810, 150, "yellow");
  if (left > 375 && left > right + 200) return 1;
  if (right > 375 && right > left + 200) return 2;
  return 0;
}

export class MatchDetector {
  constructor(template) {
    this.template = template;
    this.state = "game";
    this.votes = [0, 0, 0];
  }

  update(rgba, now) {
    if (this.state === "game") {
      if (gameSetScore(rgba, this.template) >= .70) {
        this.state = "result";
        this.gameSetAt = now;
        this.votes.fill(0);
      }
    } else if (this.state === "result") {
      const elapsed = now - this.gameSetAt;
      if (elapsed > 20000) {
        this.state = "game";
        return {state: this.state, missed: true};
      }
      if (elapsed >= 5000) {
        const side = winnerSide(rgba);
        if (side && ++this.votes[side] >= 3) {
          this.state = "game";
          return {state: this.state, side};
        }
      }
    }
    return {
      state: this.state,
      secondsUntilResult: this.state === "result"
        ? Math.max(0, Math.ceil((5000 - (now - this.gameSetAt)) / 1000))
        : null
    };
  }
}
