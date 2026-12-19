/* Sample visible pixels only. The cover brief stores the swatches, never the reference image. */
const CoverPalette = (() => {
  function swatches(pixels) {
    const bins = new Map();
    let total = 0;
    for (let i = 0; i < pixels.length; i += 4) {
      const r = pixels[i], g = pixels[i + 1], b = pixels[i + 2], weight = pixels[i + 3];
      if (!weight) continue;
      const key = ((r >> 5) << 6) | ((g >> 5) << 3) | (b >> 5);
      const bin = bins.get(key) || {weight: 0, sums: [0, 0, 0]};
      bin.weight += weight;
      bin.sums[0] += r * weight;
      bin.sums[1] += g * weight;
      bin.sums[2] += b * weight;
      bins.set(key, bin);
      total += weight;
    }
    if (!total) throw new Error("参考图全透明，请选择有可见颜色的图片");
    const ranked = [...bins.values()].sort((a, b) => b.weight - a.weight)
      .map(({weight, sums}) => ({weight, rgb: sums.map(value => Math.round(value / weight))}));
    const picked = [];
    const distinct = rgb => picked.every(other =>
      rgb.reduce((distance, channel, i) => distance + (channel - other[i]) ** 2, 0) >= 48 ** 2);
    for (const {weight, rgb} of ranked) {
      if (picked.length && weight < total * 0.001) break;
      if (distinct(rgb)) picked.push(rgb);
      if (picked.length === 5) break;
    }
    // A small recurring accent can be outnumbered by several neutral tones.
    let accent, score = 0;
    for (const {weight, rgb} of ranked) {
      const chroma = Math.max(...rgb) - Math.min(...rgb);
      const strength = weight * chroma ** 2;
      if (weight >= total * 0.0005 && chroma >= 32 && strength > score) {
        accent = rgb;
        score = strength;
      }
    }
    if (accent && distinct(accent)) picked.push(accent);
    return picked.map(rgb => "#" + rgb.map(channel => channel.toString(16).padStart(2, "0")).join(""));
  }

  async function fromImage(source) {
    const image = new Image();
    image.src = source;
    try { await image.decode(); }
    catch { throw new Error("无法读取配色参考图，请重新选择图片"); }
    const canvas = document.createElement("canvas");
    const scale = Math.min(1, 256 / Math.max(image.naturalWidth, image.naturalHeight));
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const ctx = canvas.getContext("2d");
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    return swatches(ctx.getImageData(0, 0, canvas.width, canvas.height).data);
  }
  const LINEAR = Array.from({length: 256}, (_, n) => {
    const v = n / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });

  function luminance(r, g, b) {
    return 0.2126 * LINEAR[r] + 0.7152 * LINEAR[g] + 0.0722 * LINEAR[b];
  }

  function contrastRatio(a, b) {
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  }

  function parseHex(hex) {
    if (typeof hex !== "string" || !/^#[0-9a-fA-F]{6}$/.test(hex)) return null;
    return [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)];
  }

  function contrastP10(pixels, width, height, box, inkHex) {
    const inkRgb = parseHex(inkHex);
    if (!pixels || !width || !height || !box || !inkRgb) return null;
    const x0 = Math.max(0, Math.floor(box.x));
    const y0 = Math.max(0, Math.floor(box.y));
    const x1 = Math.min(width, Math.ceil(box.x + box.w));
    const y1 = Math.min(height, Math.ceil(box.y + box.h));
    if (x1 <= x0 || y1 <= y0) return null;
    const nx = Math.min(80, x1 - x0);
    const ny = Math.min(80, y1 - y0);
    const lums = [];
    for (let v = 0; v < ny; v++) {
      const py = y0 + Math.floor(((v + 0.5) * (y1 - y0)) / ny);
      for (let u = 0; u < nx; u++) {
        const px = x0 + Math.floor(((u + 0.5) * (x1 - x0)) / nx);
        const offset = (py * width + px) * 4;
        const alpha = pixels[offset + 3] / 255;
        const r = Math.round(pixels[offset] * alpha + 255 * (1 - alpha));
        const g = Math.round(pixels[offset + 1] * alpha + 255 * (1 - alpha));
        const b = Math.round(pixels[offset + 2] * alpha + 255 * (1 - alpha));
        lums.push(luminance(r, g, b));
      }
    }
    if (!lums.length) return null;
    const inkLum = luminance(inkRgb[0], inkRgb[1], inkRgb[2]);
    const p10Of = (targetLum) => {
      const ratios = lums.map((l) => contrastRatio(targetLum, l)).sort((a, b) => a - b);
      return ratios[Math.floor(0.1 * (ratios.length - 1))];
    };
    const p10 = p10Of(inkLum);
    const blackP10 = p10Of(0);
    const whiteP10 = p10Of(1);
    return {
      p10: Number(p10.toFixed(2)),
      level: p10 >= 4.5 ? "pass" : p10 >= 3.0 ? "warn" : "fail",
      suggestedInk: blackP10 >= whiteP10 ? "#000000" : "#ffffff",
      bestP10: Number(Math.max(blackP10, whiteP10).toFixed(2)),
    };
  }

  function decodeSvgDataUrl(url) {
    if (typeof url !== "string" || !url.startsWith("data:image/svg+xml")) return null;
    const comma = url.indexOf(",");
    if (comma < 0) return null;
    const header = url.slice(0, comma);
    const body = url.slice(comma + 1);
    if (header.includes(";base64")) {
      const binary = atob(body);
      const bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0));
      return new TextDecoder().decode(bytes);
    }
    return decodeURIComponent(body);
  }

  function parseSvgMeta(svgText) {
    if (typeof svgText !== "string") return null;
    const open = svgText.match(/<svg\b[^>]*>/);
    if (!open) return null;
    const tag = open[0];
    const boxMatch = tag.match(/\bdata-text-box="(\d+),(\d+),(\d+),(\d+)"/);
    const inkMatch = tag.match(/\bdata-text-ink="(#[0-9a-fA-F]{6})"/);
    if (!boxMatch || !inkMatch) return null;
    return {
      box: { x: +boxMatch[1], y: +boxMatch[2], w: +boxMatch[3], h: +boxMatch[4] },
      ink: inkMatch[1],
      overlay: /\bdata-overlay="1"/.test(tag),
    };
  }

  function stripSvgText(svgText) {
    return typeof svgText === "string" ? svgText.replace(/<text\b[^>]*>[^<]*<\/text>/g, "") : "";
  }

  async function inspectSvg(svgUrl) {
    if (typeof document === "undefined" || typeof Image === "undefined") return null;
    let svgText;
    try { svgText = decodeSvgDataUrl(svgUrl); } catch { return null; }
    const meta = parseSvgMeta(svgText);
    if (!meta) return null;
    const clean = stripSvgText(svgText);
    const image = new Image();
    image.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(clean);
    try { await image.decode(); } catch { return null; }
    const scale = 0.25;
    const width = 270, height = 360;
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, width, height);
    ctx.drawImage(image, 0, 0, width, height);
    const scaled = {
      x: meta.box.x * scale,
      y: meta.box.y * scale,
      w: meta.box.w * scale,
      h: meta.box.h * scale,
    };
    const result = contrastP10(ctx.getImageData(0, 0, width, height).data, width, height, scaled, meta.ink);
    return result ? { ...result, overlay: meta.overlay } : null;
  }

  return {swatches, fromImage, contrastP10, decodeSvgDataUrl, parseSvgMeta, stripSvgText, inspectSvg};
})();
if (typeof module !== "undefined") module.exports = CoverPalette;
