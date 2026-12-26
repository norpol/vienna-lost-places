import { archive, chart } from "./private";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import "./style.css";

type Lang = "en" | "de";
type Text = Record<Lang, string>;
type Place = {
  id: string;
  sheet: string;
  lat: number;
  lon: number;
  district: number;
  span: number;
  kind: string;
  status: string;
  confidence: string;
  title: Text;
  context: Text;
  observation: Text;
  first: number;
  last: number;
  after: number | null;
  source: string;
  hits: Record<string, string>;
  plans: number[];
  change?: {
    peak: number;
    tree: number;
    green: number;
    votes: number[];
    mode: string;
  };
  model: {
    kind: string;
    year: number;
    trees: number;
    length: number;
    width: number;
  } | null;
  landuse: {
    year: number;
    source: string;
    features: { id: number; label: string; code: string }[];
  }[];
  sources: { label: string; url: string }[];
};
const $ = <T extends HTMLElement = HTMLElement>(id: string) =>
  document.getElementById(id) as T;
const params = new URLSearchParams(location.search);
const lang: Lang = params.get("lang") === "de" ? "de" : "en";
document.documentElement.lang = lang;
const t = (en: string, de: string) => (lang === "en" ? en : de);
const years = [
  1938,
  1956,
  1961,
  1971,
  1976,
  1981,
  1986,
  1992,
  ...Array.from({ length: 12 }, (_, i) => 2014 + i),
];
const fixed = [...years.slice(0, 8), 2024, 2025];
const districts = [
  "Innere Stadt",
  "Leopoldstadt",
  "Landstraße",
  "Wieden",
  "Margareten",
  "Mariahilf",
  "Neubau",
  "Josefstadt",
  "Alsergrund",
  "Favoriten",
  "Simmering",
  "Meidling",
  "Hietzing",
  "Penzing",
  "Rudolfsheim-Fünfhaus",
  "Ottakring",
  "Hernals",
  "Währing",
  "Döbling",
  "Brigittenau",
  "Floridsdorf",
  "Donaustadt",
  "Liesing",
];
const phrases: Record<string, string> = {
  documented: t("Documented", "Belegt"),
  partial: t("Partly documented", "Teilweise belegt"),
  unmatched: t(
    "No match in checked records",
    "Kein Treffer in geprüften Quellen",
  ),
  rejected: t("False positive", "Fehlalarm"),
  inconclusive: t("Inconclusive", "Ungeklärt"),
  high: t("High", "Hoch"),
  medium: t("Medium", "Mittel"),
  low: t("Low", "Gering"),
  ground: t("Open ground", "Freiflächen"),
  sport: t("Sport", "Sport"),
  water: t("Water", "Gewässer"),
  path: t("Paths", "Wege"),
  building: t("Buildings", "Gebäude"),
  settlement: t("Settlements", "Siedlungen"),
  transport: t("Transport", "Verkehr"),
  temporal: t("Time-series model", "Zeitreihenmodell"),
  detection: t("Image detection", "Bilderkennung"),
  control: t("Control site", "Kontrollfall"),
  context: t("Historical comparison", "Historischer Vergleich"),
};
const api = async (name: string) => {
  const response = await fetch("./" + name);
  if (!response.ok) throw Error(name);
  return response.json();
};
const [places, coverage, bounds, alignment]: [
  Place[],
  GeoJSON.FeatureCollection,
  Record<string, number[]>,
  Record<string, Record<number, { accepted: boolean; test_error_m: number }>>,
] = await Promise.all([
  api("catalogue.json"),
  api("coverage.geojson"),
  api("bounds.json"),
  api("alignment.json"),
]);
const count = coverage.features.filter(
  (f) => f.properties?.state === "complete",
).length;
const map = L.map("map", {
  attributionControl: false,
  zoomControl: false,
  minZoom: 11,
  maxZoom: 21,
  zoomSnap: 0.25,
  maxBounds: [
    [48.05, 16.05],
    [48.39, 16.7],
  ],
  zoomAnimation: false,
  fadeAnimation: false,
});
const home = () =>
  map.fitBounds(
    L.latLngBounds(places.map((p) => [p.lat, p.lon] as L.LatLngTuple)),
    { padding: [50, 65], maxZoom: 14 },
  );
if (innerWidth > 700) map.setView([48.206, 16.407], 13.25);
else home();
L.control.zoom({ position: "bottomright" }).addTo(map);
L.control.scale({ imperial: false, position: "bottomleft" }).addTo(map);
const left = $<HTMLSelectElement>("left"),
  right = $<HTMLSelectElement>("right"),
  swipe = $<HTMLInputElement>("swipe");
const panels = [map.createPane("before"), map.createPane("after")];
panels[0].style.zIndex = "260";
panels[1].style.zIndex = "250";
const sides = [L.layerGroup().addTo(map), L.layerGroup().addTo(map)];
const compare = $("compare"),
  drawer = $("panel"),
  modal = $<HTMLDialogElement>("modal");
let selected: Place | undefined;
function sync() {
  const url = new URL(location.href);
  url.searchParams.set("lang", lang);
  if (selected) url.searchParams.set("place", selected.id);
  else url.searchParams.delete("place");
  url.searchParams.set("a", left.value);
  url.searchParams.set("b", right.value);
  history.replaceState(null, "", url);
}
function split() {
  const x = +swipe.value / 100;
  const pixel = map.containerPointToLayerPoint([map.getSize().x * x, 0]).x;
  panels[0].style.clip = "rect(-99999px," + pixel + "px,99999px,-99999px)";
  compare.style.setProperty("--split", x * 100 + "%");
}
map.on("move zoom resize viewreset", split);
map.on("zoomend", () =>
  compare.classList.toggle("distant", map.getZoom() < 13),
);
compare.classList.toggle("distant", map.getZoom() < 13);
swipe.oninput = split;
swipe.setAttribute(
  "aria-label",
  t("Reveal earlier photograph", "Frühere Aufnahme einblenden"),
);
new ResizeObserver(() => {
  map.invalidateSize();
  split();
}).observe(compare);
function image(side: number, year: number) {
  const group = sides[side];
  group.clearLayers();
  const pane = side ? "after" : "before";
  const bg = year === 2025 || year === 1938 ? bounds[year] : null;
  if (bg)
    L.imageOverlay(
      "./" + year + ".webp",
      [
        [bg[1], bg[0]],
        [bg[3], bg[2]],
      ],
      { pane, zIndex: 1 },
    ).addTo(group);
  const base =
    "https://mapsneu.wien.gv.at/wmts/lb" +
    (year === 2025 ? "" : year) +
    "/" +
    (year < 2000 ? "grau" : "farbe") +
    "/google3857/{z}/{y}/{x}.jpeg";
  const tile = L.tileLayer(base, {
    pane,
    zIndex: 3,
    maxNativeZoom: year < 2000 ? 19 : 21,
    maxZoom: 21,
    keepBuffer: 1,
    bounds: [
      [48.11, 16.16],
      [48.34, 16.6],
    ],
  });
  let fails = 0;
  tile.on("tileerror", () => {
    if (++fails >= 3 && group.hasLayer(tile)) {
      $("warning").textContent = t(
        "Some tiles unavailable. Open a record for saved images.",
        "Einige Kacheln fehlen. Gesicherte Bilder im Eintrag öffnen.",
      );
      $("warning").hidden = false;
    }
  });
  tile.addTo(group);
}
function draw() {
  $("warning").hidden = true;
  image(0, +left.value);
  image(1, +right.value);
  split();
  sync();
}
for (const [select, defaultYear, label] of [
  [left, 1938, "a"],
  [right, 2025, "b"],
] as const) {
  for (const y of years) select.add(new Option(String(y), String(y)));
  select.value = String(
    years.includes(Number(params.get(label)))
      ? Number(params.get(label))
      : defaultYear,
  );
  select.setAttribute(
    "aria-label",
    select === left
      ? t("Left year", "Jahr links")
      : t("Right year", "Jahr rechts"),
  );
  select.onchange = draw;
}
const marks = L.layerGroup().addTo(map);
const no = (r: Place) => String(places.indexOf(r) + 1).padStart(2, "0");
let visiblePins: Place[] = [];
map.on("zoomend", () => markers(visiblePins));
function markers(list: Place[]) {
  visiblePins = list;
  marks.clearLayers();
  // Merge colliding pins in screen space, keeping the active case separate.
  const gap = map.getZoom() < 13 ? 24 : 36;
  const groups = list.map((p) => ({
    entries: [p],
    centre: map.project([p.lat, p.lon]),
  }));
  for (let i = 0; i < groups.length; i++) {
    const a = groups[i];
    if (a.entries[0] === selected) continue;
    for (let j = i + 1; j < groups.length;) {
      const b = groups[j];
      if (b.entries[0] === selected || a.centre.distanceTo(b.centre) >= gap) {
        j++;
        continue;
      }
      a.centre = a.centre
        .multiplyBy(a.entries.length)
        .add(b.centre.multiplyBy(b.entries.length))
        .divideBy(a.entries.length + b.entries.length);
      a.entries.push(...b.entries);
      groups.splice(j, 1);
      j = i + 1;
    }
  }
  for (const { entries, centre } of groups) {
    const p = entries[0],
      multi = entries.length > 1,
      active = p === selected;
    const label = multi
      ? entries.length + t(" cases · zoom in", " Orte · vergrößern")
      : p.title[lang];
    L.marker(map.unproject(centre), {
      alt: label,
      title: label,
      zIndexOffset: active ? 500 : 0,
      icon: L.divIcon({
        className: "pin " + (active ? "active" : multi ? "group" : ""),
        iconSize: [32, 32],
        html: multi ? "+" + entries.length : no(p),
      }),
    })
      .bindTooltip(label, { direction: "top", offset: [0, -16] })
      .on("click", () => {
        if (!multi) return openPlace(p);
        map.fitBounds(
          L.latLngBounds(entries.map((e) => [e.lat, e.lon] as L.LatLngTuple)),
          { padding: [46, 60], maxZoom: 18 },
        );
      })
      .addTo(marks);
  }
}
const statuses = (p: Place) =>
  '<span class="status ' + p.status + '">' + phrases[p.status] + "</span>";
const filters: Record<string, string> = {};
let search = "";
function list() {
  selected = undefined;
  drawer.innerHTML =
    '<div class="intro"><small>' +
    t("FIELD INDEX", "ORTSVERZEICHNIS") +
    "　/　1938 — 2025</small><h1>" +
    t("Vienna, layer by layer", "Wien, Schicht für Schicht") +
    "</h1><p>" +
    t(
      "Drag the divider to compare aerial photographs. Pick a place to examine its history.",
      "Ziehe den Regler zum Vergleich der Luftbilder. Wähle einen Ort für seine Geschichte.",
    ) +
    '</p><div class="search"><input id="search" type="search" placeholder="' +
    t("Search the atlas", "Atlas durchsuchen") +
    '"><button id="filter">' +
    t("Filters", "Filter") +
    ' ☰</button></div><div id="filters" hidden></div></div><div id="sum"></div><div id="results"></div>';
  const input = $<HTMLInputElement>("search");
  const controls = $("filters");
  for (const [key, label] of Object.entries({
    status: t("Documentation", "Quellenlage"),
    kind: t("Feature", "Typ"),
    district: t("District", "Bezirk"),
    confidence: t("Confidence", "Sicherheit"),
    source: t("Method", "Methode"),
    first: t("First shown", "Erste Sichtung"),
  })) {
    const s = document.createElement("select");
    s.setAttribute("aria-label", label);
    s.add(new Option(label, ""));
    const values = Array.from(
      new Set(places.map((p) => String(p[key as keyof Place]))),
    ).sort((a, b) => a.localeCompare(b, lang, { numeric: true }));
    for (const value of values)
      s.add(
        new Option(
          phrases[value] ?? (key === "district" ? label + " " + value : value),
          value,
        ),
      );
    s.value = filters[key] ?? "";
    s.onchange = () => {
      filters[key] = s.value;
      update();
    };
    controls.append(s);
  }
  const clear = document.createElement("button");
  clear.textContent = t("Clear all", "Zurücksetzen");
  clear.onclick = () => {
    Object.keys(filters).forEach((k) => delete filters[k]);
    search = "";
    list();
  };
  controls.append(clear);
  controls.hidden = !Object.values(filters).some(Boolean);
  $("filter").onclick = () => (controls.hidden = !controls.hidden);
  input.value = search;
  input.oninput = () => {
    search = input.value;
    update();
  };
  function update() {
    const shown = places.filter(
      (p) =>
        JSON.stringify(p)
          .toLocaleLowerCase()
          .includes(search.toLocaleLowerCase()) &&
        Object.entries(filters).every(
          ([k, v]) => !v || String(p[k as keyof Place]) === v,
        ),
    );
    $("sum").textContent =
      shown.length +
      " / " +
      places.length +
      " " +
      t("reviewed cases", "geprüfte Fälle");
    $("results").innerHTML =
      shown
        .map(
          (p) =>
            '<button class="row" data-id="' +
            p.id +
            '"><div class="thumb"><img loading="lazy" alt="" src="./evidence/' +
            p.id +
            "-" +
            (p.id === "laaer-schleife" ? 1956 : p.last) +
            '.jpg"><b>' +
            no(p) +
            "</b></div><div><small>" +
            p.district +
            ". " +
            districts[p.district - 1] +
            "　·　" +
            p.first +
            "</small><h3>" +
            p.title[lang] +
            "</h3>" +
            statuses(p) +
            "</div><span>›</span></button>",
        )
        .join("") ||
      '<p class="empty">' +
        t(
          "No matching cases. Try clearing filters.",
          "Keine passenden Fälle. Filter zurücksetzen.",
        ) +
        "</p>";
    for (const el of drawer.querySelectorAll<HTMLButtonElement>(".row"))
      el.onclick = () => openPlace(places.find((p) => p.id === el.dataset.id)!);
    markers(shown);
  }
  update();
  drawer.scrollTop = 0;
  sync();
}
function photograph(p: Place, y: string | number) {
  return (
    '<button class="photo" data-year="' +
    y +
    '"><img src="./' +
    (p.plans.includes(+y) ? "plans/" : "evidence/") +
    p.id +
    "-" +
    y +
    '.jpg" alt="' +
    p.title[lang] +
    " " +
    y +
    '"><span>' +
    (y === "dgm" ? t("Relief", "Gelände") : y) +
    "</span></button>"
  );
}
function show(html: string) {
  modal.innerHTML =
    '<form method="dialog"><button aria-label="' +
    t("Close", "Schließen") +
    '">×</button></form>' +
    html;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
}
function openPlace(p: Place, preserve = false) {
  selected = p;
  if (!preserve) {
    left.value = String(p.last === 2025 ? 1956 : p.last);
    right.value = "2025";
  }
  map.setView([p.lat, p.lon], p.span > 470 ? 16 : p.span > 260 ? 17 : 18);
  swipe.value = "42";
  draw();
  markers(places);
  const yrs = [...fixed, "dgm"];
  const allPhotos = [...yrs, ...p.plans];
  const example = p.last === 2025 ? 1956 : p.last;
  const reg = alignment[p.sheet]?.[example];
  const change = p.after
    ? (p.first === p.last
        ? t("One survey only · ", "Nur eine Aufnahme · ") + p.first
        : t("Visible in ", "Sichtbar ") + p.first + " & " + p.last) +
      t(" · changed by ", " · verändert bis ") +
      p.after
    : t("Still present in 2025", "2025 weiterhin vorhanden");
  drawer.innerHTML =
    '<div class="detail"><div class="back"><button id="back">‹ ' +
    t("All cases", "Alle Fälle") +
    '</button><button id="share">' +
    t("Copy link", "Link kopieren") +
    " ›</button></div><small>" +
    no(p) +
    "　/　" +
    p.district +
    ". " +
    t("district", "Bezirk") +
    "　·　" +
    phrases[p.kind] +
    "</small><h1>" +
    p.title[lang] +
    "</h1>" +
    statuses(p) +
    '<p class="meta">' +
    phrases[p.source] +
    " · " +
    t("Confidence", "Sicherheit") +
    " " +
    phrases[p.confidence] +
    "<br>" +
    change +
    '</p><div class="pair">' +
    photograph(p, example) +
    photograph(p, 2025) +
    "</div><p>" +
    p.observation[lang] +
    (p.model
      ? '</p><p class="meta">' +
        t("Flagged in ", "Erkannt im Jahr ") +
        p.model.year +
        " · " +
        (p.model.kind === "axis"
          ? t("line", "Linie")
          : t("rectangle", "Rechteck")) +
        " " +
        p.model.length +
        " m" +
        (p.model.kind === "axis" ? "" : " × " + p.model.width + " m") +
        "<br>" +
        t("Tree cover nearby in 2023", "Baumkronen im Umfeld 2023") +
        " · " +
        Math.round(p.model.trees * 100) +
        "%"
      : "") +
    (p.change
      ? "</p>" +
        chart(p.change.votes, t).outerHTML +
        '<p class="meta">' +
        t("Strongest signal in ", "Stärkstes Signal ") +
        p.change.peak +
        " · " +
        Math.round(100 * p.change.tree) +
        "% " +
        t(
          "trees in a 39 m window. Bars show building texture. Dates above come from visual review.",
          "Baumanteil im 39-m-Fenster. Balken zeigen Gebäudemuster. Die Zeitangaben oben stammen aus der Bildprüfung.",
        )
      : "") +
    "</p><h3>" +
    t("What the records say", "Was die Quellen sagen") +
    "</h3><p>" +
    p.context[lang] +
    (p.plans.length
      ? '</p><div class="plans">' +
        p.plans.map((y) => photograph(p, y)).join("") +
        '</div><p class="meta">' +
        t(
          "City plans and wartime damage map where available. Width ",
          "Stadtpläne und Kriegsschädenkarte je nach Verfügbarkeit. Breite ",
        ) +
        Math.max(500, 2 * Math.floor(p.span / 2)) +
        " m"
      : "") +
    "</p><h3>" +
    t("Survey sequence", "Bildfolge") +
    '</h3><p class="meta">' +
    p.span +
    " m × " +
    p.span +
    " m　·　" +
    t("North up", "Norden oben") +
    "　·　" +
    t("Sheet", "Blatt") +
    " " +
    p.sheet.replace("_", "/") +
    '</p><div class="gallery">' +
    yrs.map((y) => photograph(p, y)).join("") +
    '</div><p class="meta">' +
    t(
      "Tap an image to enlarge. Dates show when a feature was visible. Demolition may have taken place between surveys.",
      "Bild zum Vergrößern antippen. Die Daten begrenzen die Sichtbarkeit. Der Abriss kann früher erfolgt sein.",
    ) +
    "<br>" +
    example +
    " / 2025 · " +
    (reg?.accepted
      ? t(
          "Median alignment error on withheld points",
          "Medianer Lagefehler an Prüfpunkten",
        ) +
        " " +
        reg.test_error_m +
        " m"
      : t(
          "Local shift could not be verified. Allow for positional error.",
          "Lagekorrektur nicht bestätigt. Lagefehler sind möglich.",
        )) +
    "</p><h3>" +
    t("Sources & checks", "Quellen und Prüfung") +
    '</h3><p class="meta">' +
    t("Municipal layers within 60 m", "Städtische Daten im Umkreis von 60 m") +
    " · " +
    (Object.keys(p.hits).length
      ? Object.entries(p.hits)
          .map(([k, v]) => k + " #" + v)
          .join(", ")
      : t("no nearby record in eight layers", "kein Treffer in acht Ebenen")) +
    '</p><details class="uses"><summary>' +
    t("Land use at the centre", "Nutzung in der Bildmitte") +
    '</summary><p class="meta">' +
    t(
      "Original municipal codes and labels. These describe the wider parcel. A path within a forest may be classified as woodland.",
      "Originale Kürzel und Bezeichnungen der Stadt für die umgebende Fläche. Ein Weg im Wald kann als Wald erfasst sein.",
    ) +
    "</p>" +
    p.landuse
      .map(
        (q) =>
          '<a rel="noopener" target="_blank" href="' +
          q.source +
          '">' +
          (q.year === 200708 ? "2007/08" : q.year) +
          " · " +
          (q.features
            .map((f) => (f.label || f.code) + " <small>#" + f.id + "</small>")
            .join(", ") || t("No polygon", "Keine Fläche")) +
          " ›</a>",
      )
      .join("") +
    "</details>" +
    p.sources
      .map(
        (s) =>
          '<a rel="noopener" target="_blank" href="' +
          s.url +
          '">' +
          s.label +
          " ›</a>",
      )
      .join("") +
    '<button id="method">' +
    t("About the evidence", "Zur Quellenlage") +
    " ›</button></div>";
  drawer.scrollTop = 0;
  $("back").onclick = () => {
    list();
    home();
  };
  $("share").onclick = async () => {
    try {
      await navigator.clipboard.writeText(location.href);
      $("share").textContent = t("Copied", "Kopiert");
    } catch {
      show("<p>" + location.href + "</p>");
    }
  };
  $("method").onclick = info;
  function zoom(i: number) {
    const y = allPhotos[i];
    const plan = p.plans.includes(+y);
    show(
      "<h3>" +
        p.title[lang] +
        " · " +
        (plan
          ? +y === 1946
            ? t("War damage c. 1946", "Kriegsschäden um 1946")
            : t("City plan ", "Stadtplan ") + y
          : String(y).toUpperCase()) +
        '</h3><img class="large" src="./' +
        (plan ? "plans/" : "evidence/") +
        p.id +
        "-" +
        y +
        '.jpg" alt="' +
        p.title[lang] +
        '"><div class="back"><button id="prev">‹</button><span>' +
        (plan ? Math.max(500, 2 * Math.floor(p.span / 2)) : p.span) +
        ' m · © Stadt Wien</span><button id="next">›</button></div>',
    );
    $("next").onclick = () => zoom((i + 1) % allPhotos.length);
    $("prev").onclick = () =>
      zoom((i + allPhotos.length - 1) % allPhotos.length);
  }
  for (const el of drawer.querySelectorAll<HTMLButtonElement>(".photo"))
    el.onclick = () => zoom(allPhotos.map(String).indexOf(el.dataset.year!));
}
function info() {
  show(
    "<small>VERLORENES WIEN</small><h1>" +
      t("Reading the atlas", "Den Atlas lesen") +
      "</h1><p>" +
      t(
        "We compare aerial surveys with current vegetation and buildings. A place can disappear in a photograph simply because trees have grown over it. The model flags shapes for inspection. Only reviewed cases appear here.",
        "Wir vergleichen Luftbilder mit heutigen Grünflächen und Gebäuden. Ein Ort kann auf einem Foto allein durch Baumkronen verschwinden. Das Modell markiert Formen. Hier erscheinen nur geprüfte Fälle.",
      ) +
      "</p><h3>" +
      t("Coverage", "Abdeckung") +
      "</h3><p>" +
      count +
      " / " +
      coverage.features.length +
      " " +
      t(
        "sheets have ten survey dates and both elevation layers. Coverage shows individual years. A complete sheet can contain blank areas. The 2025 map uses the city’s latest imagery. Saved images keep their survey date.",
        "Blätter enthalten zehn Bildjahrgänge und beide Höhenmodelle. Die Ebene Abdeckung zeigt die Jahre. Auch vollständige Blätter können Lücken enthalten. Die Karte für 2025 nutzt die jeweils neuesten Bilder der Stadt. Gespeicherte Ausschnitte behalten ihr Aufnahmejahr.",
      ) +
      "</p><p>" +
      t(
        "No match means no identification in the checked layers and texts. Unpublished archives may contain a record. Locations are approximate.",
        "Kein Treffer bedeutet, dass die geprüften Ebenen und Texte keine Identifikation erlaubten. Unveröffentlichte Akten können Hinweise enthalten. Die Positionen sind Näherungswerte.",
      ) +
      "</p><h3>" +
      t("Reading the new signals", "Die neuen Signale lesen") +
      "</h3><p>" +
      t(
        "A random forest compares building-like textures at two scales. Bars show model output for each flight from 1938 to 2025, including two recent seasons in orange. Optical change alone cannot identify a building. Unlock opens a separate encrypted archive of research notes and unverified signals.",
        "Ein Random Forest vergleicht Gebäudemuster in zwei Maßstäben. Die Balken zeigen die Modellwerte für jeden Flug von 1938 bis 2025, die letzten beiden in Orange. Eine optische Veränderung allein bestimmt keinen Bau. Öffnen führt zum verschlüsselten Archiv mit Notizen und ungeprüften Signalen.",
      ) +
      "</p><h3>" +
      t("District note · Simmering", "Bezirkshinweis · Simmering") +
      "</h3><p>" +
      t(
        "Parallel roofs are visible in 1956 and 1961. By 1971 the rows have disappeared. Trees cover much of the site in recent images. City plans and municipal history identify a former depot, later used for refugee accommodation and largely demolished in the 1960s. Individual buildings remain unattributed. We withhold the precise location.",
        "1956 und 1961 sind parallele Dächer erkennbar. 1971 fehlen die Reihen. Heute bedecken Bäume einen großen Teil der Fläche. Stadtpläne und Stadtgeschichte belegen ein ehemaliges Depot, das später als Flüchtlingslager diente und in den 1960er-Jahren großteils abgetragen wurde. Die einzelnen Gebäude bleiben ungeklärt. Die genaue Lage bleibt unveröffentlicht.",
      ) +
      "</p><h3>" +
      t("District note · Floridsdorf", "Bezirkshinweis · Floridsdorf") +
      "</h3><p>" +
      t(
        "A second set of parallel roofs appears in 1938. The site has been divided into smaller plots by 1956. The municipal housing authority records barracks built in 1933 and the later redevelopment of the site. The precise location is withheld.",
        "Weitere parallele Dächer sind 1938 zu erkennen. 1956 ist die Fläche kleinteilig parzelliert. Wiener Wohnen dokumentiert 1933 errichtete Baracken und die spätere Neubebauung des Areals. Die genaue Lage bleibt unveröffentlicht.",
      ) +
      "</p><h3>" +
      t("District note · Döbling", "Bezirkshinweis · Döbling") +
      "</h3><p>" +
      t(
        "Three parallel strips in the 1938 photograph now lie under trees. The city plans of 1904 and 1912 already outline two of them. The terrain model shows three low ridges here. The reason for their spacing remains open. This comparison concerns the shape of the ground. We have withheld the precise location.",
        "Drei parallele Streifen im Luftbild von 1938 liegen heute unter Bäumen. Die Stadtpläne von 1904 und 1912 zeigen bereits zwei der Umrisse. Im Geländemodell sind hier drei niedrige Rücken zu sehen. Warum sie in diesen Abständen liegen, bleibt offen. Der Befund betrifft die Geländeform. Die genaue Lage bleibt unveröffentlicht.",
      ) +
      "</p><h3>" +
      t("District note · Donaustadt", "Bezirkshinweis · Donaustadt") +
      "</h3><p>" +
      t(
        "In a protected landscape, three separate clearings show roof-like shapes in 1938. None has a clear counterpart in 1956. Each is a single-date observation. Agricultural shelters or stacks are possible. No checked source identifies them individually. We keep the locations private.",
        "In einem geschützten Landschaftsraum sind 1938 an drei getrennten Lichtungen dachähnliche Formen zu sehen. 1956 gibt es keine eindeutige Entsprechung. Jede ist nur auf einem Bild zu erkennen. Unterstände oder landwirtschaftliche Stapel sind denkbar. Keine geprüfte Quelle benennt sie einzeln. Die genauen Lagen bleiben unveröffentlicht.",
      ) +
      '</p><div class="downloads">' +
      [
        "places.geojson",
        "places.csv",
        "places.gpkg",
        "coverage.geojson",
        "sources.json",
        "alignment.json",
        "summary.json",
      ]
        .map((f) => '<a href="./' + f + '" download>↓ ' + f + "</a>")
        .join("") +
      '</div><p><a target="_blank" href="https://github.com/norpol/vienna-lost-places#method">' +
      t("Method and limitations", "Methode und Grenzen") +
      ' ›</a></p><p class="meta">© Stadt Wien – data.wien.gv.at · CC BY 4.0 · ' +
      t(
        "Cropped images and derived relief.",
        "Bildausschnitte und abgeleitete Schummerung.",
      ) +
      "</p>",
  );
}
$("info").textContent = t("About & data", "Info & Daten");
$("info").onclick = info;
$("subtitle").textContent = t("VIENNA LOST PLACES", "LUFTBILDATLAS");
$("lang").textContent = lang === "de" ? "EN" : "DE";
$("lang").onclick = () => {
  const url = new URL(location.href);
  url.searchParams.set("lang", lang === "de" ? "en" : "de");
  location.assign(url);
};
$("reset").title = t("Show all places", "Alle Orte zeigen");
$("reset").onclick = home;
$("layers").textContent = t("Layers", "Ebenen") + "  ≡";
const options = $("layerpanel");
$("layers").onclick = () => (options.hidden = !options.hidden);
for (const [layer, label] of [
  ["GRM2023OGD", t("Vegetation 2023", "Grünraum 2023")],
  ["GELAENDMODELLOGD", t("Terrain", "Gelände")],
  ["GENLPLAN1904OGD", t("City plan 1904", "Stadtplan 1904")],
  ["GENLPLAN1912OGD", t("City plan 1912", "Stadtplan 1912")],
  ["BOMBENSCHADENOGD", t("War damage c. 1946", "Kriegsschäden um 1946")],
  ["coverage", t("Coverage", "Abdeckung")],
]) {
  const el = document.createElement("label");
  el.innerHTML = '<input type="checkbox"> ' + label;
  const item =
    layer === "coverage"
      ? L.geoJSON(coverage, {
          style: (f) => ({
            color: f?.properties?.state === "complete" ? "#22e2b9" : "#ffb441",
            weight: 1.6,
            fillOpacity: 0.18,
          }),
          onEachFeature: (f, l) => {
            const a = f.properties;
            l.bindPopup(
              "<strong>" +
                t("Sheet", "Blatt") +
                " " +
                a.sheet.replace("_", "/") +
                "</strong><br>" +
                a.years +
                "<br>" +
                t("Accepted alignment tests", "Bestandene Lagetests") +
                " " +
                a.accepted +
                "/" +
                a.checks +
                "<br>" +
                t("Reference", "Bezugsjahr") +
                " " +
                (a.reference ?? "–") +
                (a.accepted
                  ? ""
                  : "<br>" +
                    t("No verified shift", "Keine bestätigte Korrektur")),
            );
          },
        })
      : L.tileLayer.wms("https://data.wien.gv.at/daten/wms?", {
          layers: layer,
          format: "image/png",
          transparent: true,
          opacity: 0.6,
          pane: "overlayPane",
          maxZoom: 21,
        });
  el.querySelector("input")!.onchange = (e) => {
    if ((e.target as HTMLInputElement).checked) item.addTo(map);
    else item.remove();
  };
  options.append(el);
}
options.insertAdjacentHTML(
  "beforeend",
  "<small>" +
    t(
      "Teal · complete imagery<br>Amber · partial<br>Select a sheet for dates",
      "Türkis · alle Bilddaten<br>Orange · teilweise<br>Blatt für Jahre auswählen",
    ) +
    "</small>",
);
archive(t, bounds["2025"]);
$("info").setAttribute("aria-label", $("info").textContent!);
const target = places.find((p) => p.id === params.get("place"));
if (target) openPlace(target, params.has("a") || params.has("b"));
else {
  list();
  draw();
}
