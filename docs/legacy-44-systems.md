# Linux 4.4 系统构建与目录管理

本分支只维护 SDK 4.4，Debian 与 EmuELEC 的用户态分别在独立 Git 仓库中维护。

```text
~/histb/
├── HiSTBLinuxV100R005C00SPC060-4.4/   # SDK，4.4-hi3798mv200 分支
├── debian-for-hi3798/                # Debian 制作脚本、配置、overlay
├── emuelec-for-hi3798/               # EmuELEC 制作工程
├── build/debian/                    # Debian 临时工作树
├── artifacts/                       # 可重建产物
│   ├── debian-base/                 # debootstrap 生成的基础镜像
│   ├── debian/                      # Debian HiTool 烧录包
│   ├── flash/                       # EmuELEC p8 sparse 镜像
│   ├── usb-boot/                    # EmuELEC USB 启动镜像
│   ├── tf-card/                     # EmuELEC TF 资源
│   └── releases/                    # EmuELEC 应用发布包
└── releases/hi3798mv200/             # 校验后的版本快照
    ├── debian-4.4/<版本>/
    └── emuelec-4.4/<版本>/
```

SDK 内的 `out/` 保存内核、模块、rootbox 和中间构建文件，不作为不可变发布目录。
旧的 `scripts/debian-hi3798mv200/` 已移到 Debian 仓库；SDK 不再保存其副本。
旧 `rootfs.img` 已删除，Debian 默认从软件仓库制作基础镜像。

## 构建入口

在本 SDK 根目录准备板级配置，按原 SDK 流程构建 4.4 内核与模块：

```sh
cp configs/hi3798mv200/hi3798mv2dmo_hi3798mv200_cfg.mak cfg.mak
source ./env.sh
make build -j8
```

首次制作 Debian 基础镜像，在 Debian 工程中执行：

```sh
cd ../debian-for-hi3798
sudo bash make-base.sh
```

依赖、软件包选择与镜像配置见 Debian 工程的 `README.md` 和 `docs/from-packages.md`。
返回 SDK 根目录后，统一管理两套系统：

```sh
python3 scripts/manage-44-images.py status debian
python3 scripts/manage-44-images.py status emuelec
python3 scripts/manage-44-images.py build debian
python3 scripts/manage-44-images.py build emuelec
python3 scripts/manage-44-images.py verify debian
python3 scripts/manage-44-images.py verify emuelec
python3 scripts/manage-44-images.py snapshot debian --name <版本>
python3 scripts/manage-44-images.py snapshot emuelec --name <版本>
```

脚本向外部工程传递 `HISTB_SDK_ROOT=<本 SDK>`、`HISTB_WORK_ROOT=~/histb`，
EmuELEC 固定使用 `HISTB_TARGET=mv200`。可用 `--work-root`、`--debian-repo`、
`--emuelec-repo` 指定其他位置。EmuELEC 首次构建所需子模块和工具按其工程说明准备。
新工作树的内核源码及 `out/` 不与其他 SDK 工作树共享，构建前需准备本树的 4.4 输出。

Debian 调用其 `build.sh` 生成 512 MiB 烧录包；EmuELEC 调用
`build-flash-image.sh`。`verify` 校验已有产物；`snapshot` 先校验再生成带
`SHA256SUMS` 的独立快照，同名目录不覆盖。管理脚本不执行烧录。

两套系统各自保存完整配套的内核、模块、bootargs 和分区描述。
Debian 的 512 MiB 镜像、SDK 普通 436 MiB 布局及 EmuELEC 的 p8 镜像不能混用。
eMMC p7 是 46 MiB 起 4 MiB 的 deviceinfo 分区；EmuELEC p8 镜像仅用于对应分区，不能作为整盘镜像写入 eMMC 起始位置。

## 可选 RTL8188FU 模块

使用已经编译好的 Hi3798MV200 ARM64 4.4 内核：

```sh
source ./env.sh
make rtl8188fu -j8
# 或独立调用
make -f rtl8188fu.mak -j8
```

默认输出到 `out/<soc>/<board>/obj64/optional/rtl8188fu/rtl8188fu.ko`，
可通过 `RTL8188FU_BUILD_DIR` 指定独立输出目录。目标会检查内核版本、
CFG80211 配置及 `Module.symvers`，不会将输出写入驱动源目录。
