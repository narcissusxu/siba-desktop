# 丝芭偶像热点播报 · Siba News Desk

面向 SNH48 GROUP 粉丝与内容创作者的一款 **Windows 桌面资讯工作台**：把热点聚合、成员图鉴、图集收藏、成员档案维护、AI 辅助写稿与新闻稿导出放进同一个本地优先的应用里。界面采用浆果玫红品牌色，支持明亮 / 黑夜 / 跟随系统主题。

> 版本：1.0.12　｜　界面与打包语言：简体中文　｜　仅支持 64 位 Windows 10 / 11

![首页概览 · v1.0.12 最终打包实拍：内置静态字库、极光毛玻璃与柔光粒子](_dev/exe_validation_v112/readme_home_light.png)

## 一、直接使用（免安装）

1. 双击 `dist\SibaNewsDesk.exe`。**不需要安装 Python、PySide6 或任何其它依赖**，也不需要联网才能打开。
2. 首次启动会自动把随包内置的离线快照（官网公开名册、精选资讯、本机头像）写入当前用户的数据目录。解压单文件到临时目录可能需要几秒，请耐心等待主窗口出现。
3. 首页顶部点击 **同步最新热点** 即可联网增量采集；其余功能均可离线浏览和操作。

> exe 是单文件 GUI 程序（无控制台黑框）。它不会修改系统 PATH、不写注册表启动项、不需要管理员权限。

### 已实现的功能

| 模块 | 你可以做什么 |
| --- | --- |
| 首页概览 | 查看资讯总量、关联成员、来源数、已过滤数；浏览今日热点、最新资讯、热议成员与快捷入口 |
| 热点聚合 | 关键词搜索（标题 / 摘要 / 来源 / 成员）；输入 2–40 字关键词时实时直连 B 站公开搜索补充最新相关视频，同时保留本地旧资讯，不删除、不覆盖历史记录；内置采集同时使用 B 站公开视频搜索、360 资讯公开搜索（替代已失效的必应 RSS 通道）与小红书公开笔记索引；按来源（360资讯 / 小红书 / B站 / 综合资讯）、时间、仅收藏筛选；热度 / 最新排序；收藏；分页底栏支持输入页码后按回车或点击「跳转」直达目标页，上一页 / 下一页会同步页码；打开原文、复制标题与链接；查看资讯详情与所属成员。卡片按行自适应内容高度、摘要限制行数，不随窗口剩余高度拉长留白 |
| 多选转写 | 「AI 多选」后可跨页跨筛选累积素材，最多 12 条；一键「交给 AI 生成」并自动带入已确认的报道对象 |
| 成员百科 | 771 条官网名册记录自动按「姓名＋生日＋加入日期」归并为 753 位成员，一人一档；同一成员在不同队伍的官方任职合并展示，经历按时间合并去重到同一档案页的「履历时间线」；按姓名 / 拼音 / 别名搜索，按团体 / 队伍 / 在团状态筛选；支持人工新增、编辑与纠错，并可把成员设为报道对象直接进入 AI 写稿；详情「近期相关资讯」标题旁的「前往热点聚合检索」可一键带入成员姓名并发起热点检索；成员姓名右侧仅依据官网名册登记的微博数字 UID 展示「微博主页」链接，点击用系统默认浏览器打开 `https://weibo.com/u/{UID}`，未登记时明确显示「微博主页 · 暂未找到」，绝不按姓名猜号或编造地址 |
| 丝芭图集 | 官方公式照与资讯配图瀑布式卡片；按标题 / 成员 / 来源搜索、按成员与来源筛选；分页底栏同样支持页码直达；大图预览（缩放、适配、拖动、左右切换）；单张下载、筛选结果批量下载；文件名模板可自定义 |
| AI 创作台 | 从热点多选带入或载入最新 5 条素材；确认 / 切换报道对象、逐条开关转写素材；调整温度、目标篇幅与本次写作提示词；OpenAI 兼容接口（预置 DeepSeek、智谱 GLM、自定义）；连接测试；生成结果 Markdown 预览；历史稿件查看；复制纯文本 / Markdown、导出 `.md` |
| 设置 | 外观与主题、界面字体（默认随包内置 Noto Sans SC 五字重，也可选本机字体）/ 字号 / 整体字重（纤细、标准、半粗、粗体）/ 动效、背景粒子开关；采集并发、限速、间隔与自动采集；内容过滤规则与屏蔽名单；AI 配置与提示词；下载目录、命名模板与缓存管理；关于应用与数据目录 |
| 任务体验 | v1.0.12 全局改用随包内置的 Noto Sans SC 静态五字重字库与 FreeType 灰阶光栅器：笔画圆润、边缘干净、无彩色子像素镶边，标题 / 正文 / 标签的大小和粗细层级真实可用，六个页面与明暗主题一致；旧版配置首次启动自动切换，之后仍可主动选择本机其他字体；无边框原生窗口：品牌、拖动手柄与最小化 / 最大化 / 关闭控件都在同一条渐变色标题栏里，标题栏与侧栏、内容区连续相接；普通窗口带大圆角与柔和投影，可拖动边缘 / 四角缩放，最大化时自动铺满工作区；内容底层可选漂浮柔光粒子（约 46 颗，较旧版略多但保持克制），可随时关闭并停止动画；后台线程采集与请求不卡界面；卡页切换时展示品牌光环与磨砂遮罩，连续切页只落最后一个目标；切换明暗主题时以目标配色全窗过渡、逐页分批重建样式并保留当前页；实时搜索与热点同步期间常驻动态进度胶囊，随阶段更新关键词、排队状态与抓取进度；完成 / 失败提示；窗口尺寸较小时自动调整网格列数；偏好即时落盘 |
| 自绘弹窗 | 资讯详情、AI 转写、历史稿件、成员档案、成员资料编辑、图片预览与过滤规则编辑均为独立无边框弹窗，沿用极光毛玻璃、圆角和投影；不再显示 Windows 原生标题栏或第二枚系统关闭按钮，只用弹窗自身的一枚关闭控件（资讯与成员档案保留各自的自研关闭按钮）；支持拖动标题带、边缘与四角缩放 |

### 界面预览

| 首页概览 · 浅色（v1.0.12 最终打包实拍） | 首页概览 · 深邃夜光（v1.0.12 最终打包实拍） |
| --- | --- |
| ![浅色首页最终实拍](_dev/exe_validation_v112/readme_home_light.png) | ![深色首页最终实拍](_dev/exe_validation_v112/packaged_dark_home.png) |
| **热点聚合 · 浅色 / 清晰灰阶文字** | **丝芭图集 · 深色 / 统一字体与背景粒子** |
| ![浅色热点聚合最终实拍](_dev/exe_validation_v112/packaged_light_hot.png) | ![深色图集最终实拍](_dev/exe_validation_v112/packaged_dark_gallery.png) |

更多真实渲染截图：v1.0.12 最终打包程序的浅 / 深色六页、字体设置与粗体实拍位于 `_dev/exe_validation_v112/packaged_*.png` 与 `readme_home_light.png`；2520×1360 宽屏全页矩阵、五字重与灰阶验收位于 `_dev/typography_v112_validation/20261222_133500/`；125% / 150% / 175% 显示缩放实拍位于 `_dev/fonts_v112/scaled/`。v1.0.11 最终打包程序的七个自绘弹窗、图片预览、成员资料编辑与历史稿件实拍位于 `_dev/exe_validation_v111/`；v1.0.9 玻璃与指针光效截图位于 `_dev/glass_shots/`；更早的功能截图位于 `_dev/shots/`、`_dev/jump_shots/`、`_dev/source_shots/` 等目录。

| 自绘资讯详情 · 最终打包实拍 | 自绘成员档案 · 单关闭控件 |
| --- | --- |
| ![资讯详情浅色](_dev/exe_validation_v111/readme_news_detail.png) | ![成员档案浅色](_dev/dialogs_v111/20261221_171448/shots/member_detail_light.png) |

## 二、AI 配置说明

- 打开 **设置 → AI 配置**，选择服务商（DeepSeek / 智谱 GLM / 自定义 OpenAI 兼容），确认 Base URL、模型名称并填写 **你自己的** API Key，点击「测试连接」；成功后配置会保存并设为当前使用。
- API Key 使用 Windows **DPAPI（CurrentUser 范围）** 加密后存入本机 SQLite，不写入日志；自定义服务商同样加密保存。界面与导出不会回显明文 Key。
- 生成请求为标准的 `POST {base_url}/chat/completions`，`stream: false`，不绑定任何厂商 SDK。可对接任何兼容该协议的服务或本地网关。
- 应用**不内置、不代购、不共享**任何 API Key；未配置时 AI 页面会引导前往配置，不会发出请求。
- 模型生成内容仅供辅助，可能出错或遗漏；预览区固定提示「请核对事实后发布」。请勿把传闻当作已确认事实发布。

## 三、数据来源与边界

- **官方成员资料**：启动快照来自 SNH48 GROUP 官网公开名册（`allmembers` 公开接口与官网公式照），随包版本为 2026-12-20 的名册快照，点击「同步官网名册」可在线刷新。官网会为同一位艺人在不同队伍或兼任队伍分别建立任职记录；应用只合并姓名、生日、加入日期三项同时一致的非人工记录，保留全部原始任职记录用于后续同步，把关联资讯、收藏、图集与历史时间线归到同一个主档案；生日或加入日期缺失、或同名的不同成员不会被误合并。人工修改会保留并支持纠错。
- **热点资讯**：联网同步时会直接检索 B 站公开视频搜索的最新发布结果（按发文时间排序，取回标题、UP 主、发布日期、封面等公开信息）；原 Bing News RSS 通道已由 360 资讯公开搜索替代，按丝芭传媒 / SNH48 / GNZ48 / BEJ48 / CKG48 / CGT48 等 9 个关键词取回带明确发布时间的新闻摘要与缩略图；小红书作为补充来源，通过 360 网页公开索引发现带发布日期的官方笔记链接（非全站搜索）。当用户在热点聚合输入 2–40 字关键词时，还会实时直连 B 站搜索该关键词并增量补充最新相关视频。所有结果经本地相关性、可配置规则过滤与 URL / 标题去重后入库，已有记录不会被覆盖或删除。应用只使用无需登录的公开页面，不绕过验证码、付费墙或平台访问限制；某个来源受限时会按实测状态显示，不会把受限当成成功或编造数据。
- **离线快照**：随包提供 54 条精选资讯与随包配图、合并后的 753 位成员档案及本地公式照作为首次启动的可浏览基础；内容会随时间变旧，请以「同步最新热点」与原文为准。
- **图片版权**：图像仅作个人学习交流与收藏预览，版权归原平台、原作者及权利人所有。下载、转载或商用前请取得授权；应用「关于」与导出均保留来源提示。

## 四、本机数据与隐私

默认数据目录：`%LOCALAPPDATA%\SibaNewsDesk\`

| 内容 | 位置 |
| --- | --- |
| SQLite 数据库（资讯、成员、关系、收藏、设置、规则、稿件历史、AI 加密配置） | `siba_news.db`（首次初始化时自动生成） |
| 在线浏览图片的本地缓存 | `cache\images\` |
| 运行日志（自动轮转，不含 API Key 明文） | `logs\app.log` |
| 下载原图 / 导出稿件 | 默认 `图片\丝芭热点播报\`，可在设置中更改 |

- 除你主动点击同步、打开原文、下载、测试或生成外，应用不会上传本地数据；唯一的对外 AI 请求只会发送到你配置的服务端点。
- 调试 / 隔离测试可用环境变量 `SIBA_NEWS_DATA_DIR` 指定独立数据目录；普通用户无需设置。
- 缓存清理 / 删除过滤记录等操作都是应用内用户主动行为，并只作用于应用自身数据，不会删除随包离线快照或你已下载到下载目录的原图。

## 五、从源码运行

必须使用指定的 **sd310** 环境（已安装全部运行时依赖）：

```powershell
D:\code\miniforge\pac\envs\sd310\python.exe main.py
```

也可以在项目根目录执行：

```powershell
cd D:\code\pythonPlace\pro17SibaNews
& 'D:\code\miniforge\pac\envs\sd310\python.exe' -X utf8 main.py
```

运行时依赖见 `requirements.txt`（仅 PySide6 6.9.2，其余均为 Python 标准库 + Qt 自带模块）。

## 六、重新打包单文件 exe

环境要求：Windows x64、Python 3.10（sd310），PyInstaller 6.16.0。当前环境已具备。

```powershell
cd D:\code\pythonPlace\pro17SibaNews
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

- 输出：`dist\SibaNewsDesk.exe`（v1.0.12 实测约 104 MB，单文件、内嵌 Python 解释器、PySide6 / Qt 插件、OpenSSL、SQLite、五套静态中文字库、全部矢量图标与离线资源）。
- 脚本强制校验 Python 路径为 `D:\code\miniforge\pac\envs\sd310\python.exe`，不会调用其它解释器。
- 每次构建使用 `_dev\build_runs\pyinstaller_<时间戳>` 全新工作目录，**不执行 `--clean`，不删除任何已有文件**；如果 `dist` 已有同名 exe，会先移动到 `dist\_archive\<时间戳>\` 保留，再生成新版本。
- 使用 `packaging\app.ico` 与 `packaging\version_info.txt` 写入程序图标和 1.0.12.0 版本资源。
- 构建依赖见 `requirements-build.txt`（PyInstaller + PySide6）。图标源文件 `packaging\app_icon.png` 仅用于生成 ico，不是运行时输入。

### 独立验证方法

`dist\SibaNewsDesk.exe` 不依赖 sd310 或源码目录。验证时可将其复制到任意独立目录，清空或改写 `PATH` 后以 `SIBA_NEWS_DATA_DIR` 指向全新目录启动，检查：

1. 进程无额外安装仍能创建主窗口、日志与 SQLite；离线快照中官网公开的 771 条名册记录自动归并为 753 位去重成员，与 54 条资讯一并写入。
2. 首页、热点、成员、图集、AI、设置六个页面与主题切换可正常渲染（离线头像与本地配图可加载）。
3. 设置规则、AI mock / 真实接口、下载、收藏等关键流程正常。

## 七、工程结构

```text
pro17SibaNews/
├── main.py                         # GUI 入口：日志、异常兜底、DPI、窗口尺寸
├── build.ps1                       # 单文件打包脚本（sd310 / PyInstaller）
├── requirements.txt                # 运行时依赖
├── requirements-build.txt          # 打包依赖
├── packaging/
│   ├── app.ico                     # Windows 图标
│   ├── app_icon.png                # 品牌图标源图
│   └── version_info.txt            # Windows 版本资源
├── siba_news/
│   ├── __init__.py                 # 应用名称与版本
│   ├── config.py                   # 路径、默认设置、平台 / AI 预设、默认规则
│   ├── db.py                       # SQLite 持久层、筛选、去重、统计、稿件历史
│   ├── security.py                 # Windows DPAPI 加解密
│   ├── formatting.py               # 时间、HTML 清理、URL 归一、文件名、脱敏
│   ├── filter_engine.py            # 关键词 / 正则 / 账号屏蔽规则
│   ├── member_utils.py             # 官网名册标准化、履历解析、头像地址
│   ├── collectors.py               # 官网名册、公开 RSS、成员识别、热度评分
│   ├── seed.py                     # 离线快照初始化
│   ├── ai_service.py               # OpenAI 兼容请求、错误分类、Markdown 生成
│   ├── tasks.py                    # 采集 / AI 测试与生成 / 图片下载的后台线程
│   ├── image_cache.py              # 异步图片缓存、圆形头像与圆角封面
│   ├── icons.py / theme.py         # 内嵌 SVG 图标库、双主题样式表、字重缩放
│   ├── typography.py               # 随包五字重注册、默认字体解析、旧配置一次性迁移
│   ├── window_chrome.py            # 自绘圆角窗体、融合标题栏、窗口按钮、粒子层
│   ├── glass.py                    # 极光环境、毛玻璃卡片材质与指针响应光效
│   ├── dialog_chrome.py            # 自绘无边框弹窗基类、阴影与原生拖动缩放
│   ├── widgets.py                  # 通用控件、资讯卡片、Toast 等
│   ├── dialogs.py                  # 资讯详情、成员撰写确认、历史稿件等
│   ├── pages_core.py               # 首页、热点聚合、成员百科
│   ├── pages_more.py               # 丝芭图集、大图预览、AI 创作台
│   ├── pages_settings.py           # 设置六大分区与规则编辑
│   └── main_window.py              # 侧栏、路由、跨页协作、主题与采集调度
├── assets/
│   ├── seed/                       # 成员 / 资讯快照 JSON
│   ├── avatars/                    # 343 张随包官网头像
│   └── fonts/                      # Noto Sans SC 静态 Regular/Medium/SemiBold/Bold/ExtraBold 与 OFL 许可
├── dist/SibaNewsDesk.exe           # 最终免安装成果
├── _dev/                           # 开发测试脚本、截图、日志、构建缓存（不参与打包）
└── README.md
```

## 八、测试与质量记录

- **核心功能自动化**：`_dev/test_core_features.py` 使用隔离临时数据目录与本地 OpenAI 兼容 mock 服务，覆盖数据库迁移与离线种子、搜索 / 排序 / 收藏 / 分页、成员编辑与纠错、过滤规则、RSS 解析与 URL 归一、DPAPI、AI 错误分类（401 / 格式错误）、设置页连接测试、AI 素材选择 / 生成 / 落库 / 预览 / 历史记录等，共 **46 项通过**。日志：`_dev/test_core_features.log`。
- **界面自动化冒烟**：`_dev/smoke_ui.py` 以真实 `MainWindow` 在 1440×900 等尺寸下渲染主页、热点、成员、图集、AI、设置；执行多选→AI 转写、主题切换、成员详情等路径并输出真实控件截图到 `_dev/shots/`。已修复窗口缩小时热点卡片横向溢出、重绘残影、AI 配置页字段异常等真实问题。
- **真实网络采集演练**：在隔离临时 profile 中用真实 `CollectWorker` 同步官网与公开检索，23 秒内完成；官网 771 条同步，筛选后新增约 30 条资讯及配图，收藏 / 规则 / 用户正式数据不受影响。结果取决于当时的公开索引。
- **打包后独立验证**：
  - 将最终 exe 复制到只含该文件的独立目录 `_dev\exe_validation\portable\`，移除 Python / conda 环境变量，仅保留 `PATH=C:\Windows\System32;C:\Windows`，并使用全新的隔离数据目录启动；**3.3 秒**内出现真实主窗口（标题「丝芭偶像热点播报」，1440×900）。实拍启动后的首页见 `_dev/exe_validation/standalone_home.png`。
  - 对运行中的真实 exe 进程检查已加载模块：`python310.dll`、`Qt6Core/Gui/Widgets/Svg.dll`、`qwindows.dll`、`qjpeg/qsvg.dll`、`sqlite3.dll`、`libssl-3-x64.dll`、`libcrypto-3-x64.dll` 等全部来自 PyInstaller 临时解压目录 `_MEI…`，**没有任何模块来自 sd310、miniforge 或源码目录**。
  - 关闭窗口后进程干净退出；隔离数据目录中自动生成 `siba_news.db`，完整性检查 `ok`，实际写入成员 **771**、离线资讯 **54**、离线图片 **347**（343 张头像 + 4 张资讯配图），初始化标记为 1。报告：`_dev/exe_validation/report_standalone_2.json`。
  - 开启自动采集后再启动独立 exe：**29.2 秒**完成真实 HTTPS 采集，SQLite 中资讯从 54 增至 **80**（新增 26 条），成员 771、图片 349、采集日志 1 条；来源状态显示官网 771、必应索引 75 条候选、B站索引 11 条候选，微博 / 抖音 / 头条按设计受限，无崩溃日志。截图 `_dev/exe_validation/standalone_live_after_sync.png`，报告 `_dev/exe_validation/report_standalone_live_2.json`。
- **成员 → 热点检索联动（v1.0.3）**：`_dev/test_member_hot_jump.py` 在真实主窗口验证按钮位于「近期相关资讯」标题同行、点击即切换到热点聚合并显示加载遮罩、搜索框自动填入成员规范姓名、重置会遮挡结果筛选、只发起一次实时检索、右下 HUD 显示成员关键词、完成后自动收起，且深色主题重建后仍可使用。截图与日志保存在 `_dev/jump_shots/`、`_dev/test_member_hot_jump.log`。
- **v1.0.3 打包后实测**：独立自包含副本启动后，在成员百科搜索并打开朱怡欣，点击「前往热点聚合检索」；程序自动切到热点聚合并显示加载动效，以「朱怡欣」实时检索到 11 条 B 站视频并刷新列表。随后以同样方式打开李佳恩，自动检索补充 15 条。验证报告 `_dev/exe_validation/report_standalone_v105.json`，截图位于 `_dev/exe_validation/v103_final_shots/`。
- **成员微博主页链接（v1.0.4）**：官方名册 753 位去重成员中 503 位有有效数字 UID，250 位为占位 `0`。`_dev/test_weibo_profile_links.py` 验证：有效 UID 只生成 `https://weibo.com/u/{UID}` 并由 `QDesktopServices.openUrl` 交给默认浏览器；缺失或非法值（空、0、名字、带路径 / 伪协议的字符串等）绝不生成链接并显示「微博主页 · 暂未找到」；合并档案可在标准化行无 UID 时继承同人记录中的有效 UID；打开浏览器失败时给出警告；旧成员弹窗、深色主题重建后仍保留正确行为。截图 `_dev/weibo_shots/`，日志 `_dev/test_weibo_profile_links.log`。
- **v1.0.4 打包后实测**：独立自包含副本启动后，在成员百科打开刁昕妤，姓名右侧显示带外链图标的「微博主页」；点击后系统默认浏览器 Chrome 的窗口标题变为「@BEJ48-刁昕妤 的个人主页」，确认为官网 UID `7871066928` 对应的真实账号主页。打开曹可甜时仅显示「微博主页 · 暂未找到」，没有可点击的微博链接。最终构建的独立验证报告为 `_dev/exe_validation/report_standalone_v108.json`，截图位于 `_dev/exe_validation/v104_final_shots/`。
- **v1.0.5 数据源修复与扩充**：Bing 旧 RSS 通道在本机实测会返回非 XML 的 `syntax error: line 1, column 0`，因此不再继续请求它；原状态槽位明确迁移为「360资讯 · 公开搜索（替代原必应通道）」。内置采集依次同步官网、B站公开视频搜索、360资讯公开搜索（9 个关键词，按发布时间排序）与小红书公开笔记索引（经 360 网页索引做 best-effort 发现，仅接受官方域名的 `/explore/` 或 `/discovery/item/` 笔记链接、明确发布日期并去除乱码/重复笔记）。旧数据库首次启动自动迁移，不删除成员、资讯或收藏；旧平台状态行只保留为历史记录。
- **v1.0.5 验证**：`_dev/test_new_sources.py` 的 46 项确定性检查全部通过（时间/HTML 解析、链接白名单、缩略图升级、乱码清理、同笔记不同 token 去重、来源权重、旧数据库迁移、真实 `CollectWorker` 假网入库、360 部分关键词限流、全源受限时状态为 `limited` 而非成功或报错）。真实网络演练 `_dev/collect_v105_live_r2.log`：18.8 秒完成，抓取 211 条、新增 161 条（B站 97、360资讯 63、小红书 1 条），并新增 116 张配图；隔离测试 profile 为 `_dev/sources_v105_r2_pn2r06rh`，界面截图位于 `_dev/source_shots/`。第三方公开页面结构或限流策略可能变化，状态区会按实测标记「正常 / 受限期 / 异常 / 暂无更新」，不会编造内容或绕过验证码/登录。
- **v1.0.5 打包后真实联网验证**：在自包含副本 `_dev/exe_validation/portable_v109/SibaNewsDesk.exe` 中点击「同步最新热点」，隔离 profile 从 54 条离线资讯开始，实际联网后 SQLite 共 212 条（旧综合资讯 45、B站 106、360资讯 60、小红书 1），本次日志记录抓取 211、新增 158、重复 40、过滤 0；数据源状态四项全部实测正常：360资讯 90 条、B站 120 条、小红书公开索引 1 条、官网名册 771 位；完整性检查 `ok`。独立冷启动报告 `_dev/exe_validation/report_standalone_v109.json`，打包后的真实状态区截图 `_dev/exe_validation/v105_final_shots/01_packaged_live_source_status.png`。这些数字是当次公开索引的结果，不代表固定数量或各来源的完整性。
- **v1.0.6 页码直达与主题切换修复**：热点聚合与图集的底栏新增「跳至 [页码] 页 → 跳转」，支持输入页码后按 Enter 或点击按钮；单页结果自动禁用，切筛选、重建主题后状态保持同步。`_dev/test_v106_pagination_theme.py` 用 754 条离线夹具验证 63 页中的指定跳转、边界钳制、键盘回车、上一页 / 下一页同步、空结果禁用与重建后可用，并验证图集直达第 17 / 28 页。截图位于 `_dev/v106_shots/`，日志 `_dev/test_v106_pagination_theme.log`。同步修复了主题重建时短暂出现的空白小窗：AI 创作台的空状态控件在父级布局尚未接管时被短暂显示成 288×235 的独立顶层窗口；现在它在创建时即归属于隐藏的预览卡片，仅保留原有加载遮罩与平滑过渡。Qt 顶层窗口事件追踪、回归断言与独立桌面录屏前后对比见 `_dev/theme_widget_events_last_run.log`、`_dev/theme_external_afterfix_1/`。
- **v1.0.6 打包后实测**：隔离冷启动验证报告为 `_dev/exe_validation/report_standalone_v110.json`（2.61 秒出现主窗口，嵌入解释器与依赖全部来自 `_MEI` 临时目录，无 sd310 / 源码模块，干净退出，SQLite 完整性 `ok`）。在最终自包含副本中实际切换深色主题，并以独立桌面录屏复核：主题过渡连续帧 151–174 中不再出现白色小窗或亮色矩形；同尺度下修复前实拍最长近白连续块为 36 个采样列，修复后的遮罩帧最大仅 2 列（仅加载文字/高光）。对照材料：`_dev/packaged_theme_capture_1/sheet_zoom_158_179.png`（修复前）、`_dev/packaged_theme_afterfix_v106/sheet_packaged_v106.png`（修复后）、`_dev/v106_shots/05-07_packaged_*.jpg`。在打包程序中进入热点聚合（54 条 / 5 页）：输入 4 并点击跳转后页码变为「第 4 / 5 页」且卡片内容更新；双击页码框后键入 5 并按 Enter，直接到达「第 5 / 5 页」，下一页按钮自动禁用。截图位于 `_dev/exe_validation/v106_final_shots/`。
- **v1.0.7 Windows 文本清晰度优化（历史方案；v1.0.12 起由下文内置静态五字重 + FreeType 灰阶方案取代）**：应用入口在创建 Qt 窗口前请求原生 GDI ClearType 光栅器（`QT_QPA_PLATFORM=windows:nodirectwrite`，仍尊重用户显式设置的 Qt 平台），让小字号中文笔画吸附像素网格，避免 DirectWrite 分数步进造成的发虚、锯齿感。同时提升浅/深色主题的辅助文字对比度：白天 `muted` #8E7B86 → #6F5B66（白底对比 3.94 → 6.24）、`faint` #B6A5AE → #93808C（2.34 → 3.68），正文/次级文字也适当加深；深色 `muted`/`faint` 提升至 7.02 / 4.38。`_dev/test_font_rendering_v107.py` 验证了入口策略、显式平台尊重和对比度，并在等线（DengXian，用户截图所用字体）大号白天 2529×1357、微软雅黑 UI 标准深色 125%、Noto Sans SC 特大白天 175% 下实渲通过，日志 `_dev/test_font_rendering_v107.log`。用户截图同尺寸对照见 `_dev/font_diag/crops/before_after_wide_text_2x.png`，字体引擎实验保存在 `_dev/font_diag/`（仅诊断资料，不属于运行时依赖）。
- **v1.0.7 最终打包验证**：`dist/SibaNewsDesk.exe` 73.58 MB，SHA-256 `500399fa3693c17e8f83668113c68886d512ef5797c6f319022e272a426faebd`，Windows 文件/产品版本资源 `1.0.7.0`。复制到 `_dev/exe_validation_v107/portable_v112/`，在清除 PYTHON/CONDA/VIRTUAL_ENV/PIP/QT 等变量、仅保留系统 PATH 的隔离环境中冷启动 2.54 秒出现主窗口；冻结进程日志确认 `frozen=True`、`rasterizer_platform=windows:nodirectwrite`、`Qt=6.9.2`，无异常堆栈。打包界面实际切换深色并确认按钮、遮罩与成功提示正常；SQLite `integrity_check=ok`，753 位去重成员、54 条初始资讯；测试后正常关闭，无残留进程。完整报告 `_dev/exe_validation_v107/report_standalone_v112.json`，运行日志 `_dev/exe_validation_v107/standalone_v112_app_final.log`。
- **v1.0.8 融合窗口、大圆角、背景粒子与自定义字重**：新增 `window_chrome.py`，普通窗口采用无边框透明顶层、14 px 投影边距与 24 px 圆角，品牌区和自绘最小化 / 最大化（还原）/ 关闭按钮与侧栏、内容共用连续渐变标题栏；边缘与四角提供原生命中区（支持真实鼠标缩放、标题栏拖动与双击最大化，最大化时去掉圆角/投影并占满工作区）。内容底层为自绘粒子层，默认开启，可在「设置 → 外观与主题 → 背景粒子」关闭并停止计时动画；不拦截鼠标。新增四档整体字重：纤细 / 标准 / 半粗 / 粗体，默认标准与旧版样式表逐字节一致；调整后全应用普通正文、标题、按钮同步变化且立即落盘，重启保留。`_dev/test_chrome_v108.py` 的 **37 项**确定性检查全部通过（含字重缩放与边界、原始标准 CSS、透明窗口、标题栏按钮、粒子运动/关闭、完整命中区矩阵、主题重建、最大化/还原、重启恢复）；截图 `_dev/chrome_v108_shots/`，日志 `_dev/test_chrome_v108.log`。
- **v1.0.8 原生交互与最终打包验证**：在真实桌面合成下复核了透明投影边距、24 px 大圆角、渐变标题栏与粒子层；用系统指针实际验证了标题栏拖动（窗口位移 45×30 px）、右下角拖动缩放（1468×928 → 1403×954）以及最大化、还原、最小化、关闭。最终 `dist/SibaNewsDesk.exe` 为 **77,171,675 字节（73.6 MB）**，SHA-256 `593d9bdc86ef18861eb2342ec592fb5dc1b0e82fec3e3404b33632824f1bc075`，文件 / 产品版本资源 `1.0.8.0`。复制到 `_dev/exe_validation_v108/portable_v113/`，清除 PYTHON / CONDA / VIRTUAL_ENV / PIP / QT 等变量并仅保留系统 PATH 后冷启动 **2.57 秒**出现主窗口；冻结日志确认 `frozen=True`、`rasterizer_platform=windows:nodirectwrite`，SQLite `integrity_check=ok`（753 位去重成员、54 条离线资讯），无异常堆栈。对冻结窗口逐点验证了透明投影区 / 标题栏 / 正文 / 四边 / 四角的原生命中值，随后在打包程序中真实点击最大化 / 还原 / 最小化；通过界面实际切换深色、选择「粗体」并关闭「背景粒子」，读取隔离数据库确认 `theme=dark`、`font_weight=bold`、`particles=0`，关闭并从同一隔离目录重启后外观、粗体与粒子关闭状态均保留。隔离冷启动截图 `_dev/exe_validation_v108/standalone_v113_native_desktop_crop.png`，报告 `_dev/exe_validation_v108/report_partial_v113.json`，打包后状态截图位于 `_dev/exe_validation_v108/`。
- **v1.0.9 极光毛玻璃、指针响应光效与标题对齐**：新增 `glass.py`，由 `GlassAtmosphere` 在应用级事件过滤器中统一接管卡片、统计卡、侧栏浮层、横幅、提示条、对话框等 QFrame 的绘制：底层薄荷 / 粉 / 淡紫 / 暖杏极光环境经下采样与缓存后映射到玻璃卡片，再叠加薄色纱、柔光、细微颗粒与渐变亮边；深色对应紫红 / 莓粉 / 靛蓝极光与暗色半透材质。主界面六页、侧栏状态卡与资讯 / 稿件弹窗同步适配；原生大圆角、阴影、标题栏按钮与自定义字重保留。标题栏品牌名改为独立居中列，实测图标中心与“丝芭热点播报”文字中心均位于 y=26.0 px，副标题保持原有字距。
- **v1.0.9 自绘指针光效**：`PointerGlowOverlay` 以约 30 fps 跟随系统指针，鼠标经过玻璃卡片时在指针处产生由透明渐隐的玫红 / 珍珠白柔光与提亮轮廓，离开后淡出；经过主要 / 次要 / 分类按钮或分段按钮时显示贴合圆角的指针柔光、亮边与按钮外光晕；填充按钮内部高光限制强度，保持文字可读；输入框、文本标签不拦截、不遮挡操作。关闭“背景粒子”不会关闭指针光效；减少动效模式与主题过渡可正常抑制 / 恢复指针层，主题重建后不会残留已销毁控件。
- **v1.0.9 验证**：`_dev/test_glass_v109.py` 通过，核验 1.0.9 版本、品牌标题与图标中心对齐、浅 / 深色极光与毛玻璃缓存、六页玻璃控件覆盖、热点新闻卡 / 主按钮 / 次按钮 / 设置卡的指针目标命中与离开清除、主题重建后的新卡片仍可命中且无 `QWidget::mapTo` 警告、模态资讯弹窗可正常打开。截图与真实指针测试在 `_dev/glass_shots/`、`_dev/glass_v109_test_shots/`，日志 `_dev/test_glass_v109.log`。
- **v1.0.9 最终打包验证**：`dist/SibaNewsDesk.exe` 为 **77,182,268 字节（73.61 MB）**，SHA-256 `24ab30fc2f319c8916430641daba39aed4037f04ed501d00feaab8e784df7fe9`，文件 / 产品版本资源 `1.0.9.0`。仅复制该 exe 到 `_dev/exe_validation_v109/portable_v114/`，清除 Python / Conda / Qt 环境变量且仅保留系统 PATH 后冷启动约 **2.8 秒**出现主窗口；冻结日志确认 `frozen=True`、`rasterizer_platform=windows:nodirectwrite`、`Qt=6.9.2`，SQLite 完整性 `ok`，753 位去重成员、54 条离线资讯，正常关闭。在隔离打包程序中移动真实系统指针：移开后第一张热点卡与同步按钮无光效；移到卡片上出现粉色轮廓与局部柔光，移到同步按钮上出现亮边与外部玫红光晕。相同坐标的图块差异确认控件区域响应而远处像素不变。打包后的浅 / 深色极光毛玻璃、玻璃卡片指针悬停与完整报告保存在 `_dev/exe_validation_v109/`。
- **v1.0.10 修复滚动区域的指针光效溢出**：成员百科履历时间线嵌在详情滚动区内，其完整绘制框可能延伸到滚动视口之外。指针光效层现在沿目标控件到主窗口的祖先生成可见区域裁剪，并与视口矩形及圆角路径相交；无论时间线、按钮或其他可滚动内容位于哪一段，柔光、描边与外溢光晕都不会画到视口、标题栏、侧栏或窗口之外。`_dev/test_timeline_glass_clip_v110.py` 在真实滚动到中段后悬停并再次滚动，确认光效只出现在可见的表格区域，实际滚动时裁剪实时同步，离开后光效清除且无 Qt 警告；`_dev/test_glass_v109.py` 的全量玻璃 / 指针回归同时通过。修复后的源码实拍 `_dev/timeline_clip_v110/02_dark_timeline_scrolled_hover_fixed.png`。
- **v1.0.10 最终打包验证**：`dist/SibaNewsDesk.exe` 为 **77,183,522 字节（73.61 MB）**，SHA-256 `198fdf1c7cc5336b4a4038303b2995414b593467c7feb689f06a955024a61a04`，文件 / 产品版本资源 `1.0.10.0`。仅复制该 exe 到独立目录 `_dev/exe_validation_v110_run4/portable_v117/`，清除 Python / Conda / 虚拟环境 / Qt 环境变量并仅保留系统 PATH，使用干净 profile 冷启动 **2.71 秒**出现主窗口；冻结日志确认 `frozen=True`、`rasterizer_platform=windows:nodirectwrite`，SQLite 完整性 `ok`、753 位去重成员、54 条离线资讯、正常关闭。随后在打包程序中用真实系统鼠标点击切换深色并进入成员百科，在右侧详情使用系统滚轮向下滚动后悬停：与移开指针的基线相比，254,400 个变化像素全部位于详情视口内（边界 `(669,162)–(1392,723)`），视口外变化像素为 **0**。证据截图 `standalone_v115_members_dark.png`（滚动前）、`standalone_v115_timeline_scrolled_away.png`（滚动后无悬停）、`standalone_v115_timeline_scrolled_hover.png`（滚动后悬停）与报告 `report_standalone_v117.json` 均位于 `_dev/exe_validation_v110_run4/`。复验日志 `_dev/test_timeline_glass_clip_v110.log`、`_dev/test_glass_v109.log`、`_dev/validate_exe_v110_run4.log`。
- **v1.0.11 自绘弹窗与图集直达修复**：新增 `dialog_chrome.py`，资讯详情、AI 生成、历史稿件、成员详情、成员资料编辑、图片预览、过滤规则编辑七个内置弹窗统一改用透明无边框窗体。Windows 原生 `WS_CAPTION / WS_SYSMENU / WS_MINMAXBOX` 标题栏被移除，由弹窗内一枚自研关闭控件统一负责关闭；弹窗同时沿用极光毛玻璃背景、圆角、投影以及原生命中区（拖动、边缘 / 四角缩放、关闭按钮正常）。`GalleryPage.open_member()` 现在先校验成员、重置搜索与来源筛选及分页，再显示该成员图集；成员详情“查看全部”及跨页调用均走该入口。`_dev/test_dialogs_v111.py` 对七个弹窗逐一验证窗口样式、无原生标题栏、唯一关闭控件可点击关闭与缩放命中区；并从成员页选中杨冰怡后真实点击“查看全部”，确认切到图集、只显示该成员的 1 张图片、第一页且搜索 / 来源 / 分页已重置，日志无 `AttributeError`。浅 / 深色截图、报告位于 `_dev/dialogs_v111/20261221_171448/`。
- **v1.0.11 最终打包验证**：`dist/SibaNewsDesk.exe` 为 **77,185,874 字节（73.61 MB）**，SHA-256 `2b5cfd1c8aa572e0d7a39fadfcf07f98261ca9276c8af0a0e2d8b3765a098327`，文件 / 产品版本资源 `1.0.11.0`。仅复制该 exe 到 `_dev/exe_validation_v111/portable_v120/`，清除 Python / Conda / 虚拟环境 / Qt 环境变量并仅保留系统 PATH，使用干净隔离 profile 冷启动 **2.69 秒**出现主窗口；冻结日志确认 `frozen=True`、`rasterizer_platform=windows:nodirectwrite`、`Qt=6.9.2`，SQLite 完整性 `ok`、753 位去重成员、54 条离线资讯，正常退出且无异常堆栈。在打包程序中真实操作：① 成员百科选中杨冰怡，点击“查看全部”后直接切到图集，标题为“共 1 张图片 · 杨冰怡”、仅 1 页，未出现异常弹窗，日志无 `GalleryPage` 属性错误；② 打开图片预览、资讯详情、成员资料编辑、历史稿件，实拍均只有自绘圆角窗体和一枚自研关闭控件，实际点击均只关闭该子弹窗；③ 切换深色主题正常。以只读 Win32 查询确认主窗与成员编辑窗均无 `WS_CAPTION / WS_SYSMENU / WS_MAXIMIZEBOX`。报告 `_dev/exe_validation_v111/report_final.json`、实拍与原生样式记录同目录。
- **v1.0.12 全局字体显示重做（取代旧 GDI 默认）**：新增 `siba_news/typography.py` 与 `assets/fonts/`，随应用内置由 Noto Sans SC 可变字体实例化出的 **Regular 400 / Medium 500 / SemiBold 600 / Bold 700 / ExtraBold 800** 五套静态字库（约 50.4 MB，附 SIL OFL 1.1 许可及来源说明），不再依赖目标电脑是否安装该字体，也不再把粗细交给系统模拟。Windows 下入口默认选择 Qt 的 FreeType 光栅器（`QT_QPA_PLATFORM=windows:fontengine=freetype`，仍尊重外部显式设置），以小字号灰阶抗锯齿替代旧 GDI ClearType 的彩色子像素描边；全局应用字体、样式表字体栈、设置字体下拉与保存解析全部统一到该字族。旧配置通过 `typography_revision` 仅迁移一次：历史上自动保存的 Segoe UI / 雅黑 / 等线等被动切换为内置 Noto Sans SC；迁移后用户在设置里主动选择的本机字体在重启后仍保留。`_dev/test_typography_v112.py` 全部通过：冻结字体目录含五字重、Qt 识别为五个独立字重、灰度抗锯齿的 RGB 覆盖率偏差仅 0.0091、五字重墨量从 2957.3 逐级增至 4827.7（真正变粗而非重复字体）、2520×1360 宽屏明暗六页实拍成功且 1386 个可见文字控件全部解析为 Noto Sans SC。宽屏逐页实拍、灰阶与字重证据位于 `_dev/typography_v112_validation/20261222_133500/`，日志 `_dev/test_typography_v112.log`。
- **v1.0.12 多缩放验证与粒子微调**：除 100% 外，在 Qt 显示缩放 **125% / 150% / 175%** 下分别实渲首页、热点、图集、成员、设置、AI 的明暗代表页面（1790×960、2148×1152、2506×1344 等原生输出），中文边缘连续、无重叠或异常截断，截图位于 `_dev/fonts_v112/scaled/`；字体引擎对照与裁切细节见 `_dev/fonts_v112/lab1`–`lab3`。`canvas.ParticleField` 的柔光粒子数量由 **38 增至 46（+8，约增加 21%）**，仅小幅加密，保留原来的缓慢漂移、柔光配色、可关闭与停动画行为；源码实拍 `_dev/typography_v112_validation/20261222_133500/wide/*.png` 同时验证六页 1386 个文本控件仅使用内置字族、深浅色各页粒子正常运动。
- **v1.0.12 最终打包验证**：`dist/SibaNewsDesk.exe` 为 **108,959,726 字节（103.91 MB）**，SHA-256 `16618cb971a40258a4c6691d828de8efdafed9eceaf6b54497b0ced9d0539b23`，文件与产品版本资源 `1.0.12.0`。仅复制该 exe 到 `_dev/exe_validation_v112/portable_v121/`，清除 Python / Conda / 虚拟环境 / Qt 环境变量并仅保留系统 PATH，在全新隔离 profile 冷启动 **2.89 秒**出现主窗口；冻结日志实测 `frozen=True`、`rasterizer_platform=windows:fontengine=freetype`，五套字体从单文件解压到独立 `_MEI211043/assets/fonts/` 后被 Qt 全部加载（`missing=[]`、五种字重齐全），SQLite 完整性 `ok`、753 位成员、54 条离线资讯、无异常堆栈。在打包程序中逐页实拍浅 / 深色首页、热点聚合、成员百科、丝芭图集、AI 创作台、设置，并实际切换至深色及「粗体」，确认内置灰阶字体随主题与字重即时更新、重启保留；另外用旧配置副本验证历史 DengXian 自动迁移到 Noto Sans SC（`revision 0 → 2`），随后主动选择 DengXian 再重启仍被保留。最终报告 `_dev/exe_validation_v112/report_final.json`，启动审计 `report_initial.json`，打包实拍 `readme_home_light.png`、`packaged_light_*.png`、`packaged_dark_*.png` 同目录。

> 说明：AI 生成链路在自动化测试中使用本地兼容 mock 验证协议、解析、落库与界面；没有可用的真实厂商 API Key 时不会产生付费调用。填入自己的 Key 并在「AI 配置」测试成功即可实际生成。

## 九、常见问题

- **首次打开较慢？** 单文件 exe 每次启动需解压内置资源到临时目录，通常数秒；杀毒软件首次扫描可能再稍慢。请等待主窗口出现，勿反复双击。
- **同步后没有微博 / 抖音内容，或某个来源显示受限？** 应用只使用 B站、360资讯及小红书公开索引等无需登录的公开页面，不绕过平台访问限制、不模拟登录、不破解验证码；第三方页面结构或限流策略可能调整。可在设置 → 数据采集的数据源状态中查看每次实测结果与说明，随后重试；小红书索引是补充来源，数量通常少于 B站与 360资讯。
- **AI 按钮为何是灰色？** 需先保存有效的 AI 配置（API Key、Base URL、模型），并至少保留一条素材。
- **数据会丢失吗？** 资料、收藏、设置与稿件历史均存储在本机 SQLite；覆盖 / 重装 exe 不会清空 `%LOCALAPPDATA%\SibaNewsDesk\`。请勿手动删除该目录，除非确认不再需要本机数据。
- **界面字太小 / 想换深色？** 侧栏底部可一键切换明暗；设置 → 外观与主题可切换跟随系统、字号四档、整体字重与字体。默认使用随包内置的 Noto Sans SC 五字重灰阶渲染，无需另装字体；旧版保存的旧字体偏好升级后首次启动会自动切到新的清晰默认值。

## 十、使用声明

本项目为粉丝向学习交流工具，与丝芭传媒、SNH48 GROUP 及各内容平台无隶属或合作关系。名称、成员资料、图片与资讯版权归各自权利人所有。采集、AI 生成与图片下载仅用于个人学习研究，请遵守目标网站条款与法律法规，不用于造谣、侵权、商业化盗用或自动化滥用。
