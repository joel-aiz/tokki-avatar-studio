// The parts v2 template (docs/parts-v2.md): the base body in the rest pose (기본 대기), one group per bone
// (rig-<bone>, back to front as the rig draws them), each part with its data-color, and the joints as marks
// (rig-joints: joint-<bone> circles where each bone turns). A designer draws an outfit on it in Figma.
//
//   node tools/pose_rig_lab/template.js catalog/rig_test/index.html tools/pose_rig_lab/parts_v2_template.svg
const fs = require("fs");
const [page, out] = process.argv.slice(2);
const js = fs.readFileSync(page, "utf8").match(/<script>([\s\S]*)<\/script>/)[1];
const els = {};
const mk = (id) => els[id] || (els[id] = { id, value: "", checked: id === "useOffsets", innerHTML: "", textContent: "",
  addEventListener() {}, querySelectorAll: () => [] });
global.document = { getElementById: mk };
global.performance = { now: () => 0 }; global.requestAnimationFrame = () => 0; global.cancelAnimationFrame = () => {};
const api = new Function(js + "; return {RIG, BONE_OF, MARKUP, LAYER_BONES, worlds, apply, down, f6};")();

// the sample's paint -> the palette slot it stands for (the catalog's colorBindings)
const COLOR_OF = { "#F39F8D": "skin", "#444444": "top", "#FEFFEC": "top_inner", "#813F33": "bottom",
  "#B24400": "shoes", "#4D2206": "shoes_sole" };
const W = api.worlds(api.down, true);
const m = (b) => `matrix(${W[b].map(api.f6).join(" ")})`;
let body = "";
for (const b of api.LAYER_BONES) {
  const ids = api.down.order.filter((id) => api.BONE_OF[id] === b);
  if (!ids.length) continue;
  const parts = ids.map((id) => api.MARKUP[id].replace(/ fill="([^"]*)"/, (all, f) =>
    COLOR_OF[f.toUpperCase()] ? `${all} data-color="${COLOR_OF[f.toUpperCase()]}"` : all)).join("\n    ");
  body += `  <g id="rig-${b}" transform="${m(b)}">\n    ${parts}\n  </g>\n`;
}
const joints = Object.keys(api.RIG.pivots).map((b) => { const [x, y] = api.apply(W[b], api.RIG.pivots[b]);
  return `    <circle id="joint-${b}" cx="${x.toFixed(2)}" cy="${y.toFixed(2)}" r="1.2" fill="#00B8D9"/>`; }).join("\n");
fs.writeFileSync(out, `<svg xmlns="http://www.w3.org/2000/svg" width="200" height="280" viewBox="0 0 200 280" fill="none">
  <!-- parts v2 template (docs/parts-v2.md): 기본 대기. Draw each piece in its bone's group (rig-<bone>), on past its
       joints as a round cap half the limb wide; mark what the catalog recolors with data-color. rig-joints: guides -->
${body}  <g id="rig-joints">
${joints}
  </g>
</svg>
`);
console.log(out);
