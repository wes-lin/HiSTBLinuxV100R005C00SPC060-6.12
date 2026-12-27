# Linux 6.12 平台工具

SDK 的 `build.sh` 转发工作区调度，平台构建组件位于本目录。
公共约束见 [common-platform.md](../../docs/common-platform.md)。

| 目录 | 作用 |
| --- | --- |
| `build/platform.sh` | 内核、媒体模块、GPU 模块与平台输入准备 |
| `build/platform-package.py` | 收集平台输出，生成公共包及校验清单 |
| `build/platform-bootloader.sh` | 配套 bootloader 构建与单 reg 基线的多版本 fastboot 生成 |
| `build/fastboot-variants.py` | 按 `source/boot/sysreg/hi3798mv200/*.reg` 生成各 DDR reg 变体 |
| `build/common-profile.py` | 公共配置、启动参数、Logo 保护和模块校验 |
| `build/make-boot-media.py` | MBR + FAT32 + ext4 整盘镜像底层工具 |
| `build/build-resize-helper.sh` | 编译扩容工具，分发公共扩容核心 |
| `build/patch.sh` | 内核补丁维护 |
| `tests/media-probe.sh`、`display-probe.sh` | 驱动编译审计和平台构建输入 |
| `runtime/` | initramfs、公共根分区扩容、Logo 交接和设备侧工具 |

`build/align-fip.py`、`extract-bl31.py` 处理 FIP 载荷；`initramfs.sh` 供需要
initramfs 的独立维护流程使用，当前公共系统直接挂载 `root=` 指定的真实根分区。
`platform-gpu.sh`、`platform-firmware.py` 是平台子步骤。生成目录不入 Git。

宿主回归位于 `scripts/tests/`。示例：

```sh
python3 scripts/tests/kernel612-fip-tools-test.py
python3 scripts/tests/kernel612-common-profile-test.py
python3 scripts/tests/kernel612-fastboot-variants-test.py
bash build.sh sdk --plan
```

三个系统的镜像后端为 `scripts/images/package.py`，统一卷标 `HISTBBOOT` / `SYSTEM`。
