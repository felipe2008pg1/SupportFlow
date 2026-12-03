// Draws a QR code from the module rows sent by the API using DOM nodes only
// (no HTML strings, no data: images), so the strict CSP stays untouched.
const SVG_NS = "http://www.w3.org/2000/svg";
const QUIET_ZONE = 4; // modules of empty margin that scanners require

// Pure helper: rows of "0"/"1" -> SVG path data, one rectangle per run of dark modules.
export function qrPath(rows, quiet = QUIET_ZONE) {
  const parts = [];
  rows.forEach((row, y) => {
    let x = 0;
    while (x < row.length) {
      if (row[x] !== "1") {
        x += 1;
        continue;
      }
      let end = x;
      while (end < row.length && row[end] === "1") end += 1;
      parts.push(`M${x + quiet} ${y + quiet}h${end - x}v1h-${end - x}z`);
      x = end;
    }
  });
  return parts.join("");
}

// Returns an <svg> element, or null when the data is malformed (the manual key stays available).
export function qrCode(rows, label) {
  const valid = Array.isArray(rows) && rows.length > 0 && rows.every((r) => typeof r === "string" && /^[01]+$/.test(r));
  if (!valid) return null;
  const size = rows.length + QUIET_ZONE * 2;
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${size} ${size}`);
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", label);
  svg.setAttribute("class", "qr");
  svg.setAttribute("shape-rendering", "crispEdges");
  const background = document.createElementNS(SVG_NS, "rect");
  background.setAttribute("width", String(size));
  background.setAttribute("height", String(size));
  background.setAttribute("fill", "#fff"); // always black on white, also in dark mode
  const modules = document.createElementNS(SVG_NS, "path");
  modules.setAttribute("d", qrPath(rows));
  modules.setAttribute("fill", "#000");
  svg.append(background, modules);
  return svg;
}