# DeepSeek 滑鼠鍵盤對接程式

讓本機 Ollama 上的 DeepSeek 透過文字描述，操作滑鼠和鍵盤。每個動作都要你按 `y` 才會執行。

## 下載

[下載 ZIP](https://github.com/SQXSG/Deepseek-ai-A/archive/refs/heads/main.zip)，解壓縮後在資料夾內開啟終端機。

## 需要準備

- Python 3.9 以上
- [Ollama](https://ollama.com)，並已下載模型：`ollama pull deepseek-r1:14b`

使用其他模型時，修改 `deepseek_bridge.py` 開頭的 `MODEL`。

## 執行

```
pip install -r requirements.txt
python deepseek_bridge.py
```

## 指令

| 輸入 | 作用 |
| --- | --- |
| `存 開始探索` | 3 秒內把滑鼠移到按鈕上，記住它的位置 |
| `列表` | 顯示已儲存的按鈕 |
| `刪 開始探索` | 刪除按鈕 |
| `離開` | 結束程式 |
| 其他文字 | 當成畫面描述，傳給 DeepSeek |

## 第一次測試

1. 輸入 `存 開始探索`，把滑鼠移到該按鈕上。
2. 輸入：`現在進行對接測試，請選擇 move，把滑鼠移到「開始探索」，先不要點擊。`
3. 按 `y`。滑鼠有移動就代表對接成功。

## 注意

- 緊急停止：把滑鼠甩到螢幕左上角。
- 按鈕記的是螢幕座標，儲存後不要移動遊戲視窗。
- 模型看不到畫面，需要由你描述。
- 遊戲可能禁止自動化工具，使用前請先查看條款，帳號風險自負。
