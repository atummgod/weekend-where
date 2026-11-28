import { CITIES, DEFAULT_ORIGIN, SOURCE_NAMES, checkedPhoto, compact, distance, emptyLibrary, inWeekend,
  itemKeys, mapURL, matches, mergeLibraries, photoURL, safeURL, sameEntry, validOrigin, validateLibrary,
  weekend } from "./logic.js?v=1.0.1";

const $ = id => document.getElementById(id);
const SAVE_KEY = "weekend-where.pages.library.v1";
const PAGE = 6;
const LIMIT = 4 * 1024 * 1024;
const AGE_LIMIT = 28 * 3600000;
const unknown = "未知";
const format = options => new Intl.DateTimeFormat("zh-TW", { timeZone: "Asia/Taipei", ...options });
const shortDate = format({ month: "numeric", day: "numeric" });
const longDate = format({ year: "numeric", month: "numeric", day: "numeric" });
const fullTime = format({ year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit",
  minute: "2-digit", hourCycle: "h23" });

const state = {
  feed: null, records: [], aliases: new Map(), weekend: 0, library: "saved", personal: emptyLibrary(),
  visible: { events: PAGE, spots: PAGE, library: PAGE }, picks: [], detail: null, selected: new Map(),
};
let toastTimer, readRequest, storageError, lastRandom, nextViewUpdate;

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
}

function link(label, value, className) {
  const href = safeURL(value);
  if (!href) return null;
  const anchor = node("a", className, label);
  anchor.href = href;
  anchor.target = "_blank";
  anchor.rel = "noopener noreferrer";
  return anchor;
}

function notify(message) {
  clearTimeout(toastTimer);
  $("toast").hidden = false;
  $("toast").textContent = message;
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, 4200);
}

function loadPersonal() {
  try {
    const saved = localStorage.getItem(SAVE_KEY);
    state.personal = saved ? validateLibrary(JSON.parse(saved)) : emptyLibrary();
    storageError = false;
  } catch {
    storageError = true;
    notify("無法讀取瀏覽器收藏。可先匯入先前的 JSON 備份。");
  }
}

function writePersonal(personal, { restore = false } = {}) {
  if (storageError && !restore) {
    notify("收藏讀取異常。請先由「備份與復原」匯入 JSON。");
    return false;
  }
  try {
    const json = JSON.stringify(personal);
    if (new Blob([json]).size > LIMIT) throw new Error("收藏超過備份大小");
    localStorage.setItem(SAVE_KEY, json);
    state.personal = personal;
    storageError = false;
    render();
    return true;
  } catch {
    notify("無法寫入瀏覽器收藏，請檢查儲存空間或瀏覽器設定。");
    return false;
  }
}

function visitDate(time) {
  return longDate.format(new Date(time));
}

function dateRange(item, detailed = false) {
  if (!item.start || !item.end) return unknown;
  const [start, end] = [new Date(item.start), new Date(item.end)];
  const fmt = detailed ? fullTime : shortDate;
  if (!detailed && longDate.format(start) === longDate.format(end)) return fmt.format(start);
  return fmt.format(start) + " 至 " + fmt.format(end);
}

function getEntry(item) {
  return state.selected.get(item.key);
}

function indexLibrary() {
  state.selected = new Map();
  const latest = (a, b) => !a || (b && Date.parse(b) > Date.parse(a)) ? b : a;
  for (const [key, entry] of Object.entries(state.personal.entries)) {
    const current = itemKeys(entry.item).map(alias => state.aliases.get(alias)).find(Boolean);
    const item = current ?? entry.item;
    const group = state.selected.get(item.key);
    state.selected.set(item.key, { item, keys: [...(group?.keys ?? []), key],
      saved: latest(group?.saved, entry.saved), visited: latest(group?.visited, entry.visited) });
  }
}

function toggle(item, field) {
  if (storageError) return notify("收藏讀取異常。請先由「備份與復原」匯入 JSON。");
  loadPersonal();
  indexLibrary();
  const current = getEntry(item);
  const entries = { ...state.personal.entries };
  for (const key of current?.keys ?? []) delete entries[key];
  const entry = { item: compact(item), saved: current?.saved ?? null, visited: current?.visited ?? null };
  entry[field] = entry[field] ? null : new Date().toISOString();
  if (entry.saved || entry.visited) entries[item.key] = entry;
  const active = document.activeElement;
  const actionKey = active?.dataset.actionKey;
  const scope = active?.closest("dialog, .shelf")?.id;
  if (writePersonal({ ...state.personal, entries })) {
    if (actionKey && scope) {
      const container = $(scope);
      const target = [...container.querySelectorAll("[data-action-key]")]
        .find(element => element.dataset.actionKey === actionKey);
      (target ?? container.querySelector(".tabs [aria-pressed=true]"))?.focus({ preventScroll: true });
    }
    notify(field === "saved" ? (entry.saved ? "已加入想去" : "已移除想去")
      : (entry.visited ? "已記錄造訪" : "已移除造訪紀錄"));
  }
}

function action(text, click, className) {
  const button = node("button", className, text);
  button.type = "button";
  button.addEventListener("click", click);
  return button;
}

function collectionAction(item, field) {
  const active = Boolean(getEntry(item)?.[field]);
  const label = field === "saved" ? (active ? "已收藏" : "想去") : (active ? "已造訪" : "記錄造訪");
  const button = action(label, () => toggle(item, field), "secondary");
  button.setAttribute("aria-label", label + " " + item.name);
  button.setAttribute("aria-pressed", String(active));
  button.dataset.actionKey = item.key + ":" + field;
  return button;
}

function photo(item, detailed = false) {
  const pic = item.pictures[0];
  if (!pic) return null;
  const figure = node("figure", detailed ? "detail-photo" : "photo");
  const img = node("img");
  img.loading = detailed ? "eager" : "lazy";
  img.decoding = "async";
  img.alt = pic.caption;
  img.addEventListener("error", () => figure.remove(), { once: true });
  figure.append(img);
  if (detailed) {
    const caption = node("figcaption", "meta");
    const creator = pic.author === pic.publisher ? pic.author : pic.author + " · " + pic.publisher;
    caption.append(document.createTextNode(pic.caption + " · " + creator + " · "),
      link(pic.license, pic.licenseUrl), document.createTextNode(" · "), link("圖片原始頁", pic.sourcePage),
      document.createTextNode(" · 已縮放並轉為 JPEG"));
    figure.append(caption);
  }
  imageSource(img, pic, detailed ? "(max-width: 640px) calc(100vw - 72px), 565px"
    : "(max-width: 580px) calc(100vw - 28px), (max-width: 840px) 42vw, 360px");
  return figure;
}

function imageSource(img, pic, sizes) {
  img.width = pic.thumb.width;
  img.height = pic.thumb.height;
  img.sizes = sizes;
  img.srcset = photoURL(pic.thumb) + " " + pic.thumb.width + "w"
    + (pic.large.width > pic.thumb.width ? ", " + photoURL(pic.large) + " " + pic.large.width + "w" : "");
  img.src = photoURL(pic.thumb);
}

function distanceText(km) {
  return km === null ? "直線距離未知" : km.toFixed(1) + " 公里 · 直線距離";
}

function openDetail(item) {
  state.detail = item;
  renderDetail();
  if (!$("detail").open) $("detail").showModal();
}

function renderDetail() {
  const item = state.detail;
  if (!item) return;
  const title = node("h2", "", item.name);
  title.id = "detail-title";
  $("detail").setAttribute("aria-labelledby", title.id);
  const fields = node("dl", "detail-list");
  function field(name, value) {
    fields.append(node("dt", "", name), node("dd", "", value || unknown));
  }
  field("縣市", item.cities.join("、") || item.city);
  if (item.kind === "event") {
    field("活動期間", dateRange(item, true));
    if (item.onlyHoliday) field("場次", "官方標記僅假日，請查看活動公告");
    if (["EventCancelled", "EventPostponed", "Pending"].includes(item.status)) {
      field("活動狀態", { EventCancelled: "已取消", EventPostponed: "已延期", Pending: "待定" }[item.status]);
    }
  } else {
    field("開放資訊", item.hours);
    if (item.status !== 1) field("營運狀態", { 0: "永久停止", 2: "非營運時段", 3: "暫停營運",
      9: "待確認" }[item.status] || unknown);
  }
  field("地址", item.address);
  field("費用", item.fee);
  field("停車", item.parking);
  field("距離", distanceText(distance(state.personal.origin, item.coords)));
  const current = getEntry(item);
  if (current?.visited) field("造訪日期", visitDate(current.visited));
  const links = node("div", "dialog-actions");
  const official = link("官方資訊", item.url, "secondary");
  const navigation = link("地圖導航", mapURL(item), "primary");
  links.append(collectionAction(item, "saved"), collectionAction(item, "visited"));
  if (navigation) links.append(navigation);
  if (official) links.append(official);
  if (!official) field("官方頁面", unknown);
  if (!navigation) field("地圖導航", "缺少座標與地址");
  const provenance = node("ul", "meta");
  for (const ref of item.sources) {
    const li = node("li");
    const label = (SOURCE_NAMES[ref.source] ?? ref.source) + " · " + ref.id;
    const sourcePage = state.feed?.sources.find(s => s.id === ref.source)?.page;
    li.append(link(label, ref.url || sourcePage) || document.createTextNode(label));
    provenance.append(li);
  }
  const image = photo(item, true);
  $("detail-content").replaceChildren(...(image ? [image] : []), title, fields, links);
  if (item.description) $("detail-content").append(node("p", "description", item.description));
  $("detail-content").append(provenance);
}

function card(item, type) {
  const article = node("article", "card");
  article.dataset.itemKey = item.key;
  const info = node("div", "card-info");
  const place = [item.city, item.district].filter(Boolean).join("・") || "縣市未知";
  info.append(node("p", "tags", [place, ...item.categories].join(" / ")), node("h3", "", item.name));
  if (item.kind === "event") info.append(node("p", "meta", dateRange(item)));
  if (type === "visited" && getEntry(item)?.visited) {
    info.append(node("p", "meta", "造訪 " + visitDate(getEntry(item).visited)));
  } else {
    info.append(node("p", "meta", distanceText(distance(state.personal.origin, item.coords))));
  }
  const actions = node("div", "card-actions");
  const detail = action("查看詳情", () => openDetail(item));
  detail.setAttribute("aria-label", "查看詳情 " + item.name);
  actions.append(detail, collectionAction(item, type === "visited" ? "visited" : "saved"));
  const image = photo(item);
  if (image) {
    const pic = item.pictures[0];
    const credit = node("a", "card-credit", "圖片 · " + pic.author);
    credit.href = "./sources.html#photo-" + pic.id;
    credit.title = pic.publisher + " · " + pic.license;
    image.querySelector("img").addEventListener("error", () => credit.remove(), { once: true });
    info.append(credit);
    article.append(image);
  }
  article.append(info, actions);
  return article;
}

function list(id, items, message, type = "") {
  const target = $({ events: "event-cards", spots: "spot-cards", library: "library-cards" }[id]);
  const shown = items.slice(0, state.visible[id]);
  target.replaceChildren(...(shown.length ? shown.map(item => card(item, type)) : [node("p", "empty", message)]));
  $("more-" + id).hidden = items.length <= shown.length;
}

function render() {
  indexLibrary();
  const current = new Date();
  const range = weekend(current, state.weekend);
  const weekName = state.weekend ? "下週末" : "本週末";
  const filters = { region: $("region").value, category: $("category").value,
    radius: $("radius").value, search: $("search").value.trim(), withPhotos: $("with-photos").checked };
  const results = state.records.map(item => ({ item, km: distance(state.personal.origin, item.coords) }))
    .filter(({ item, km }) => matches(item, filters, km));
  const events = results.filter(({ item }) => item.kind === "event" && inWeekend(item, range, current))
    .sort((a, b) => Number(Date.parse(b.item.start) >= range.start) - Number(Date.parse(a.item.start) >= range.start)
      || Date.parse(a.item.end) - Date.parse(b.item.end));
  nextViewUpdate = events.reduce((earliest, { item }) => Math.min(earliest, Date.parse(item.end) + 1),
    weekend(current, 0).end);
  const spots = results.filter(({ item }) => item.kind === "spot" && ![0, 3].includes(item.status))
    .sort((a, b) => (a.km ?? Infinity) - (b.km ?? Infinity) || a.item.name.localeCompare(b.item.name, "zh-TW"));
  const library = [...state.selected.values()].filter(entry => entry[state.library])
    .sort((a, b) => Date.parse(b[state.library]) - Date.parse(a[state.library])).map(entry => entry.item);
  state.picks = [...events, ...spots].map(({ item }) => item);
  $("random").disabled = state.picks.length === 0;
  $("origin-label").textContent = state.personal.origin.name;
  $("date-label").textContent = shortDate.format(range.start) + "（六）– " + shortDate.format(range.end - 1) + "（日）";
  $("event-title").textContent = weekName + "限定活動";
  $("distance-note").hidden = filters.radius === "any";
  for (const button of document.querySelectorAll("[data-week]")) {
    const offset = Number(button.dataset.week);
    const dates = weekend(current, offset);
    button.setAttribute("aria-pressed", String(offset === state.weekend));
    button.querySelector("span").textContent = shortDate.format(dates.start) + "–" + shortDate.format(dates.end - 1);
  }
  const unloaded = state.feed ? "官方資料尚未就緒。可在頁尾查看更新狀態。" : "正在讀取官方資料。";
  list("events", events.map(({ item }) => item), state.records.length
    ? "這個週末沒有符合篩選的活動。" : unloaded);
  list("spots", spots.map(({ item }) => item), state.records.length ? "沒有符合篩選的景點。" : unloaded);
  list("library", library, state.library === "saved" ? "點選景點或活動的「想去」即可收藏。" : "可於詳情記錄造訪。", state.library);
  if ($("detail").open) renderDetail();
}

function renderFeed() {
  const feed = state.feed;
  const isStale = source => source.stale || !source.success || Date.now() - Date.parse(source.success) > AGE_LIMIT;
  const stale = feed.sources.some(isStale);
  const time = feed.updatedAt ? fullTime.format(new Date(feed.updatedAt)) : "尚無成功更新";
  $("update-status").textContent = [
    "最近成功更新 " + time, stale ? "部分或全部來源資料可能過期" : "",
  ].filter(Boolean).join(" · ");
  $("sources").replaceChildren(...feed.sources.map(source => {
    const li = node("li");
    li.append(link(source.name, source.page) || node("span", "", source.name));
    li.append(node("p", "meta", [
      source.success ? "成功取得 " + fullTime.format(new Date(source.success)) : "尚無快取",
      source.published ? "來源時間 " + fullTime.format(new Date(source.published)) : "",
      source.error ? "更新失敗 " + source.error : "",
      isStale(source) ? "資料可能過期" : "",
    ].filter(Boolean).join(" · ")));
    return li;
  }));
}

function hero() {
  const pic = state.records.find(item => item.pictures[0]?.id === "daxi")?.pictures[0];
  if (!pic) return;
  const img = $("hero-photo");
  if (img.src === photoURL(pic.thumb)) return;
  img.alt = pic.caption;
  img.addEventListener("load", () => {
    img.hidden = false;
    $("hero-caption").hidden = false;
  }, { once: true });
  const credit = node("a", "", pic.caption + " · " + pic.author);
  credit.href = "./sources.html#photo-" + pic.id;
  $("hero-caption").replaceChildren(credit);
  imageSource(img, pic, "(max-width: 580px) calc(100vw - 28px), 670px");
}

async function readCatalog() {
  if (readRequest) return readRequest;
  $("refresh").disabled = true;
  readRequest = (async () => {
    try {
      const response = await fetch(state.feed ? "./data/status.json" : "./data/catalog.json", { cache: "no-store" });
      if (!response.ok) throw new Error("HTTP " + response.status);
      let feed = await response.json();
      const changed = !state.feed || feed.updatedAt !== state.feed.updatedAt
        || feed.mediaRevision !== state.feed.mediaRevision
        || feed.sources.some((source, index) => source.success !== state.feed.sources[index]?.success);
      if (changed && !feed.records) {
        const catalog = await fetch("./data/catalog.json", { cache: "no-store" });
        if (!catalog.ok) throw new Error("HTTP " + catalog.status);
        feed = await catalog.json();
      }
      state.feed = feed;
      if (changed) {
        state.records = feed.records.map(item => {
          const picture = checkedPhoto(item.pictures?.[0]);
          return { ...item, pictures: picture ? [picture] : [] };
        });
        state.aliases = new Map(state.records.flatMap(item => itemKeys(item).map(key => [key, item])));
        render();
        hero();
      }
      renderFeed();
    } catch {
      const last = state.feed?.updatedAt;
      $("update-status").textContent = last
        ? "連線暫時失敗 · 最近成功更新 " + fullTime.format(new Date(last))
        : "資料連線暫時失敗，可重新載入。";
    } finally {
      $("refresh").disabled = false;
      readRequest = null;
    }
  })();
  return readRequest;
}

for (const city of CITIES) $("region").add(new Option(city, city));
for (const button of document.querySelectorAll("[data-week], [data-library]")) {
  button.addEventListener("click", () => {
    if (button.hasAttribute("data-week")) {
      state.weekend = Number(button.dataset.week);
      state.visible.events = PAGE;
    } else {
      state.library = button.dataset.library;
      state.visible.library = PAGE;
      for (const peer of document.querySelectorAll("[data-library]")) {
        peer.setAttribute("aria-pressed", String(peer === button));
      }
    }
    render();
  });
}
for (const id of ["region", "radius", "category", "search", "with-photos"]) {
  $(id).addEventListener(id === "search" ? "input" : "change", () => {
    state.visible.events = state.visible.spots = PAGE;
    render();
  });
}
for (const id of ["events", "spots", "library"]) {
  $("more-" + id).addEventListener("click", () => { state.visible[id] += PAGE; render(); });
}
$("random").addEventListener("click", () => {
  const choices = state.picks.length > 1 ? state.picks.filter(item => item.key !== lastRandom) : state.picks;
  if (!choices.length) return;
  const item = choices[Math.floor(Math.random() * choices.length)];
  lastRandom = item.key;
  openDetail(item);
});

const populateOrigin = origin => {
  for (const [key, value] of Object.entries(origin)) $("origin-form").elements.namedItem(key).value = value;
};
$("origin-button").addEventListener("click", () => {
  populateOrigin(state.personal.origin);
  $("origin").showModal();
});
$("reset-origin").addEventListener("click", () => populateOrigin(DEFAULT_ORIGIN));
$("origin-form").addEventListener("submit", event => {
  event.preventDefault();
  const fields = new FormData(event.target);
  const origin = { name: fields.get("name").trim(), lat: Number(fields.get("lat")), lon: Number(fields.get("lon")) };
  if (!validOrigin(origin)) return notify("請輸入名稱與有效座標。");
  if (writePersonal({ ...state.personal, origin })) $("origin").close();
});

$("library-tools").addEventListener("click", () => {
  $("backup-status").textContent = "";
  $("backup").showModal();
});
$("export").addEventListener("click", () => {
  if (storageError) {
    $("backup-status").textContent = "目前無法讀取收藏，請先保留既有備份。";
    return;
  }
  const href = URL.createObjectURL(new Blob([JSON.stringify(state.personal)], { type: "application/json" }));
  const a = node("a");
  a.href = href;
  a.download = "weekend-where-" + new Date().toISOString().slice(0, 10) + ".json";
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 10000);
  $("backup-status").textContent = "已送出 JSON 下載。";
});
$("import").addEventListener("change", async event => {
  const input = event.target;
  const file = input.files[0];
  if (!file) return;
  try {
    if (file.size > LIMIT) throw new Error("檔案大於 4 MB");
    const backup = validateLibrary(JSON.parse(await file.text()));
    const combined = mergeLibraries(state.personal, backup);
    if (!writePersonal(combined, { restore: true })) throw new Error("瀏覽器無法儲存");
    $("backup-status").textContent = "已合併收藏並還原備份中的出發點。";
  } catch (error) {
    $("backup-status").textContent = "匯入失敗，原有紀錄已保留。 " + error.message;
  } finally {
    input.value = "";
  }
});

for (const button of document.querySelectorAll("[data-close]")) {
  button.addEventListener("click", () => button.closest("dialog").close());
}
$("detail").addEventListener("close", () => { state.detail = null; });
$("refresh").addEventListener("click", readCatalog);
window.addEventListener("storage", event => {
  if (event.key === SAVE_KEY || event.key === null) { loadPersonal(); render(); }
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) { render(); readCatalog(); }
});
setInterval(() => {
  if (!document.hidden && Date.now() >= nextViewUpdate) render();
}, 15000);

loadPersonal();
render();
readCatalog();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("./photos-sw.js").catch(() => {});
