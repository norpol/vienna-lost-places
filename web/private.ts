import L from "leaflet";
import "./private.css";

type Translate = (en: string, de: string) => string;
interface RecordData {
  title?: string;
  body?: string;
  refs?: [string, string][];
  near: { name: string; m: number; page: number }[];
  sheet: string;
  lon: number;
  lat: number;
  district: number;
  mode?: string;
  peak?: number;
  rank?: number;
  votes?: number[];
  tree?: number;
  green?: number;
  hits: Record<string, string>;
  use: Record<string, { code: string; label: string; id: number }[]>;
  image: [string, number, number];
}
const dates = [1938, 1956, 1961, 1971, 1976, 1981, 1986, 1992, 2024, 2025];
export function chart(votes: number[], t: Translate) {
  const plot = document.createElement("div");
  plot.className = "series";
  for (const [i, y] of dates.entries()) {
    const b = document.createElement("span");
    b.title = y + " · " + Math.round(votes[i] * 100) + "%";
    const bar = document.createElement("i");
    bar.style.height = votes[i] * 45 + 1 + "px";
    b.append(bar, String(y).slice(-2));
    plot.append(b);
  }
  const label = document.createElement("small");
  label.textContent = t(
    "Building texture · 1938–2025",
    "Gebäudemuster · 1938–2025",
  );
  plot.prepend(label);
  return plot;
}
function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  text = "",
  cls = "",
) {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = text;
  return el;
}
function choice(label: string) {
  const s = element("select");
  s.setAttribute("aria-label", label);
  return s;
}
const decoder = new TextDecoder();
async function readCipher(name: string, key: CryptoKey, signal: AbortSignal) {
  if (!/^(index|[0-9a-f]{16}-[0-9]+)\.bin$/.test(name)) throw Error();
  const res = await fetch("./locked/" + name, {
    signal,
    referrerPolicy: "no-referrer",
    cache: name === "index.bin" ? "no-store" : "default",
  });
  if (!res.ok) throw Error("offline");
  const bytes = new Uint8Array(await res.arrayBuffer());
  return await crypto.subtle.decrypt(
    {
      name: "AES-GCM",
      iv: bytes.slice(0, 12),
      additionalData: new TextEncoder().encode("vienna-v1/" + name),
    },
    key,
    bytes.slice(12),
  );
}
export function archive(t: Translate, bounds: number[]) {
  const button = document.querySelector<HTMLButtonElement>("#private")!;
  button.textContent = t("Unlock", "Öffnen");
  button.onclick = () => {
    const dialog = element("dialog", "", "vault");
    dialog.setAttribute(
      "aria-label",
      t("Private research", "Private Forschung"),
    );
    const stop = new AbortController();
    let dispose = () => {};
    const close = () => dialog.close();
    dialog.addEventListener(
      "close",
      () => {
        stop.abort();
        dispose();
        window.removeEventListener("pagehide", close);
        dialog.replaceChildren();
        dialog.remove();
        button.focus();
      },
      { once: true },
    );
    window.addEventListener("pagehide", close);
    const cancel = element("button", "×", "vclose");
    cancel.setAttribute("aria-label", t("Close", "Schließen"));
    cancel.onclick = close;
    const form = element("form", "", "unlock");
    const input = element("input");
    input.type = "password";
    input.required = true;
    input.autocomplete = "off";
    input.spellcheck = false;
    input.placeholder = t(
      "64-character access key",
      "Zugangsschlüssel (64 Zeichen)",
    );
    input.setAttribute("aria-label", input.placeholder);
    const submit = element(
      "button",
      t("Unlock research", "Forschung öffnen"),
      "solid",
    );
    const err = element("p", "", "v-error");
    err.setAttribute("role", "alert");
    const load = element("input");
    load.type = "file";
    load.accept = ".txt";
    load.setAttribute(
      "aria-label",
      t("Choose key file", "Schlüsseldatei auswählen"),
    );
    const label = element(
      "label",
      t("Or choose the key file", "Oder Schlüsseldatei auswählen"),
    );
    label.append(load);
    load.onchange = async () => {
      const file = load.files?.[0];
      if (file && file.size < 256) {
        input.value = (await file.text()).trim();
        form.requestSubmit();
      } else
        err.textContent = t(
          "Choose the small text key file.",
          "Bitte die kleine Schlüsseldatei wählen.",
        );
      load.value = "";
    };
    form.append(
      element("small", t("Encrypted archive", "Verschlüsseltes Archiv")),
      element("h2", t("Private research", "Private Forschung")),
      element(
        "p",
        t(
          "Sensitive comparisons and the model queue. The key stays in this tab. Closing the archive locks it again.",
          "Sensible Bildvergleiche und Modellvorschläge. Der Schlüssel bleibt in diesem Tab. Beim Schließen wird das Archiv gesperrt.",
        ),
      ),
      input,
      label,
      submit,
      err,
    );
    form.onsubmit = async (ev) => {
      ev.preventDefault();
      if (submit.disabled) return;
      submit.disabled = true;
      err.textContent = t("Opening…", "Laden…");
      try {
        const value = input.value.trim();
        input.value = "";
        if (!crypto.subtle) throw Error("secure");
        if (!/^[a-f0-9]{64}$/i.test(value)) throw Error();
        const bytes = Uint8Array.from(value.match(/../g)!, (v) =>
          parseInt(v, 16),
        );
        const key = await crypto.subtle.importKey(
          "raw",
          bytes,
          "AES-GCM",
          false,
          ["decrypt"],
        );
        bytes.fill(0);
        const raw = await readCipher("index.bin", key, stop.signal);
        const data = JSON.parse(decoder.decode(raw));
        if (!dialog.open) return;
        dispose = viewer(dialog, t, data.records, key, stop.signal, bounds);
      } catch (error) {
        submit.disabled = false;
        err.textContent =
          error instanceof Error && error.message === "offline"
            ? t(
                "Archive missing. Check the deployment.",
                "Archiv nicht verfügbar. Veröffentlichung prüfen.",
              )
            : error instanceof Error && error.message === "secure"
              ? t("Use HTTPS or localhost.", "HTTPS oder localhost verwenden.")
              : t(
                  "Could not unlock. Check the key and archive.",
                  "Öffnen fehlgeschlagen. Schlüssel und Archiv prüfen.",
                );
      }
    };
    document.body.append(dialog);
    dialog.append(cancel, form);
    dialog.showModal();
    input.focus();
  };
}
function viewer(
  dialog: HTMLDialogElement,
  t: Translate,
  records: RecordData[],
  key: CryptoKey,
  signal: AbortSignal,
  bounds: number[],
) {
  dialog.classList.add("open");
  const top = element("div", "", "vtop");
  const lock = element("button", t("Lock & close", "Sperren"), "solid");
  lock.onclick = () => dialog.close();
  top.append(
    element("b", t("Private research", "Private Forschung")),
    element("small", t("Keep locations private", "Orte vertraulich behandeln")),
    lock,
  );
  const grid = element("div", "", "vgrid");
  const side = element("section", "", "vside");
  const search = element("input");
  search.type = "search";
  search.autocomplete = "off";
  search.placeholder = t("Site, record or sheet", "Ort, Eintrag oder Blatt");
  search.setAttribute("aria-label", search.placeholder);
  const filter = choice(t("Review group", "Prüfgruppe"));
  for (const [value, title] of [
    ["notes", t("Research notes", "Forschungsnotizen")],
    ["shortlist", t("Forest shortlist", "Waldauswahl")],
    ["all", t("All records", "Alle Einträge")],
    ["model", t("Model queue", "Modellvorschläge")],
    ["empty", t("No nearby index hit", "Kein Eintrag im Umkreis")],
    ["repeat", t("Repeated signal", "Wiederholtes Signal")],
    ["brief", t("Brief signal", "Kurzes Signal")],
    ["conversion", t("Land-use change", "Nutzungswechsel")],
    ["trees", t("70%+ trees", "Ab 70 % Bäume")],
  ])
    filter.add(new Option(title, value));
  const district = choice(t("District", "Bezirk"));
  district.add(new Option(t("All districts", "Alle Bezirke"), ""));
  for (let i = 1; i <= 23; i++)
    district.add(new Option(String(i) + ".", String(i)));
  district.add(new Option(t("Buffer", "Puffer"), "0"));
  const filters = element("div", "", "vfilters");
  filters.append(filter, district);
  const stat = element("small", "", "vstat");
  const list = element("div", "", "vlist");
  const panel = element("article", "", "vdetail");
  const mapEl = element("div", "", "vmap");
  const leftPane = element("div", "", "vindex");
  leftPane.append(mapEl, search, filters, stat, list);
  side.append(leftPane);
  grid.append(side, panel);
  dialog.replaceChildren(top, grid);
  const m = L.map(mapEl, {
    attributionControl: false,
    preferCanvas: true,
    minZoom: 8,
    zoomSnap: 0.25,
    maxZoom: 16,
    zoomAnimation: false,
    fadeAnimation: false,
  });
  const region = L.latLngBounds([bounds[1], bounds[0]], [bounds[3], bounds[2]]);
  L.imageOverlay("./2025.webp", region).addTo(m);
  const layer = L.layerGroup().addTo(m);
  const cursor = L.circleMarker([48.2, 16.3], {
    interactive: false,
    color: "#fff",
    weight: 3,
    fillColor: "#ef572e",
    fillOpacity: 1,
    radius: 7,
  });
  const modes: Record<string, string> = {
    repeat: t("Repeated", "Wiederholt"),
    brief: t("Brief", "Kurz"),
    conversion: t("Land use", "Nutzung"),
  };
  const labels = records.map(
    (r, i) =>
      r.title ||
      "#" +
        (i + 1) +
        " · " +
        (r.near[0]?.name || t("Sheet ", "Blatt ") + r.sheet),
  );
  const corpus = records.map((r, i) =>
    [
      labels[i],
      r.body,
      r.sheet,
      r.peak,
      r.near.map((q) => q.name),
      Object.values(r.hits),
      Object.keys(r.hits),
    ]
      .join(" ")
      .toLocaleLowerCase(),
  );
  let current = -1,
    generation = 0,
    batch = "",
    cache: ArrayBuffer | undefined,
    loaded = 0,
    filtered: number[] = [];
  const buttons = new Map<number, HTMLButtonElement>();
  function renderMore() {
    for (const i of filtered.slice(loaded, loaded + 50)) {
      const r = records[i];
      const b = element("button", "", "vrow");
      b.append(
        element(
          "small",
          (r.district || "–") +
            " · " +
            (r.body ? t("Notes", "Notiz") : modes[r.mode!]) +
            (r.peak ? " · " + r.peak : ""),
        ),
        element("b", labels[i]),
      );
      b.onclick = () => select(i);
      b.classList.toggle("here", i === current);
      buttons.set(i, b);
      list.append(b);
    }
    loaded += 50;
  }
  list.onscroll = () => {
    if (
      loaded < filtered.length &&
      list.scrollTop + list.clientHeight + 150 >= list.scrollHeight
    )
      renderMore();
  };
  function update() {
    const q = search.value.toLocaleLowerCase().trim(),
      f = filter.value;
    filtered = [];
    buttons.clear();
    layer.clearLayers();
    cursor.remove();
    records.forEach((r, i) => {
      if (district.value !== "" && r.district !== +district.value) return;
      if (!corpus[i].includes(q)) return;
      if (!(
        f === "all" ||
        (f === "notes" && r.body) ||
        (f === "model" && r.mode) ||
        (f === "shortlist" &&
          r.mode === "repeat" &&
          (r.tree ?? 0) >= 0.7 &&
          !Object.keys(r.hits).length) ||
        (f === "trees" && (r.tree ?? 0) >= 0.7) ||
        (f === "empty" && r.mode && !Object.keys(r.hits).length) ||
        r.mode === f
      ))
        return;
      filtered.push(i);
    });
    list.replaceChildren();
    list.scrollTop = 0;
    loaded = 0;
    renderMore();
    stat.textContent =
      filtered.length + " / " + records.length + " · © Stadt Wien";
    for (const i of filtered) {
      const r = records[i];
      L.circleMarker([r.lat, r.lon], {
        radius: filtered.length > 500 ? 3 : 5,
        weight: 1,
        color: "#163930",
        fillColor: r.body ? "#ffd366" : "#a6efd4",
        fillOpacity: 0.9,
      })
        .on("click", () => select(i))
        .addTo(layer);
    }
    if (filtered.length) {
      m.fitBounds(
        L.latLngBounds(filtered.map((i) => [records[i].lat, records[i].lon])),
        { padding: [12, 12], maxZoom: 14 },
      );
      select(filtered[0], false);
    } else {
      generation++;
      panel.replaceChildren(element("p", t("No results.", "Keine Treffer.")));
    }
  }
  function link(name: string, url: string) {
    const a = element("a", name);
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    if (url.startsWith("https://")) a.href = url;
    return a;
  }
  async function select(i: number, focus = true) {
    const r = records[i],
      ticket = ++generation;
    buttons.get(current)?.classList.remove("here");
    current = i;
    buttons.get(i)?.classList.add("here");
    cursor.setLatLng([r.lat, r.lon]).addTo(m).bringToFront();
    if (focus) m.setView([r.lat, r.lon], Math.max(m.getZoom(), 13));
    panel.scrollTop = 0;
    const pictures = element(
      "div",
      t("Loading photographs…", "Bilder laden…"),
      "vphotos",
    );
    const caption = r.body
      ? t(
          "Research note · original text in English",
          "Forschungsnotiz · Originaltext auf Englisch",
        )
      : t(
          "Unverified model signal · nearby names are landmarks only",
          "Ungeprüftes Signal · Ortsnamen dienen nur zur Orientierung",
        );
    panel.replaceChildren(
      element("small", caption),
      element("h2", labels[i]),
      element(
        "code",
        r.lat.toFixed(6) +
          ", " +
          r.lon.toFixed(6) +
          " · " +
          r.sheet.replace("_", "/"),
      ),
      pictures,
    );
    if (filter.value === "shortlist")
      panel.append(
        element(
          "p",
          t(
            "Forest shortlist · Strong signal in consecutive surveys, at least 70% tree cover and no hit within 60 m in the eight cultural layers.",
            "Waldauswahl · Starkes Signal in aufeinanderfolgenden Aufnahmen, mindestens 70 % Bäume und kein Treffer in acht Kulturebenen im Umkreis von 60 m.",
          ),
          "meta",
        ),
      );
    if (r.body) {
      // The reference list below already contains the clickable citations.
      panel.append(
        element("p", r.body.replace(/\[([^\]]+)\]\(https:\/\/[^)]+\)/g, "$1")),
      );
    }
    if (r.votes) {
      panel.append(
        chart(r.votes, t),
        element(
          "p",
          t("Rank score", "Rangwert") +
            " " +
            r.rank?.toFixed(2) +
            " · " +
            Math.round(r.tree! * 100) +
            "% " +
            t(
              "trees in a 39 m window. Bars measure texture. They cannot establish a loss.",
              "Baumanteil im 39-m-Fenster. Balken zeigen Bildmuster, keine Verlustwahrscheinlichkeit.",
            ),
          "meta",
        ),
      );
    }
    const land = element("div", "", "vuse");
    for (const y of [1981, 1985, 1991, 1997, 2003, 200708, 2012, 2024]) {
      const cell = element("div");
      cell.append(
        element("small", y === 200708 ? "2007/08" : String(y)),
        element("b", r.use[y].map((x) => x.label || x.code).join(", ") || "—"),
        element("small", r.use[y].map((x) => "#" + x.id).join(", ")),
      );
      land.append(cell);
    }
    panel.append(
      element("h3", t("Municipal land use", "Realnutzung")),
      land,
      element("h3", t("Eight inventories · 60 m", "Acht Inventare · 60 m")),
      element(
        "p",
        Object.entries(r.hits)
          .map(([k, v]) => k + " #" + v)
          .join(" · ") ||
          t(
            "No indexed object nearby. Archives may hold more.",
            "Kein Objekt im Umkreis. Weitere Akten sind möglich.",
          ),
        "meta",
      ),
    );
    panel.append(
      element(
        "h3",
        t("Sources and nearby names", "Quellen und nahe Ortsnamen"),
      ),
    );
    for (const [label, url] of r.refs || []) panel.append(link(label, url));
    for (const n of r.near)
      panel.append(
        link(
          n.name + " · " + n.m + " m",
          "https://www.geschichtewiki.wien.gv.at/?curid=" + n.page,
        ),
      );
    panel.append(
      element(
        "p",
        t(
          "Image centres are approximate. No access is implied.",
          "Bildmitten sind Näherungswerte. Kein Zutrittsrecht.",
        ) + " © Stadt Wien – data.wien.gv.at · CC BY 4.0",
        "meta",
      ),
    );
    try {
      const [name, start, length] = r.image;
      const bytes =
        batch === name && cache ? cache : await readCipher(name, key, signal);
      if (ticket !== generation || signal.aborted) return;
      cache = bytes;
      batch = name;
      const sprite = await createImageBitmap(
        new Blob([bytes.slice(start, start + length)], { type: "image/webp" }),
      );
      if (ticket !== generation || signal.aborted) {
        sprite.close();
        return;
      }
      const size = sprite.width / 4;
      const crop = (idx: number) => {
        const c = element("canvas");
        c.width = size;
        c.height = size;
        c.getContext("2d")!.drawImage(
          sprite,
          (idx % 4) * size,
          Math.floor(idx / 4) * size,
          size,
          size,
          0,
          0,
          size,
          size,
        );
        return c;
      };
      const cells = [...dates, t("Ground", "Relief")].map((y, j) => {
        const el = element("button");
        el.append(crop(j), element("span", String(y)));
        return el;
      });
      sprite.close();
      const pair = element("button", "", "vpair");
      pair.title = t(
        "Enlarge or reduce comparison",
        "Bildvergleich vergrößern oder verkleinern",
      );
      pair.setAttribute("aria-label", pair.title);
      pair.setAttribute("aria-pressed", "false");
      pair.onclick = () => {
        pair.setAttribute(
          "aria-pressed",
          String(pictures.classList.toggle("enlarged")),
        );
        pair.scrollIntoView({ block: "nearest" });
      };
      const fields = [
        choice(t("Left year", "Jahr links")),
        choice(t("Right year", "Jahr rechts")),
      ];
      const slide = element("input");
      slide.type = "range";
      slide.value = "50";
      slide.setAttribute("aria-label", t("Image divider", "Bildtrenner"));
      const controls = element("div", "", "vselect");
      controls.append(fields[0], slide, fields[1]);
      const draw = () => {
        const [a, b] = fields.map((s) =>
          cells[s.selectedIndex].querySelector("canvas")!,
        );
        const c = element("canvas");
        c.width = size;
        c.height = size;
        const ctx = c.getContext("2d")!;
        ctx.drawImage(b, 0, 0);
        const split = (size * +slide.value) / 100;
        if (split) ctx.drawImage(a, 0, 0, split, size, 0, 0, split, size);
        ctx.fillStyle = "#ffcb70";
        ctx.fillRect(split, 0, 1, size);
        pair.replaceChildren(c);
      };
      fields.forEach((s, j) => {
        for (const [n, cell] of cells.entries())
          s.add(new Option(cell.textContent!, String(n)));
        s.selectedIndex = j ? 9 : Math.max(0, dates.indexOf(r.peak || 1938));
        s.onchange = draw;
      });
      slide.oninput = draw;
      const thumbs = element("div", "", "vthumbs");
      cells.forEach((b, j) => {
        b.onclick = () => {
          fields[0].selectedIndex = j;
          draw();
        };
        thumbs.append(b);
      });
      pictures.replaceChildren(pair, thumbs, controls);
      draw();
    } catch {
      if (ticket === generation && !signal.aborted)
        pictures.textContent = t(
          "Image batch unavailable. Select the row to retry.",
          "Bilder nicht verfügbar. Zeile erneut wählen.",
        );
    }
  }
  let pending: number | undefined;
  search.oninput = () => {
    window.clearTimeout(pending);
    pending = window.setTimeout(update, 180);
  };
  filter.onchange = update;
  district.onchange = update;
  m.invalidateSize();
  update();
  lock.focus();
  return () => {
    generation++;
    window.clearTimeout(pending);
    cache = undefined;
    layer.clearLayers();
    cursor.remove();
    // Leaflet may still have queued canvas paints from a fast fitBounds.
    requestAnimationFrame(() => m.remove());
    buttons.clear();
  };
}
