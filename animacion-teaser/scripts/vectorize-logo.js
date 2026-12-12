/**
 * Vectoriza el logo raster (assets/logo-trace-src.png, blanco sobre negro, 4x)
 * con Potrace y genera src/teaser/logoPath.ts con:
 *  - viewBox ajustado al contenido
 *  - un array de trazados, uno por glifo (ordenados de izquierda a derecha)
 *
 * Uso: node scripts/vectorize-logo.js
 */
const fs = require("fs");
const path = require("path");
const potrace = require("potrace");

const ROOT = path.resolve(__dirname, "..");
const SRC = path.join(ROOT, "assets", "logo-trace-src.png");
const SCALE = 4; // la imagen de entrada está ampliada 4x

potrace.trace(
  SRC,
  {
    blackOnWhite: false, // trazar las zonas claras (el logo)
    threshold: 128,
    turdSize: 20,
    optTolerance: 0.25,
    alphaMax: 0.9,
  },
  (err, svg) => {
    if (err) throw err;
    const d = (svg.match(/ d="([^"]+)"/) || [])[1];
    if (!d) throw new Error("No se encontró ningún path");

    // Potrace emite subpaths que empiezan por "M". Agrupamos contornos
    // interiores (agujeros, p.ej. la A) con su contorno exterior por bbox.
    const subs = d.match(/M[^M]+/g).map((s) => s.trim());
    const nums = (s) => s.match(/-?\d*\.?\d+/g).map(Number);
    const bbox = (s) => {
      const n = nums(s);
      const xs = n.filter((_, i) => i % 2 === 0);
      const ys = n.filter((_, i) => i % 2 === 1);
      return { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) };
    };
    const items = subs.map((s) => ({ s, b: bbox(s) }));
    items.sort((a, b) => (b.b.x1 - b.b.x0) * (b.b.y1 - b.b.y0) - (a.b.x1 - a.b.x0) * (a.b.y1 - a.b.y0));

    const glyphs = [];
    for (const it of items) {
      const parent = glyphs.find(
        (g) => it.b.x0 >= g.b.x0 && it.b.x1 <= g.b.x1 && it.b.y0 >= g.b.y0 && it.b.y1 <= g.b.y1
      );
      if (parent) parent.parts.push(it.s);
      else glyphs.push({ b: it.b, parts: [it.s] });
    }
    glyphs.sort((a, b) => a.b.x0 - b.b.x0);

    // Escalar a coordenadas del PNG original y ajustar viewBox
    const all = glyphs.map((g) => g.b);
    const minX = Math.min(...all.map((b) => b.x0));
    const minY = Math.min(...all.map((b) => b.y0));
    const maxX = Math.max(...all.map((b) => b.x1));
    const maxY = Math.max(...all.map((b) => b.y1));
    const tx = (s) => {
      let i = 0;
      return s.replace(/-?\d*\.?\d+/g, (m) => {
        const v = Number(m);
        const out = i % 2 === 0 ? (v - minX) / SCALE : (v - minY) / SCALE;
        i++;
        return out.toFixed(2).replace(/\.?0+$/, "");
      });
    };
    // Potrace usa coordenadas absolutas (M, L, C) -> transformación segura
    if (/[a-z]/.test(d.replace(/e-?\d/g, ""))) {
      throw new Error("Se esperaban comandos absolutos en el path de Potrace");
    }
    const glyphPaths = glyphs.map((g) => g.parts.map(tx).join(" "));
    const w = ((maxX - minX) / SCALE).toFixed(2);
    const h = ((maxY - minY) / SCALE).toFixed(2);

    const ts = `// Generado automáticamente por scripts/vectorize-logo.js a partir de
// assets/playmatic-logo.png. Puedes sustituirlo por los trazados de tu SVG
// oficial: un string "d" por glifo/pieza (el orden define el orden del trazo).
export const LOGO_VIEWBOX = "0 0 ${w} ${h}";

export const LOGO_GLYPHS: string[] = ${JSON.stringify(glyphPaths, null, 2)};
`;
    fs.writeFileSync(path.join(ROOT, "src", "teaser", "logoPath.ts"), ts);
    fs.writeFileSync(
      path.join(ROOT, "assets", "playmatic-logo.svg"),
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}"><path fill="#fff" fill-rule="evenodd" d="${glyphPaths.join(" ")}"/></svg>\n`
    );
    console.log(`OK: ${glyphs.length} glifos, viewBox 0 0 ${w} ${h}`);
  }
);
