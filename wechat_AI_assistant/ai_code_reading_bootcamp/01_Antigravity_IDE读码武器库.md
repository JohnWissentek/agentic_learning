# 第 1 课：Antigravity IDE 读码武器库（第 1 小时）

> **本小时目标**：告别“用鼠标滚轮硬翻 1,700 行代码”。只学 **10 个 macOS 快捷键 + 3 个侧边栏面板 + 1 个离线 X 光脚本**，让你看任何大文件都能像翻书查目录一样快。

---

## 一、为什么你在 IDE 里看大文件会头晕？

因为你用读 Word 文档的方式在读代码——从第 1 行往下滚。
**Antigravity IDE 的底层是 VS Code**，它自带一整套专门用来“把代码拆成图纸”的原生工具。你电脑里的 `.vscode/settings.json` 我们已经配好了所有项目的 Python 路径，所以这些原生导航功能**离线也能全部生效**。

> **万能保底口诀**：万一某个快捷键你一时忘了，或者被别的软件占用了，永远可以按 **`Cmd + Shift + P`** 打开「命令面板」，直接输入中文或英文关键词（如 `折叠` / `Fold` / `大纲` / `Outline` / `调用层次` / `Call Hierarchy`）就能立刻调出！

---

## 二、先学会 4 个「降维」武器：把 1,700 行瞬间压成 1 页目录

遇到几百上千行的大文件，**千万不要往下滚**，第一时间用下面 4 招把它压扁：

| 武器 | macOS 快捷键 | 鼠标怎么点 | 它能帮你干什么 |
| :--- | :--- | :--- | :--- |
| **1. 一键全部折叠** | 先按 `Cmd + K`，松开后再按 `Cmd + 0` | 命令面板搜 `Fold All` | 把整个文件里所有函数体瞬间折起来，只剩函数名标题！1,700 行秒变 1 屏目录 |
| **2. 一键全部展开** | 先按 `Cmd + K`，松开后再按 `Cmd + J` | 命令面板搜 `Unfold All` | 恢复全部展开；平时更推荐点某一个函数行号旁边的小箭头 `>` 只展开你想看的那一个 |
| **3. 左侧「大纲」面板** | 无（常驻左下角） | 左侧资源管理器最下面展开 **`OUTLINE`（大纲）** | 像 Word 左侧目录一样列出当前文件的所有类、函数、方法，点谁跳到谁 |
| **4. 文件内快搜函数** | `Cmd + Shift + O` | 顶部路径栏（面包屑）点击函数名 | 弹出本文件所有函数清单，直接打字筛选（例如打 `verify` 或 `run_`）；输入 `@:` 还能按类别分组 |

### 🎯 立刻动手练 3 分钟（实操 1）
1. 按 **`Cmd + P`**（快速打开文件），输入 `agentic_workflow.py` 回车打开它（1,100 多行）。
2. 按 **`Cmd + K` 再按 `Cmd + 0`**（全部折叠）。看！1,100 行是不是立刻缩成了不到 20 行清单？
3. 看一下左侧栏最下方的 **`OUTLINE`（大纲）**，点击 `run_agentic_audit_pipeline`，光标会瞬间跳过去，再点行号旁的小三角 `>` 展开这一段。
4. 按 **`Cmd + Shift + O`**，输入 `holiday`，看看能瞬间定位哪几个节假日函数。

---

## 三、再学会 4 个「追踪」武器：顺藤摸瓜看清文件之间谁调谁

这是解决你**“不知道 A 文件跳到了 B 文件哪里”**的终极武器，程序员每天按几百次：

| 武器 | macOS 快捷键 | 鼠标怎么点 | 大白话作用 |
| :--- | :--- | :--- | :--- |
| **5. 跳进定义（钻进去）** | 按住 `Cmd` + 左键点函数名（或光标放上去按 `F12`） | 右键 → `Go to Definition` | 看到 `run_five_layer_hard_rules(...)` 不知道里面怎么算的？`Cmd+点击` 直接飞进它所在的文件和那一行！ |
| **6. 原路返回（退回来）** | **`Ctrl + -`**（减号） | 顶部菜单 `Go → Back` | **最关键的一键！** 钻进 3 层文件看完后，连按几下 `Ctrl + -`，像浏览器“后退”一样精准回到刚才看的那一行（前进是 `Ctrl + Shift + -`） |
| **7. 偷看定义（不离开当前页）** | `Option + F12` | 右键 → `Peek → Peek Definition` | 在当前代码下方弹出一个小窗，偷看这个函数怎么写的，按 `Esc` 关掉，不打断思路 |
| **8. 查谁调用了它（顺藤摸瓜）** | `Shift + F12`（查所有引用）<br>**`Shift + Option + H`**（看调用层次树） | 右键 → `Peek → Peek Call Hierarchy` | 想知道“谁启动了这个函数？它又调用了谁？”打开「调用层次」，点右上角切换 **Incoming（谁调我）** 和 **Outgoing（我调谁）**，整条调用链树状图直接出来！ |

### 🎯 立刻动手练 5 分钟（实操 2：跨 3 个文件追踪一次完整调用）
1. 按 `Cmd + P`，输入 `cli.py`，选考勤项目的 `attendance_audit_integration/src/attendance_audit_integration/cli.py`。
2. 按 `Cmd + G`（跳到指定行），输入 `173` 回车，看到 `audit_engine.run_live_agentic_audit(`。
3. 按住 **`Cmd` + 左键点击** `run_live_agentic_audit` → 你会飞进 `audit_engine.py`。
4. 再按住 **`Cmd` + 左键点击** 里面的 `run_live_agentic_audit` → 你会飞进 `agentic_workflow.py` 第 1041 行！
5. 在 `agentic_workflow.py` 里往下扫 40 行，看到 `run_agentic_audit_pipeline(...)`，再 **`Cmd + 点击`** 跳进去。
6. 现在连按 **3 次 `Ctrl + -`** → 感受一下瞬间倒带回到 `cli.py` 第 173 行的爽感！
7. 光标停在 `run_five_layer_hard_rules` 上，右键选 **`Peek → Peek Call Hierarchy`**（或按 `Shift + Option + H`），看看“谁调用了它”以及“它调用了谁”。

---

## 四、最后掌握 2 个「全局搜索与对照」武器

| 武器 | macOS 快捷键 | 用在什么场景 |
| :--- | :--- | :--- |
| **9. 跨文件全局搜索** | **`Cmd + Shift + F`** | 网页上看到一个报错文字、一个按钮字样（比如 `"补交日报"` 或 `"/api/items"`），全局一搜，立刻找到它藏在哪个文件哪一行！<br>**小技巧**：点搜索框右下角的 `...`，在 `files to include` 填 `wechat_AI_assistant/attendance_audit_integration/src`，就能只搜源码不搜测试和文档 |
| **10. 左右分屏对照** | **`Cmd + \`** | 左边开流程主文件（如 `agentic_workflow.py`），右边开数据结构（`schemas.py`）或规则函数（`verifier.py`），像摊开两张图纸对照看 |

---

## 五、Antigravity IDE 专属 AI 读码辅助（有网时事半功倍，无网时用上面的原生键）

除了 VS Code 原生导航，Antigravity IDE 本身还有 3 个专门辅助**理解代码**的能力（不需要聊天写一大段）：

1. **划词就地解释（`Cmd + I`）**：选中一段看不懂的 10～20 行 Python 代码 → 按 `Cmd + I` → 输入「用大白话按步骤解释这 15 行在算什么，不要改代码」。
2. **函数头上方的内联快捷按钮（Code Lens）**：在类或函数名正上方会出现小灰字按钮，直接点 `Explain Code` 即可只讲解这一个函数。
3. **侧边栏对话精准 `@` 指定文件**：提问时打 `@` 选具体文件（比如 `@agentic_baseline.py`），直接问「帮我把 `@agentic_baseline.py` 里的 5 层硬算画成一张输入→输出的步骤表，标上行号」。

---

## 六、本营附赠离线神器：「代码 X 光机」脚本

在高铁没网、或者想 1 秒钟看清一个陌生文件夹/大文件时，在 Antigravity 底部终端（按 `Ctrl + ~` 打开）直接运行我们刚建好的离线脚本 [scripts/xray_code.py](scripts/xray_code.py)：

```bash
# 1. 看整个考勤审计项目的源码地图（按「入口→红区→配置→核心流程→对接」自动排好序）
python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/attendance_audit_integration/src

# 2. 看整个董事长助理项目的源码地图（含网页前端 index.html）
python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/chairman_assistant/src

# 3. 透视单个 1,700 行的 Python 大文件（只抽骨架、隐藏细节）
python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/attendance_audit_integration/src/attendance_audit_integration/services/agentic_baseline.py

# 4. 透视 2,800 行的网页前端 index.html（拆出样式/骨架/脚本，列出全部 /api/ 请求）
python3 wechat_AI_assistant/ai_code_reading_bootcamp/scripts/xray_code.py wechat_AI_assistant/chairman_assistant/src/wechat_assistant/web/static/index.html
```

### 🎯 第 1 小时通关检验（做到这 3 条就进入第 2 课）
- [ ] 在终端跑通上面 4 条 `xray_code.py` 命令里的至少 2 条，看懂输出的分组。
- [ ] 不用鼠标滚动，仅靠 `Cmd+P`、`Cmd+K Cmd+0`、`Cmd+点击` 和 `Ctrl+-` 在 3 个文件间来回跳转一次。
- [ ] 用 `Cmd+Shift+F` 在考勤项目里搜一次 `"SUBSIDY_CAP_EXCEEDED"`，1 秒跳到 `verifier.py` 的对应行。

通关了？继续 **[第 2 课：一眼找到任何项目的入口与地图](02_一眼找到任何项目的入口与地图.md)**！
