export const CITIES = [
  "臺北市", "新北市", "基隆市", "桃園市", "新竹市", "新竹縣", "宜蘭縣",
  "苗栗縣", "臺中市", "彰化縣", "南投縣", "雲林縣", "嘉義市", "嘉義縣",
  "臺南市", "高雄市", "屏東縣", "花蓮縣", "臺東縣", "澎湖縣", "金門縣", "連江縣",
];
export const NORTH = new Set(CITIES.slice(0, 7));
// Taoyuan City tourism resource 414, public Daxi Old Street landmark.
export const DEFAULT_ORIGIN = { name: "大溪老街（公開參考點）", lat: 24.8847, lon: 121.28867 };
export const SOURCE_NAMES = {
  "national-event": "交通部觀光署・活動",
  "national-spot": "交通部觀光署・景點",
  "taoyuan-event": "桃園市政府觀光旅遊局・行事曆",
  "taoyuan-spot": "桃園市政府觀光旅遊局・熱門景點",
};
const PHOTO_FILE = /^assets\/photos\/[a-z0-9-]+-[a-f0-9]{12}-(480|960)\.jpg$/;
const DAY = 86400000;
const TAIWAN_OFFSET = 8 * 3600000;
const INVALID_EVENTS = new Set(["EventCancelled", "EventPostponed", "Pending"]);

export function weekend(now, offset) {
  const today = Math.floor((now.getTime() + TAIWAN_OFFSET) / DAY) * DAY;
  const weekday = new Date(today).getUTCDay();
  const saturday = today + ((weekday === 0 ? -1 : 6 - weekday) + offset * 7) * DAY;
  return { start: saturday - TAIWAN_OFFSET, end: saturday + 2 * DAY - TAIWAN_OFFSET };
}

export function inWeekend(item, range, now) {
  const start = item.start ? Date.parse(item.start) : NaN;
  const end = item.end ? Date.parse(item.end) : NaN;
  return !INVALID_EVENTS.has(item.status) && start <= end && start < range.end
    && end >= range.start && end >= now.getTime();
}

export function distance(origin, coords) {
  if (!Array.isArray(coords) || coords.length !== 2 || !coords.every(Number.isFinite)) return null;
  const [lat, lon, a, b] = [origin.lat, origin.lon, ...coords].map(number => number * Math.PI / 180);
  const h = Math.sin((lat - a) / 2) ** 2 + Math.cos(lat) * Math.cos(a) * Math.sin((lon - b) / 2) ** 2;
  return 12742.0176 * Math.asin(Math.min(1, Math.sqrt(h)));
}

export function matches(item, filters, km) {
  const { region, category, radius, search, withPhotos } = filters;
  const cities = item.cities ?? [];
  const inRegion = region === "north" ? cities.some(city => NORTH.has(city)) : cities.includes(region);
  const normalize = value => value.normalize("NFKC").toLowerCase().replaceAll("台", "臺");
  return (region === "all" || inRegion) && (!category || item.categories.includes(category))
    && (!withPhotos || !!item.pictures[0])
    && (radius === "any" || (km !== null && km <= Number(radius)))
    && (!search || normalize([item.name, item.address, item.city, item.district, ...cities].join(" ")).includes(normalize(search)));
}

export function safeURL(value) {
  if (typeof value !== "string") return null;
  try {
    const url = new URL(value);
    if (["https:", "http:"].includes(url.protocol) && !url.username && !url.password) return url.href;
  } catch { /* Invalid URL. */ }
  return null;
}

export function mapURL(item) {
  const destination = item.coords?.join(",") || item.address;
  return destination ? "https://www.google.com/maps/dir/?api=1&destination=" + encodeURIComponent(destination) : null;
}

export function itemKeys(item) {
  return item.sources.map(({ source, id }) => source + ":" + id);
}

export function photoURL(variant) {
  if (!variant || typeof variant.path !== "string" || !PHOTO_FILE.test(variant.path)) return null;
  return new URL("./" + variant.path, import.meta.url).href;
}

export function checkedPhoto(photo) {
  if (!photo || !photoURL(photo.thumb) || !photoURL(photo.large)) return null;
  for (const variant of [photo.thumb, photo.large]) {
    if (![variant.width, variant.height].every(value => Number.isInteger(value) && value >= 140 && value <= 960)) return null;
  }
  const { id, caption, author, publisher, license, thumb, large } = photo;
  if (![id, caption, author, publisher, license].every(value => typeof value === "string" && value && value.length <= 300)) return null;
  const sourcePage = safeURL(photo.sourcePage);
  const licenseUrl = safeURL(photo.licenseUrl);
  if (!sourcePage || !licenseUrl || new URL(sourcePage).protocol !== "https:"
    || new URL(licenseUrl).protocol !== "https:") return null;
  if (!["media.taiwan.net.tw", "commons.wikimedia.org"].includes(new URL(sourcePage).hostname)
    || !["data.gov.tw", "creativecommons.org"].includes(new URL(licenseUrl).hostname)) return null;
  const variant = ({ path, width, height }) => ({ path, width, height });
  return { id, caption, author, publisher, license, sourcePage, licenseUrl, thumb: variant(thumb), large: variant(large) };
}

const timestamp = value => typeof value === "string" && value.length < 45 && Number.isFinite(Date.parse(value));
const validSource = source => Object.hasOwn(SOURCE_NAMES, source);
const optionalText = (value, max = 10000) => typeof value === "string" && value.length <= max ? value : null;

export function validOrigin(origin) {
  return !!origin && typeof origin.name === "string" && !!origin.name.trim() && origin.name.length <= 60
    && Number.isFinite(origin.lat) && Math.abs(origin.lat) <= 90
    && Number.isFinite(origin.lon) && Math.abs(origin.lon) <= 180;
}

export function emptyLibrary() {
  return { version: 1, origin: { ...DEFAULT_ORIGIN }, entries: {} };
}

export function compact(item) {
  const { kind, name, city, cities, district, address, coords, pictures, url, fee, parking, hours,
    start, end, status, onlyHoliday, categories, sources, key } = item;
  return { kind, name, city, cities, district, address, coords, pictures: pictures.slice(0, 1),
    url, fee, parking, hours, start, end, status, onlyHoliday, categories, sources, key };
}

function validatedItem(item) {
  if (!item || !["event", "spot"].includes(item.kind) || !optionalText(item.name, 1000)
    || !Array.isArray(item.sources) || !item.sources.length || item.sources.length > 32) {
    throw new Error("有一筆收藏資料格式不正確");
  }
  const sources = item.sources.map(ref => {
    if (!ref || !validSource(ref.source) || !optionalText(ref.id, 180)) throw new Error("收藏缺少原始來源或 ID");
    return { source: ref.source, id: ref.id, url: safeURL(ref.url) };
  });
  const aliases = itemKeys({ sources });
  if (!aliases.includes(item.key)) throw new Error("收藏識別碼與來源不一致");
  const picture = checkedPhoto(item.pictures?.[0]);
  const coords = item.coords;
  return {
    key: item.key, kind: item.kind, name: item.name, sources,
    city: optionalText(item.city, 10), district: optionalText(item.district, 20),
    cities: Array.isArray(item.cities) ? item.cities.filter(city => CITIES.includes(city)) : [],
    address: optionalText(item.address), url: safeURL(item.url),
    coords: Array.isArray(coords) && coords.length === 2 && coords.every(Number.isFinite)
      && Math.abs(coords[0]) <= 90 && Math.abs(coords[1]) <= 180 ? coords : null,
    pictures: picture ? [picture] : [],
    fee: optionalText(item.fee), parking: optionalText(item.parking), hours: optionalText(item.hours),
    start: timestamp(item.start) ? item.start : null, end: timestamp(item.end) ? item.end : null,
    status: optionalText(item.status, 60) ?? (Number.isInteger(item.status) ? item.status : null),
    onlyHoliday: item.onlyHoliday === true,
    categories: Array.isArray(item.categories) ? item.categories.filter(value =>
      ["市集", "藝文", "攝影", "自然", "季節活動", "其他"].includes(value)) : [],
  };
}

export function validateLibrary(value) {
  if (value?.version !== 1 || !validOrigin(value.origin) || !value.entries
    || typeof value.entries !== "object" || Array.isArray(value.entries)) {
    throw new Error("備份版本或格式不正確");
  }
  const entries = {};
  for (const [key, entry] of Object.entries(value.entries)) {
    const item = validatedItem(entry?.item);
    if (key !== item.key || !(timestamp(entry.saved) || timestamp(entry.visited))) {
      throw new Error("有一筆收藏日期或識別碼不正確");
    }
    entries[key] = { item, saved: timestamp(entry.saved) ? entry.saved : null,
      visited: timestamp(entry.visited) ? entry.visited : null };
  }
  const { name, lat, lon } = value.origin;
  return { version: 1, origin: { name, lat, lon }, entries };
}

export function sameEntry(a, b) {
  const aliases = new Set(itemKeys(a));
  return itemKeys(b).some(key => aliases.has(key));
}

export function mergeLibraries(existing, backup) {
  const entries = { ...existing.entries };
  const latest = values => values.filter(Boolean).sort((a, b) => Date.parse(b) - Date.parse(a))[0] ?? null;
  for (const entry of Object.values(backup.entries)) {
    const matching = Object.entries(entries).filter(([, candidate]) => sameEntry(entry.item, candidate.item));
    const related = [entry, ...matching.map(([, value]) => value)];
    for (const [key] of matching) delete entries[key];
    const item = related.reduce((a, b) => a.item.sources.length >= b.item.sources.length ? a : b).item;
    entries[item.key] = { item, saved: latest(related.map(a => a.saved)), visited: latest(related.map(a => a.visited)) };
  }
  return { version: 1, origin: backup.origin, entries };
}
