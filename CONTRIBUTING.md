# 参与流光相册

先看 [README](README.md)、[产品规则](docs/产品规则.md)和[开发路线](docs/开发路线.md)。影响磁盘操作、文件配对、格式或依赖授权的修改，先说明使用场景、数据风险和回退办法。

## 提交前

1. 只使用授权样片或合成测试库，补充能够复现问题的最小用例。不要提交工作目录、个人照片、真实坐标或私人日志。
2. 在 Windows x64 按 README 准备环境。运行下面的检查，并选择与改动有关的桌面流程。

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

Keep changes focused. Include a regression case, state what was tested, and use synthetic data only. Submit code you have the right to contribute under this project's license. Record provenance and notices for all third-party materials.
