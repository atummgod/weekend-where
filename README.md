# 週末去哪裡｜GitHub Pages

瀏覽臺灣週末活動與景點。收藏、造訪與個人出發點存於目前裝置的瀏覽器。地圖導航由使用者點擊開啟。

## 發布與每日刷新

- GitHub Pages 以 GitHub Actions 為發布來源。工作流程於臺灣時間每天 04:23 排入佇列，亦可在 Actions 頁手動執行 **Refresh and deploy Pages**。
- 每次下載觀光署活動與景點 JSON ZIP，以及桃園市政府開放平台的行事曆與景點 XML。保留來源原始 ID、每一來源最後成功時間及授權頁。發布網站的「完整資料與照片授權」有顯名資訊。
- 個別下載失敗時，保留網站上次發布之安全狀態中的該來源資料，並標示可能過期。若無法取得可驗證的舊狀態，建置停止，最後一版網站繼續提供服務。首次部署可使用內附的公開安全快照。
- GitHub 免費方案使用公開儲存庫的標準 GitHub-hosted runner。若排程因無儲存庫活動被 GitHub 停用，從 Actions 恢復並手動執行。[Pages 文件](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages) · [排程停用規則](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)

## 維護

```console
python -B scripts/build.py --out dist
python -B scripts/verify.py dist
python -B tests/recovery.py dist
```

公開檔案只來自網站資產及依白名單產生的公開資料。新增來源前應核對下載資源的公開授權、快取與資料新鮮度。

## 照片清冊與審核

- `site/photo-registry.json` 記錄原始檔案頁、拍攝者、提供單位、個別授權、審核日期、配對證據、官方 ID 與衍生檔校驗碼。具相同活動屆次或同一景點的來源 ID 可對應同一張照片。頁面內的圖片署名可開啟清冊。
- [觀光署多媒體平台](https://media.taiwan.net.tw/zh-tw/portal/media)以逐件素材審查，採用原始頁明示完全授權及署名的照片。通路限定或應先申請的照片需另取得可再發布的書面依據才可使用。[觀光署素材使用規範](https://media.taiwan.net.tw/zh-tw/portal/home/faq)
- Wikimedia Commons 候選可用 `python -B scripts/commons_candidates.py 九份老街 25.10987 121.84518 --alias "Jiufen Old Street"` 查找。工具結合檔案位置、名稱及授權資料。維護人須開啟原頁複核拍攝主體、公開識別碼、作者與限制，活動亦須確認屆次。座標相近的其他景點、照片日期或主體無法核實，以及地圖、插圖和美術作品，均不進入清冊。
- 審核通過後，將照片縮為兩個適應式 JPEG 版本，去除 EXIF 等中繼資料，使用檔案雜湊前 12 碼作為檔名的一部分。未審核的原始圖片網址留在來源系統。每日 Actions 從清冊以官方 ID、名稱、類型及縣市配對，驗證允許發布的檔案後才部署。
- 快取僅限有指紋的本站照片。若要撤下照片，先移出清冊及兩張衍生檔，再依同一流程發布。新頁面即停止顯示該照片，瀏覽器可能仍保留舊版本的本機快取直到淘汰。
