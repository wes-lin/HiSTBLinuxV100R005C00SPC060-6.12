# Debian / HisiELEC / EmuELEC 公共平台

Hi3798MV200 的三个系统共用 SDK `histb-common-v1`，版本为 `6.12.0-YYYYMMDD`。
日期由 SDK 生成，消费端读取包内版本。内核、DTB、模块和启动文件来自同一次公共包。

## 平台约束

- COMPAT/time32 支持内建；MMC/SD、USB 主控/存储和 ext4 内建，直接按 `root=` 启动。
- RTL8XXXU 为模块，真实根分区挂载后加载；公共包同时携带 `rtlwifi/rtl8188fufw.bin`。
- 启动模板唯一来源为 `configs/hi3798mv200/prebuilts/emmc_bootargs.txt`。
  启动顺序 USB → TF → eMMC，根分区分别为 `/dev/sda2`、`/dev/mmcblk1p2`、`/dev/mmcblk0p8`。
  eMMC p7 为 4 MiB deviceinfo 分区（46 MiB 起，512 KiB 记录），`common-profile.py` 同时校验其镜像。
- 一次性强制从 eMMC 启动的覆盖模板为
  `configs/hi3798mv200/prebuilts/emmc_bootargs_force_emmc.txt`；`platform-package.py`
  为两份模板分别生成 64 KiB 的 `bootargs.bin` 与 `bootargs-force-emmc.bin`，
  `common-profile.py` 校验两者均存在且内容不同。
- 保留顶部 64 MiB no-map Logo 显存和 `restore-v1` 声明。bootloader 验证声明与
  地址后保留主图层；内核使用同一早期交接代码。说明见 [Logo 交接](fastboot-logo-handoff.md)。
- bootloader 为 `source/boot/sysreg/hi3798mv200/` 的每个 DDR reg 表各生成一份
  fastboot 镜像，放在公共包的 `fastboot/`（`manifest.json` 记录型号、reg 文件名、
  大小与 SHA-256）。`fastboot.bin` 是默认镜像；`partitions/fastboot/` 同时携带
  全部变体，按板卡 DDR 类型、容量和板层数选择对应的 `.bin` 写入 1 MiB 的 eMMC
  fastboot 分区。`common-profile.py` 校验变体数量、SHA-256 和各自嵌入的 reg 表。
- USB/TF 镜像卷标统一为 `HISTBBOOT`、`SYSTEM`；根分区和文件系统使用公共首启扩容核心。

## 一次性系统切换

公共打包器 `scripts/images/package.py` 给每个系统 rootfs 注入：

- `/usr/sbin/histb-system-switch`（0755）：`status | switch | restore`。根据
  `/proc/cmdline` 的 `root=` 判断当前处于内部（eMMC p8）或外部（TF/USB p2）介质；
  `switch` 把 eMMC p2 改写为另一份 bootargs 镜像，读回 SHA-256 校验后重启。
- `/etc/histb-bootargs-auto.bin`（0644）：默认 USB → TF → eMMC 镜像。
- `/etc/histb-bootargs-force-emmc.bin`（0644）：强制从 eMMC 启动的镜像。

公共启动核心 `/usr/sbin/histb-resize-root` 在每次启动开头调用
`histb-system-switch restore`：当系统确实从内部介质启动时，发现 p2 仍是强制 eMMC
镜像就恢复为默认镜像。因此切换只生效一次，之后重启重新遵循 USB → TF → eMMC 顺序。
HisiELEC 关机菜单与 EmuELEC Quit 菜单调用 `histb-system-switch switch`；
HisiELEC 通过 `runtime/system-switch-label.py` 把目标介质写入当前皮肤设置
（`SystemSwitchTarget`），用于显示对应标签。

分区包的 `partitions/` 同时携带 `bootargs-force-emmc.bin` 与
`emmc_bootargs_force_emmc.txt`，便于恢复或手工重写 p2。

## 构建与校验

调度器位于工作区，SDK `build.sh` 是兼容入口：

```sh
bash build.sh sdk -j 4
bash build.sh all --plan
```

平台产物为 `out/hi3798mv200_6.12/platform/bookworm/kernel-candidate/`。
`HISTB_PLATFORM_WORK` 可隔离整个平台输出，各消费者必须使用同一路径。
`common-profile.py` 检查内核配置、两份启动参数模板与 64 KiB 镜像、Logo 保留区、
模块版本及 SHA256SUMS。
相同版本字符串不足以证明配套，文件校验值也必须一致。

三个系统组装 rootfs 后统一调用 `scripts/images/package.py`，生成 eMMC 分区包
和唯一的 USB/TF `<system>-mv200.img`，详见 [镜像工具](../scripts/images/README.md)。
ROM 注入只修改整盘镜像副本；eMMC 根文件系统保持不含该 ROM 归档。

## 维护边界

构建和离线校验不会自动部署设备。更新内核时必须同步公共模块目录及必要的
应用 GPU 模块，避免运行中混用新旧文件。先保存备份，再按目标设备的完整更新流程
切换并重启。离线文件系统和启动配置检查不代替 USB/TF 实际启动、HDMI 和外设验收。
