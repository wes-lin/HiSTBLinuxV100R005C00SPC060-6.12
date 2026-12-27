# 公共镜像打包

当前范围是 Hi3798MV200 的 6.12 公共平台。Debian、EmuELEC、HisiELEC 和 SDK
使用此处唯一的打包器。4.4/MV100 原发布流程保留。

```sh
python3 scripts/images/package.py --system debian \
  --rootfs /path/to/assembled-rootfs.img --output /path/to/release
```

`--system` 支持 `debian`、`emuelec`、`hisielec`、`sdk`；`--rootfs` 接受 raw ext4
或 Android sparse ext4。系统名只选择 rootfs 内模块和服务的布局，不修改系统应用。
`--platform` 默认为 SDK 的公共 kernel-candidate，可用 `HISTB_PLATFORM_WORK` 选择
隔离构建。`--board-images` 提供本板的 baseparam、PQ、Logo；内核、bootloader 和
启动参数一律来自经过校验的公共平台包。

输出只有：

- `partitions/`：`emmc_partitions.xml`、fastboot、bootargs（`bootargs.bin` 与
  `bootargs-force-emmc.bin`）、内核、板级参数、p7 `deviceinfo.img`（512 KiB，其余
  4 MiB 填 `0xFF`）及 `rootfs.ext4`。同时携带两份启动参数文本
  `emmc_bootargs.txt`、`emmc_bootargs_force_emmc.txt`。`partitions/fastboot/`
  为每种 Hi3798MV200 DDR reg 表各放一份 fastboot 镜像（`manifest.json` 记录对应
  reg 与 SHA-256）；`fastboot.bin` 仍是公共默认镜像。rootfs 是 Android sparse，
  零块显式 FILL，RAW 单块最大 4 MiB。
- `<system>-mv200.img`：唯一的 USB/TF 通用整盘镜像；不另生成 usb/tf 命名的副本。
  MBR + 64 MiB FAT32 `HISTBBOOT`（`HIKERNEL.BIN`）+ ext4 `SYSTEM`。
  p1 只存放约 14 MiB 的内核；64 MiB 是保持 FAT32 规范（≥65525 簇）的最小
  常用取值，`--boot-size` 仍可显式覆盖。
- `manifest.json`、`README.txt`、`SHA256SUMS` 和镜像校验文件。

同一个规范化 rootfs 同时用于分区包和整盘镜像：根挂载按 UUID，首次启动扩容核心
直接取 SDK runtime 源码。系统适配器负责启用 systemd/BusyBox 薄包装并准备目标架构
的 `histb-mbr-grow`、`resize2fs`、`histb-deviceinfo` 等文件，打包器不执行目标二进制。

打包器自身会对每个系统的 rootfs 做规范化并注入公共组件（`normalize()`）：

- `/usr/sbin/histb-resize-root`（0755）：公共首次启动扩容核心，同时调用
  `histb-system-switch restore` 恢复默认启动顺序；
- `/usr/sbin/histb-system-switch`（0755）：一次性启动介质切换工具
  （`status | switch | restore`）；
- `/etc/histb-bootargs-auto.bin`、`/etc/histb-bootargs-force-emmc.bin`（0644）：
  由公共包的两份 64 KiB bootargs 镜像复制而来。

因此系统适配器不需要再自行复制或安装上述共享文件，只需保证 rootfs 可启动、
扩容服务已启用并带有目标架构的辅助二进制。

发布前检查：模块和配置逐文件对比公共包、扩容 inode、e2fsck、sparse 往返、MBR
布局、FAT 内核读回及 p2 完整哈希；失败保留原发布目录，输入 rootfs 不被修改。
构建结果不能替代实机冷启动和扩容测试。通用镜像依赖 eMMC 中配套的 bootloader
和环境，写入移动介质不会自动改写 eMMC。拔出外部介质后按环境回退到 eMMC。

公共内核版本格式为 `6.12.0-YYYYMMDD`，日期由 SDK 的 `release-date.sh` 生成，
可用 `HISTB_BUILD_DATE=YYYYMMDD` 固定构建日。所有消费端读取公共包的
`kernel-release.txt`，不自行取日期。`manifest.json` 同时记录 FIP 和平台清单的
SHA-256，用于区分同一天的多次构建。

实际镜像集成测试：

```sh
python3 scripts/tests/image-package-test.py --rootfs /path/to/adapted-debian.raw \
  --emuelec-rootfs /path/to/assembled-emuelec.ext4
```

## 选择输出

公共打包器接受 `--formats partitions disk rootfs`（可任意组合），默认
`partitions disk`。只选择 `disk` 不需要板级 Logo/PQ 文件，也不会生成分区包；
只选择 `partitions` 不制作 FAT/MBR；只选择 `rootfs` 输出 raw `rootfs.ext4`，
它不是可直接写整盘启动的镜像。manifest 记录实际生成的类型及实际执行的检查。

日常构建可用 SDK 的 `make -f Makefile.systems` 配置 `SYSTEMS`、`OUTPUTS`，
见 [统一构建](../../docs/build.md)。选择发布类型时会整体替换对应发布目录，
此前未选择的类型不保留在该目录中；输入 rootfs 和其他系统的发布目录不修改。

公共镜像工具测试：

```sh
python3 scripts/tests/image-package-test.py --rootfs /path/to/adapted-debian.raw \
  --emuelec-rootfs /path/to/assembled-emuelec.ext4
python3 scripts/tests/kernel612-system-switch-test.py
```
