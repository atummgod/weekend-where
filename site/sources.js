function makeLink(label, href) {
  const anchor = document.createElement("a");
  anchor.textContent = label;
  anchor.href = href;
  return anchor;
}

const status = document.getElementById("photo-list-status");
try {
  const response = await fetch("./photo-registry.json");
  if (!response.ok) throw new Error("Photo registry is unavailable");
  const { photos } = await response.json();
  const items = photos.map(photo => {
    const entry = document.createElement("li");
    entry.id = "photo-" + photo.id;
    entry.append(makeLink(photo.caption, photo.sourcePage),
      " · " + (photo.author === photo.publisher ? photo.author : photo.author + " · " + photo.publisher) + " · ",
      makeLink(photo.license, photo.licenseUrl));
    return entry;
  });
  document.getElementById("photo-list").append(...items);
  status.hidden = true;
  if (location.hash.startsWith("#photo-")) document.getElementById(location.hash.slice(1))?.scrollIntoView();
} catch {
  status.textContent = "暫時無法載入圖片授權，可使用下方清冊連結。";
}
