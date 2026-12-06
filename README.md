# neko 🐈 — 住在終端機裡的貓

一隻用真實營養學規則養的貓。時間是真的在走：你不餵牠，牠會餓、會瘦；餵太多，牠會胖。
牠住在你的終端機空白處，也會在 Claude Code 的輸入框上方陪 Claude 工作。

| 部分 | 語言 | 做什麼 |
|---|---|---|
| `neko_api/` | Python | **所有計算和紀錄**：營養模型、心情、體重、紀錄、存檔（`state.json`）、`neko-core` 指令、HTTP API、體重模擬 |
| `neko_terminal/` | Python | **畫面和終端機互動**：像素貓動畫、`neko shell`、Claude Code 外掛用的畫面 |
| `neko_visit/` | Python | **桌面拜訪**：Windows／Linux X11 浮動貓咪、小視窗、邀請、端對端加密與連線服務 |
| `mod/` | TypeScript | Claude Code 外掛：輸入框上方的貓 |
| `codex/` | Codex 外掛 | 在對話裡查狀態、餵貓、玩球，和終端機共用存檔 |

終端機直接使用 `neko_api` 的營養模型和存檔鎖，Claude Code、Codex 和 HTTP API 共用同一隻貓。像素動畫使用 NumPy 和 Numba，第一次繪圖時會編譯數值運算並快取。

---

## 快速開始

需要 Python 3.10 以上（有 [uv](https://github.com/astral-sh/uv) 會自動用它）。

```bash
make            # 列出所有指令
make shell      # 開一個 shell，貓住在終端機的空白處（第一次會自動建立 .venv 並安裝依賴）
make install    # 裝到 ~/.local/bin，之後在哪裡都能直接打 neko shell
```

新領養的貓預設叫 **TCSG12**，改名：`.venv/bin/neko-core rename 小黑`。

---

## 遠端拜訪（Windows／Linux X11）

雙方只需安裝 TemiNeko 的桌面版。主人按「邀請朋友接待」，把畫面中的邀請連結傳給朋友；朋友把連結貼進「接受貓咪拜訪」，雙方各自確認後開始。連結內含服務位址與一次性邀請碼，10 分鐘後失效。拜訪時主人桌面上的貓會暫時離開，主人端小視窗顯示訪客貓咪附近的區域；朋友的貓走進範圍時也會出現。

```bash
make visit              # 安裝桌面依賴並開啟 TemiNeko 桌面程式
make install-visit      # 安裝桌面程式並註冊 temineko:// 邀請連結
make visit-service      # 本機測試用連線服務；跨網路使用需部署公開的 wss 服務
```

Windows 使用者可下載 Windows 工作流程產生的 `TemiNeko-Visit.exe`，直接開啟；不需要另外安裝 Python。首次啟動會替目前使用者註冊 `temineko://` 邀請連結，無需管理員權限。自行建置需要 Windows 上的 Python：在原始碼目錄開啟 PowerShell，執行 `./packaging/build_windows.ps1`，完成後到 `dist/TemiNeko-Visit.exe` 取用。從已開啟的 PowerShell 執行可保留錯誤輸出。終端機的 `neko shell` 仍只支援 Unix 類系統。

Windows 版目前待實際 Windows 桌面驗收；工作流程會在 Windows 上跑拜訪測試、建置執行檔，並檢查打包後能載入依賴。首次試用時請確認浮動貓咪、桌布、顯示縮放及手動開關應用程式分享。

正式使用時，主人先在桌面程式的「連線服務」欄填入專案部署的 `wss://網域/visit`；朋友貼上邀請連結後會自動帶入同一服務位址。Linux 執行 `make install-visit` 後，也能直接開啟 `temineko://` 邀請連結；已有桌面程式開啟時，連結會送到現有視窗。接待者可選擇桌布檔；程式會先嘗試讀取 Windows 或 GNOME 的桌布。預設不傳送應用程式、圖示、通知或游標；接待者按「開放應用程式畫面」並再次確認後，才會傳送訪客貓咪附近的實際畫面。分享期間有紅色提示，可隨時按鈕停止，拜訪結束後許可清除。

畫面傳輸經邀請秘密綁定的端對端加密。程式會嘗試 WebRTC 直接連線；失敗時透過專案連線服務轉送密文。服務可自動提供 STUN 位址；「STUN」欄也可填 `stun:網域:3478` 覆寫，提高跨網路直連機率。部署方式與限制見 [遠端拜訪服務操作說明](docs/remote-visit-operations.md)。Linux 桌面版需要 X11 工作階段，現階段未支援 Wayland。Windows 版目前以主要螢幕為拜訪畫面；若桌布是動態背景或無法讀取，接待者需自行選擇圖片。

---

## 用法

### neko shell：貓住在終端機的空白處

```bash
neko shell        # 或 make shell；exit 離開
```

- 終端機照常使用。貓只出現在現在空白、而且平常很少被寫到的地方（多半是右下角）。
- 輸出一碰到貓那塊，那塊立刻還給你；不急的時候（例如游標靠近）貓會走過去、跳過去換位置。
- vim、less 這類全螢幕程式執行時貓先躲起來。
- 最下面一列顯示貓的狀態和餵食快捷鍵。
- 餵食：按 **Ctrl+]** 再按 **1** 乾糧、**2** 濕食、**3** 零食。餵完會更新貓和底部狀態列，3 秒後在 shell 閒置時清除提示列以外的畫面。這段時間若繼續輸入指令，就會取消清除。連按兩次 Ctrl+] 可送出這個按鍵給 shell。

### Claude Code 外掛

`mod/` 讓貓在 Claude 工作時陪在輸入框上方：看你打字、陪 Claude 改檔、指令失敗嚇一跳、做完叫你。

1. `make build`
2. 把 `mod/` 加進 Claude Code 的外掛資料夾，例如設定 `CLAUDE_CODE_PLUGIN_DIRS=<repo>/mod`

外掛會執行 `<repo>/.venv/bin/neko`；放在別的地方的話設定 `NEKO_BIN`。

| 指令 | 做什麼 |
|---|---|
| `/neko 乾糧`、`/neko 濕食`、`/neko 零食` | 餵食（英文 `dry`、`wet`、`treat` 也可以） |
| `/neko 摸摸`、`丟球`、`叫牠`、`跳`、`哄睡`、`吃飯` | 讓貓做動作（只有動畫，不影響營養） |
| `/neko 收起`、`/neko 出來` | 把貓藏起來 / 叫出來 |
| `/neko 大小 1.5` | 調整解析度（字調小之後可以調大，貓畫得更細） |

### Codex 外掛

在專案根目錄用 Codex CLI 安裝：

```bash
make build venv
export NEKO_CORE="$PWD/.venv/bin/neko-core"
codex plugin marketplace add ./codex
codex plugin add neko@neko-local
```

從同一個 shell 開啟新的 Codex 對話，輸入「看看 neko 餓不餓」、「餵 neko 20 克濕食」或「陪 neko 玩球」。也可以在技能選單選 `neko:cat`。外掛會在對話中回報結果，狀態和終端機一樣存在 `~/neko/state.json`（可用 `NEKO_STATE` 指定）。如果想從其他專案使用，在 shell 設定檔裡把 `NEKO_CORE` 設為上述執行檔的絕對路徑。

輸入「貓貓呢」會在對話裡看到貓目前的像素圖。想在打字和等回覆時都看到動畫，在終端機執行 `make codex`（需要 tmux）。Codex 會開在上方，像素貓住在下方十行；離開 Codex 時，貓的窗格會一起關閉。要接回上一個對話可用 `sh codex/neko/bin/neko-codex run resume --last`。

### 其他

```bash
neko              # 全螢幕的貓（按 q 離開）
neko line         # 一行狀態，給 tmux 狀態列：set -g status-right '#(neko line)'
neko feed wet     # 餵食（dry 乾糧 10 克、wet 濕食 40 克、treat 零食 4 克）
```

### 貓什麼時候會睡覺

貓不會自己睡，只有在「等」的時候才會：

| 什麼時候 | 哪裡 | 什麼時候醒 |
|---|---|---|
| Claude 這一輪做了超過 45 秒 | Claude Code | 這一輪結束 |
| Claude 跑的 shell 指令超過 10 秒還沒好 | Claude Code | 指令跑完 |
| 你在 `neko shell` 跑的指令超過 10 秒還沒好（vim、less 不算） | neko shell | 指令跑完 |
| `/neko 哄睡` | Claude Code | 睡 20 秒左右 |

動畫狀態存在 `pane.json`，neko shell 和 Claude Code 共用，所以兩邊的貓會一起睡、一起醒。

---

## 規則（營養模型）

| 項目 | 公式 / 數值 |
|---|---|
| 每日熱量需求 | `70 × 體重(kg)^0.75 × 1.2`（RER × 結紮成貓係數） |
| 體重變化 | 每多吃或少吃 7000 kcal，體重 ±1 kg |
| 肚子容量 | 最多存一天半的熱量（飽食度 150%），超出容量的熱量轉成體重 |
| 理想體重 | 4.0 kg；體重下限 2.88 kg（太久沒回來會有鄰居幫忙餵） |
| 體態分數 BCS | 1–9，5 為理想，每偏離理想體重 10% 差一級 |
| 心情 | 每小時 −1.5；摸摸 +3、玩球 +18、零食 +10、吃飽 +6、吃太撐 −5 |

| 食物 | kcal/kg | 預設份量 |
|---|---|---|
| 乾糧 `dry` | 3800 | 10 g |
| 濕食 `wet` | 1000 | 40 g |
| 零食 `treat` | 3750 | 4 g |

`mood` 可能是：`starving`、`hungry`、`full`、`bored`、`happy`、`ok`。

---

## Python 核心

### neko-core

終端機版靠這個指令跟 Python 講話，你也可以自己用：

```bash
neko-core status          # 狀態（JSON）
neko-core line            # (^.^) TCSG12 3.99kg 肚子17%
neko-core feed wet 30     # 餵 30 克濕食
neko-core pet | play      # 摸摸、丟球
neko-core rename 小黑     # 改名（最多 12 字）
neko-core log 5           # 最近 5 筆紀錄
neko-core adopt [名字]    # 重新領養（目前這隻會離開）
```

成功時印 `{"ok": true, "message": ..., "cat": {...}}`，失敗時印 `{"ok": false, "error": ...}` 並以 1 結束。

### HTTP API

```bash
make api                        # http://127.0.0.1:8000，文件在 /docs（Swagger UI）
PORT=9000 make api
```

| 方法 | 路徑 | 說明 |
|---|---|---|
| `GET` | `/cat` | 貓現在的狀態 |
| `GET` | `/cat/log?limit=20` | 最近的紀錄 |
| `POST` | `/cat/feed` | 餵食 `{"food": "dry" \| "wet" \| "treat", "grams": 30}`（grams 可省略） |
| `POST` | `/cat/pet` | 摸摸 |
| `POST` | `/cat/play` | 丟球；貓餓壞了會回 `409` |
| `POST` | `/cat/rename` | 改名 `{"name": "小黑"}`（最多 12 字） |
| `POST` | `/cat/advance` | 快轉時間 `{"hours": 6}`（測試用） |
| `POST` | `/cat/adopt` | 重新領養 `{"name": "新貓", "confirm": true}` |
| `GET` | `/foods` | 食物種類與熱量 |
| `GET` | `/nutrition?weight=4.5` | 某個體重一天該吃多少（kcal、乾糧克數、濕食克數） |
| `POST` | `/simulate` | 模擬固定餵法下的體重變化，**不影響存檔** |

```bash
$ curl -s -X POST localhost:8000/cat/feed -H 'Content-Type: application/json' -d '{"food": "wet"}'
{"message":"TCSG12 吃了 40 克（40 kcal）","cat":{"name":"TCSG12","weight_kg":3.986,"bcs":5,"mood":"ok","face":"o.o", ...}}

$ curl -s -X POST localhost:8000/simulate -H 'Content-Type: application/json' \
       -d '{"start_weight": 4, "daily_kcal": 280, "days": 90, "jitter": 0.1, "seed": 1}'
[{"day":0,"w":4.0,"bcs":5,"need":237.6}, ..., {"day":90,"w":4.3974,"bcs":6,"need":255.1}]
```

API 預設只聽 `127.0.0.1`，而且沒有驗證；要對外開放的話請自己加上驗證。

### 在 Python 裡直接用

```python
from neko_api.model import FOODS, need, simulate
from neko_api.store import Store

print(need(4.0))                      # 237.6 kcal/天

with Store().edit() as cat:           # 讀檔 → 算到現在 → 修改 → 存回
    print(cat.feed(FOODS["dry"], 15))

points = simulate(start_w=4.0, daily_kcal=260, days=180)
```

---

## 開發

```bash
make test       # Python 測試
make fmt        # 整理格式（ruff）
make check      # 全部檢查一次：格式、ruff、測試、外掛驗證
make clean      # 刪掉編譯產物和快取
```

| 環境變數 | 用途 |
|---|---|
| `NEKO_STATE` | 存檔位置（預設 `~/neko/state.json`；`pane.json` 等動畫狀態放在同一個資料夾） |
| `NEKO_CORE` | `neko-core` 指令的覆寫路徑。終端機預設直接呼叫 Python 核心 |
| `NEKO_BIN` | Claude Code 外掛用的 `neko` 執行檔（預設 `<repo>/.venv/bin/neko`） |
| `NEKO_LOG` | neko shell 把貓換位置的原因寫到這個檔案（除錯用） |

### 專案結構

```
.
├── neko_api/            Python：所有計算和紀錄
│   ├── model.py         營養模型、心情、吃飯的規則 + 模擬
│   ├── store.py         讀寫 state.json（原子寫入 + 檔案鎖）
│   ├── core.py          每個操作（餵食、摸摸、改名…）和狀態格式
│   ├── cli.py           neko-core 指令
│   └── server.py        FastAPI 路由
├── neko_terminal/       Python 終端機與動畫
│   ├── cli.py           neko 指令、Claude Code 的動畫串流
│   ├── animation.py     動作劇本與共用的 pane.json
│   ├── poses.py         骨架與步態
│   ├── geometry.py      立體模型
│   ├── render.py        光線步進與像素著色
│   ├── scene.py         組合畫面、輸出 Raster 格子
│   ├── terminal.py      全螢幕與 tmux 窗格
│   └── shell.py         neko shell：pty、找空白處、讓位、狀態列
├── neko_visit/          Windows／Linux X11 桌面拜訪、連線與加密
├── mod/                 Claude Code 外掛（hooks/register.tsx）
├── tests/               pytest
├── Makefile
└── pyproject.toml
```

## 授權

[MIT](LICENSE)
