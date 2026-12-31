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

## 模式

- **一般學習**：玩家操作，大肥魚記住步驟和戰鬥部署。
- **自主學習**：學過的畫面照公式做，其他問 DeepSeek。
- **挑戰高難**：選已解鎖的最高難度，打法保守。
- **刷錢**：難度 0，存完源石錠後退出重開。請先用一般學習示範一輪。

## 開發

更新程式並推送到 `main` 後，GitHub Actions 會在 Windows 上測試、打包並發布新的安裝檔。

想更換網站的圖案，替換 `docs/mascot.svg` 即可。

## 限制

- 只能按 E、Q、F、V、Esc、空白鍵，滑鼠只在遊戲視窗內操作。
- 戰鬥重播玩家示範過的部署；同一張地圖換了幹員時，會暫停思考後部署到示範過的位置。沒學過的地圖要先示範。
- 自動嘗試不同分隊、幹員、技能與路線，成績存在 `plays.json`，每 3 輪整理成方法。
- 「學習」是把有效的操作存成公式（`formulas.json`）和經驗（`lessons.json`），不會改變模型本身。
- 自動操作可能違反遊戲條款並影響帳號，請自行評估風險。

這是玩家自製工具，與鷹角網路和 DeepSeek 官方無關。
