# 流光相册的本机数据

Windows 0.5.7 · [English summary](#english-summary)

## 什么时候读文件

- 选择文件、拖入窗口或使用 Windows 打开方式时，先核对该件及同层伙伴。打开文件夹会枚举所选目录和子目录。只选预期的来源，避免直接选整块磁盘。
- 读取 LIVP 时，程序按需将包内照片或短片暂存到系统临时目录，供本机解码器使用。操作结束后清理临时文件。异常退出可能留下临时副本。原图目录不会产生拆分文件，预览遵循下方缓存规则。
- 使用相似查找、完全查重时才分析所选范围。打开单项信息可读定位。进入地图或旅程后，位置索引会检查当前来源，直到完成或手动暂停。可清除索引并关闭自动读取。
- 图库通过这台电脑上的临时回环端口与界面通信。应用不提供账号、遥测、云端传图或在线地图查询。WebView2 的系统行为和主动打开外部网页由相应软件管理。网络盘、同步文件夹也可能由操作系统下载或同步。

## 哪些数据会留下

单文件免安装版和安装版共用当前 Windows 账户的本机资料目录。免安装版启动时会把程序组件展开到系统临时目录，正常退出后清理该临时目录。复制 EXE 不会带走相簿、预览或编辑记录。删除 EXE 也不会删除这些资料。

| 位置 | 内容和处理方式 |
| --- | --- |
| `%LOCALAPPDATA%\LumaPhotos\index.sqlite3` 及其伴随文件 | 文件名、原路径、最近来源、相簿、收藏、说明、编辑记录、分析结果和位置等。存于本机，未提供应用层加密。移除最近来源只移除入口 |
| 同目录的 `cache` | 可能包含可辨认的缩略图、关键帧和带声音的预览。可在应用内清理。清缓存在原片离线时可能使预览暂时不可用 |
| 同目录的 `Luma-events.log` 及轮转文件 | 警告或错误的时间、级别、代码位置、有限的错误类别和退出码。不写入原始异常正文、FFmpeg 输出或调用栈。升级前的 `Luma.log` 可能含完整路径，旧文件不会被静默删除 |
| `diagnostics` | 仅在主动运行开发自检时生成。含模拟测试副本、独立测试库和结果。不要上传整个目录 |
| 所选来源的 `.luma-trash` | 已确认移入的原件、关联附件及恢复记录，仍占空间。需要原盘和本机记录才能恢复。不要手动拆散或把它当成备份 |

## 编辑、移除与分享

完成编辑只更新本机参数。移除相簿成员只解除引用。移入最近删除会实际移动文件，永久删除无法撤销。查重和相似推荐不自动删图。

未修改的原片副本保留原始元数据。分享前检查画面、定位、文件名、声音和附带文件。重新编码的副本可选择去掉位置，仍可能带有拍摄日期或相机信息。清除位置索引不会改写原片中的定位。

换机前退出程序，备份原件和本机资料目录，先处理尚待恢复的项目。完整清除本机资料会丢失相簿、编辑与恢复记录。应用内清除不等于物理擦除，也不会删除其他备份。

## English summary

LIVP decoding uses temporary local copies of the requested components. They are removed after use. An unexpected shutdown may leave temporary files. Previews use the normal cache.

The single-file and installed editions share the current Windows user's local library. The standalone EXE unpacks program files into a temporary folder at launch and removes that folder on normal exit. Copying or deleting the EXE does not copy or erase your library.

Luma processes selected files locally. Its unencrypted local database, previews, recovery records and optional location index can contain sensitive data. Removing an album reference leaves the file in place. Moving an item to recovery changes the files on disk. Originals retain metadata. Inspect exported files before sharing. Never post a library database, unredacted logs, URLs, photos or coordinates in a public issue. See [security reporting](SECURITY.md).
