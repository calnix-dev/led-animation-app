"use strict";
// Shows and sends animations to LED name badges with Calnix's firmware, over Web Bluetooth.
const W = 44, H = 11, STRIP = 11, HEADER = 64, SHADE_STRIPS = 18, SHADE_FRAME = SHADE_STRIPS * STRIP;
const ROOM = 262144, ORIGINAL_ROOM = 8000, CHUNK = 16;
const SHADE_FPS = [2, 4, 6, 8, 10, 15, 20, 30, 40, 60];
const LOOKS = [0, 1, 2, 3, 5, 8, 11, 15].map(level => (level / 15) ** (1 / 2.2));
const COLORS = { red: ["#ff3b28", "#2a0b09", "#120404"], green: ["#3dff5a", "#0a260e", "#031004"], blue: ["#3d7bff", "#0b1430", "#040814"],
  white: ["#f4f8ff", "#22242a", "#0c0d10"], yellow: ["#ffd21f", "#2a2207", "#120e03"], pink: ["#ff5fb8", "#2a0f1f", "#12060d"] };
// Written out in full: Bluefy can't read the short numbers
const [SERVICE, WRITE, PACKED, INFO, FIRMWARE, SETTINGS, SETTING] = ["fee0", "fee1", "fee2", "180a", "2a26", "f055", "f057"].map(short => `0000${short}-0000-1000-8000-00805f9b34fb`);
const $ = id => document.getElementById(id);
const pause = ms => new Promise(done => setTimeout(done, ms));
const capital = text => text[0].toUpperCase() + text.slice(1);

// ---- what a badge gets: 64 bytes that describe up to 8 messages, then their dots ----

/** messages: [{data, mode, speed (1 to 10), shaded, blink, border}] */
function buildPayload(messages) {
  const size = HEADER + messages.reduce((sum, m) => sum + m.data.length, 0);
  const out = new Uint8Array(Math.ceil(size / CHUNK) * CHUNK);
  out.set([0x77, 0x61, 0x6e, 0x67]);
  let at = HEADER;
  messages.forEach((m, n) => {
    out[6] |= (m.blink ? 1 : 0) << n;
    out[7] |= (m.border ? 1 : 0) << n;
    out[8 + n] = m.speed - 1 << 4 | m.mode;
    const strips = m.data.length / STRIP;
    out[16 + 2 * n] = strips >> 8;
    out[17 + 2 * n] = strips & 255;
    if (m.shaded) { out[44] = 0x54; out[45] = 0x4c; out[47] |= 1 << n; }
    out.set(m.data, at);
    at += m.data.length;
  });
  return out;
}

/** The time goes along with it, for the badge's clock. */
function stamped(payload, now = new Date()) {
  const out = payload.slice();
  out.set([now.getFullYear() & 255, now.getMonth() + 1, now.getDate(), now.getHours(), now.getMinutes(), now.getSeconds()], 38);
  return out;
}

const hasShades = p => p[44] === 0x54 && p[45] === 0x4c && p[47] !== 0;
const needsBig = p => p.length > 32256 || hasShades(p) && p.subarray(8, 16).some(mode => mode >> 4 > 7);

/** [{count, ms, draw(n, dots)}]: the pictures of each message, as the badge plays them. dots are 44 x 11 shades. */
function films(p) {
  const list = [];
  let at = HEADER;
  for (let n = 0; n < 8; n++) {
    const strips = p[16 + 2 * n] << 8 | p[17 + 2 * n], start = at;
    at += strips * STRIP;
    if (!strips) continue;
    const mode = p[8 + n] & 15, speed = p[8 + n] >> 4;
    if (hasShades(p) && p[47] >> n & 1) {
      list.push({ count: Math.floor(strips / SHADE_STRIPS), ms: 1000 / SHADE_FPS[speed], draw(k, dots) {
        const from = start + k * SHADE_FRAME;
        for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
          const c = (x >> 3) * STRIP + y, bit = 7 - (x & 7);
          dots[y * W + x] = (p[from + c] >> bit & 1) | (p[from + 66 + c] >> bit & 1) << 1 | (p[from + 132 + c] >> bit & 1) << 2;
        }
      } });
      continue;
    }
    const width = strips * 8;
    const window = (left, dots) => {
      for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
        const a = x + left;
        dots[y * W + x] = a >= 0 && a < width && p[start + (a >> 3) * STRIP + y] >> (7 - (a & 7)) & 1 ? 7 : 0;
      }
    };
    if (mode === 5) list.push({ count: Math.max(1, Math.floor(strips / 6)), ms: 1000 / ANIMATION_FPS[Math.min(speed, 7)], draw: (k, dots) => window(k * 48, dots) });
    else if (mode < 2) list.push({ count: width + W + 1, ms: 117 - speed * 13, draw: (k, dots) => window(mode ? width - k : k - W, dots) });
    else list.push({ count: 1, ms: 2500, draw: (k, dots) => window(Math.min(0, -((W - width) >> 1)), dots) }); // only hinted at
  }
  return list;
}

// ---- the preview ----

class Screen {
  constructor(color, upright, dot) {
    this.canvas = document.createElement("canvas");
    this.upright = upright;
    this.dot = dot;
    this.canvas.width = (upright ? H : W) * dot + dot;
    this.canvas.height = (upright ? W : H) * dot + dot;
    this.context = this.canvas.getContext("2d");
    this.dots = new Uint8Array(W * H);
    this.shown = new Uint8Array(W * H);
    this.paint(color);
  }
  paint(color) {
    this.color = color;
    const [lit, unlit, back] = COLORS[color], parts = code => [1, 3, 5].map(i => parseInt(code.slice(i, i + 2), 16));
    const a = parts(unlit), b = parts(lit), d = this.dot;
    this.stamps = document.createElement("canvas");
    this.stamps.width = 8 * d; this.stamps.height = d;
    const c = this.stamps.getContext("2d");
    c.fillStyle = back; c.fillRect(0, 0, 8 * d, d);
    LOOKS.forEach((look, n) => {
      c.fillStyle = `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * look)).join()})`;
      c.beginPath(); c.arc(n * d + d / 2, d / 2, d * 0.44, 0, 7); c.fill();
    });
    this.context.fillStyle = back;
    this.context.fillRect(0, 0, this.canvas.width, this.canvas.height);
    this.shown.fill(255);
  }
  show() {
    const d = this.dot, half = d / 2;
    for (let n = 0; n < W * H; n++) {
      const shade = this.dots[n];
      if (shade === this.shown[n]) continue;
      this.shown[n] = shade;
      const x = n % W, y = n / W | 0, a = this.upright ? H - 1 - y : x, b = this.upright ? x : y;
      this.context.drawImage(this.stamps, shade * d, 0, d, d, half + a * d, half + b * d, d, d);
    }
  }
}

let playing = 0;
/** Play several screens in step. */
function play(pairs) {
  const mine = ++playing, begin = performance.now();
  const shows = pairs.map(([screen, payload]) => {
    const list = films(payload);
    return { screen, list, total: list.reduce((sum, f) => sum + f.count * f.ms, 0), last: "" };
  });
  const step = now => {
    if (mine !== playing) return;
    for (const show of shows) {
      if (!show.total) continue;
      let t = Math.max(0, now - begin) % show.total, n = 0;
      while (n < show.list.length - 1 && t >= show.list[n].count * show.list[n].ms) { t -= show.list[n].count * show.list[n].ms; n++; }
      const k = Math.min(show.list[n].count - 1, Math.floor(t / show.list[n].ms)), key = n + "/" + k;
      if (key === show.last) continue;
      show.last = key;
      show.list[n].draw(k, show.screen.dots);
      show.screen.show();
    }
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

// ---- libraries ----

async function inflate(bytes) {
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

async function deflate(bytes) {
  const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream("deflate"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

function readPack(buffer) {
  const bytes = new Uint8Array(buffer);
  if (new TextDecoder().decode(bytes.subarray(0, 8)) !== "CNXLIB1\n") throw new Error("This is not a library file for this app.");
  const length = new DataView(buffer).getUint32(8, true), start = 12 + length;
  const items = JSON.parse(new TextDecoder().decode(bytes.subarray(12, start)));
  for (const item of items) for (const part of item.parts) {
    if (start + part.at + part.length > bytes.length) throw new Error("The library file is not complete. Copy it to the phone again.");
    part.packed = async () => bytes.slice(start + part.at, start + part.at + part.length);
    part.load = async () => inflate(await part.packed());
  }
  return items;
}

const store = {
  open() {
    return this.base ??= new Promise((done, failed) => {
      const ask = indexedDB.open("led-badge", 1);
      ask.onupgradeneeded = () => { ask.result.createObjectStore("files"); ask.result.createObjectStore("own", { keyPath: "id" }); };
      ask.onsuccess = () => done(ask.result);
      ask.onerror = () => failed(ask.error);
    });
  },
  async run(name, mode, action) {
    const base = await this.open();
    return new Promise((done, failed) => {
      const change = base.transaction(name, mode), ask = action(change.objectStore(name));
      change.oncomplete = () => done(ask.result);
      change.onerror = change.onabort = () => failed(change.error);
    });
  },
};

let starter = [], packed = [], own = [];
let chosen = null, draft = null;   // the item that's shown; what is being made

function ownItem({ id, title, payload }) {
  return { id, title, group: "My own", about: "", own: true, seconds: films(payload).reduce((sum, f) => sum + f.count * f.ms, 0) / 1000,
    parts: [{ badge: "", upright: false, size: payload.length, load: async () => payload, packed: () => deflate(payload) }] };
}

function fillList() {
  const words = $("search").value.trim().toLowerCase(), groups = new Map();
  const known = new Set(packed.map(item => item.title));
  for (const item of [...own, ...starter.filter(item => !known.has(item.title)), ...packed]) {
    if (words && !`${item.title} ${item.group} ${item.about}`.toLowerCase().includes(words)) continue;
    groups.set(item.group, [...groups.get(item.group) ?? [], item]);
  }
  const open = new Set([...$("list").querySelectorAll("details[open]")].map(d => d.dataset.name));
  $("list").replaceChildren(...[...groups].map(([name, items]) => {
    const box = document.createElement("details"), head = document.createElement("summary");
    box.dataset.name = name;
    box.open = !!words || open.has(name) || name === "My own" || name === "Included";
    head.textContent = `${name} (${items.length})`;
    box.append(head, ...items.map(item => {
      const button = document.createElement("button"), title = document.createElement("span"), size = document.createElement("span");
      button.className = "item";
      button.item = item;
      title.textContent = item.title;
      size.textContent = `${Math.round(item.seconds)} s${item.parts.length > 1 ? `, ${item.parts.length} badges` : ""}`;
      button.append(title, size);
      button.setAttribute("aria-pressed", item === chosen);
      button.onclick = () => choose(item);
      return button;
    }));
    if (name === "My own") {
      const remove = document.createElement("button");
      remove.textContent = "Remove the one that's chosen";
      remove.onclick = removeOwn;
      box.append(remove);
    }
    return box;
  }));
}

async function removeOwn() {
  if (!chosen?.own) return say("Choose one of your own first.");
  if (!await question(`Remove "${chosen.title}" from this phone?`)) return;
  await store.run("own", "readwrite", own => own.delete(chosen.id));
  own = own.filter(item => item !== chosen);
  chosen = null;
  fillList();
  choose([...own, ...packed, ...starter][0]);
}

// ---- the order of linked badges ----

const orders = {
  all: (() => { try { return JSON.parse(localStorage.getItem("orders")) ?? {}; } catch { return {}; } })(),
  key: item => `${item.parts.map(p => p.upright ? "|" : "-").join("")} ${item.parts.map(p => p.badge).sort().join(" ")}`,
  of(item) {
    const drawn = item.parts.map(p => p.badge), mine = this.all[this.key(item)];
    return Array.isArray(mine) && [...mine].sort().join() === [...drawn].sort().join() ? mine : drawn;
  },
  set(item, order) {
    this.all[this.key(item)] = order;
    try { localStorage.setItem("orders", JSON.stringify(this.all)); } catch { /* only for now, then */ }
  },
};

let held = null, showing = 0, payloads = [];

async function choose(item) {
  if (!item || sending) return;
  const mine = ++showing;
  chosen = item;
  held = null;
  for (const button of document.querySelectorAll(".item")) button.setAttribute("aria-pressed", button.item === item);
  let loaded;
  try {
    loaded = await Promise.all(item.parts.map(part => part.load()));
  } catch (e) {
    if (mine === showing) say(`This one can't be opened: ${e.message}`, "bad");
    return;
  }
  if (mine !== showing) return; // another one was chosen meanwhile
  payloads = loaded;
  $("title").textContent = item.title;
  const size = Math.max(...payloads.map(p => p.length));
  $("about").textContent = `${item.about ? item.about + ". " : ""}${item.seconds.toFixed(0)} seconds, ${(size / 1000).toFixed(size < 9500 ? 1 : 0)} KB${item.parts.length > 1 ? " for each badge" : ""}.`;
  setUpScreens();
}

function setUpScreens() {
  const linked = chosen.parts.length > 1, order = linked ? orders.of(chosen) : [$("color").value];
  const side = linked && chosen.parts.every(p => p.upright);
  const wide = Math.min(588, document.documentElement.clientWidth - 32), sharp = Math.min(3, window.devicePixelRatio || 1);
  const shown = !linked ? wide : side ? Math.min(62, (wide - 24) / chosen.parts.length) : Math.min(wide, chosen.parts.length > 2 ? 216 : 300);
  const screens = chosen.parts.map((part, n) => {
    const dots = side ? H + 1 : W + 1, screen = new Screen(order[n], part.upright, Math.max(3, Math.round(shown * sharp / dots)));
    screen.canvas.style.width = `${part.upright && !side ? shown * (H + 1) / (W + 1) : shown}px`;
    screen.canvas.setAttribute("role", "img");
    screen.canvas.setAttribute("aria-label", `${order[n]} badge`);
    if (linked) screen.canvas.onclick = () => tapScreen(n);
    return screen;
  });
  $("screens").className = side ? "side" : "";
  $("screens").replaceChildren(...screens.map(s => s.canvas));
  $("order").hidden = !linked;
  $("order").textContent = `${side ? "Left to right" : "Top to bottom"}: ${order.join(", ")}. Tap two to swap their colors.`;
  $("single").hidden = linked;
  document.querySelector(".stage").classList.toggle("pinned", !linked); // several are too high for that
  $("several").hidden = !linked;
  if (linked) fillSeveral();
  play(screens.map((screen, n) => [screen, payloads[n]]));
}

function tapScreen(n) {
  if (sending) return;
  const all = [...$("screens").children];
  if (held === null || held === n) {
    held = held === n ? null : n;
    all.forEach((canvas, k) => canvas.classList.toggle("held", k === held));
    return;
  }
  const order = [...orders.of(chosen)];
  [order[n], order[held]] = [order[held], order[n]];
  orders.set(chosen, order);
  held = null;
  sent.clear();
  setUpScreens();
}

// ---- sending ----

let sending = null;      // {stop: whether to give up}
const sent = new Set();  // badges of the linked show that have their part
let sentFor = null;

function fillSeveral() {
  if (sentFor !== chosen) { sent.clear(); sentFor = chosen; }
  $("several").replaceChildren(...orders.of(chosen).map((color, n) => {
    const row = document.createElement("div"), light = document.createElement("i"), name = document.createElement("span"), button = document.createElement("button");
    row.className = "badge";
    light.style.background = COLORS[color][0];
    name.textContent = capital(color) + (sent.has(color) ? ": sent" : "");
    button.textContent = sent.has(color) ? "Again" : "Send";
    if (!sent.has(color) && !orders.of(chosen).slice(0, n).some(c => !sent.has(c))) button.className = "go";
    button.disabled = !!sending || !navigator.bluetooth;
    button.onclick = () => send(n, color);
    row.append(light, name, button);
    return row;
  }));
}

function say(text, kind = "soft") {
  $("say").textContent = text;
  $("say").className = kind;
}

/** Ask yes or no, or with a field for a PIN. Returns true or the PIN, or null. */
function question(text, pin = false) {
  $("question").textContent = text;
  $("answer").hidden = !pin;
  $("answer").value = "";
  $("ask").returnValue = "no";
  $("ask").showModal();
  return new Promise(done => { $("ask").onclose = () => done($("ask").returnValue === "yes" ? (pin ? $("answer").value : true) : null); });
}

// iPhones keep showing the first name they ever saw of a badge. So this remembers which one is which by the phone's own number for it.
const known = {
  all: (() => { try { return JSON.parse(localStorage.getItem("badges")) ?? {}; } catch { return {}; } })(),
  any() { return Object.keys(this.all).length > 0; },
  color(device) { return /^Badge (\w+)/.exec(this.all[device.id] ?? "")?.[1]; },
  set(device, name) {
    if (!device.id) return;
    this.all[device.id] = name;
    try { localStorage.setItem("badges", JSON.stringify(this.all)); } catch { /* only for now, then */ }
  },
};

/** Which part of the linked show does this badge get? The one asked for, unless it's known to be another badge. */
async function partFor(device, color) {
  const order = orders.of(chosen), its = known.color(device);
  if (its === color) return color;
  if (order.includes(its)) {
    if (sent.has(its) && !await question(`This is the ${its} badge, and it has its part already. Send it again?`)) throw new Error("Nothing was sent.");
    return its;
  }
  const name = its ? known.all[device.id] : /^Badge \w+/.test(device.name ?? "") ? device.name : "";
  if (!its && name.split(" ")[1] === color) return color;
  const ask = name ? `This badge is called "${name}". Send it the part for ${color} anyway?`
    : known.any() ? `This badge isn't known yet. Is it the ${color} one? To have it recognized, name it below the list.` : "";
  if (ask && !await question(ask)) throw new Error("Nothing was sent.");
  return color;
}

async function send(place, color = "") {
  let payload = payloads[place], part = chosen?.parts[place];
  if (sending || !payload) return;
  let which = color ? `the ${color} badge` : "the badge";
  const job = sending = { stop: false };
  let device = null, awake = null;
  $("busy").hidden = false;
  $("bar").removeAttribute("value");
  $("left").textContent = "";
  $("send").disabled = $("give").disabled = true;
  if (chosen.parts.length > 1) fillSeveral();
  say(color ? known.any() ? "Choose any of your badges in the list. The app knows which is which, whatever the list calls them." : `Choose the badge in the list. Only ${which} should be in BT-PAIRING now.` : "Choose the badge in the list.");
  try {
    device = await chooseDevice();
    if (color) {
      color = await partFor(device, color);
      place = orders.of(chosen).indexOf(color);
      [payload, part, which] = [payloads[place], chosen.parts[place], `the ${color} badge`];
    }
    say(`Sending to ${which}. Keep this page open and the phone near it.`);
    try { awake = await navigator.wakeLock?.request("screen"); } catch { /* the screen may go dark, then */ }
    await upload(device, payload, part.packed, job);
    const took = job.took < 90 ? `${Math.ceil(job.took)} seconds` : `${(job.took / 60).toFixed(1)} minutes`;
    if (color) {
      sent.add(color);
      const missing = orders.of(chosen).filter(c => !sent.has(c));
      say(missing.length ? `${capital(color)} is done, it took ${took}. Next is ${missing[0]}, in BT-PAIRING too.`
        : `All badges are done, the last one took ${took}. With radio sync they find each other. Otherwise tap all lower buttons at the same moment.`, "good");
    } else say(`Sent in ${took}. The badge plays it now.`, "good");
  } catch (e) {
    say(job.stop ? "Stopped. The badge has no complete animation now, so send one again." : nobody(e) ? "No badge was chosen. Is it in BT-PAIRING?" : `It didn't work: ${e.message || e}`, "bad");
  } finally {
    try { device?.gatt.disconnect(); } catch { /* it's gone already */ }
    try { await awake?.release(); } catch { /* same */ }
    sending = null;
    $("busy").hidden = true;
    $("send").disabled = $("give").disabled = !navigator.bluetooth;
    if (chosen.parts.length > 1) fillSeveral();
  }
}

const nobody = e => e.name === "NotFoundError" || /cancel/i.test(e.message ?? "");

async function chooseDevice() {
  const ask = wish => navigator.bluetooth.requestDevice(wish);
  try {
    return await ask({ filters: [{ services: [SERVICE] }], optionalServices: [INFO, SETTINGS] });
  } catch (e) {
    if (nobody(e)) throw e;
    try {
      return await ask({ acceptAllDevices: true, optionalServices: [SERVICE, INFO, SETTINGS] }); // lists everything nearby
    } catch (again) {
      throw nobody(again) ? again : new Error(`${e.message || e} / ${again.message || again}`);
    }
  }
}

/** Give a badge the name that the Bluetooth list shows. It's kept in the badge's settings. */
async function giveName() {
  if (sending) return;
  const name = $("name").value;
  sending = { stop: false };
  $("give").disabled = $("send").disabled = true;
  if (chosen?.parts.length > 1) fillSeveral();
  const tell = (text, kind) => { $("named").textContent = text; $("named").className = kind ?? "soft"; };
  tell(`Choose the badge that should be called "${name}". Only that one should be in BT-PAIRING now.`);
  let device = null;
  try {
    device = await chooseDevice();
    tell("Naming it...");
    const server = await device.gatt.connect();
    let line;
    try { line = await (await server.getPrimaryService(SETTINGS)).getCharacteristic(SETTING); } catch { throw new Error("this badge can't be named. It needs Calnix's firmware."); }
    await put(line, Uint8Array.of(4, 1, ...new TextEncoder().encode(name)));
    await put(line, Uint8Array.of(6)); // save the settings
    // It only shows the new name after a restart, and restarts before it can answer
    await Promise.race([put(line, Uint8Array.of(1, 2)).catch(() => {}), pause(4000)]);
    tell(`Done. The badge restarts and is called "${name}" from now on.`, "good");
    known.set(device, name);
    const next = $("name").selectedIndex + 1;
    if (next < $("name").length) $("name").selectedIndex = next;
  } catch (e) {
    tell(nobody(e) ? "No badge was chosen. Is it in BT-PAIRING?" : `It didn't work: ${e.message || e}`, "bad");
  } finally {
    try { device?.gatt.disconnect(); } catch { /* it's gone already */ }
    sending = null;
    $("give").disabled = $("send").disabled = !navigator.bluetooth;
    if (chosen?.parts.length > 1) fillSeveral();
  }
}

/** Refuse what the firmware on this badge can't show, before anything on it is overwritten. */
async function checkFirmware(server, payload) {
  const needed = payload.length > ORIGINAL_ROOM || hasShades(payload);
  let version = null;
  try {
    const value = await (await (await server.getPrimaryService(INFO)).getCharacteristic(FIRMWARE)).readValue();
    version = new TextDecoder().decode(new Uint8Array(value.buffer, value.byteOffset, value.byteLength));
  } catch { /* asked below */ }
  if (version === null) {
    if (needed && !await question("The badge didn't tell which firmware it has. This animation needs Calnix's firmware v2.0 or newer. Does it have that?")) throw new Error("Nothing was sent.");
    return 0;
  }
  const found = /calnix-v(\d+)\.(\d+)/i.exec(version), number = found ? +found[1] * 100 + +found[2] : 0;
  if (!needed) return number;
  if (number < (needsBig(payload) ? 200 : 105)) throw new Error(`This needs Calnix's firmware ${needsBig(payload) ? "v2.0" : "v1.5"} or newer, and the badge has ${found ? found[0] : "another one"}. Nothing was sent.`);
  return number;
}

function pinPacket(pin) {
  const packet = new Uint8Array(CHUNK);
  packet.set(new TextEncoder().encode(pin));
  return packet;
}

const put = (line, bytes) => line.writeValueWithResponse ? line.writeValueWithResponse(bytes) : line.writeValue(bytes);

function progress(job, done) {
  const now = performance.now();
  if (now - job.drawn < 250) return;
  job.drawn = now;
  const rest = (now - job.begin) / 1000 / done * (1 - done);
  $("bar").value = done;
  $("left").textContent = `${Math.floor(done * 100)} %${now - job.begin > 3000 ? `, ${rest > 90 ? `about ${Math.round(rest / 60)} minutes` : `${Math.ceil(rest)} seconds`} left` : ""}`;
}

async function upload(device, payload, packed, job) {
  const server = await device.gatt.connect();
  const version = await checkFirmware(server, payload);
  const service = await server.getPrimaryService(SERVICE);
  Object.assign(job, { begin: performance.now(), drawn: 0 });
  let quick = null;
  if (window.CompressionStream && window.DecompressionStream) try { quick = await service.getCharacteristic(PACKED); } catch { /* older firmware */ }
  if (quick) await uploadPacked(device, await packed(), payload.length, job);
  else if (version >= 204) throw new Error("the phone still has the badge's old firmware in mind. Turn Bluetooth off and on in the iPhone's settings, then try again.");
  else await uploadPlain(device, await service.getCharacteristic(WRITE), stamped(payload), job);
  job.took = (performance.now() - job.begin) / 1000;
}

// ---- the quick way, since v2.4: compressed. See unpack.h of the firmware ----

const BUSY = 1, DONE = 2; // what the badge says. 0 is nothing yet, 3 that it failed
const WHY = ["", "the data was damaged", "the data was damaged", "its memory failed", "this is not an animation", "something else was started on it"];

async function uploadPacked(device, data, size, job) {
  const now = new Date(), begin = new Uint8Array(16), numbers = new DataView(begin.buffer);
  begin.set([1, 0, now.getFullYear() & 255, now.getMonth() + 1, now.getDate(), now.getHours(), now.getMinutes(), now.getSeconds()]);
  numbers.setUint32(8, data.length, true);
  numbers.setUint32(12, size, true);

  let line, pinLine, state, at = 0, begun = false, stuck = 0, breaks = 0, starts = 0;
  const ask = async () => {
    const v = await line.readValue();
    return state = { is: v.getUint8(1), room: Math.max(16, v.getUint8(2) - 4), locked: v.getUint8(3), got: v.getUint32(4, true), of: v.getUint32(8, true), why: v.getUint8(12) };
  };
  const open = async () => {
    if (!device.gatt.connected) {
      const gone = pause(8000).then(() => { throw new Error("the badge doesn't answer"); });
      await Promise.race([device.gatt.connect(), gone]);
    }
    const service = await device.gatt.getPrimaryService(SERVICE);
    line = await service.getCharacteristic(PACKED);
    pinLine = await service.getCharacteristic(WRITE);
    await ask();
    while (state.locked) {
      const pin = job.pin ?? await question("Type the PIN that the badge shows.", true);
      if (pin === null) throw Object.assign(new Error("Nothing was sent."), { final: true });
      job.pin = null;
      if (/^\d{4}$/.test(pin)) try { await put(pinLine, pinPacket(pin)); job.pin = pin; } catch (e) { if (!device.gatt.connected) throw e; }
      await ask();
    }
  };

  for (;;) {
    if (job.stop) throw new Error("Stopped.");
    if (begun && at >= data.length && !device.gatt.connected) return; // it plays, and has turned off its Bluetooth
    try {
      if (!line || !device.gatt.connected) {
        await open();
        begun = begun && state.is === BUSY && state.of === data.length; // go on where it was
        if (begun) at = state.got;
      }
      if (!begun) {
        if (++starts > 3) throw Object.assign(new Error("the badge couldn't take it, three times"), { final: true });
        await put(line, begin);
        begun = true;
        at = 0;
      }
      if (at < data.length) {
        const part = data.subarray(at, at + state.room), piece = new Uint8Array(4 + part.length);
        piece.set([2, at & 255, at >> 8 & 255, at >> 16]);
        piece.set(part, 4);
        await put(line, piece);
        at += part.length;
        stuck = 0;
        progress(job, at / data.length);
        continue;
      }
      // All of it is there. Is it right?
      await ask();
      if (state.is === DONE) return;
      if (state.is !== BUSY) begun = false;
      else if (++stuck > 100) throw Object.assign(new Error("the badge doesn't finish"), { final: true });
      else await pause(50);
    } catch (e) {
      if (e.final) throw e;
      if (!device.gatt.connected || !line) {
        if (begun && at >= data.length) continue;
        if (++breaks > 4) throw new Error(`the connection broke at ${Math.round(100 * at / data.length)} %. Turn on BT-PAIRING again and send it once more. (${e.message || e})`);
        line = null;
        $("left").textContent = "Connecting again...";
        await pause(300);
        continue;
      }
      // It refused something: because it is busy, or since an answer got lost
      if (++stuck > 60) throw new Error(`the badge stopped taking it at ${Math.round(100 * at / data.length)} %. (${e.message || e})`);
      try { await ask(); } catch { continue; }
      if (state.is === BUSY && begun) at = state.got;
      else {
        if (begun && WHY[state.why] && state.why > 2) throw new Error(`the badge says: ${WHY[state.why]}`);
        begun = false;
      }
      await pause(40);
    }
  }
}

// ---- the slow way, for all others ----

async function uploadPlain(device, line, payload, job) {
  const write = bytes => put(line, bytes);
  const works = async bytes => { try { await write(bytes); return true; } catch (e) { if (!device.gatt.connected) throw e; return false; } };
  const first = payload.slice(0, CHUNK);
  // The firmware wants a PIN first. With its PIN turned off that is 0000, else it shows one.
  if (!await works(first)) {
    let open = await works(pinPacket("0000"));
    while (!open) {
      const pin = await question("Type the PIN that the badge shows.", true);
      if (pin === null) throw new Error("Nothing was sent.");
      open = /^\d{4}$/.test(pin) && await works(pinPacket(pin));
    }
    await write(first);
  }
  for (let at = CHUNK; at < payload.length; at += CHUNK) {
    if (job.stop) throw new Error("Stopped.");
    try {
      await write(payload.slice(at, at + CHUNK));
    } catch (e) {
      throw new Error(`the connection broke at ${Math.round(100 * at / payload.length)} %. Turn on BT-PAIRING again and send it once more. (${e.message || e})`);
    }
    progress(job, Math.min(1, (at + CHUNK) / payload.length));
  }
}

// ---- making your own ----

const EMOJI = { "\u2764": ":HEART:", "\u2665": ":HEART:", "\u{1F642}": ":happy:", "\u{1F600}": ":happy:", "\u{1F60A}": ":happy:", "\u{1F6B2}": ":bicycle:" };

/** The dots of a text, and the characters that the badge's font doesn't have. */
function drawText(text) {
  const strips = [], missing = new Set();
  const add = hex => strips.push(...hex.match(/../g).map(byte => parseInt(byte, 16)));
  for (const [emoji, icon] of Object.entries(EMOJI)) text = text.replaceAll(emoji, icon);
  for (const piece of text.normalize("NFC").replace(/[\uFE0F\u200D]/g, "").split(/(:\w+:)/)) {
    const icon = /^:\w+:$/.test(piece) && ICONS[piece.slice(1, -1)];
    if (icon) { add(icon); continue; }
    for (const ch of piece) FONT[ch] ? add(FONT[ch]) : /\s/.test(ch) ? add(FONT[" "]) : missing.add(ch);
  }
  return { data: Uint8Array.from(strips), missing: [...missing] };
}

function makeText() {
  const { data, missing } = drawText($("text").value);
  $("missing").textContent = missing.length ? `The badge has no ${missing.join(" ")}` : "";
  if (!data.length) return;
  if (HEADER + data.length > ORIGINAL_ROOM) return say("This text is too long.", "bad");
  show($("text").value.trim() || "Text", buildPayload([{ data, mode: +$("mode").value, speed: +$("speed").value, blink: $("blink").checked, border: $("border").checked }]));
}

function show(title, payload) {
  draft = { id: "", title, payload };
  $("keep").disabled = false;
  choose(ownItem(draft));
}

/** All pictures of a GIF as {width, height, frames: [{pixels (RGBA), ms}]}. Browsers on iPhones only give the first one. */
function readGif(bytes) {
  let at = 6;
  const byte = () => { if (at >= bytes.length) throw new Error("the GIF is not complete"); return bytes[at++]; }, two = () => byte() | byte() << 8;
  const width = two(), height = two(), flags = byte();
  at += 2;
  if (!width || !height || width * height > 4e6) throw new Error("the GIF is too large");
  const table = count => { const from = at; at += 3 * count; return bytes.subarray(from, at); };
  const shared = flags & 128 ? table(2 << (flags & 7)) : null;
  const blocks = () => { const parts = []; for (let size = byte(); size; size = byte()) { parts.push(bytes.subarray(at, at + size)); at += size; } return parts; };
  const frames = [], screen = new Uint8ClampedArray(width * height * 4);
  let clear = -1, wait = 100, dispose = 0;
  while (at < bytes.length) {
    const kind = byte();
    if (kind === 0x3b) break;
    if (kind === 0x21) {
      const label = byte(), data = blocks();
      if (label === 0xf9 && data[0]) {
        const [bits, low, high, see] = data[0], hundredths = low | high << 8;
        dispose = bits >> 2 & 7; clear = bits & 1 ? see : -1; wait = [100, 1000 / 60][hundredths] ?? hundredths * 10; // 1 is as close as a GIF gets to 60 a second
      }
      continue;
    }
    if (kind !== 0x2c) throw new Error("the GIF is damaged");
    const left = two(), top = two(), wide = two(), high = two(), more = byte(), colors = more & 128 ? table(2 << (more & 7)) : shared;
    if (!colors) throw new Error("the GIF has no colors");
    const before = dispose === 3 ? screen.slice() : null, dots = unpack(byte(), blocks(), wide * high);
    const rows = more & 64 ? [[0, 8], [4, 8], [2, 4], [1, 2]].flatMap(([from, step]) => Array.from({ length: Math.max(0, Math.ceil((high - from) / step)) }, (_, n) => from + n * step)) : null;
    for (let n = 0; n < dots.length; n++) {
      const x = left + n % wide, line = n / wide | 0, y = top + (rows ? rows[line] : line), color = dots[n];
      if (color === clear || x >= width || y >= height) continue;
      screen.set([colors[3 * color], colors[3 * color + 1], colors[3 * color + 2], 255], (y * width + x) * 4);
    }
    frames.push({ pixels: screen.slice(), ms: wait });
    if (frames.length * width * height > 1.5e8) throw new Error("the GIF is too large. Make it smaller first");
    if (dispose === 2) for (let y = top; y < Math.min(height, top + high); y++) screen.fill(0, (y * width + left) * 4, (y * width + Math.min(width, left + wide)) * 4);
    if (before) screen.set(before);
    clear = -1; wait = 100; dispose = 0;
  }
  if (!frames.length) throw new Error("there is no picture in it");
  return { width, height, frames };
}

/** Undo the GIF's compression. */
function unpack(bits, parts, count) {
  const out = new Uint8Array(count), before = new Uint16Array(4096), last = new Uint8Array(4096), stack = new Uint8Array(4097);
  const clear = 1 << bits, end = clear + 1;
  let size = bits + 1, next = end + 1, old = -1, first = 0, held = 0, room = 0, n = 0;
  for (let i = 0; i < clear; i++) last[i] = i;
  for (const part of parts) for (const value of part) {
    held |= value << room; room += 8;
    while (room >= size) {
      let code = held & (1 << size) - 1, top = 0;
      held >>>= size; room -= size;
      if (code === clear) { size = bits + 1; next = end + 1; old = -1; continue; }
      if (code === end || n >= count) return out;
      const now = code;
      if (old === -1) { out[n++] = first = last[code]; old = code; continue; }
      if (code >= next) { stack[top++] = first; code = old; }
      while (code > end) { stack[top++] = last[code]; code = before[code]; }
      stack[top++] = first = last[code];
      if (next < 4096) { before[next] = old; last[next++] = first; if (next === 1 << size && size < 12) size++; }
      while (top && n < count) out[n++] = stack[--top];
      old = now;
    }
  }
  return out;
}

/** The first picture of any other format, made smaller by the browser if it's large. */
async function readPicture(file) {
  const address = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = address;
    await image.decode();
    const scale = Math.min(1, 1000 / Math.max(image.naturalWidth, image.naturalHeight)), canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const c = canvas.getContext("2d");
    c.drawImage(image, 0, 0, canvas.width, canvas.height);
    return { width: canvas.width, height: canvas.height, frames: [{ pixels: c.getImageData(0, 0, canvas.width, canvas.height).data, ms: 1000 }] };
  } finally { URL.revokeObjectURL(address); }
}

/** One picture as 44 x 11 shades. Each dot is the mean of what lies below it. */
function shrink({ width, height }, pixels, fit, invert) {
  const scale = fit === "cover" ? Math.min(width / W, height / H) : Math.max(width / W, height / H);
  const left = (width - W * scale) / 2, top = (height - H * scale) / 2, out = new Uint8Array(W * H);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const x0 = Math.round(left + x * scale), x1 = Math.max(x0 + 1, Math.round(left + (x + 1) * scale));
    const y0 = Math.round(top + y * scale), y1 = Math.max(y0 + 1, Math.round(top + (y + 1) * scale));
    let sum = 0;
    for (let b = y0; b < y1; b++) for (let a = x0; a < x1; a++) {
      if (a < 0 || b < 0 || a >= width || b >= height) continue;
      const i = (b * width + a) * 4, grey = (pixels[i] * 299 + pixels[i + 1] * 587 + pixels[i + 2] * 114) / 1000;
      sum += (invert ? 255 - grey : grey) * pixels[i + 3] / 255;
    }
    out[y * W + x] = Math.round(sum / ((x1 - x0) * (y1 - y0)) * 7 / 255);
  }
  return out;
}

function packShades(dots) {
  const out = new Uint8Array(SHADE_FRAME);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) for (let bit = 0; bit < 3; bit++) {
    if (dots[y * W + x] >> bit & 1) out[bit * 66 + (x >> 3) * STRIP + y] |= 128 >> (x & 7);
  }
  return out;
}

/** Pictures with their own times as one message. It uses the badge's lowest rate that keeps up with them. */
function buildShades(pictures) {
  const total = pictures.reduce((sum, p) => sum + p.ms, 0), most = Math.floor((ROOM - HEADER) / SHADE_FRAME);
  if (pictures.length === 1) return buildPayload([{ data: join(Array(4).fill(pictures[0].data)), mode: 5, speed: 1, shaded: true }]);
  const quickest = Math.min(...pictures.map(p => p.ms)), slowest = Math.max(...pictures.map(p => p.ms));
  // At an even pace, keep every picture once. GIFs count in steps of 10 ms, so 60 a second are 10 and 20 ms in turn.
  const pace = total / pictures.length, off = SHADE_FPS.map(fps => Math.abs(1000 / fps - pace) / pace), near = off.indexOf(Math.min(...off));
  if (slowest - quickest <= 10 && off[near] < 0.2 && pictures.length <= most) {
    return buildPayload([{ data: join(pictures.map(p => p.data)), mode: 5, speed: near + 1, shaded: true }]);
  }
  let rate = SHADE_FPS.findIndex(fps => 1000 / fps <= quickest + 1);
  if (rate < 0) rate = SHADE_FPS.length - 1;
  while (rate > 0 && total * SHADE_FPS[rate] / 1000 > most) rate--;
  const count = Math.max(1, Math.round(total * SHADE_FPS[rate] / 1000));
  if (count > most) throw new Error(`it lasts ${Math.round(total / 1000)} seconds, which is too long`);
  const out = [];
  for (let k = 0, n = 0, ends = pictures[0].ms; k < count; k++) {
    const middle = (k + 0.5) * total / count;
    while (middle >= ends && n < pictures.length - 1) ends += pictures[++n].ms;
    out.push(pictures[n].data);
  }
  return buildPayload([{ data: join(out), mode: 5, speed: rate + 1, shaded: true }]);
}

function join(parts) {
  const out = new Uint8Array(parts.reduce((sum, p) => sum + p.length, 0));
  let at = 0;
  for (const part of parts) { out.set(part, at); at += part.length; }
  return out;
}

let picture = null; // {title, width, height, frames}

async function openPicture(file) {
  if (!file) return;
  say("Reading the picture...");
  await pause(0);
  try {
    const bytes = new Uint8Array(await file.arrayBuffer()), gif = bytes[0] === 0x47 && bytes[1] === 0x49 && bytes[2] === 0x46;
    picture = { title: file.name.replace(/\.\w+$/, ""), ...gif ? readGif(bytes) : await readPicture(file) };
    $("fitting").hidden = false;
    makePicture();
  } catch (e) {
    say(`This picture can't be used: ${e.message || e}.`, "bad");
  }
}

function makePicture() {
  if (!picture) return;
  try {
    const pictures = picture.frames.map(f => ({ ms: f.ms, data: packShades(shrink(picture, f.pixels, $("fit").value, $("invert").checked)) }));
    show(picture.title, buildShades(pictures));
    say("This is how it looks on the badge.");
  } catch (e) {
    say(`This picture can't be used: ${e.message || e}.`, "bad");
  }
}

async function keep() {
  if (!draft) return;
  const item = { ...draft, id: `own-${Date.now()}` };
  try {
    await store.run("own", "readwrite", box => box.put(item));
  } catch (e) {
    return say(`It can't be kept: ${e.message || e}`, "bad");
  }
  own.push(ownItem(item));
  $("keep").disabled = true;
  fillList();
  tab("library");
  choose(own.at(-1));
  say(`"${item.title}" is under My own now.`, "good");
}

// ---- the page ----

function tab(name) {
  for (const each of ["library", "make"]) {
    $(each).hidden = each !== name;
    $(`tab-${each}`).setAttribute("aria-pressed", each === name);
  }
}

async function openPack(file) {
  if (!file) return;
  say("Reading the library...");
  try {
    const buffer = await file.arrayBuffer(), items = readPack(buffer);
    await store.run("files", "readwrite", files => files.put(buffer, "library"));
    packed = items;
    fillList();
    choose(packed[0]);
    say(`${items.length} animations are on this phone now.`, "good");
  } catch (e) {
    say(e.message || String(e), "bad");
  }
}

async function start() {
  $("where").hidden = !!navigator.bluetooth;
  $("send").disabled = $("give").disabled = !navigator.bluetooth;
  for (const n of ["", " 2"]) for (const color of Object.keys(COLORS)) $("name").add(new Option(`Badge ${color}${n}`));
  $("give").onclick = giveName;
  for (const color of Object.keys(COLORS)) $("color").add(new Option(`${capital(color)} badge`, color));
  try { $("color").value = localStorage.getItem("color") || "green"; } catch { $("color").value = "green"; }
  if (!$("color").value) $("color").value = "green";
  $("color").onchange = () => { try { localStorage.setItem("color", $("color").value); } catch { /* only for now, then */ } if (chosen) setUpScreens(); };
  $("send").onclick = () => send(0);
  $("stop").onclick = () => { if (sending) { sending.stop = true; $("left").textContent = "Stopping..."; } };
  $("tab-library").onclick = () => tab("library");
  $("tab-make").onclick = () => tab("make");
  $("search").oninput = fillList;
  $("pack").onchange = e => { openPack(e.target.files[0]); e.target.value = ""; };
  $("picture").onchange = e => { openPicture(e.target.files[0]); e.target.value = ""; };
  for (const id of ["text", "mode", "speed", "blink", "border"]) $(id).oninput = makeText;
  for (const id of ["fit", "invert"]) $(id).onchange = makePicture;
  $("keep").onclick = keep;
  try { starter = readPack(await (await fetch("starter.badge")).arrayBuffer()); } catch (e) { say(`The included animations are missing: ${e.message}`, "bad"); }
  try {
    own = (await store.run("own", "readonly", box => box.getAll())).map(ownItem);
    const kept = await store.run("files", "readonly", files => files.get("library"));
    if (kept) packed = readPack(kept);
  } catch (e) { say(`What was kept on this phone can't be read: ${e.message || e}`, "bad"); }
  fillList();
  choose([...packed, ...starter, ...own][0]);
}
start();
