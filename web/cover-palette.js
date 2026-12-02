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
  return {swatches, fromImage};
})();
if (typeof module !== "undefined") module.exports = CoverPalette;
