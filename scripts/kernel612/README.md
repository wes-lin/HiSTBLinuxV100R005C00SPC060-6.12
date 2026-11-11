# Linux 6.12 工具目录

原先散落在 `scripts/kernel612-*` 的 17 个文件已按用途归档。旧路径不再保留；
Makefile、SDK 文档及 Debian/HisiELEC 的调用入口已同步更新。

## 构建与镜像工具：`build/`

| 工具                                      | 用途                                                                                                                                                                  |
| ----------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `platform.sh`                             | 构建当前 6.12 平台内核、媒体模块及 GPU 模块                                                                                                                           |
| `platform-gpu.sh`、`platform-firmware.py` | 构建 GPU 模块、收集平台固件                                                                                                                                           |
| `platform-package.py`                     | 收集平台构建产物并打包镜像                                                                                                                                            |
| `final-package.sh`                        | 收集已构建内核和 15 个媒体模块，生成 Debian 烧录快照；校验版本及符号依赖                                                                                              |
| `align-fip.py`                            | 将 FIP 的 BL33 按 2 MiB 对齐；当前 SDK 和 HisiELEC 打包流程使用                                                                                                       |
| `make-boot-media.py`                      | 唯一整盘镜像生成器：MBR + p1 FAT32 + p2 ext4。默认模式扩容 ext4 并改写 fstab（Debian）；`--fit-rootfs` 复制 rootfs 并统一卷标、镜像止于 rootfs 末尾，由首启扩容（EmuELEC） |
| `extract-bl31.py`                         | 从已有 FIP 提取 BL31，供内核镜像打包使用                                                                                                                              |
| `initramfs.sh`                            | 构建最小 Debian 启动 initramfs                                                                                                                                        |
| `build-resize-helper.sh`                  | 唯一入口：编译 aarch64/armhf 的 `histb-mbr-grow` 与静态 `resize2fs`，并把统一扩容核心分发到 Debian/EmuELEC 两棵 rootfs 树                                             |
| `patch.sh`                                | 查看、导出、应用内核补丁；`reset` 会丢弃内核工作树修改                                                                                                                |

从 SDK 根目录使用，例如：

```sh
bash scripts/kernel612/build/final-package.sh
bash scripts/kernel612/build/patch.sh status
```

`final-package.sh` 收集 `out/hi3798mv200_6.12/media-probe/` 的现有构建输出，
不负责从零编译整套内核及媒体驱动。构建/打包脚本可能更新 `out/`，不应当作只读检查运行。

## 移植试验与验证工具：`tests/`

| 工具               | 用途                                                       |
| ------------------ | ---------------------------------------------------------- |
| `media-probe.sh`   | 厂商 common/MMZ 编译审计，以及独立 physical/audio 内核试验 |
| `display-probe.sh` | 显示、VDEC/VPSS、音频及 GPU 驱动试编译                     |

这两个 probe 工具仍用于驱动编译审计、回归与准备构建产物，继续保留。
宿主机单元测试位于 `scripts/tests/kernel612-*-test.py`。

## 已归档的早期媒体试验

2026-11-04：原 `scripts/media612/` 的 19 个文件，以及 8 个早期播放器构建/阶段打包脚本，
统一移动至 [scripts/archive/media612](../archive/media612/README.md)。

- `src/`：原生解码、音频、容器播放器、Qt/GPU 窗口验证源码和板端辅助文件。
- `build/`：VDEC/PCM/container/sync/duration/seek 构建，以及 video/audio 阶段快照打包。

归档内容退出日常构建维护；正式 SDK、Debian 及 HisiELEC 构建不调用该目录。
旧路径不保留兼容包装，文档复现命令及归档脚本的路径已同步调整。

## 启动文件：`runtime/`

- `init`：打入 initramfs 的 `/init`，负责挂载 eMMC 根文件系统并启动 Debian。
- `emmc-check.sh`：initramfs 中的只读 eMMC 检查工具。
- `histb-resize-root`：唯一一份根分区/文件系统扩容核心（POSIX sh），自动识别
  eMMC / TF 卡 / USB；Debian 只保留 systemd 薄壳，EmuELEC 只保留 init.d 薄壳。
- `histb-mbr-grow.c`：TF/USB 场景把 MBR 末分区扩到介质末尾，并用 BLKPG 通知
  运行中的内核；两种 ABI 的静态二进制由 `build/build-resize-helper.sh` 生成。
- `build-out/`：上述构建产物，属于生成物，不要手工修改。

当前 Debian 12 的 rootfs 适配在同级 `debian-for-hi3798/` 维护；
Kodi 的构建、安装和上板回归在同级 `HisiELEC/scripts/` 维护。
本次只整理工具位置及调用关系，不删除历史验证代码，不修改或刷写设备内核。

验证中修复了 `extract-bl31.py` 原有的 BL31 UUID 字节序错误。
`python3 scripts/tests/kernel612-fip-tools-test.py` 可检查提取、对齐、载荷保留和重复对齐；
当前 HisiELEC FIP 的副本也已验证可提取出与 SDK 完全一致的 BL31。

TF/USB 镜像默认卷标统一为：p1 FAT32 `HISTBBOOT`，p2 ext4 `SYSTEM`。SDK extfs 和 Debian 根文件系统生成时也使用 `SYSTEM`。
