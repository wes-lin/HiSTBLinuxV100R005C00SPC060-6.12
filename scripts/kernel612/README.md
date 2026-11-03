# Linux 6.12 工具目录

原先散落在 `scripts/kernel612-*` 的 17 个文件已按用途归档。旧路径不再保留；
Makefile、SDK 文档及 Debian/HisiELEC 的调用入口已同步更新。

## 构建与镜像工具：`build/`

| 工具 | 用途 |
|---|---|
| `final-package.sh` | 收集已构建内核和 15 个媒体模块，生成 Debian 烧录快照；校验版本及符号依赖 |
| `align-fip.py` | 将 FIP 的 BL33 按 2 MiB 对齐；当前 SDK 和 HisiELEC 打包流程使用 |
| `extract-bl31.py` | 从已有 FIP 提取 BL31，供内核镜像打包使用 |
| `initramfs.sh` | 构建最小 Debian 启动 initramfs |
| `patch.sh` | 查看、导出、应用内核补丁；`reset` 会丢弃内核工作树修改 |

从 SDK 根目录使用，例如：

```sh
bash scripts/kernel612/build/final-package.sh
bash scripts/kernel612/build/patch.sh status
```

`final-package.sh` 收集 `out/hi3798mv200_6.12/media-probe/` 的现有构建输出，
不负责从零编译整套内核及媒体驱动。构建/打包脚本可能更新 `out/`，不应当作只读检查运行。

## 移植试验与验证工具：`tests/`

| 工具 | 用途 |
|---|---|
| `media-probe.sh` | 厂商 common/MMZ 编译审计，以及独立 physical/audio 内核试验 |
| `display-probe.sh` | 显示、VDEC/VPSS、音频及 GPU 驱动试编译 |
| `vdec-smoke-build.sh` | 构建原生 VDEC 短视频验证工具 |
| `pcm-file-build.sh` | 构建 PCM 文件音频验证工具 |
| `container-build.sh` | 构建早期容器解复用与播放工具，使用隔离的 Debian 9 FFmpeg 开发包 |
| `sync-build.sh`、`duration-build.sh`、`seek-build.sh` | 分别构建同步、限时及跳转试验播放器 |
| `video-package.sh`、`audio-package.sh` | 保存阶段性试验产物，不是当前 HisiELEC 安装入口 |

这些工具仍可供驱动回归及复现历史试验使用，不是 Kodi 的运行依赖。
其中 probe 工具也用于生成后续构建所需的驱动产物，不能因归入测试目录就视作无用文件。
宿主机单元测试继续位于 `scripts/tests/kernel612-*-test.py`，测试客户端源码继续位于 `scripts/media612/`。

## 启动文件：`runtime/`

- `init`：打入 initramfs 的 `/init`，负责挂载 eMMC 根文件系统并启动 Debian。
- `emmc-check.sh`：initramfs 中的只读 eMMC 检查工具。

当前 Debian 12 的 rootfs 适配在同级 `debian-for-hi3798/` 维护；
Kodi 的构建、安装和上板回归在同级 `HisiELEC/scripts/` 维护。
本次只整理工具位置及调用关系，不删除历史验证代码，不修改或刷写设备内核。

验证中修复了 `extract-bl31.py` 原有的 BL31 UUID 字节序错误。
`python3 scripts/tests/kernel612-fip-tools-test.py` 可检查提取、对齐、载荷保留和重复对齐；
当前 HisiELEC FIP 的副本也已验证可提取出与 SDK 完全一致的 BL31。
