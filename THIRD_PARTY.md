# 第三方组件与素材 · Third-party notices

Luma Photos 0.5.7 · Windows x64 · Open-source release

项目自有源代码、原创文档和程序图标采用 GNU GPL 第 2 版或以后版本（GPL-2.0-or-later），见同级 LICENSE。第三方组件、商标、外部内容、照片、地图和数据各自保留相应的权利和许可。示例的时间、配对信息和练习地点用于演示。没有任何供应商或素材提供者为流光相册背书。

安装版和旧版 ZIP 的离线许可文本位于 `_internal/guide/licenses/`。单文件免安装版将这些文本和项目许可一并打包，运行时可从“使用说明”底部打开“来源与组件”，旁边的 `licenses` 文件夹里有各组件的许可文本。源码对应目录为 `guide/licenses/`。源代码中另有 `docs/atlas.json` 与 `docs/localities.json`，记录地图输入和摘要。依赖版本与 SHA-256 见 `requirements-build.txt`、`requirements.txt` 与 `package-lock.json`。

## 媒体组件

| 分发内容 | 版本与来源 | 许可与使用方式 |
| --- | --- | --- |
| FFmpeg | [GyanD 9.0.2 Essentials](https://github.com/GyanD/codexffmpeg/releases/tag/9.0.2) · [FFmpeg 上游提交](https://github.com/FFmpeg/FFmpeg/commit/946fcce07b6dcd0331c8cc609192aeff5e1924f8) | 未修改的独立进程，实际构建报告 GPL-3.0-or-later，含静态库。FFmpeg-GPLv3.txt |
| imageio-ffmpeg | [0.8.2](https://pypi.org/project/imageio-ffmpeg/0.8.2/) · [供应方校验记录](https://github.com/imageio/imageio-ffmpeg/blob/v0.8.2/tools/ffmpeg-sources.json) | Python 包使用 BSD-2-Clause。随附 FFmpeg 单独适用上行条款 |
| Pillow | [13.0.0](https://pypi.org/project/pillow/13.0.0/) | 详见 pillow-LICENSE.txt，内含图像编解码与字体库说明 |
| pillow-heif | [1.9.0](https://pypi.org/project/pillow-heif/1.9.0/) · [二进制许可说明](https://github.com/bigcat88/pillow_heif/blob/v1.9.0/LICENSES_bundled.txt) | Python 源码 BSD-3-Clause，Windows wheel 的上游声明为 GPLv2。加载以下本机动态库 |
| libheif 与 libde265 | [libheif 1.23.7](https://github.com/strukturag/libheif/releases/tag/v1.23.7) · [libde265 1.1.3](https://github.com/strukturag/libde265/releases/tag/v1.1.3) | 库采用 LGPLv3，保留各自 COPYING 全文。样例程序、其他封装有各自条款 |
| x265 | [4.3](https://github.com/Multicorewareinc/x265/releases/tag/4.3) | 保留 x265 的 COPYING 与上游声明。运行库另见 GCC runtime exception、MinGW-w64 与 winpthreads 文本 |

本包 FFmpeg 文件 SHA-256 为 `3256173f3f8bffd7df12227c68adf68025edb1832273a9530688a7bb1ed8edec`。精确构建参数和已确认的来源见同一许可目录中的 `codec-sources.txt`。本机核验用的 [FFmpeg 主源码](https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.xz) 和 [签名](https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.xz.asc) 不包含所有第三方静态依赖的构建材料。

**源码与复核**　[本版本的编解码组件源码及核验材料](https://github.com/LiangJue/LumaPhotos-Windows/releases/download/v0.5.7/LumaPhotos-0.5.7-Codec-Sources.zip)包括上述上游源码、发行签名、配置和摘要。此材料包不涵盖 FFmpeg 静态构建的全部第三方依赖。再分发时请核对实际组合的许可、版本、修改、构建脚本和对应源码要求。详见 [FFmpeg 许可说明](https://ffmpeg.org/legal.html)、[GPLv2 第 3 节](https://opensource.org/license/gpl-2-0)及 [GPLv3 第 6 节](https://opensource.org/license/gpl-3-0)。

## 桌面、网络与前端

- CPython 3.12、SQLite、Flask、Werkzeug、Jinja2、MarkupSafe、Waitress、Bottle、blinker、click、itsdangerous、colorama、typing-extensions、packaging、pycparser、cffi、piexif、pywebview、pythonnet 和 clr-loader 按各组件条款使用。保留 Python、PyInstaller 的复制条款与引导程序例外。OpenSSL 3.0.16 采用 Apache-2.0，SQLite 3.49.1 上游声明为公有领域。Windows 系统模块按适用的系统和运行库条款使用。
- proxy-tools 0.1.0 的发布元数据和源文件标注有差异。源文件注明源自 Werkzeug，按 BSD 处理并随包附上 [Armin Ronacher 与 Jonathan Tushman 的原始署名和许可](https://github.com/jtushman/proxy_tools/blob/ccd35a569b95bec271a59890780c7821756c548a/LICENSE.txt)。
- [.NET WebView2 SDK 1.0.3856.49](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3856.49) 的托管封装与加载器来自 pywebview，附带 WebView2-LICENSE.txt 和 WebView2-NOTICE.txt。系统的 [WebView2 运行时](https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution)另行提供。
- React、React DOM、scheduler、TanStack Virtual、Lucide React、Leaflet 的许可随离线说明提供。开发工具与运行依赖分开锁定。

## 地图与地名

Made with Natural Earth. [Natural Earth](https://www.naturalearthdata.com/about/terms-of-use/) 提供公共领域地理数据。GeoNames geographical database © GeoNames contributors，依据 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 使用 [GeoNames](https://www.geonames.org/export/) 数据。流光筛选、匹配和合并地名，补充中文、舍入坐标、生成索引并对切片坐标无损压缩。另使用 [OurAirports](https://ourairports.com/data/) 公共机场资料和 [Administrative-divisions-of-China](https://github.com/modood/Administrative-divisions-of-China) 区划资料。来源与版本见素材说明。地图用于回看拍摄地点，不能作为实走轨迹或法定边界依据。向公众分发地图及带地图的材料前应核查适用地区的地图审核要求。

## 演示与练习素材

README 展示图取自项目作者的日本旅行影像及流光相册发布片。实况演示为静音节选，地图虚线用于演示停留点顺序。照片和动态片段仅用于本项目展示，自有代码的许可不授予这些摄影作品的独立使用权。展示图保存在 GitHub 仓库的展示目录，不写入用户图库，也不随 Windows 程序分发。下载图标采用 Lucide，地图署名见上文。


- [MDN 花开示例](https://interactive-examples.mdn.mozilla.net/pages/tabbed/video.html)的 CC0 视频与 [shared-assets 原文件](https://github.com/mdn/shared-assets/blob/main/videos/flower.mp4)内容匹配。截取片段、抽帧、转码并重新配对。
- [Aurora Australis as seen from ISS](https://svs.gsfc.nasa.gov/31281/)，Earth Science and Remote Sensing Unit, NASA Johnson Space Center。演示用的南极光和入夜来自同一资料的不同片段。
- [scikit-image 0.24 示例](https://scikit-image.org/docs/0.24.x/api/skimage.data.html)包括 Stefan van der Walt 的 Chelsea、Rachel Michetti 的 Coffee（CC0）、NASA 的 Eileen Collins、NASA / ESA / HUDF09 团队的 Hubble eXtreme Deep Field、SpaceX 的 DSCOVR 发射照片。练习库与说明沿用上述素材和本程序合成示例。详见 [NASA 媒体规则](https://www.nasa.gov/nasa-brand-center/images-and-media/)，尤其是第三方权利、人物与商业推广限制。

Original code is GPL-2.0-or-later. The licenses and credits above apply separately to their respective components. See the linked release for the available upstream source archives, checksums and build details.
