# usdzgate

[![CI](https://github.com/LeeJUNhao791/usdzgate/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/LeeJUNhao791/usdzgate/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/LeeJUNhao791/usdzgate)](https://github.com/LeeJUNhao791/usdzgate/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[English](README.md) | **简体中文**

**别再把未 64 字节对齐、缩水 100 倍的故障 USDZ 发往 iOS AR Quick Look：一条离线命令静态门禁 Apple `.usdz` 64 字节 ZIP mmap 对齐、`ZIP_STORED`、`upAxis`/`metersPerUnit`、iOS 纹理显存预算与 GLB↔USDZ 跨平台交付一致性。**

> 稳定版 [**v0.1.0**](https://github.com/LeeJUNhao791/usdzgate/releases/tag/v0.1.0)：建议在全新虚拟环境中安装（`python -m pip install --no-deps .` 或 `-e .`）；GitHub 标签 `v0.1.0` 与 `pyproject.toml` 中的 `0.1.0` 一致，`usdzgate --version` 输出 `usdzgate 0.1.0`。

*纯 Python 3.11+ 标准库 &middot; 零第三方运行时依赖 &middot; 100% 离线确定性内核 &middot; 跨平台（Linux / macOS / Windows）*

[离线演示输出](docs/assets/usdzgate-demo-transcript.txt) &middot; [合成样例生成脚本](examples/build_fixtures.py) — *15 秒终端 GIF 与概览 SVG 均由本地合成沙发样例（`examples/sofa.glb`、`examples/broken-sofa.usdz`、`examples/ship-ready-sofa.usdz`）的真实离线 CLI 运行结果渲染，并非 iOS 真机 AR Quick Look 录屏。*

![usdzgate 15 秒离线 Apple USDZ 64 字节对齐与 GLB 一致性门禁演示](docs/assets/usdzgate-demo.gif)

![usdzgate 异常 USDZ 拦截 vs 64 字节对齐可交付 USDZ 通过对比](docs/assets/usdzgate-demo.svg)

---

## 为什么需要 `usdzgate`？

跨平台 3D Web 与移动端团队常同时向 WebGL/Android 交付 `.glb`、向 iOS/visionOS AR Quick Look 交付 `.usdz`——但 Linux/Windows CI 节点缺少 Apple `usdchecker`，极易漏掉致命的苹果端交付事故：重新打包的 ZIP 若误用 `ZIP_DEFLATED` 压缩或缺少 64 字节本地文件头（`0x1986`）填充会破坏零拷贝 `mmap` 加载；根 USD 层未排首位或残留 `@../...@` 外部纹理引用会导致 iPhone 白模；`upAxis = "Z"` 与 `metersPerUnit = 0.01` 会静默把 2.2 米沙发掀翻躺倒并缩水成 2.2 厘米微缩玩具；8K 纹理瞬间击穿 iOS AR Quick Look 显存上限；GLB↔USDZ 双管线导出还会悄悄丢失法线贴图或产生 100 倍尺度漂移。

`usdzgate` 仅凭 Python 3.11+ 标准库即可执行高速、确定性、只读离线门禁：

1. **`check <model.usdz>`** — 直接读取 ZIP 本地文件头（`30 + fname_len + extra_len`）精确校验 `ZIP_STORED` 与 64 字节对齐（`UZ101`）；校验首条目根 USD 顺序、安全路径与内嵌 `@...@` 引用（`UZ102`）；检查 USDA `upAxis`/`metersPerUnit` 并解析 USDC `PXR-USDC` Crate 头（`UZ201`）；纯标准库解析 PNG（`IHDR`）、JPEG（`SOF0`/`SOF2`）与 KTX2 字节头，守住分辨率与 RGBA8 + `1.33x` Mipmap 显存预算（`UZ301`）。
2. **`parity <model.glb> <model.usdz>`** — 在全套 `UZ1xx`–`UZ3xx` 检查之上叠加二进制 GLB（`0x46546C67`）JSON 块解析：将 GLB `POSITION` 包围盒尺寸（含节点 `scale`/`matrix`）与 USDZ 物理尺寸（`extent`/`points * metersPerUnit`）比对，拦截 100x/1000x 尺度漂移与 Y/Z 轴翻转（`UZ401`），并检出缺失纹理或 PBR 材质槽位漂移（`UZ402`）。
3. **安全加固 CI 报告** — 严格三态退出码（`0` 通过、`1` 门禁拦截、`2` 无法检查/输入异常），支持 `--format text|json|markdown|html` 与只创建 `--out <new-dir>` 输出 `report.json`、`report.md` 及零脚本 CSP `report.html`，全链路自动脱敏 `<USER_HOME>` 与 `<REDACTED_SECRET>`。

---

## 15 秒快速上手

### 免安装直接运行

```bash
PYTHONPATH=src python -B -m usdzgate --version
python -B examples/run_demo.py
```

### 从本地可编辑源码安装

```bash
python -m pip install --no-deps -e .
usdzgate --version
```

### 核心 CLI 工作流

```bash
# 1. 审计合成故障 USDZ（退出码 1：拦截 UZ101、UZ102、UZ201、UZ301）并写入只创建报告包
usdzgate check examples/broken-sofa.usdz --out ./usdzgate-report

# 2. 审计 GLB <-> USDZ 跨平台交付一致性（退出码 1：拦截 UZ101-UZ402，含 100x 尺度漂移与法线缺失）
usdzgate parity examples/sofa.glb examples/broken-sofa.usdz --max-scale-ratio 1.05 --max-tex-px 4096 --max-vram-mib 128

# 3. 验证 64 字节对齐、ZIP_STORED 的可交付 USDZ 通过单文件与一致性双门禁（退出码 0）
usdzgate check examples/ship-ready-sofa.usdz
usdzgate parity examples/sofa.glb examples/ship-ready-sofa.usdz --format json
```

---

## 确定性检测规则表（`UZ101`–`UZ402`）

| 规则编号 | 规则族 | 严重级别 | 检测内容 |
| :---: | :---: | :---: | :--- |
| `UZ101` | `UZ1xx` | high | `.usdz` 内部存在非 `ZIP_STORED`（经过压缩）成员，或成员载荷起始偏移未按 64 字节对齐（`(header_offset + 30 + fname_len + extra_len) % 64 != 0`）。 |
| `UZ102` | `UZ1xx` | high | 成员路径不安全（`..`、绝对路径 `/`、盘符、反斜杠），首个归档条目非根 `.usda`/`.usdc`/`.usd` 层，或 USDA 含外部/未内嵌 `@../...@` / `@/...@` / `@http...@` 引用。 |
| `UZ201` | `UZ2xx` | high / medium | `upAxis` 朝向不匹配（声明 `"Z"`/`"X"` 而非 Apple AR Quick Look 与 glTF 的 `"Y"`），或极端/厘米当米 `metersPerUnit` 陷阱（如 `0.01`、`0.001`、`<= 0` 或缺省缩水）。干净解析 USDC `PXR-USDC` 头。 |
| `UZ301` | `UZ3xx` | high | 内嵌 PNG（`IHDR`）、JPEG（`SOF0`/`SOF2`/SOF）或 KTX2 纹理超出 `--max-tex-px`（默认 `4096`）、纹理头损坏，或 RGBA8 + `1.33x` Mipmap 估算总显存超出 `--max-vram-mib`（默认 `128`）。 |
| `UZ401` | `UZ4xx` | high | （`parity`）比对 GLB `POSITION` 包围盒尺寸（含节点 `scale`/`matrix`）与 USDZ 物理尺寸（`* metersPerUnit`），拦截超出 `--max-scale-ratio`（默认 `1.05`）的尺度漂移或 Y/Z 朝向翻转。 |
| `UZ402` | `UZ4xx` | high / medium | （`parity`）材质与纹理一致性漂移：GLB 声明了 PBR 纹理/图像，但 USDZ 零内嵌纹理、纹理数量不足或丢失 GLB 的 PBR 槽位（`baseColor`、`normal`、`metallicRoughness`、`occlusion`、`emissive`）。 |

---

## CLI 参考与三态退出码契约

| 命令 | 用途 | 关键参数 |
| --- | --- | :--- |
| `usdzgate check <model.usdz>` | 离线静态检查 Apple USDZ 容器对齐、空间尺度与显存预算 | `--max-tex-px 4096`, `--max-vram-mib 128`, `--format text\|json\|markdown\|html`, `--out <new-dir>`, `--max-file-bytes N` |
| `usdzgate parity <model.glb> <model.usdz>` | 全套 USDZ 检查 + GLB↔USDZ 尺度、轴向与 PBR 纹理一致性门禁 | `--max-scale-ratio 1.05`, `--max-tex-px 4096`, `--max-vram-mib 128`, `--format text\|json\|markdown\|html`, `--out <new-dir>`, `--max-file-bytes N` |
| `usdzgate --version` | 输出已安装版本号（`usdzgate 0.1.0`）并退出 `0` | — |

| 退出码 | 状态 | 含义 |
| :---: | :---: | :--- |
| `0` | `pass` | 所有适用的 `UZ1xx`–`UZ4xx` 规则全部通过且零违规（或 `--version` 成功）。 |
| `1` | `fail` | 有效资产已解析，至少触发一条 `UZ101`–`UZ402` 门禁规则。 |
| `2` | `unable` | CLI 参数/阈值无效、文件缺失/损坏/超限、ZIP 炸弹解压超限、`..` 路径穿越、软链接/重解析点，或 `--out` 目录已存在。 |

---

## 诚实边界与安全保障

- **USDA 与二进制 USDC Crate**：`usdzgate` 完整解析 USDA 文本层（`upAxis`、`metersPerUnit`、`extent`/`points`、`xformOp:scale`、`@...@` 引用、`UsdPreviewSurface` 槽位），并在纯标准库下离线校验二进制 USDC（`PXR-USDC`）魔数与 Crate 版本头；零依赖标准库不做完整二进制 Crate LZ4 场景树解码，也绝不虚报结果。
- **合成演示样例**：`examples/sofa.glb`、`examples/broken-sofa.usdz`、`examples/ship-ready-sofa.usdz` 以及演示文本、SVG 和 15 秒 GIF 均通过 `examples/build_fixtures.py` 与 `examples/run_demo.py` 在本地真实离线运行可复现生成。
- **失败关闭安全与零脚本 CSP HTML**：强制执行 `--max-file-bytes`、ZIP 成员有界解压、拒绝 `..` 路径穿越与软链接/重解析点（退出码 `2`）及只创建 `--out` 输出目录；全输出与错误日志自动脱敏宿主路径（`<USER_HOME>`）与密钥前缀（`<REDACTED_SECRET>`），`report.html` 严格注入 `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; img-src data:; script-src 'none'`。

---

## 本地验证

```bash
PYTHONPATH=src python -B -m unittest discover -s tests -v
python -B examples/run_demo.py
```

另见 [CONTRIBUTING.md](CONTRIBUTING.md)、[SECURITY.md](SECURITY.md)、[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)、[CHANGELOG.md](CHANGELOG.md) 与 [LICENSE](LICENSE)。
