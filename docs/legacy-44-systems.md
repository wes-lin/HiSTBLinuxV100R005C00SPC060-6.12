# Hi3798MV200：4.4 Debian 与 EmuELEC 现状清单

记录日期：2026-10-28。这里只盘点本机文件；不代表已验证当前文件与设备上正在运行的版本相同。

## 4.4 Debian

- 独立工程：`/home/wesl/histb/debian-for-hi3798`。默认从软件仓库制作 `artifacts/debian-base/stretch-arm64.img`，再生成板级烧录包。旧 `rootfs.img` 已按要求删除，其历史 SHA256 和软件包清单保存在外部工程的检查记录中。后续修改写入该工程的 `rootfs/`、`configs/` 和 `scripts/`。
- 构建说明：外部工程的 `README.md`。完整烧录包迁到 `/home/wesl/histb/artifacts/debian/`，包含 `emmc_partitions.xml`、`bootargs.bin`、`hi_kernel.bin`、`rootfs_debian_512M.ext4` 等。工作树迁到 `/home/wesl/histb/build/debian/rootfs/`，raw 镜像输出到同级的 `rootfs-adapted.img`。
- 这套 XML 从 46 MiB 起写入 512 MiB rootfs；其 `bootargs.bin` 使用根分区延伸至 eMMC 末尾的布局。该布局与目前 6.12 测试机使用的 `436M(rootfs),-(others)` 不同。整包刷写会改动分区解释，不能只换其中一个文件而沿用另一套 bootargs。
- 迁移前 `20261028-inventory` 快照的关键文件 SHA256（重建后的当前校验值见 `artifacts/debian/SHA256SUMS`）：

  | 文件 | SHA256 |
  | --- | --- |
  | `bootargs.bin` | `e5706f2945981bff5bcfab6d26d86e6a655c1d8947358873cfadfc59670a117c` |
  | `hi_kernel.bin` | `da71873c92f051eaa424bdb3d3f5ea82be2c1f377e868159b3b0016a9c72ffc3` |
  | `rootfs_debian_512M.ext4` | `118dc15c733a0bda83ba4079c48127b081888e5924912400be58dedb2bcef7b5` |
  | `emmc_partitions.xml` | `024aec2c55a74c45e5971f6c9d6521240db63956e19b173c4150b18d69dfde3a` |

## 4.4 EmuELEC

- 独立工程：`/home/wesl/histb/emuelec-for-hi3798`。MV200 构建和刷写说明见其 `README.md`；构建入口为 `easy-build.sh`，发布入口为 `build-flash-image.sh`。
- 该工程的 `emuelec` 与 `sdk` 是 Git 子模块；本机仓库内均未检出。构建时通过 `HISTB_WORK_ROOT=/home/wesl/histb` 将成品放在仓库外的 `/home/wesl/histb/artifacts/`。本机已有 EmuELEC MV200 成品，之前仅检查仓库内目录而判断“没有成品”是错误的。
- `artifacts/flash/` 有版本号 `20261026T161159Z-cd20a137eaa8-rf2c9c6149591` 的 **p7/rootfs 单分区** Android sparse 镜像，并带 `FLASH-INSTRUCTIONS.txt` 和 SHA256。其镜像校验已通过；它不是整盘镜像，不能写到 eMMC 起始扇区。
- `artifacts/usb-boot/` 有版本号 `20261026T172640Z-cd20a137eaa8` 的 MV200 USB 启动盘镜像、bootloader、bootargs 和说明。镜像文件本机 SHA256 为 `161cacaf79ab7be7d94235046ab0b5b4108e32e5a950cae59ef3dfec9d61d431`；USB 包的校验文件另含构建时的绝对路径条目，故须分别核对镜像和源 rootfs。
- `artifacts/tf-card/` 有资源和 `MANIFEST.sha256`，本机清单校验已通过；`artifacts/releases/` 有打包发布文件。现有成品的生成状态与设备上的实际烧录状态仍需分别核对。
- 工程设计的 MV200 产物为 p7 rootfs 镜像、TF 资源包和可选 USB 启动盘。它依赖同批 4.4 内核和模块。重新构建时须按其文档固定子模块版本与目标板配置。
- SDK 当前 `out/hi3798mv200/hi3798mv2dmo/rootbox/` 中能看到 EmuELEC 文件；这说明工作树曾用于相关构建，不能仅凭目录内容判定现有 `emmc_image` 的系统身份或适合刷机。先重新生成并校验发布包，再标注版本。

## 当前 SDK 的普通 4.4 eMMC 包

`out/hi3798mv200/hi3798mv2dmo/image/emmc_image/` 另有 `rootfs_436M.ext4` 和独立的 `bootargs.bin`、`hi_kernel.bin`、XML。它是单独一套 436 MiB rootfs 布局，不能与上面的 512 MiB Debian 包混用。已有文件不应直接改名为 Debian 或 EmuELEC 发布版。

## 后续管理规则

1. Debian 4.4 从软件仓库生成基础镜像，再通过 overlay 和适配脚本重建，EmuELEC 通过其独立仓库重建；两者各自保存完整的一套内核、模块、bootargs、rootfs 和分区 XML。
2. 发布到单独目录，例如 `releases/hi3798mv200/debian-4.4/<版本>/` 与 `releases/hi3798mv200/emuelec-4.4/<版本>/`。发布目录只放经过校验的不可变产物、SHA256SUMS、源提交号、板型和刷写说明；`out/`、`build/`、`rootbox/` 保持为可重建的工作区。
3. 不在当前运行 6.12 的设备上试刷 4.4 整包。先备份对应 eMMC 分区与 bootargs，并核对 USB/eMMC 回退方案；只读盘点和离线重建可以先做。
4. 6.12 的内核及模块独立保存在 `out/hi3798mv200_6.12/`。旧 4.4 用户态可以继续使用，但内核模块必须与各自内核版本配套。

## 统一脚本（仅 4.4）

从 SDK 根目录运行 `python3 scripts/manage-44-images.py`，目标选 `debian` 或 `emuelec`：

```sh
python3 scripts/manage-44-images.py status debian
python3 scripts/manage-44-images.py status emuelec
python3 scripts/manage-44-images.py verify debian
python3 scripts/manage-44-images.py verify emuelec
python3 scripts/manage-44-images.py snapshot debian --name 20261028-inventory
python3 scripts/manage-44-images.py snapshot emuelec --name 20261028-inventory
```

`verify` 对 Debian 检查烧录包的校验清单；基础镜像存在时也核对其 SHA256，已删除时仍可按发布记录校验成品，对 EmuELEC 检查 p7、USB、TF 清单和应用发布包的 SHA256。`snapshot` 先校验，再复制到 `~/histb/releases/hi3798mv200/<系统>-4.4/<名称>/`，生成 `SHA256SUMS`；同名目录不会覆盖。EmuELEC 快照包含 TF 资源，但不含用户 BIOS/ROM。

重建命令：

```sh
python3 scripts/manage-44-images.py build debian
python3 scripts/manage-44-images.py build emuelec
```

Debian 新增从软件仓库制作基础镜像的方式：在外部工程执行
`sudo bash make-base.sh`，完成后在这里执行
`python3 scripts/manage-44-images.py build debian`。配置与权限要求见
`~/histb/debian-for-hi3798/docs/from-packages.md`。默认 `build debian` 使用新基础镜像，`--from-base` 保留为兼容参数。

Debian 调用外部工程的 `build.sh`（512 MiB、精简）；缺少提取树时先从生成的基础镜像提取。`--debian-repo` 或 `HISTB_DEBIAN_ROOT` 可指定工程路径。也可在外部工程直接执行 `bash build.sh`。EmuELEC 用固定 `HISTB_TARGET=mv200`、`HISTB_WORK_ROOT=~/histb`、`HISTB_SDK_ROOT=<当前 SDK>` 调用原工程 `build-flash-image.sh`，这是完整重建，需按原工程准备工具、空间和源码。EmuELEC 重建可能刷新 SDK 共用的 4.4 内核输出目录；Debian 自身的输出已在 SDK 外。每次重建后重新 `verify` 和 `snapshot`。脚本不提供烧录命令，也不会写入设备。
