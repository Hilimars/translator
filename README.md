# 游戏翻译助手（GameTranslator）

打游戏时看不懂外服队友/对手在公屏说什么，现有截屏翻译又不够准 —— 这个小工具直接把**聊天区域截图交给视觉大模型**，
一次完成「识别 + 结合游戏语境翻译成中文」；反过来，输入中文即可翻译成目标语言并**自动输入到游戏聊天框**。

- 纯 Python（PySide6 + requests），Windows 桌面常驻托盘，不注入游戏进程、不读内存。
- 任何 **OpenAI 兼容**的大模型接口都能用；默认配置为智谱的免费模型（`glm-4.6v-flash` 看图 + `glm-4.5-flash` 翻译）。

## 功能

| 功能 | 默认快捷键 | 说明 |
|---|---|---|
| 截图翻译 | `Alt + T` | 冻结当前画面并接管鼠标，拖拽框选文字后松开即翻译。按 `Esc` 或右键取消，退出框选时焦点还给游戏 |
| 重翻上次区域 | `Alt + S` | 不用重新框选，直接重翻上次那块区域（画面没变化时不会重复请求模型） |
| 输入翻译 | `Alt + E` | 弹出玻璃卡片输入框 → 输入中文 → `Enter` 翻译并**自动复制到剪贴板** → 再按 `Enter` / `Esc` 关窗回游戏直接 `Ctrl+V`（`Ctrl+Enter` 一步完成） |

悬浮窗支持「自动刷新」（5/10/30 秒定时重翻，适合持续盯着聊天区）、复制、取消置顶。
输入弹窗里可随时切换目标语言（英/日/韩/西/葡/法/德/俄/泰/越/印尼……17 种）；全程通过剪贴板 + 手动 `Ctrl+V` 发言，零模拟按键、不注入游戏进程，对各类反作弊游戏完全友好。

程序还提供鲸鱼娘桌宠。开启「播放动画」后，拖动时她会挥动手脚和尾巴。单击头部会抱头，单击身体会笑，单击腿部会抱腿跳。双击打开输入翻译，右键进入设置或直接发起翻译。桌宠默认置顶。在「桌宠 → 隐藏桌宠的应用」里可以从已打开的应用中勾选并保存，切到这些应用时隐藏，切到其他应用或桌面时恢复。刚打开的应用可通过「刷新应用列表」加入列表。截图和重翻会先暂时隐藏桌宠，避免桌宠进入送给视觉模型的图像。角色设计由 [ZipZipPipe](https://space.bilibili.com/4168597) 创作，动作素材基于 [vlln/whale-girl](https://github.com/vlln/whale-girl#state-preview)。[素材署名与来源](app/assets/whale_pet/sprites/NOTICE.txt)

所有快捷键都可以在「设置 → 快捷键」里重新录制。

## 快速开始（源码运行）

需要 Windows 10 2004+ / Windows 11，Python 3.10 – 3.13。

```powershell
cd D:\004za\code\translator
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt      # 国内可加 -i https://pypi.tuna.tsinghua.edu.cn/simple
.venv\Scripts\pythonw.exe main.py                              # 无控制台窗口启动；调试用 python main.py --verbose
```

或者直接双击 **`start.bat`**（第一次会自动创建虚拟环境并安装依赖）。若后台仍有旧版本实例，启动脚本会让它退出并启动新版。重复启动当前版本会打开已有主界面。
已经在 `dist\GameTranslator\` 打好包的话，直接双击里面的 `GameTranslator.exe` 即可，不需要 Python。

首次启动会打开**主界面**（以后随时**左键点一下托盘图标**打开）：

1. 到 [智谱开放平台](https://bigmodel.cn/console/apikeys) 注册并复制 API Key（免费模型不需要充值）。
2. 填到「接口」页，点「测试文字模型」「测试视觉模型」确认连通。
3. 点「保存设置」立即生效。主界面右上角 ✕ 只是收起到托盘。

配置默认保存在本地用户目录 `%APPDATA%\GameTranslator\config.json`（旧版本放在程序目录里的 `config.json` 会在启动时自动迁移），以后更新或替换程序文件夹无需重新填写 Base URL、API Key 和快捷键；日志在 `logs\translator.log`。

> 用 Anaconda/conda 的 Python 创建虚拟环境时，Qt 6.12+ 会和 conda 自带的旧 ICU 冲突，
> 报 `DLL load failed ... 找不到指定的程序`。本程序在 `app/__init__.py` 里启动即预加载系统 ICU 已规避；
> 如果你自己写脚本复用这些模块，请**先 `import app` 再 import PySide6**。

### 换成别的大模型

只要提供 `/chat/completions` 的 OpenAI 兼容接口都行，在「设置 → 接口」里改三项即可：

| 服务 | Base URL | 视觉模型示例 | 文字模型示例 |
|---|---|---|---|
| 智谱（默认） | `https://open.bigmodel.cn/api/paas/v4` | `glm-4.6v-flash`（免费）、`glm-4.6v` | `glm-4.5-flash`（免费）、`glm-4.5-air` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini`、`gpt-4o` | `gpt-4o-mini` |
| DeepSeek（仅文字） | `https://api.deepseek.com` | — | `deepseek-chat` |
| 阿里云百炼 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-vl-plus`、`qwen-vl-max` | `qwen-plus`、`qwen-flash` |
| SiliconFlow | `https://api.siliconflow.cn/v1` | `Qwen/Qwen2.5-VL-72B-Instruct` | `deepseek-ai/DeepSeek-V3` |

「附加参数」会原样合并进请求体，默认是 `{"thinking": {"type": "disabled"}}`（关闭 GLM-4.5+/4.6V 的思考模式，翻译更快）。
换到不支持该参数的服务时把它清空即可。

## 启动速度

在开发机上实测（缓存已热）：源码运行约 **0.3 秒**、打包后的目录版约 **0.6 秒**就能在托盘就绪。
如果感觉慢，几乎都是下面两种情况：

- **冷启动**：开机后第一次运行，Windows Defender 会逐个扫描 ~100 个 DLL 文件，机械硬盘上可能要十几秒；之后会快很多。
  想彻底避免等待：在主界面勾选 **「开机自动启动（最小化到托盘）」**，让它登录后就在托盘待命（写入当前用户的启动项，不需要管理员）。
  也可以把程序所在文件夹加入杀毒软件的信任区。
- **翻译本身慢**：这是大模型接口的响应时间（视觉模型一般 2–8 秒），和程序语言无关。想快一点：模型选带 `flash` 的、保持「附加参数」里 `{"thinking":{"type":"disabled"}}`、截图框选只包住聊天区域（图越小越快）。

> **用 C 重写会更快吗？** 程序本身已经做了延迟导入（`requests` 等只在第一次请求时加载），启动时间主要花在
> Python 解释器 + Qt 的几十 MB DLL 加载上，换成 C++/Qt 大约能从 0.6 秒降到 0.2 秒、冷启动少扫描一些文件；
> 但实际使用中最耗时的是等大模型返回（秒级），这部分和语言无关。所以更划算的做法是常驻托盘 + 开机自启，而不是重写。

## 打包成独立程序

```powershell
build.bat          # 安装 pyinstaller + pillow、生成图标、产出 dist\GameTranslator\（目录版）
```

产物是 `dist\GameTranslator\` 文件夹（含 `GameTranslator.exe` 和 `_internal\`），**整个文件夹一起拷走**即可，
用户设置保存在 `%APPDATA%\GameTranslator\config.json`（更新版本自动读取），日志生成在 `GameTranslator.exe` 旁边的 `logs\`。目录版不需要自解压，启动最快，也不受临时目录权限影响，**推荐用这种**。

如果一定要单个 exe，可以用单文件版 spec（产物 `dist_onefile\GameTranslator.exe`，约 46MB）：

```powershell
$env:PYTHONPATH = "$PWD\tools\pyi_bootstrap;$env:PYTHONPATH"       # 让 PyInstaller 的子进程也能导入 PySide6
.venv\Scripts\pyinstaller.exe --noconfirm --clean --distpath dist_onefile GameTranslator_onefile.spec
```

> 单文件版每次启动会先把自身解压到 `%TEMP%\_MEIxxxx`（慢 1–2 秒）。PyInstaller 的引导程序会拒绝在"低完整性"等受限进程里
> 创建这个目录，报 `Could not create temporary directory` —— 从某些宿主软件的内嵌文件面板里双击就可能触发，
> 请到**资源管理器**里双击，或直接改用目录版。

打包脚本做了三处针对 conda 环境的处理：通过 `tools\pyi_bootstrap\sitecustomize.py` 让 PyInstaller 的隔离子进程
也能导入 PySide6（否则 Qt 平台插件不会被收集）；在 spec 里剔除 conda 自带的 ICU（Qt 6.12+ 用的是系统 ICU）；
以及把构建期的 `sitecustomize` 排除在包外。排查打包问题时可以用 `GameTranslator_debug.spec`（目录版 + 控制台），
它的错误输出直接显示在命令行里。

## 使用提示与常见问题

- **托盘里找不到图标？** 先确认是在**文件资源管理器里双击**启动的。如果是在某个软件的内嵌文件面板 / 沙箱里启动的，
  程序会以"受限权限"运行，Windows 不会显示它的托盘图标（也无法向游戏输入文字）——这时主界面顶部会出现橙色提示。
  退出后到文件夹里重新双击即可。两个找回窗口的办法：**再双击一次 GameTranslator.exe**（已有实例会直接弹出主界面），或左键点托盘图标。
- **全屏游戏里按 Alt+T / Alt+E 会切出游戏？** 现在的机制：
  - **Alt+T 截图翻译**：先用 DXGI 桌面复制或 BitBlt 保存当前画面，再激活框选窗口。确认或取消后立即把焦点还给游戏。
    部分独占全屏游戏失去焦点时会最小化，遇到这种情况可改用无边框窗口。
  - **Alt+E 输入弹窗**：要用输入法打中文，默认会激活自己（游戏失去焦点）。**无边框窗口**模式下游戏不会最小化，输入完自动切回。
    如果游戏是**独占全屏 / 一失焦就最小化**：在主界面「翻译与输入」页勾选 **「输入弹窗不抢游戏焦点（实验性）」**，
    游戏始终是前台窗口，按键和输入法"借"给弹窗。代价：游戏若用 Raw Input 读键盘，打字时按键也会被游戏看到（例如走位）。
    独占全屏对任何不注入游戏的工具都是硬限制，能改成无边框窗口就改。
- **双击没反应 / 想确认环境是否正常？** 在命令行里运行一次自检，结果会打印出来并写进日志：
  ```powershell
  dist\GameTranslator\GameTranslator.exe --selftest      # 源码方式：.venv\Scripts\python.exe main.py --selftest
  ```
  它会检查平台插件、抓屏、防截屏、三个快捷键是否注册成功、弹窗 / 主界面能否创建、✕ 关闭后能否再次唤起、
  当前进程权限级别、托盘是否可用、API 是否配置，全部通过时输出 `"SELFTEST": "OK"`。
- **关掉主界面后怎么再打开？** 主界面的 ✕ 只是最小化到托盘：**左键点一下托盘图标**（任务栏右下角，可能在「∧」隐藏图标里）即可打开，右键菜单第一项「打开主界面（设置）」也行；**再双击一次程序**同样能唤出主界面。
- **命令行参数**：`--settings` 启动后直接打开主界面；`--minimized` 启动时隐藏主界面和托盘气泡，桌宠按设置显示（开机自启使用此模式）；`--selftest` 自检后退出；`--verbose` 输出调试日志。
- **`Could not create temporary directory`**：这是单文件版（onefile）PyInstaller 引导程序在创建自解压目录时被拒。
  从某些宿主软件的内嵌文件面板、或以受限身份启动时会这样；请到资源管理器里双击，或改用目录版（推荐，`build.bat` 默认产出）。
- **游戏要用无边框窗口 / 窗口化模式。** 独占全屏的游戏上叠不出悬浮窗，而且弹窗抢焦点时会把独占全屏的游戏最小化。
- **文字输不进文本框 / 游戏聊天框？**
  1. 先确认主界面顶部**没有橙色「受限权限（Low）」提示**：如果程序放在带 Low 完整性标签的沙箱文件夹里，即使在资源管理器双击也会被 Windows 强降为 Low 权限并拦截全部输入。把压缩包解压到桌面 / `D:\GameTranslator` 等普通目录再启动，或点主界面右下角「以管理员重启」即可解除。
  2. 如果游戏以管理员身份运行，请点主界面「以管理员重启」（或右键 `GameTranslator.exe` →「以管理员身份运行」），会自动接管后台普通权限实例。
  3. 默认输入方式为「剪贴板粘贴（推荐）」（通过 `Ctrl+V` 瞬间填入，且默认把译文保留在剪贴板作为兜底）；如果光标已在输入框内，不要勾选「先按 Enter 打开聊天框」。如果游戏禁用 `Ctrl+V`，可试「模拟键入」或「窗口消息（WM_CHAR）」。
  4. **关于 VALORANT（Riot Vanguard）等内核反作弊游戏**：Vanguard 会在内核层拦截一切软件模拟按键（`SendInput` / 驱动模拟容易触发封号风险，本工具绝不注入进程或装内核驱动）。在无边框模式下点「输入到游戏」会立刻切回游戏并把译文留在剪贴板，若自动粘贴被 Vanguard 拦截，只需手动按一次物理 `Ctrl+V` 即可零风险发出。
- **截图里把自己的悬浮窗拍进去了？** 本应用抓图时会避开译文悬浮窗。译文窗也可以显示在录屏或串流画面里。
- **快捷键没反应 / 提示被占用。** 有些软件（如 QQ 截图）会注册 `Alt+Q` 之类的组合；到主界面「快捷键」页换一个组合，例如 `Ctrl+Alt+T`。也可以不用快捷键：托盘右键菜单里有截图翻译 / 输入翻译。
  源码启动诊断可运行 `start.bat --selftest`。
- **反作弊。** 本工具只用系统公开 API（`RegisterHotKey`、`BitBlt`、`SendInput`），不注入、不读写游戏内存，但任何模拟输入类工具在带内核反作弊（Vanguard / EAC / BattlEye）的游戏里都存在被误判的可能，请自行评估风险。
- **多显示器。** 框选蒙层覆盖整个虚拟桌面；在缩放比例不同的多屏上框选第二块屏幕时如果位置有偏差，把该屏缩放设为 100% 可规避。
- **识别不准。** 把「截图放大倍数」调到 3×，或换更强的视觉模型（如 `glm-4.6v`、`gpt-4o`）。
- **一条聊天消息混用多种语言。** `Alt+T` 框选整条消息即可自动翻成简体中文，发言者昵称照常显示。

## 项目结构

```
main.py                 入口：日志、单实例、异常兜底弹窗、QApplication
app/
  __init__.py          启动即预加载系统 ICU（conda 环境下 Qt 6.12+ 的 DLL 冲突修复）
  runtime.py           上述修复的实现与说明
  app.py               TranslatorApp：把热键、截图、模型、窗口、托盘串起来
  config.py            配置默认值 / 读写 / 语言表
  hotkeys.py           RegisterHotKey + Qt 原生事件过滤器
  winutil.py           Win32：热键解析、前台窗口、SendInput 键入、剪贴板、窗口防截屏
  capture.py           屏幕抓取：DXGI 桌面复制优先（能抓全屏游戏），BitBlt 兜底；放大、PNG 编码
  llm.py               OpenAI 兼容客户端（错误转为可读提示，限流自动重试一次）
  translator.py        提示词（截图→中文，中文→目标语言）与结果清洗
  worker.py            QThread 后台任务
  autostart.py         开机自启（HKCU Run 项）
  selftest.py          --selftest 环境自检
  ui/
    main_window.py      主界面：状态 + 设置表单 + 操作按钮（✕ = 收起到托盘）
    settings_form.py    设置表单（接口 / 快捷键 / 翻译与输入），主界面与对话框共用
    settings_dialog.py  模态设置对话框（自检 / 脚本化流程用）
    region_selector.py  全屏框选蒙层
    result_window.py    译文悬浮窗（置顶、不抢焦点）
    input_popup.py      中文输入弹窗
    tray.py             托盘菜单
    style.py            深色主题与程序生成的图标
tools/
  make_icon.py         生成 app.ico
  pyi_filters.py       打包产物过滤（剔除用不到的 Qt 模块，116MB → 66MB）
  profile_startup.py   启动耗时剖析
  tray_probe.py        托盘排查：看 Explorer 有没有登记本程序的图标
  smoke_real.py        真实平台冒烟：悬浮窗、抓屏、防截屏
  peimports.py         PE 导入表检查（排查 DLL 问题时用）
  pyi_bootstrap/       PyInstaller 构建期引导（见上文）
tests/                  单元测试：test_core.py（26 个，不依赖 Qt）+ test_gui.py（26 个，离屏 GUI）
GameTranslator.spec     PyInstaller 配置（目录版，推荐）
GameTranslator_onefile.spec  PyInstaller 配置（单文件版，可选）
GameTranslator_debug.spec  PyInstaller 配置（目录版 + 控制台，排查问题用）
start.bat / build.bat   启动 / 打包
```

## 运行测试

```powershell
.venv\Scripts\python -m unittest discover -s tests -v      # 共 52 个（注册表写入、真实 Win32 窗口相关在受限环境/离屏下会跳过）
.venv\Scripts\python tools\smoke_real.py                   # 真实平台冒烟（会短暂显示一个悬浮窗，不抢焦点）
```
