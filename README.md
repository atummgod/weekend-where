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

公開檔案只來自網站資產及依白名單產生的公開資料。新增影像前應核對個別作品的公開再發布條款及署名。新增來源前應核對該下載資源的公開授權，並驗證快取與資料新鮮度。
