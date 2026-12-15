"use strict";

const $ = (selector) => document.querySelector(selector);
const token = new URLSearchParams(location.search).get("token") || "";

let socket = null;
let state = null;

function send(command) {
  if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(command));
}

function connect() {
  socket = new WebSocket(`ws://${location.host}/ws?token=${encodeURIComponent(token)}`);
  socket.onmessage = (message) => {
    const data = JSON.parse(message.data);
    if (data.channels) {
      state = data;
      render();
    }
  };
  socket.onclose = () => {
    // bez spojenia by obrazovka ukazovala starý stav ako platný
    $("#summary").textContent = "Spojenie s apkou sa prerušilo";
    $("#summary").dataset.tone = "alarm";
    setTimeout(connect, 1000);
  };
}

/** Prepíše text len pri zmene, aby sa nerušil výber a čítačky. */
function text(element, value) {
  if (element.textContent !== value) element.textContent = value;
}

/** Pole, do ktorého sa práve píše, sa neprepisuje. */
function value(element, next) {
  if (document.activeElement === element) return;
  if (element.type === "checkbox") element.checked = next;
  else if (element.value !== String(next)) element.value = next;
}

/** Zoznam sa postaví nanovo len vtedy, keď sa zmení jeho zloženie. */
function rebuild(container, signature, build) {
  if (container.dataset.signature === signature) return;
  container.dataset.signature = signature;
  container.replaceChildren(...build());
}

function element(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children);
  return node;
}

const STATES = {
  ok: ["V poriadku", "ok", ""],
  ringing: ["Zvoní", "warn", ""],
  feedback: ["Píska", "alarm", ""],
  silence: ["Výpadok", "alarm", "Z mikrofónu ide digitálne ticho"],
  drop: ["Výpadok", "alarm", "Signál je pod šumovým prahom"],
  clipping: ["Clipping", "alarm", "Uber gain na zvukovej karte"],
  crackle: ["Praská", "warn", "Skontroluj kábel a konektor"],
  hum: ["Brum", "warn", "Skontroluj kábel a zem"],
  whine: ["Vysoký tón", "warn", "Skontroluj zdroje, prevodník a kabeláž"],
  crosstalk: ["Presluch", "warn", ""],
};

const hz = (freq) => `${Math.round(freq)} Hz`;
const bandName = (band) => (band >= 1000 ? `${band / 1000} kHz` : `${band} Hz`).replace(".", ",");
const BANDS = [20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000];
const nearestBand = (freq) => BANDS.reduce((a, b) => (Math.abs(Math.log2(freq / b)) < Math.abs(Math.log2(freq / a)) ? b : a));

function describe(channel) {
  const live = channel.live;
  if (channel.measuring) return { state: "Skúška slučky", tone: "warn", detail: "Karta sa práve meria, sledovanie je na chvíľu pozastavené" };
  if (!channel.online && !channel.lost) return { state: "Pripájam sa", tone: "idle", detail: "Karta sa na chvíľu napája" };
  if (!channel.online) return { state: "Odpojené", tone: "alarm", detail: "Skontroluj USB kábel. Po pripojení sa apka napojí sama." };
  if (live.test) {
    const silent = live.test.phase === "silence";
    return {
      state: silent ? "Buď ticho" : "Hovor",
      freq: `${Math.ceil(live.test.remaining)} s`,
      tone: "warn",
      detail: silent ? "Meriam šum mikrofónu" : "Hovor do mikrofónu normálnym hlasom",
    };
  }
  let [label, tone, detail] = STATES[live.state] || STATES.ok;
  let freq = "";
  const tones = live.tones.filter((t) => t.kind === live.state);
  if (live.state === "crosstalk") detail = `Počuť tu ${live.crosstalk}, skontroluj krabičku a kábel`;
  if (tones.length) {
    const strongest = tones.reduce((a, b) => (b.level > a.level ? b : a));
    freq = hz(strongest.freq);
    if (live.state !== "whine") detail = `Stiahni na EQ pásmo ${bandName(nearestBand(strongest.freq))}`;
  }
  if (live.state === "ok" && live.peak < -90) [label, tone, detail] = ["Ticho", "idle", "Ticho sa nehlási, mikrofón nemusí byť živý"];
  if (live.learning) detail = "Učím sa šumový prah, buď ticho";
  if (live.state === "ok" && channel.test_result) {
    const result = channel.test_result;
    return {
      state: result.ok ? "Test prešiel" : "Test našiel chybu",
      tone: result.ok ? "ok" : "warn",
      detail: result.message.replace("Test: ", "").replace(/^./, (c) => c.toUpperCase()),
    };
  }
  return { state: label, tone, detail, freq };
}

function renderChannels() {
  const container = $("#channels");
  const channels = state.channels;
  rebuild(container, JSON.stringify(channels.map((c) => [c.device, c.index])), () =>
    channels.map((channel) => {
      const node = $("#channel-template").content.firstElementChild.cloneNode(true);
      const target = { device: channel.device, channel: channel.index };
      const name = node.querySelector(".name");
      name.addEventListener("change", () => send({ cmd: "set_channel", ...target, name: name.value }));
      name.addEventListener("keydown", (event) => event.key === "Enter" && name.blur());
      node.querySelector(".expect").addEventListener("change", (event) => send({ cmd: "set_channel", ...target, expect_live: event.target.checked }));
      node.querySelector(".test").addEventListener("click", () => send({ cmd: "start_test", ...target }));
      node.querySelector(".learn").addEventListener("click", () => send({ cmd: "learn_noise", ...target }));
      node.querySelector(".dismiss").addEventListener("click", () => send({ cmd: "dismiss_test", ...target }));
      return node;
    })
  );

  channels.forEach((channel, i) => {
    const node = container.children[i];
    const view = describe(channel);
    node.dataset.tone = view.tone;
    value(node.querySelector(".name"), channel.name);
    value(node.querySelector(".expect"), channel.expect_live);
    text(node.querySelector(".source"), `${channel.device}, vstup ${channel.index + 1}`);
    text(node.querySelector(".state"), view.state);
    text(node.querySelector(".freq"), view.freq || "");
    text(node.querySelector(".detail"), view.detail);

    const rms = channel.online ? Math.max(-80, Math.min(0, channel.live.rms)) : -80;
    const fill = node.querySelector(".fill");
    fill.style.width = `${((rms + 80) / 80) * 100}%`;
    fill.classList.toggle("hot", channel.online && channel.live.peak > -6);
    const meter = node.querySelector(".meter");
    meter.setAttribute("aria-valuenow", Math.round(rms));
    const floor = node.querySelector(".floor");
    floor.hidden = channel.floor === null || channel.floor < -80;
    if (!floor.hidden) floor.style.left = `${((channel.floor + 80) / 80) * 100}%`;
    let level = "bez signálu";
    if (channel.online && channel.live.rms > -120) level = `${Math.round(channel.live.rms)} dB`;
    text(node.querySelector(".value"), level);
    text(node.querySelector(".last"), channel.last ? `${channel.last.time} ${channel.last.message}` : "");

    const busy = !channel.online || Boolean(channel.live.test) || channel.live.learning;
    node.querySelector(".test").disabled = busy;
    node.querySelector(".learn").disabled = busy;
    node.querySelector(".dismiss").hidden = !channel.test_result;
  });
  $("#empty").hidden = channels.length > 0 || state.waiting.length > 0;
}

function renderSummary() {
  const summary = $("#summary");
  const views = state.channels.map((c) => ({ name: c.name, ...describe(c) }));
  const alarms = views.filter((v) => v.tone === "alarm");
  const warnings = views.filter((v) => v.tone === "warn");
  const worst = alarms[0] || warnings[0];
  let label = "Všetko v poriadku";
  let tone = "ok";
  if (worst) {
    const rest = alarms.length + warnings.length - 1;
    label = `${worst.name}: ${worst.state.toLowerCase()}` + (rest ? ` (a ďalšie ${rest})` : "");
    tone = alarms.length ? "alarm" : "warn";
  } else if (state.waiting.length) {
    [label, tone] = ["Čakám na zvukovú kartu", "alarm"];
  } else if (!views.length) {
    [label, tone] = ["Nič sa nesleduje", "idle"];
  }
  text(summary, label);
  summary.dataset.tone = tone;

  const notice = [];
  if (state.demo) notice.push("Demo režim: zvuk je umelý, mikrofóny sa nepočúvajú.");
  if (state.waiting.length) notice.push(`Nepripojené: ${state.waiting.join(", ")}.`);
  if (state.error) notice.push(state.error);
  text($("#notice"), notice.join(" "));
  $("#notice").hidden = notice.length === 0;
}

function renderRingout() {
  text($("#ringout-toggle"), state.ringout.active ? "Zastaviť ring-out" : "Spustiť ring-out");
  rebuild($("#ringout-rows"), JSON.stringify(state.ringout.items), () =>
    state.ringout.items.map((item) =>
      element(
        "tr",
        {},
        element("td", {}, hz(item.freq)),
        element("td", {}, bandName(item.band)),
        element("td", {}, item.channels.join(", ")),
        element("td", {}, item.kind === "feedback" ? "Pískalo" : "Zvonilo"),
        element("td", {}, String(item.count))
      )
    )
  );
}

function renderEvents() {
  const events = state.events;
  const signature = events.length ? `${events.length} ${events[0].time} ${events[0].message} ${events[0].name}` : "";
  rebuild($("#event-rows"), signature, () =>
    events.map((event) => {
      const row = element(
        "tr",
        {},
        element("td", {}, event.time),
        element("td", {}, event.name || event.device),
        element("td", {}, event.message)
      );
      row.dataset.severity = event.active ? event.severity : "info";
      return row;
    })
  );
}

function renderSettings() {
  const devices = $("#devices");
  const signature = JSON.stringify(state.devices.map((d) => [d.key, d.present, d.selected, d.channels.map((c) => [c.index, c.enabled, c.name])]));
  rebuild(devices, signature, () => {
    if (!state.devices.length) return [element("p", {}, "Nenašlo sa žiadne vstupné zariadenie.")];
    return state.devices.map((device) => {
      const box = element("input", { type: "checkbox", checked: device.selected });
      box.addEventListener("change", () => {
        const keys = state.devices.filter((d) => (d.key === device.key ? box.checked : d.selected)).map((d) => d.key);
        send({ cmd: "select_devices", keys });
      });
      const channels = device.channels.map((channel) => {
        const enabled = element("input", { type: "checkbox", checked: channel.enabled });
        enabled.addEventListener("change", () => send({ cmd: "set_channel", device: device.key, channel: channel.index, enabled: enabled.checked }));
        return element("label", { className: "check" }, enabled, `Vstup ${channel.index + 1}: ${channel.name}`);
      });
      return element(
        "div",
        { className: "device" },
        element("label", { className: "check" }, box, device.present ? device.key : `${device.key} (nepripojené)`),
        element("div", { className: "device-channels" }, ...channels)
      );
    });
  });

  const presets = $("#preset-list");
  rebuild(presets, JSON.stringify(state.presets), () => state.presets.map((name) => element("option", { value: name }, name)));
  $("#preset-load").disabled = state.presets.length === 0;

  const sound = state.sound;
  const output = $("#sound-output");
  const outputs = [...new Set([sound.output, ...sound.outputs].filter(Boolean))];
  rebuild(output, JSON.stringify(outputs), () => [
    element("option", { value: "" }, "Vyber výstup zvuku"),
    ...outputs.map((name) => element("option", { value: name }, name)),
  ]);
  value(output, sound.output);
  value($("#sound-enabled"), sound.enabled);
  $("#sound-test").disabled = !sound.output;

  const thresholds = $("#thresholds");
  rebuild(thresholds, state.thresholds.map((t) => t.key).join(), () => {
    const groups = new Map();
    for (const item of state.thresholds) {
      if (!groups.has(item.group)) groups.set(item.group, element("div", { className: "group" }, element("h3", {}, item.group)));
      const input = element("input", { type: "number", step: item.step, id: `t-${item.key}` });
      input.addEventListener("change", () => input.value !== "" && send({ cmd: "set_threshold", key: item.key, value: Number(input.value) }));
      groups.get(item.group).append(
        element("label", { className: "threshold" }, element("span", {}, item.label), input, element("span", {}, item.unit))
      );
    }
    return [...groups.values()];
  });
  for (const item of state.thresholds) value(document.getElementById(`t-${item.key}`), item.value);
}

const LOOP_TONES = { ok: ["V poriadku", "ok"], vystraha: ["Vystraha", "warn"], chyba: ["Chyba", "alarm"] };
const loopSelected = new Map();
const number = (value, digits = 1) => value.toFixed(digits).replace(".", ",").replace("-", "−");

function responseChart(points) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 300 96");
  svg.setAttribute("class", "response");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Odozva reťazca od 50 Hz do 16 kHz");
  const x = (freq) => 8 + (Math.log(freq / 50) / Math.log(16000 / 50)) * 284;
  const y = (level) => 48 - Math.max(-12, Math.min(12, level)) * 4;
  const add = (tag, attributes) => {
    const node = document.createElementNS(ns, tag);
    for (const [key, val] of Object.entries(attributes)) node.setAttribute(key, val);
    svg.append(node);
  };
  for (const level of [-6, 0, 6]) add("line", { x1: 8, x2: 292, y1: y(level), y2: y(level), class: level === 0 ? "zero" : "grid" });
  add("polyline", { points: points.map(([f, v]) => `${x(f).toFixed(1)},${y(v).toFixed(1)}`).join(" "), class: "curve" });
  return svg;
}

function loopResult(row) {
  const [label, tone] = LOOP_TONES[row.state] || LOOP_TONES.ok;
  const findings = row.findings.length
    ? row.findings.map((f) => element("li", { className: f.severity }, element("strong", {}, f.message), element("span", {}, f.hint)))
    : [element("li", { className: "none" }, element("strong", {}, row.signal ? "Nenašla sa žiadna chyba" : "Bez merania"))];
  const metrics = [];
  if (row.signal && row.gain_db !== null) {
    const add = (name, value) => metrics.push(element("div", {}, element("dt", {}, name), element("dd", {}, value)));
    add("Hlasitosť", `${number(row.gain_db)} dB`);
    add("Šum", `${number(row.noise_dbfs, 0)} dBFS`);
    add("Odstup od šumu", `${number(row.snr_db, 0)} dB`);
    add("Skreslenie", `${number(row.thd_percent, 2)} %`);
    add("Oneskorenie", `${Math.round(row.delay_ms)} ms`);
    if (row.isolation) add("Presluch", `${row.isolation.bounded ? "nad " : ""}${number(row.isolation.db, 0)} dB`);
  }
  const node = element(
    "article",
    { className: "loop-result" },
    element("div", { className: "loop-head" }, element("h3", {}, row.name), element("span", { className: "loop-state" }, label)),
    element("ul", { className: "findings" }, ...findings),
    element("dl", { className: "metrics" }, ...metrics)
  );
  node.dataset.tone = tone;
  if (row.response.length) node.append(responseChart(row.response), element("p", { className: "caption" }, "Odozva od 50 Hz do 16 kHz, rozsah ±12 dB"));
  return node;
}

function renderLoop() {
  const loop = state.loop;
  const cards = loop.cards;
  for (const card of cards) if (!loopSelected.has(card.key)) loopSelected.set(card.key, true);
  const outputs = [...new Set([...loop.outputs, ...cards.map((c) => c.output)].filter(Boolean))];
  rebuild($("#loop-cards"), JSON.stringify([cards.map((c) => [c.key, c.present]), outputs]), () => {
    if (!cards.length) return [element("p", {}, "Najprv v Nastaveniach vyber zvukové karty.")];
    return cards.map((card) => {
      const box = element("input", { type: "checkbox", checked: loopSelected.get(card.key) });
      box.addEventListener("change", () => loopSelected.set(card.key, box.checked));
      const select = element("select", { "aria-label": `Výstup pre ${card.key}`, id: `loop-out-${cards.indexOf(card)}` },
        element("option", { value: "" }, "Vyber výstup karty"),
        ...outputs.map((name) => element("option", { value: name }, name)));
      select.addEventListener("change", () => send({ cmd: "loop_choose", device: card.key, output: select.value }));
      return element("div", { className: "loop-card" },
        element("label", { className: "check" }, box, card.present ? card.key : `${card.key} (nepripojené)`),
        element("label", {}, "Výstup ", select));
    });
  });
  cards.forEach((card, i) => {
    const select = document.getElementById(`loop-out-${i}`);
    if (select) {
      value(select, card.output);
      select.disabled = loop.running;
    }
  });
  value($("#loop-level"), loop.level);
  const chosen = cards.filter((c) => loopSelected.get(c.key));
  $("#loop-start").disabled = loop.running || !chosen.length || chosen.some((c) => !c.present || !c.output);
  $("#loop-cancel").hidden = !loop.running;
  $("#loop-level").disabled = $("#loop-label").disabled = loop.running;
  const progress = loop.progress;
  text($("#loop-progress"), loop.running && progress ? `${progress.text}` : "");
  text($("#loop-message"), loop.message);
  $("#loop-message").hidden = !loop.message;
  rebuild($("#loop-changes"), JSON.stringify(loop.changes), () => loop.changes.map((line) => element("p", {}, line)));
  $("#loop-changes").hidden = loop.changes.length === 0;
  rebuild($("#loop-results"), JSON.stringify([loop.time, loop.results.map((r) => [r.name, r.state])]), () =>
    loop.results.length
      ? [element("h2", {}, `Výsledok z ${loop.time}${loop.label ? `, ${loop.label}` : ""}`), ...loop.results.map(loopResult)]
      : []
  );
}

function render() {
  text($("#version"), state.version);
  renderLoop();
  renderSummary();
  renderChannels();
  renderRingout();
  renderEvents();
  renderSettings();
}

function show(view) {
  for (const name of ["mics", "ringout", "loop", "events", "settings", "help"]) $(`#view-${name}`).hidden = name !== view;
  for (const button of document.querySelectorAll("nav button")) {
    if (button.dataset.view === view) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  if (view === "settings" || view === "loop") send({ cmd: "refresh" });
}

for (const button of document.querySelectorAll("[data-view]")) button.addEventListener("click", () => show(button.dataset.view));
$("#ringout-toggle").addEventListener("click", () => send({ cmd: "ringout", action: state.ringout.active ? "stop" : "start" }));
$("#ringout-clear").addEventListener("click", () => send({ cmd: "ringout", action: "clear" }));
$("#open-logs").addEventListener("click", () => send({ cmd: "open_logs" }));
$("#refresh").addEventListener("click", () => send({ cmd: "refresh" }));
$("#preset-save").addEventListener("click", () => send({ cmd: "save_preset", name: $("#preset-name").value }));
$("#preset-load").addEventListener("click", () => send({ cmd: "load_preset", name: $("#preset-list").value }));
$("#sound-enabled").addEventListener("change", (event) => send({ cmd: "sound", enabled: event.target.checked }));
$("#sound-output").addEventListener("change", (event) => send({ cmd: "sound", output: event.target.value }));
$("#sound-test").addEventListener("click", () => send({ cmd: "sound", test: true }));
$("#loop-start").addEventListener("click", () => {
  const chosen = state.loop.cards.filter((c) => loopSelected.get(c.key));
  send({
    cmd: "start_loop",
    devices: chosen.map((c) => c.key),
    outputs: Object.fromEntries(chosen.map((c) => [c.key, c.output])),
    level: Number($("#loop-level").value),
    label: $("#loop-label").value,
  });
});
$("#loop-cancel").addEventListener("click", () => send({ cmd: "cancel_loop" }));
$("#thresholds-reset").addEventListener("click", () => send({ cmd: "reset_thresholds" }));
$("#year").textContent = new Date().getFullYear();

connect();
