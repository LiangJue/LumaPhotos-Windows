# 参与流光相册

[产品介绍](README.md) · [开发路线](docs/开发路线.md) · [产品规则](docs/产品规则.md) · [选片与回忆设计](docs/人物分类与回忆.md) · [English](#english)

影响磁盘操作、文件配对、格式或依赖授权的修改，先说明使用场景、数据风险和回退办法。

## 文档索引

| 需要查阅的内容 | 入口 |
| --- | --- |
| 日常操作与功能覆盖 | [图文使用说明](guide/使用说明.html) · [60 项功能地图](guide/功能地图.html) |
| 媒体、位置与原件安全 | [隐私说明](PRIVACY.md) · [安全反馈](SECURITY.md) · [素材与组件](guide/素材与组件.txt) |
| 验证记录 | [实况与大图库](docs/验证/实况与大图库.md) · [图库与整理](docs/验证/图库与整理.md) · [地图与旅程](docs/验证/地图与旅程.md) |
| 版本与许可 | [更新记录](CHANGELOG.md) · [项目许可](LICENSE) · [第三方声明](THIRD_PARTY.md) |

## 开发环境

开发环境为 Windows 11 x64、CPython 3.12 x64、Node.js 24、Microsoft Edge WebView2 运行时。界面使用 React、TypeScript 和 CSS。媒体端为 Python、Pillow、libheif 与 FFmpeg，索引为 SQLite。本机接口使用临时端口和单次启动随机路径，检查主机与来源。以下命令只供开发者使用。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --no-deps -r requirements-build.txt
.\.venv\Scripts\python.exe -m pip install --require-hashes --no-deps --no-build-isolation -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
npm.cmd ci --ignore-scripts
npm.cmd run build
.\.venv\Scripts\python.exe -m scripts.make_docs
.\.venv\Scripts\python.exe main.py
```

开发时可加 `--demo` 打开样张，或在命令尾部传入单个媒体文件路径或一个以上的文件夹路径。命令行也可以同时传入一组同目录同名的 HEIC/JPEG 和 MOV。源代码归档包含已准备的演示文件和图标，无需访问任何外部素材网站。`scripts/demo.py` 仅记录样张生成方式，重新生成需在 work 中手动准备授权的原始素材。`scripts/icon.mjs` 用于重新生成程序图标。

### 重建离线数据（可选）

源码包带有预生成的 `app/atlas/earth.luma`，正常构建无需下载地理数据。地图使用 [Natural Earth](https://www.naturalearthdata.com/about/terms-of-use/) 和 [GeoNames](https://www.geonames.org/export/)（[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)），已筛选地名、匹配部分中文译名并生成分级的离线矢量数据。用 Leaflet 在本机绘制。若要重新制图，按 [输入清单](docs/atlas.json) 将公开数据放在 `work/map-data` 下的对应相对路径，按 `scripts/build_atlas.py` 文件头配置可选工具。GeoNames 的上游数据会更新。

城市和交通参考数据保存于 `app/atlas/localities.gz`，街镇参考点保存于 `app/atlas/route-names.luma`。二者已包含在源码包中。只有重新生成时才需按[数据清单](docs/localities.json)放置原始文件，另备好[底图清单](docs/atlas.json)中的 `regions/CA.zip`，按脚本文件头安装可选工具后运行 `python -m scripts.build_localities`。加上 `--routes-only` 可只生成街镇参考点。

## 测试与构建

在项目根目录的 PowerShell 执行。桌面测试在 `work` 下使用独立资料库和样张，另有两组不随源码分发的[公开实况样本](docs/验证/实况与大图库.md)。缺少它们时会跳过对应测试，`scripts/interaction.py` 也需要这两组样本。

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe -m scripts.ui_test
.\.venv\Scripts\python.exe -m scripts.check_guide
.\.venv\Scripts\python.exe -m scripts.loadtest 20000
.\.venv\Scripts\python.exe -m scripts.release --check
```

### 桌面回归

可用 `.\.venv\Scripts\python.exe -m scripts.regression --stress` 一次运行双窗口回归、压力测试、实况鼠标交互和指南检查。完整运行需要上面的两组外部测试样本。单独验证某项可以使用 `--only OPENING SCROLL`。结果写在 `work/regression`，不要将测试输出和截图直接上传。

Windows 临时目录过深时，请为测试指定一个短且全新的临时路径。不要把已有文件夹或图库指定为 pytest 的临时目录。

每次只启用一项主场景。可叠加 `$env:QA_NARROW='1'` 验证窄窗。例子用完会清除本次设置的变量。

```powershell
$env:QA_OPENING = '1'
try {
    .\.venv\Scripts\python.exe -m scripts.ui_test
} finally {
    Remove-Item Env:QA_OPENING
}
```

| 环境变量 | 测试内容 |
| --- | --- |
| 均不设置 | 看图、实况播放、选帧、调色、裁剪、信息、筛选和导出面板 |
| `$env:QA_OPENING='1'` | 单件打开、配对、拖放、同层核对与编辑状态 |
| `$env:QA_SCROLL='1'` | 快速滚动、停下后的加载与反向回看 |
| `$env:QA_DATES='1'` | 验证 36 个月份、4 个年份和 5 种窗口尺寸的卡片行距、遮挡与点击区域 |
| `$env:QA_INDEX='1'` | 模拟慢盘、暂停与取消、恢复读取、预览播放、分批和全量查找 |
| `$env:QA_PLACES='1'` | 位置读取、旅程编辑、常住地、跨日界线和地图交互 |
| `$env:QA_DESTINATIONS='1'` | 行政归属、远近地区、途中筛选与纠错、存相簿、原件校验 |
| `$env:QA_ROUTES='1'` | 同城往返、站号定位、跨年、选择单站、折返和长行程分页 |
| `$env:QA_PLACE_VOLUME='50802'` | 合成小图的位置索引、暂停继续、旅程首屏和热启动 |
| `$env:QA_ALBUMS='1'` | 四个来源、多相簿、视频与实况、重排、局部查找、跨来源回收、断盘恢复 |
| `$env:QA_ORGANIZE='1'` | 两个截屏入口、筛选、选择、核对、恢复、跳过、相似与重复优先级、手动比较 |
| `$env:QA_SCOPES='1'` | 自定布局、相机连拍、分类更正、目录月份、搜索范围、保护、实况附件、空图库恢复 |
| `$env:QA_LARGE='51928'` | 生成临时小图，检查首尾滚动、位置恢复、虚拟网格、按需分析和暂停。可加 `$env:QA_MULTI='1'` 将其分布到四个来源 |

如需单独测试大组查找，可设置 `QA_LARGE=22773`、`QA_MULTI=1`、`QA_FULL_MATCH=1`。该检查只在自己生成的临时目录内运行，完成 21,021 张模拟候选的分析，并检查特大分组末尾的缩略带。

### 构建与分发

运行 `.\build.ps1` 生成前端、离线说明、测试结果、源码归档和便携包。同一版本已有交付时，打包脚本拒绝覆盖。仅更新文档时无需重新发布。

#### 单文件免安装版

在编译前端、生成说明并核对锁定依赖后，用 Windows x64 和 CPython 3.12 执行以下命令。它会单独构建 EXE，保留已发布的 MSI 和 ZIP。

```powershell
.\.venv\Scripts\python.exe -m scripts.portable
```

[打包脚本](scripts/portable.py)复用 [PyInstaller 配置](LumaPhotos.spec)，审核来源清单、内嵌资源、许可文本和 FFmpeg，输出 `release/LumaPhotos-<版本>-Portable-x64.exe`。单文件程序启动时在临时目录展开组件，不注册安装项，不需要提升权限。正常退出会清理程序临时目录。与安装版共用当前用户的本机资料库，切换版本前先退出应用。

测试时把 EXE 单独放进包含中文和空格的目录，从不同工作目录运行。保留下载来源标记，在未安装流光的环境测试启动、帮助、实况播放、编辑和导出。运行 `--self-test` 时使用内置样张和独立资料目录，核对本次结果的 `ok` 字段。另测只读来源、缺失运行时和 Windows 阻止组件加载的情况。发布页须链接对应源码和校验值。

#### Windows 安装包

Windows 资源管理器解压来自浏览器的旧 ZIP 时，可能把互联网来源标记传给其中的组件，导致 .NET Framework 拒绝加载 Python.Runtime.dll 或 WebView2 程序集。仅运行本地构建或检查 ZIP 的校验值，无法覆盖这个场景。

安装包由审核过的 Windows ZIP 制作。使用项目指定的 Windows x64 CPython 3.12、系统 Windows Installer 和 MakeCab。打包工具用到 3.12 中的 `msilib`，终端用户无需安装 Python。下面以 0.5.6 发布时的 ZIP 和已核对的 SHA-256 为例。

```powershell
.\.venv\Scripts\python.exe -m scripts.installer .\release\LumaPhotos-0.5.6-Windows-x64.zip --sha256 1a994c9d5245d74c0f5a9bb3145d0e99c0461f3dafb163c77a27147fe62619b5
```

[安装包脚本](scripts/installer.py)校验输入后生成单个 MSI。程序放在当前用户的 `%LOCALAPPDATA%\Programs\LumaPhotos`，资料库仍在 `%LOCALAPPDATA%\LumaPhotos`。安装包使用系统标准操作，不修改安全策略。修复和卸载由 Windows Installer 处理。升级时保留产品系列标识并递增版本号。

发布验收请用干净的 Windows 用户环境，保留系统的默认安全设置。

1. 用浏览器下载正式附件，核对来源及校验值。记录任何 SmartScreen 提示，区分发布者信誉、病毒检测和程序启动失败。不要停用防护。
2. 在已安装和缺少 WebView2 的环境分别检查直接安装和微软运行时指引。检查中文路径、桌面和开始菜单快捷方式。确认安装后的文件与审核过的 ZIP 逐项相同。
3. 从快捷方式启动，用内置样张检查实况、编辑和导出。运行 `& "$env:LOCALAPPDATA\Programs\LumaPhotos\流光相册.exe" --self-test` 后查看 `%LOCALAPPDATA%\LumaPhotos\diagnostics` 内本次的 `result.json`，确认 `ok` 为真。自检使用独立测试图库。
4. 验证修复和卸载，核对测试资料库与照片未被删除。发布后用未登录浏览器复核两个语言版本的下载按钮、公开安装包与帮助链接。

#### 说明和发布素材

- 修改操作说明或功能地图时，编辑 `docs/` 下的 HTML 模板和 `features.json`，再运行 `.\.venv\Scripts\python.exe -m scripts.make_docs`。同名素材和许可在 `guide/` 中是离线交付副本，需要保留。
- [源码打包工具](scripts/release.py)会比对[审核清单](docs/sample-files.json)中的文件名和资源哈希。新增文件前请先审核内容，再调整清单。不要收录个人照片、真实位置、私人测试记录、交接资料或本机环境。
- 公开分发前核对第三方组件、样本和地图署名及对应源码的提供要求。

### 许可与参与

自有代码及原创文档采用 [GNU GPL 第 2 版或以后版本](LICENSE)（SPDX `GPL-2.0-or-later`）。第三方代码、二进制、地图和样片遵循[各自的许可与署名](THIRD_PARTY.md)。项目不隶属 Apple、Microsoft 或任何素材提供方。商标和背书不包含在代码授权中。

## 源码导航

| 路径 | 职责 |
| --- | --- |
| main.py、app/server.py | 原生窗口、文件夹选择、本机媒体流、导出任务 |
| app/metadata.py、app/stillmeta.py、app/quicktime.py | EXIF 定位、保守配对、非恒定帧率、时标轨 |
| app/catalog.py、app/sources.py | 多目录扫描、来源身份、索引复用、收藏、评分和非破坏性编辑 |
| app/scanpreview.py、ui/scanning.tsx | 分阶段加载、临时只读网格和大图预览 |
| app/workload.py、app/similar.py | 单线程分析、内存检查、特征缓存、分批与查重 |
| app/albums.py、app/db.py | 本机相簿、文件夹、成员、顺序、封面及事务 |
| app/location.py、app/gpsmeta.py、app/places.py、app/place_worker.py | 单项坐标、文件头复用、整库位置读取与增量显示 |
| app/travel.py、app/visits.py、app/localities.py | 常住地、行政归属、途经点和区域分段 |
| app/atlas.py、app/atlas/earth.luma、scripts/build_atlas.* | 本机只读区域底图、地名和可选制图流程 |
| app/journeys.py、ui/places.ts、ui/geo/ | 行程建议、可编辑引用、位置读取、地图、日期和停留点 |
| app/route.py、ui/geo/Itinerary.tsx | 详细停留点、回到先前位置的提示和逐站回看 |
| app/opening.py、ui/drop.tsx | Windows 单文件、拖入选择与实况优先读取 |
| app/media.py、app/edits.py、app/exporter.py | 预览、色彩、构图、视频渲染和校验 |
| app/classify.py、app/similar.py | 截图线索、相机连拍、近似比较、完全重复校验 |
| app/trash.py、app/cleanup_api.py | 移除与恢复记录、确认凭据、后台操作 |
| ui/browse.ts、ui/gallery.tsx、ui/collections.tsx | 统一范围、分类、固定、分区、搜索与返回 |
| ui/sources.tsx、ui/position.ts、ui/albums.tsx、ui/albumBar.tsx | 来源选择、恢复位置、相簿管理与成员操作 |
| ui/wall.tsx、ui/operations.tsx、ui/matches.tsx、ui/recovery.tsx | 虚拟网格、多选、分组、核对与恢复 |
| ui/compare.tsx、ui/viewer.tsx、ui/sheets.tsx | 并排比较、单张查看、信息、分类更正与导出 |
| docs/features.json | 功能地图原始数据和对应苹果源页面 |
| tests/、scripts/ | 回归测试、端到端验证、说明与打包脚本 |

## 提交前

1. 只使用授权样片或合成测试库，补充能够复现问题的最小用例。不要提交工作目录、个人照片、真实坐标或私人日志。
2. 在 Windows x64 按上面的步骤准备环境。运行下面的检查，并选择与改动有关的桌面流程。

```powershell
npm.cmd test
.\.venv\Scripts\python.exe -m ruff check app scripts tests main.py
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe -m scripts.release --check
```

3. 修改界面后重新运行 `npm.cmd run build`。修改指南时编辑源模板，再运行 `scripts.make_docs`。新增分发文件需审查 [清单](docs/sample-files.json)，不得跳过媒体校验。不要为满足测试而清掉真实用户状态。
4. 说明修改了什么、使用的系统、通过和跳过的检查。修复文件操作需要核对原件哈希、重名冲突、中断和恢复。普通问题可公开讨论，安全问题见 [SECURITY.md](SECURITY.md)。

请只提交你有权按项目许可提供的内容。第三方资源应提供原始来源、许可、版本、改动与必要署名。

## English

Use 64-bit CPython 3.12 and Node.js 24 on Windows. Start in a clean checkout. The Python lock files select the Windows x64 wheels used for this release. The source-only proxy-tools dependency builds with the pinned tools. See [Setup](#开发环境) for the shared commands and [the test matrix](#测试与构建) for desktop suites.

Keep changes focused. Include a regression case, state what was tested, and use synthetic data only. Submit code you have the right to contribute under this project's license. Record provenance and notices for all third-party materials.

Original code and documentation are licensed under the [GNU GPL version 2 or later](LICENSE), SPDX `GPL-2.0-or-later`. Separate notices apply to [third-party code, maps and samples](THIRD_PARTY.md). No endorsement by Apple, Microsoft or any material provider is implied.
