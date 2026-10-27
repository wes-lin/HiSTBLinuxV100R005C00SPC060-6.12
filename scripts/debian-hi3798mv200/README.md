# Debian rootfs 的 Hi3798MV200/MV200M 适配

输入是仓库根目录的 `rootfs.img`：Debian 9.13、ARM64、systemd，原始容量 500 MiB。
适配使用当前 `4.4.35_hi3798mv2x` 内核和同一次构建的模块，烧写文件系统为 512 MiB，启动后自动扩到剩余 eMMC。

## 目录组织

- `rootfs/`：默认写入镜像的静态文件，相对路径与镜像内的绝对路径对应。
  例如 `rootfs/etc/removable-media.conf` 安装到 `/etc/removable-media.conf`。
- `extras/`：按需手动部署的工具及说明，不参与默认镜像构建。
- `README.md`：构建、烧录及上板检查说明，也随烧录包输出。

构建入口仍为 `scripts/adapt_debian_rootfs.py`。脚本遍历 `rootfs/` 安装普通文件，
`usr/local/sbin/`、`usr/sbin/` 和 `etc/update-motd.d/` 下文件权限为 `0755`，其他文件为 `0644`，
目录为 `0755`，不依赖主机检出时的权限。静态树暂不支持符号链接；
服务启用链接统一由构建脚本中的 `links` 定义。
内核模块、模块索引、内核配置、System.map、适配清单及基于原镜像修改的
`fstab` 继续由构建脚本生成，不放入静态树。

## 生成

在 SDK 根目录执行（主机需要 Python 3、e2fsprogs 和 kmod）：

```bash
source ./env.sh
mkdir -p out/hi3798mv200/hi3798mv2dmo/debian-rootfs
debugfs -R 'rdump / out/hi3798mv200/hi3798mv2dmo/debian-rootfs' rootfs.img
python3 scripts/adapt_debian_rootfs.py --size-mib 512 --slim
```

普通用户提取时可能看到 debugfs 的 chown 权限提示。提取目录用于查看和修改，
镜像生成通过复制原始 ext4 再注入适配文件，保留原文件的 UID/GID、权限及链接；
不需要 sudo、挂载或 chroot，也不会执行目标板二进制。
此脚本仅注入下面列出的适配内容，任意手工修改提取目录不会自动打进镜像。
修改驱动启动行为请编辑 `rootfs/` 下对应文件后重新运行适配脚本。

`--slim` 只清理 APT 下载和索引缓存、未使用的语言翻译、普通文档及 man/info
手册。保留中文、英文、C/POSIX，保留 `/usr/lib/locale` 的运行时 locale 数据、
版权/许可证文件及海思适配记录。已安装软件包和服务配置保持不变。
之后使用 apt 安装软件前需先运行 `apt update`；安装或升级软件可能重新生成
缓存、翻译和文档。省略 `--slim` 可从原始镜像重新生成未精简的适配镜像。

输出：

- `out/hi3798mv200/hi3798mv2dmo/debian-rootfs/`：适配后的可查看文件树。
- `out/hi3798mv200/hi3798mv2dmo/debian-rootfs-adapted.img`：可用 debugfs 修改的 raw ext4。
- `out/hi3798mv200/hi3798mv2dmo/image/debian_image/`：独立的 HiTool 烧录包和校验清单。

原始 `rootfs.img` 和 SDK 的 `emmc_image` 烧录包保持原样。

## 适配内容

- 将 `modules.order` 列出的本次 ARM64 内核模块装入 `/lib/modules/4.4.35_hi3798mv2x/kernel/`，
  校验 ELF 架构和 vermagic，并生成 `modules.dep` 等索引。
- `hisilicon-modules.service` 在 udev 启动及根文件系统重挂载后、sysinit 完成前，
  按 SDK 的运行时依赖顺序加载海思驱动。显示链上的必需模块失败时服务报错，
  其余模块失败会记录日志后继续。仅有 ELF 的 depends 列表不足以替代此顺序。
- 保留 Debian 的 systemd、udev、libc、DHCP 网络和账户设置；不复制 SDK 的
  BusyBox、旧 udev、动态库及系统级调优脚本。
- tty1 在海思服务运行后显示 HDMI 登录提示；额外启用 ttyAMA0 串口登录。
  HDMI 启用仍依赖配套内核的 fbcon 和 `console=tty0`。
- 添加 framebuffer 的 video 组权限；`/dev` 由内核 devtmpfs 和 Debian udev 管理。
- `/etc/fstab` 明确根分区 `/dev/mmcblk0p7`；启用适配后的首次启动扩容服务。
  它检查 rootfs 为 ext4、起点为 46 MiB、分区至少 512 MiB 且覆盖剩余 eMMC，在根文件系统
  重挂载为可写后运行 `resize2fs`，仅扩展文件系统，不运行 fdisk 或改变分区边界。
  成功后记录当前分区大小，再次启动跳过；分区容量变化后会重新检查和扩容。
  原 unit 备份到 `/usr/share/doc/hisilicon/resize2fs.service.original`。
- 不混入旧的预编译 `fusion.ko`、`tntfs.ko`，也不安装 Docker 程序。
- 在 `/boot/` 保存本次内核配置及 System.map，适配清单保存在
  `/usr/share/doc/hisilicon/adaptation.json`。

## 烧录

用 **debian_image 中的** `emmc_partitions.xml`，配套刷入 `bootargs.bin`、
`hi_kernel.bin`、`rootfs_debian_512M.ext4`。XML 中 rootfs 的 512 MiB 长度用于
烧写小镜像；运行时分区由 bootargs 的 `blkdevparts` 决定：

```text
1M(boot),1M(bootargs),4M(baseparam),4M(pqparam),4M(logo),32M(kernel),-(rootfs)
```

rootfs 从 46 MiB 延伸到 eMMC 末尾，不再单独保留 others 分区。
启动后扩容服务将 512 MiB 文件系统扩到该分区大小，无需 fdisk 或修改 MBR/GPT。
8 GB 设备的实际容量由硬件报告，扣除前 46 MiB 后由根文件系统使用。

此布局会将原 others 区域用于 rootfs，启用前备份其中需要保留的数据。
必须刷入本目录新生成的 `bootargs.bin`；旧的 `512M(rootfs),-(others)` 参数
无法自动扩满 eMMC。

本适配提供 framebuffer 内核日志和文本登录，不安装桌面或视频播放器。
HDMI 输出模式沿用 fastboot/baseparam 的显示初始化。

## 上板检查

```sh
uname -r
systemctl status hisilicon-modules.service
systemctl status resize2fs.service
journalctl -b -u hisilicon-modules.service
lsmod
cat /sys/class/graphics/fb0/name
systemctl status getty@tty1.service serial-getty@ttyAMA0.service
df -h /
cat /proc/cgroups
```

离线检查不能验证实际 HDMI 握手或板载外设，仍需上板启动确认。

镜像中的全零块使用 sparse FILL 显式写零，不使用 DONT_CARE。
海思烧录实现会跳过 DONT_CARE 并保留旧分区内容，不能用它表示文件中的零数据。

Debian 网络：内核关闭 `CONFIG_ANDROID_PARANOID_NETWORK`，取消 Android GID 3003 限制。
默认网关和 DNS 保持原 Debian 配置。
修改内核后执行 `source ./env.sh`、`make linux -j$(nproc)`。
生成的内核位于 `out/hi3798mv200/hi3798mv2dmo/image/emmc_image/hi_kernel.bin`，
此配置修改只需烧入新的内核，无需重新打包 rootfs 或修改 bootargs。

## TF 卡和 USB 存储自动挂载

适配脚本会安装 `removable-media`、配置文件、udev 规则和两个 systemd 服务，
启用 `removable-media-scan.service`。生成新镜像并烧写后生效；
修改模板不会自动更新正在运行的设备。

- 开机补扫已存在的设备；运行中由 udev 的 add/change 事件触发设备实例服务。
- TF 根据 sysfs 的 SD 类型识别，USB 根据 udev 的总线类型识别。系统 eMMC 不匹配。
- 仅挂载存在文件系统的设备，多分区分别挂载；整盘格式也支持，但有分区时跳过整盘。
- 默认目录 `/mnt/media/<文件系统UUID>`，不依赖 mmcblk/sd 编号和插入顺序。
  无 UUID 时使用设备序列号/物理路径与分区号的摘要；UUID 冲突时追加设备摘要。
  无 UUID 的介质在更换接口或缺少序列号时可能改变路径。
- 已有挂载不会重复接管；目的目录非空或为符号链接时拒绝覆盖。
- 各实例通过锁串行执行。挂载失败最多尝试三次，并记录到 journal，不阻塞系统启动。
- 服务绑定设备生命周期；拔出时卸载，设备已经移除且普通卸载失败时才使用延迟卸载。
  写入中直接拔出仍可能损坏数据。正常弹出应先关闭播放器等使用者，再执行
  `systemctl stop removable-media@<设备名>.service`，确认成功后拔出。
- 不自动格式化或修复文件系统。挂载默认读写，并使用 nosuid,nodev,noexec,noatime。

根文件系统只需已有的 Bash、udev 和 util-linux/coreutils，不引入 Python。
FAT32、ext2/3/4 可直接使用。原始 rootfs.img **没有** exFAT、NTFS 用户态工具，
要支持这两种格式，应先在 Debian 根系统中安装 `exfat-fuse exfat-utils ntfs-3g`，
并将安装后的根系统作为新的适配输入；适配脚本不会从主机或运行设备复制动态库。
缺少工具时对应卷会报明确错误，其他卷正常挂载。
`adaptation.json` 中记录镜像内是否含有对应挂载工具。

配置 `/etc/removable-media.conf` 可调整根目录、文件系统白名单、只读模式，以及
FAT/exFAT/NTFS 的 UID/GID/umask。此文件由 root 加载，必须仅 root 可写；
ext 系列保留盘内的所有者和权限。修改后需要卸载并重新挂载对应设备。

此适配不会修改播放器数据库或搬动卡内文件。

检查命令：

```bash
lsblk -f
systemctl status removable-media-scan.service
systemctl status 'removable-media@*.service'
journalctl -u 'removable-media@*' -b
findmnt -r | grep /mnt/media/
# 为部署规则前已经插入的设备重新补扫：
systemctl restart removable-media-scan.service
```

### Docker 数据位于 TF 卡时

可选工具和部署说明见 [extras/docker-media/](extras/docker-media/README.md)，不默认写入镜像。

## 登录 Logo 和欢迎信息

- `rootfs/etc/banner.txt`：Debian ASCII 字符 Logo。
- `rootfs/etc/update-motd.d/60-welcome`：以黄色显示 Logo，并输出板卡、CPU、系统版本、
  存储、内存、运行时间、eth0 的 IP/MAC 和温度。

内核信息沿用原始 Debian 的 `/etc/update-motd.d/10-uname`，不在模板中重复维护。
登录时由 Debian 现有的 PAM MOTD 配置调用。适配脚本自动将这些文件写入镜像，
并将 `update-motd.d/` 下的脚本安装为 `0755`。修改后重新生成镜像并烧写，
或手动将文件部署到设备上的相同路径。

这些文件保留现有 rootfs 的内容；设备信息依赖海思 `/proc` 节点、eMMC 布局和 eth0，
不同硬件或接口名称可能需要调整 `60-welcome`。

## RTL8188FTV USB Wi-Fi（可选）

板载 USB ID 为 `0bda:f179` 时，可使用 SDK 自带 RTL8188FU 驱动。
在完成前述内核构建和 rootfs 提取后，执行：

```bash
source ./env.sh
python3 scripts/adapt_debian_rootfs.py --size-mib 512 --slim --with-rtl8188fu
```

此选项调用本目录的 `build-rtl8188fu.sh`，在临时目录中编译原驱动源码，
使用当前 ARM64 内核构建产物，不修改 SDK 的 Wi-Fi 总开关或原驱动目录。
内核需已构建 `CONFIG_CFG80211=m`。驱动经 ARM64/vermagic 校验后安装到
`/lib/modules/4.4.35_hi3798mv2x/kernel/drivers/net/wireless/rtl8188fu/rtl8188fu.ko`，
与现有模块一起生成依赖和 USB alias 索引，并记录到适配清单。
启动或插入设备时，Debian udev 根据 USB ID 自动加载驱动及 cfg80211 依赖。
省略该选项不会额外安装此驱动。

烧写新镜像后检查：

```sh
lsmod | grep -E 'rtl8188fu|cfg80211'
# 如未自动加载，手动加载并检查日志：
modprobe rtl8188fu
dmesg | tail -n 80
ip link
ip link set wlan0 up
iw dev wlan0 scan
```

接口名以 `ip link` 为准，扫描命令需要设备装有 `iw`。
此步骤仅安装驱动；连接热点和 DHCP 需通过 Debian 的网络配置另行设置。
该驱动已通过 ARM64 编译，仍需设备验证加载、扫描及连接。

## 播放器的系统依赖和 ALSA 输出

基础 Debian 镜像不包含完整播放器插件。安装 qt-player 后需要安装
`gstreamer1.0-tools gstreamer1.0-plugins-base gstreamer1.0-plugins-good
 gstreamer1.0-plugins-bad gstreamer1.0-alsa gstreamer1.0-libav`。
缺少这些运行时插件，即使播放器私有 ELF 依赖检查通过，也可能立即播放失败。

当 SDK 配置启用 `CFG_HI_SND_ALSA_AO_SUPPORT=y` 时，适配脚本选用单独构建的
`obj64/source/msp/drv/aiao/aiao_v1_1/hi_aiao.ko`，检查其包含 `AO_ALSA_ModInit`，
再沿用原有架构和 vermagic 校验。内核构建目录中较早生成的同名模块可能不包含 ALSA。
启动后 `cat /proc/asound/cards` 应显示 `HISI-AIAO`，仅出现 USB 遥控器录音声卡不足以播放声音。
