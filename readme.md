# HiSTBLinux SDK（Hi3798MV200 / Linux 6.12）

本仓库是 Hi3798 的 HiSTBLinux SDK，当前统一构建针对 Hi3798MV200 / Linux 6.12，
负责公共内核、DTB、模块、固件、bootloader（fastboot/FIP）、启动参数、板级配置和
镜像打包后端。统一调度、系统配置和依赖图位于同级工作区仓库（`histb-workspace`）。

## 文档

- [公共平台说明](docs/common-platform.md)：`histb-common-v1` 平台约束、启动介质顺序、
  bootargs 与一次性系统切换、构建校验。
- [统一构建](docs/build.md)：SDK 的构建入口与工作区调度关系。
- [Logo 连续交接](docs/fastboot-logo-handoff.md)：bootloader 保留 G0 启动图的条件与测试。
- [内核补丁管理](patches/README.md)：6.12 内核补丁导出与应用流程。
- [公共镜像打包](scripts/images/README.md)：eMMC 分区包与 USB/TF 通用整盘镜像。
- [工作区入口](https://github.com/wes-lin/histb-workspace/blob/main/README.md)：
  多仓库版本锁、构建命令与各系统说明。

## 常用入口

在工作区根目录执行 `make menuconfig`、`make plan`、`make sdk` 等统一命令；
SDK 根目录的 `build.sh` 和 `Makefile.systems` 作为兼容入口转发到工作区。
平台专用构建仍使用 `Makefile.6.12`、`scripts/kernel612/`。

```sh
bash build.sh sdk -j 4
bash build.sh all --plan
```

## 目录

| 目录 | 内容 |
| --- | --- |
| `configs/hi3798mv200/` | 6.12 内核 defconfig、启动参数模板与板级预置文件 |
| `scripts/kernel612/` | 6.12 平台构建、打包脚本与运行时公共组件 |
| `scripts/images/` | eMMC 分区包与 USB/TF 整盘镜像打包器 |
| `patches/6.12/` | 由内核仓库导出的内核补丁 |
| `source/kernel/linux-6.12.y/` | 本地检出的内核源码（由独立仓库锁定，不入库） |
| `out/hi3798mv200_6.12/` | 平台构建输出（不入库） |

## 启动参数与平台产物

- 启动顺序固定为 USB → TF → eMMC，模板位于
  `configs/hi3798mv200/prebuilts/emmc_bootargs.txt`；一次性强制 eMMC 启动的覆盖模板为
  `emmc_bootargs_force_emmc.txt`。
- 平台产物位于 `out/hi3798mv200_6.12/platform/bookworm/kernel-candidate/`，包含日期
  版本内核（`6.12.0-YYYYMMDD`）、DTB、模块、固件、bootloader、`bootargs.bin`、
  `bootargs-force-emmc.bin`、eMMC p7 `deviceinfo.img`、每种 Hi3798MV200 DDR reg 表
  对应的 `fastboot/<型号>.bin`（清单 `fastboot/manifest.json`）及校验清单。
- 内核源码本地检出与补丁切换见 [patches/README.md](patches/README.md)。

## 注意

- 6.12 平台产物必须按版本与校验值成套使用，不能与旧 4.4 内核、模块或启动文件混用。
- 上游 SDK 示例区域包含示例证书、密钥和刷机工具；不要替换为生产凭据，也不要提交
  设备唯一数据或大型构建输出。
