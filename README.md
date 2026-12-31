# 大肥魚

按一下 `P`，讓本機 DeepSeek（Ollama）操作明日方舟視窗。再按一次就停止。只支援 Windows。

- [下載 Windows 安裝檔](https://github.com/SQXSG/Deepseek-ai-A/releases/latest/download/Fatfish-Setup.exe)
- [教學網站](https://sqxsg.github.io/Deepseek-ai-A/)

## 快速開始

1. 下載並點兩下 `Fatfish-Setup.exe`，按「確認安裝」。
2. 大肥魚會自動打開，桌面也會出現捷徑。
3. 按「一鍵啟動」，等燈變綠。
4. 切到明日方舟，按 `P`。

設定和學習紀錄存在 `%LOCALAPPDATA%\Fatfish`。

## 開發

更新程式並推送到 `main` 後，GitHub Actions 會在 Windows 上測試、打包並發布新的安裝檔。

想更換網站的圖案，替換 `docs/mascot.svg` 即可。

## 限制

- 只能按 E、Q、F、V、Esc、空白鍵，並點擊遊戲視窗內辨識到的文字。
- 不能拖曳部署幹員，戰鬥需要自己打。
- 「學習」是把每次操作整理成經驗，存在 `lessons.json` 供下次參考，不會改變模型本身。
- 自動操作可能違反遊戲條款並影響帳號，請自行評估風險。

這是玩家自製工具，與鷹角網路和 DeepSeek 官方無關。
