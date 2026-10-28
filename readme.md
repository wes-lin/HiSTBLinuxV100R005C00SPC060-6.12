# HiSTB Linux 4.4 SDK

当前分支：`4.4-hi3798mv200`。Debian、EmuELEC、构建产物和发布包按独立目录管理，见 [4.4 系统构建说明](docs/legacy-44-systems.md)。

# Hi3798mv100 （Huawei ec6108v9 IPTV）Linux的编译 烧录 blog
本文记录了为华为机顶盒EC6108v9c（海思Hi3798mv100芯片）编译内核、烧录uboot以及刷入Ubuntu 22.04 rootfs的过程。
## 基本环境
目标板：IPTV退役的华为机顶盒EC6108v9c（ hisilicon Hi3798mv100 1G 8G emmc）
编译环境：Ubuntu 22.04
海思linux内核：HiSTBLinux 适用于hi3798mv100 mv200 
SDK: HiSTBLinuxV100R005C00SPC060

## 环境准备
https://github.com/zjkanjie/HiSTBLinuxV100R005C00SPC060
```
#切换到工作目录
cd HiSTBLinuxV100R005C00SPC060  #$SDK_path
#安装需要的编译工具，可以使用SDK带的shell脚本，也可以自己安装
sh server_install.sh
#or
apt-get install gcc make gettext bison flex bc zlib1g-dev libncurses5-dev lzma
#拷贝SDK中预先定义的
cp configs/hi3798mv100/hi3798mdmo1g_hi3798mv100_cfg.mak ./cfg.mak

source ./env.sh  #SDK各种环境变量
#按需修改编译的配置
make menuconfig
make build -j4 2>&1  | tee -a buildlog.txt
```

制成功后，在out/hi3798mv100可以找到编译好的fastboot-burn.bin、bootargs.bin、hi_kernel.bin，分别是uboot引导文件、uboot引导参数配置和linux内核。
## 使用HiTool烧录到eMMC
具体烧录方案可以搜索hitool教程。

## 高级编译
### 自定义linux内核
ARM平台内核配置文件采用defconfig格式，正确使用和保存deconfig的流程如下：

先执行了上面的编译一次 才有 linux-4.4.y 文件夹

source/kernel/linux-4.4.y/arch/arm/configs/hi3798mv100_defconfig 
cd source/kernel/linux-4.4.y/

1. 先备份hi3798mv100_defconfig
2. make ARCH=arm hi3798mv100_defconfig #从defconfig生成标准linux内核配置.config文件
3. make ARCH=arm menuconfig #修改内核配置，并保存
4. make ARCH=arm savedefconfig #重新生成defconfg文件
5. cp defconfig arch/arm/configs/hi3798mv100_defconfig  #复制defconfig文件到正确的位置。
6. make distclean #清理之前编译生产的文件
7. cd $SDK_path;make linux  #重新编译kernel

需关注的kernel编译参数 才能支持docker：

    打开devtmpfs,/dev 文件系统

    打开open by fhandle syscalls

    打开cgroup功能
    

## 刷机包-二进制文件
文件下载 release
fastboot-bin.bin  uboot分区包
bootargs.bin   uboot参数分区包
hi_kernel.bin  kernel分区包

rootfs_128m.ext  root根分区包
emmc_partitions.xml  刷机分区配置文件
如调整分区大小，需要重新生成bootargs.bin 和调整分区配置文件。
使用华为hi-tool,emmc烧录


根目录下 hi3798mv100_defconfig 是我配置好的 hi3798mv100 芯片的 支持Docker 的配置 替换到 /source/kernel/linux-4.4.y.patch 编译即可!

根目录下 bootargs_input.txt 是启动配置文件

## 重新编译启动配置
对于bootargs自定义，客户可以直接修改bootargs_xx.txt，然后使用命令“mkbootargs”生成bootargs。下面给出了一个演示：


`mkbootargs -s 64 -r bootargs.txt -o bootargs.bin`


## Hi3798MV200/MV200M（ARM64）的 Docker 内核配置

本工程当前 `cfg.mak` 使用 `CFG_HI_CPU_ARCH=arm64` 和
`CFG_HI_KERNEL_CFG=hi3798mv200_defconfig`。MV100 的 ARM32 配置不能直接覆盖此配置。
Docker 所需功能已添加到
`source/kernel/linux-4.4.y.patch/arch/arm64/configs/hi3798mv200_defconfig`，
并保留 HDMI framebuffer console 配置。

启用的功能包括 cgroup v1 控制器（cpu/cpuset/cpuacct/memory/pids/devices/freezer/blkio）、
namespaces、seccomp、POSIX mqueue、devtmpfs、多实例 devpts、OverlayFS、
veth/bridge、IPv4/IPv6 iptables 和 NAT，以及 IPVS/VXLAN/macvlan/ipvlan。
这些容器功能编入内核，无需另行加载对应模块。没有启用 swap 及 swap 限额统计。

在 SDK 根目录重新编译：

```bash
source ./env.sh
make linux -j4
# 内核改变后，同步本次构建的模块，保留 rootbox 的其他文件
cp -a out/hi3798mv200/hi3798mv2dmo/kmod/. out/hi3798mv200/hi3798mv2dmo/rootbox/kmod/
make extfs
```

刷入配套产物：

- `out/hi3798mv200/hi3798mv2dmo/image/emmc_image/hi_kernel.bin`
- `out/hi3798mv200/hi3798mv2dmo/image/emmc_image/rootfs_436M.ext4`

这里提供内核支持，rootfs 不包含 Docker 程序或 Docker 启动脚本。
用户自行安装与 ARM64/Linux 4.4 兼容的 Docker、containerd、runc 及 iptables。
不能仅根据内核配置推断任意新版运行时都兼容 Linux 4.4。

启动 Docker 前，需要由用户空间挂载 cgroup v1 控制器和 `/dev/pts`，
启用 IP forwarding；Docker 数据目录应放在空间充足的可写 ext4 分区，
当前 436 MiB 根分区不适合存放容器镜像。
本内核没有 `CONFIG_CGROUP_BPF`（较新内核的功能）；离线运行 Moby 的
check-config.sh 时，其 cgroup hierarchy 检查反映编译主机，不能作为目标板验证结果。

设备上可先检查：

```sh
uname -m                         # 应为 aarch64
zcat /proc/config.gz | grep -E 'CONFIG_(CGROUPS|MEMCG|SECCOMP|OVERLAY_FS|VETH|BRIDGE)='
cat /proc/cgroups
cat /proc/mounts | grep cgroup
```

安装并启动 Docker 后验证：

```sh
docker info
docker run --rm hello-world
docker run --rm --memory=64m --cpus=0.5 busybox sh -c 'echo container-ok'
```

参考：[Docker 二进制安装要求](https://docs.docker.com/engine/install/binaries/)、
[Moby 内核配置检查脚本](https://github.com/moby/moby/blob/v24.0.9/contrib/check-config.sh)。


### 精简 eMMC 分区布局

当前普通 eMMC 配置删除 deviceinfo/softwareinfo/loaderdb/loader/trustedcore
五个未使用的分区（共 52 MiB），将这部分容量加入 rootfs：
kernel 位于 14 MiB、大小 32 MiB；rootfs 位于 46 MiB、大小 436 MiB，
对应 `/dev/mmcblk0p7`。rootfs 末尾仍为 482 MiB，others 起点不变。
bootcmd 从 eMMC 扇区 `0x7000`（14 MiB / 512）读取 kernel。

这是实际布局变更。须按新的 XML 配套刷入 bootargs.bin、hi_kernel.bin 和
rootfs_436M.ext4；旧 rootfs 位于 98 MiB，不能原地套用新的启动参数。
刷入新 rootfs 会覆盖旧根分区数据，请先备份。此布局仅用于当前未启用
TEE/apploader 的普通 eMMC 配置，不适用于其他板型或 dongle 配置。


`make extfs` 现在使用 Python 3 和 e2fsprogs (`e2fsck`) 检查 sparse ext4。
SDK 旧版 make_ext4fs 在某些容量下生成的 inode 位图填充错误会在临时展开镜像上
自动修复并重新输出 sparse 镜像；校验失败时不会复制新镜像到 emmc_image。
