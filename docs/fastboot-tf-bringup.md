# Hi3798MV200 fastboot TF 接入（实验版本）

本版本为当前 SDK fastboot 增加板载 TF/SDIO0 的手动访问能力。
目标设备为 Hi3798MV200，后续加载的系统为 Linux 6.12；fastboot 本身独立编译。
尚未上板验证，不能据此声称 TF 启动成功。启动环境、自动 bootcmd 和 TF 卡内容未修改。

## 实现

- 保留 eMMC 为设备 0，仅在运行时芯片 ID 为 MV200 时注册 TF 为设备 1。
- 注册不访问 TF 寄存器；执行 TF 初始化时才配置 SDIO0。
- TF 使用控制器 `0xf9820000`、CRG `0xf8a2209c`、LDO `0xf8a2011c`、引脚组 `0xf8a210c0`。
- 使用 3.3V、25MHz、4bit；识别阶段从低速/1bit 开始，不启用 UHS、1.8V、HS200/HS400 或调谐。
- TF 初始化走 CMD8/ACMD41；禁止失败后回退到 eMMC CMD1。
- TF 时钟与引脚路径不调用 eMMC 专用时序函数。DMA 描述符环沿用现有同步串行请求机制。
- 在移交内核前复位已访问过的 TF 控制器并清除 DMA 描述符地址，保留卡供电。
- 修复重复调用 `mmc_initialize()` 清空设备链表的问题。
- `struct mmc` 的新字段追加在末尾，保留当前 SDK 产品库读取的原有字段偏移。

寄存器依据为 SDK 4.4 的 `himci_hi3798mv2x.c`、SD 设备树，以及本项目已验证的 6.12 TF 配置。
冷启动供电、卡检测、引脚复用、DMA/FIFO 行为仍需上板核实。

## 构建

从 SDK 根目录执行：

```sh
source ./env.sh
make -C source/boot SDK_DIR="$PWD" \
  O="$PWD/out/hi3798mv200_6.12/fastboot-tf" prepare
make -C source/boot SDK_DIR="$PWD" \
  O="$PWD/out/hi3798mv200_6.12/fastboot-tf" \
  LIBSPRODUCT="$PWD/out/hi3798mv200/hi3798mv2dmo/obj/source/boot/product/libproduct.a" \
  -o product -j4 fastboot
```

这里仅跳过产品库重编译，链接本 SDK 已生成的 `libproduct.a`；保留 `cfg.mak` 的产品功能和 DDR 配置。
`-o product` 告诉 make 复用已有产品库；前一步 `prepare` 负责生成完整配置。
不要清空 `CFG_HI_BUILD_WITH_PRODUCT` 或 `CONFIG_PRODUCT_WITH_BOOT`，它们会同时关闭产品功能配置。
产物为 `out/hi3798mv200_6.12/fastboot-tf/fastboot/fastboot-burn.bin`。

## 本机验证

```sh
python3 scripts/tests/fastboot-tf-test.py
git diff --check
```

主机测试编译实际 `mmc_init()` / `mmc_initialize()` 函数和 TF 寄存器辅助代码，模拟协议返回值及 MMIO。
覆盖 eMMC/SD 分流、初始化失败、重复初始化、TF 操作不访问 eMMC 寄存器，以及移交前停止 DMA。
这些检查不能代替真实硬件读卡。

## 上板验证顺序

先准备串口和可恢复的原 fastboot 备份。本文不提供未经现场核对的烧写分区命令。
在确认使用本版本后，中断自动启动，先执行只读检查：

```text
mmc list
mmc rescan 1
mmcinfo 1
```

预期设备 0 是原 eMMC、设备 1 名为 `hi3798mv200 TF`。注意 SDK 原有的
`mmcinfo` 和 `mmc rescan` 命令没有可靠透传初始化错误，须检查日志和真实读卡结果。
TF 有 FAT 第一分区和测试内核文件时，可使用现有 USB 启动相同的加载地址：

```text
fatls mmc 1:1
fatload mmc 1:1 0x1FFFFC0 HIKERNEL.BIN
crc32 0x1FFFFC0 ${filesize}
```

先与主机文件校验值核对，再检查 eMMC 和 USB 原启动路径，以及无卡/坏卡时的返回情况。
当前已有的媒体 TF 卡曾使用 ext4 第一分区；不能直接套用 FAT 命令，更不要为测试格式化用户卡。
若要真正从 TF 启动，还需单独准备合适的分区和系统、检查该内核的 initramfs 根设备选择，
验证手动启动后再加入自动 bootcmd。当前未实施这部分。

## 本次构建结果（2026-11-06）

完整交叉编译、链接与打包成功。最终镜像 864256 字节，SHA256：

```text
05283ac347cfea040c6d0cd7d67bfbd9aa6d71f9ebfd7240b8e9df8272d79a66
```

生成的功能宏与 SDK 原构建配置一致（仅 boot register 文件绝对路径不同）。
链接符号中已确认 TF shutdown/状态及产品 Flash 接口存在。
主机协议/MMIO 测试和 `git diff --check` 通过；SDK 原有编译警告仍存在。
未烧写设备、未修改启动环境、未写入 TF 卡。下一阶段为串口下实际识卡和文件校验。

## 2026-11-08 首次上板与诊断 v2

用户串口反馈：`mmc list` 可看到 TF 设备 1，但 `mmc rescan 1` 无输出，
`mmcinfo 1` 的 CID、容量、块长均为零。设备 0 的 eMMC 仍正确识别为
8GTF4、7818182656 字节、8bit。该结果仅证明设备注册成功，TF 初始化失败。

诊断 v2 修正 `mmcinfo`、`mmc rescan` 的错误返回与提示，避免继续输出无效卡信息。
增加 TF 初始化前后的 CRG/LDO/CDETECT/VERID，以及命令错误、CMD8、ACMD41、
初始化失败阶段日志。成功的 CMD55/ACMD41 轮询不逐条打印，避免大量串口输出干扰时序。
本版未绕过卡检测，未改变电压/时钟方案；先确认失败阶段再修硬件初始化。

诊断镜像独立保存在：
`out/hi3798mv200_6.12/fastboot-tf-diag-v2/fastboot/fastboot-burn.bin`。
构建方法沿用上文，将输出目录替换为 `fastboot-tf-diag-v2`。
部署后执行 `mmc list`、`mmc rescan 1`、`mmcinfo 1`，保存完整串口输出。

## 2026-11-08 诊断 v3：保留引脚复用

v2 上板：CDETECT=0、VERID=0x5342290a，PWREN=1、UHS_REG=0，
CMD0 完成，但 CMD8/CMD55 返回 -19，RINTSTS=0x104（命令完成 + 响应超时）。
CMD0 不需要卡响应，所以不能据此认为卡通信成功。

用户重启后、未执行 TF 初始化时的引脚值：

```text
f8a210c0: 00000f31 00000173 00000173 000001d3
f8a210d0: 00000173 00000173 00000173 00000130
```

v2 初始化后对应 CLK/CMD/DATA 变为 0x150/0x1d0，说明驱动错误地将
boot-reg 设置的复用功能 3 清成了 0。SDK 原始 Linux SD 驱动仅调整驱动强度/转换速率，
保留复用位。v3 改为保留复用位，并增加主机回归断言，检查功能 3 及其他无关位不变。
这是已确认的初始化代码错误；是否完全解释响应超时仍需 v3 上板验证。

新产物目录：`out/hi3798mv200_6.12/fastboot-tf-diag-v3/fastboot/`。
测试仍执行 `mmc list`、`mmc rescan 1`、`mmcinfo 1`。可追加读取
`md.l 0xf8a210c0 8`，确认 CLK/CMD/DATA 低两位仍为 3。

## 2026-11-08 诊断 v4：修复 SD 数据接收缓冲区

v3 上板已收到 CMD8 回显 0x1aa，ACMD41、CMD2/3/9/7/51 成功；
随后触发 data abort，LR=0x00c0dac8，复位并重新从 eMMC 启动。
该现象不是 rescan 正常返回后继续自动启动。
符号定位落在 `hi_mci_request()` 读数据后的处理位置。

SDK `ALLOC_CACHE_ALIGN_BUFFER` 声明的是指向对齐内存的指针。
原 `sd_change_freq()` 使用 `data.dest = (char *)&scr`，将栈上指针变量的
地址交给 DMA，CMD51 的 8 字节传输因此覆盖栈。另有两处 SD switch 状态缓冲区
同样错误使用 `&switch_status`。v4 将三处都改为传入缓冲区指针本身。

新增 `python3 scripts/tests/fastboot-sd-buffer-test.py`，编译真实 SD SCR/switch
路径，模拟 DMA 写入，验证对齐缓冲区及默认速率/高速两条路径。
修复版通过；将旧 SCR 写法注入测试副本后，对齐断言失败，证明能检出该回归。
原 TF 协议和引脚复用回归也通过。实际卡读取稳定性仍需上板确认。

v4 产物目录：`out/hi3798mv200_6.12/fastboot-tf-diag-v4/fastboot/`。
更新后执行 `mmc rescan 1`、`mmcinfo 1`，确认命令返回提示符、卡容量及总线宽度。

## 2026-11-08 v4 实卡读取核对

用户 fastboot 上板：SD32G、31267487744 字节、25MHz、4bit，rescan 返回 0。
单块读取 LBA0/1 成功，保护 MBR 及 EFI PART 签名正确；读取 LBA0 起 8 扇区两次，
均为 `8 blocks read: OK`，CRC32=789633a0。
随后通过 SSH 在 Linux 确认 `/dev/mmcblk1` 为 SD/SD32G、61069312 扇区，
只读读取前 4096 字节：前 512 字节 CRC32=78395aab、前 4096 字节 CRC32=789633a0，
两者均与 fastboot 结果匹配。未写入或格式化卡。
证据：`out/hi3798mv200_6.12/fastboot-tf-diag-v4/linux-readback/`。
此结论覆盖卡识别与已测试区域的单/多块读取；尚未验证 FAT 文件加载、整镜像加载或 TF 系统启动。

## 2026-11-08 用户授权重新格式化当前 TF

在用户明确要求使用当前 TF 并格式化后，确认目标 `/dev/mmcblk1` 为 SD32G、
61069312 扇区，根系统为 eMMC `/dev/mmcblk0p7`，停止 TF 自动挂载并重新分区。
新建 DOS/MBR：p1 从 LBA2048 开始，1048576 扇区（512MiB），FAT32/TFBOOT；
p2 从 LBA1050624 开始使用剩余空间，ext4/TFROOT。旧文件已由此次格式化清除。

板上缺少 mkfs.vfat，采用主机 mkfs.vfat 制作文件系统后写入目标分区。
当前 Linux 内核 FAT 挂载报告 cp437 缺失，因此用主机 mtools 将 eMMC p6 的
32MiB 完整分区副本作为 HIKERNEL.BIN 写入 FAT，再写回卡；未改写 eMMC 或启动环境。
FAT fsck 检查通过，已写入区域 34623488 字节逐字节读回一致。
HIKERNEL.BIN 长 33554432（0x2000000）字节，CRC32=d5f63ced，
SHA256=6b2a47fcbc577af0e5917aeddf312252453082d0f03828177aa152ef137fe2ea。
TFROOT 分区为空，未部署完整根系统。临时自动挂载屏蔽在结束时撤销。
下一步 fastboot 执行 fatls/fatload 与上述文件 CRC 核对；不要依赖旧 GPT 扇区 CRC。
证据和主机工具位于 `out/hi3798mv200_6.12/fastboot-tf-diag-v4/tf-format/`。

## 2026-11-08 诊断 v5：接通 MMC 文件系统接口

当前 TF 已有 MBR/FAT32 分区及 HIKERNEL.BIN，但 v4 `fatls mmc 1:1` 返回
`Invalid boot device`。源码确认该错误发生在 `get_dev("mmc", 1)` 返回空时，
尚未进入分区或 FAT 检查。MV200 配置只启用 CONFIG_GENERIC_MMC/CONFIG_CMD_MMC，
未启用 `disk/part.c` 块设备表所需的 CONFIG_MMC，因此 FAT 框架没有 MMC 接口。
此外原 mmc_get_dev 直接返回描述符，没有初始化卡或调用 init_part 探测分区表。

v5 增加 CONFIG_MMC，并在 mmc_get_dev 中先初始化设备，失败则返回空，
成功后探测分区表再返回描述符。增加主机测试覆盖未知设备、初始化失败和成功后的分区探测。
原 raw MMC 读卡、引脚复用、SD 缓冲区回归继续保留。无需重新格式化 TF。
产物：`out/hi3798mv200_6.12/fastboot-tf-diag-v5/fastboot/fastboot-burn.bin`。
上板执行 fatls/fatload，目标 HIKERNEL.BIN 33554432 字节、CRC32=d5f63ced。

v5 最终构建/链接及主机测试通过。正常块读 CMD16/17/18/12/13 日志已压缩，
错误日志保留，以免加载 32MiB 文件时串口输出成为瓶颈。
最终镜像 864768 字节，SHA256：
`b2624926ca04143384b09adc7af044861dafbf98bd968f0fddc5180ef875ed14`。

## 2026-11-08 诊断 v6：限制 TF 单次读取为 64KiB

v5 实卡 FAT 目录成功列出 33554432 字节 HIKERNEL.BIN，但完整加载在 CMD18
LBA0x1028 等待数据完成超时（RINTSTS=0x24）。随后用户限制 fatload 长度测试：
4KiB 成功，CRC32=f5f47e98；64KiB 成功，CRC32=ceef3269，均与源文件一致。
当前 SDK 原读取循环单次上限为 65535 扇区，接近 32MiB，超过已验证的 TF 事务长度。
尚未确定大事务超时的硬件根因。

v6 只对 sd_only 设备将单次上限改为 128 扇区（512 字节块时为 64KiB），
完整文件由多个 CMD18/CMD12 事务连续读取；eMMC 保留原 65535 扇区上限。
新增 `python3 scripts/tests/fastboot-sd-read-test.py`，执行真实 mmc_mbread 循环，
检查 0/1/8/128/129/256/65536/65539 块的分批、地址连续性、尾块、错误处理和 eMMC 上限。
主机测试通过不能替代实卡完整文件校验。
新镜像目录：`out/hi3798mv200_6.12/fastboot-tf-diag-v6/fastboot/`。
上板重新加载完整 HIKERNEL.BIN，要求读出 33554432 字节且 CRC32=d5f63ced。

v6 最终构建/链接通过，镜像 864768 字节，SHA256：
`506bdc8d53356d9a1f543b2b0b745177091108c295f8933438548f67c1835620`。

## 2026-11-08 v6 完整文件与手动启动通过

用户在 fastboot 下执行 `fatload mmc 1:1 0x1FFFFC0 HIKERNEL.BIN`，
完整读取 33554432 字节，`crc32 0x1FFFFC0 2000000` 得到 d5f63ced，
与源文件一致，验证了分批读取完整内核。
确认 bootargs 的 root=/dev/mmcblk0p7 后，执行 `bootm 0x1FFFFC0`。
日志确认 FIP 解析、BL31 跳转及 Linux 6.12 启动成功。
Debian 登录后用户执行 uname -r 得到 6.12.0-20261105，findmnt / 显示
/dev/mmcblk0p7、ext4、rw,noatime。

结论：该设备上 v6 的“TF 加载内核 → eMMC 根系统”手动启动路径验证通过。
TF 独立根系统、自动 USB→TF→eMMC 顺序、冷启动反复测试尚未验证；
本次没有保存新 bootcmd，TFROOT 分区仍为空。

## 2026-11-08 TF 内核文件调整为固定 16MiB

用户要求替换后固定为 16MiB。核对真实 FIP ToC：BL31 在 0x88，
BL33 在 0x200000、长度 0xc71f14，所需末尾为 0xe71f14。
SDK dump_toc 显示的连续 offset 是计算展示值，不能据此截断真实文件。
保留全部有效数据与内部偏移，将末尾补零至 16777216（0x1000000）字节。
CRC32=ff33deb0，SHA256=11836c1cc9c60f97805dc2ef7e1fcb6a10e38a7816e4690b20c72e613a294ab3。

用户插回 TF 后，通过 SSH 确认 SD32G、61069312 扇区、TFBOOT 512MiB。
先备份完整 FAT 分区，再将旧 HIKERNEL.BIN 重命名为 HIKERNEL.BAK（33554432 字节），
写入新的 HIKERNEL.BIN（16777216 字节）。FAT fsck 通过，全部修改区间读回逐字节一致。
临时自动挂载屏蔽已撤销；eMMC 未改动。该 16MiB 文件的 fastboot 加载/CRC/启动尚待上板测试。
本机证据：`out/hi3798mv200_6.12/fastboot-tf-diag-v6/kernel-16MiB/replace-20261108-221756/`。

## 2026-11-08 诊断 v7：实际切换至 SD 25MHz 时钟

用户反馈 TF 加载明显慢于 USB。复查 SDK mmc_startup：SD 分支完成总线宽度设置后
只写 tran_speed=25000000/50000000，没有调用 mmc_set_clock；eMMC 分支有该调用。
因此之前 mmcinfo 的 Tran Speed=25000000 只是字段值，不能证明实际时钟达到 25MHz。
v4 原始块读日志 CLKDIV=0x20，TF 源时钟 25MHz，实际卡时钟为
25000000/(2*32)=390625Hz，仍为识别阶段低速。先前记录的 25MHz 是目标配置，
v1-v6 的成功加载并未验证实际运行在目标频率。

v7 在 SD 成功协商后调用 mmc_set_clock，将实际时钟切到主机支持的速率，
TF 当前上限仍为 25MHz，保留 v6 64KiB 分批读取以单独验证时钟改动。
新增 TF clock 日志打印 requested/source/divider/actual，预期 divider=0、actual=25000000。
新增 fastboot-sd-clock-test.py，执行实际 SD 分支与时钟设置函数，验证协商后应用时钟、
主机上限及总线宽度设置失败时不继续提速。所有主机回归测试通过。
大事务超时可能与原低速下所需时间超过轮询超时有关，但尚未实测证实。
新版本的加载耗时、CRC 和启动仍需上板验证；理论时钟提升不等于相同比例实际提速。
镜像目录：`out/hi3798mv200_6.12/fastboot-tf-diag-v7/fastboot/`。
TF 当前内核为 16MiB，CRC32=ff33deb0，更新 fastboot 后无需改卡。

## 2026-11-08 恢复 TF 原始 32MiB 内核

用户反馈 v7 加载明显变快，随后要求恢复原始大小。
连接 Debian 并确认 TF 身份后，读取 FAT 元数据及 HIKERNEL.BAK 的完整内容，
核对其 33554432 字节、CRC32=d5f63ced、SHA256 与原始源文件一致。
将当前 16MiB HIKERNEL.BIN 保留为 HIK16M.BAK，将原 HIKERNEL.BAK 恢复为 HIKERNEL.BIN。
仅修改 FAT 根目录的一个扇区（分区内偏移 1064960），未重写文件数据或 eMMC。
元数据和完整 32MiB 内容再次读回一致，临时自动挂载屏蔽已撤销。
当前 TF：HIKERNEL.BIN=33554432 字节，HIK16M.BAK=16777216 字节。

## 2026-11-08 部署 debian-for-hi3798 根系统到 TF

用户指定 `\\wsl.localhost\Ubuntu-22.04\home\wesl\histb\debian-for-hi3798`。
该目录是 Debian 构建工程，使用其已生成 raw 根镜像
`/home/wesl/histb/build/debian/rootfs-adapted.img`（512MiB，Debian 12.15）。
镜像原配置为 6.12.0-histb、eMMC 根；部署到 `/dev/mmcblk1p2` 后：

- 离线扩容到全部 7502336 个 4KiB 块，实际可用约 27GiB。
- TFROOT UUID 改为 `0da841d3-9420-4205-944e-b9ca9af45049`，避免与镜像或 eMMC 标识冲突。
- fstab 的根指向该 UUID，FAT 第一分区挂载至 `/boot/tf`，带 nofail、iocharset=utf8。
- 保留工程自身系统，额外安装当前板上 6.12.0-20261105 的匹配模块和固件，执行 depmod。
- 禁用该镜像中仅支持 eMMC 的 resize2fs.service；TF 已离线扩容。
- 保留同一物理设备的 SSH host keys 和授权公钥，chroot 检查 Debian shell/init、sshd 配置及模块依赖通过。
- `/etc/histb-tf-root` 记录来源、根设备与内核版本。

旧 initramfs 固定 ROOTDEV=/dev/mmcblk0p7。修改 runtime/init，按命令行 root=/dev/...
选择根设备，无 root= 时保留 eMMC 默认。实际 AArch64 BusyBox 测试覆盖 TF、eMMC、USB、
重复 root= 和错误输入。initramfs 构建支持独立输出目录。
从原 #19 内核输出复制独立构建，保留 release=6.12.0-20261105（make 需传 LOCALVERSION=），
仅更换 initramfs，并内建 cp437/ASCII/UTF8，解决当前 FAT 挂载缺字符集。
原内核所有导出符号 CRC 未改变；uImage header/data CRC、DTB 放置和实际嵌入 /init 校验通过。

新 FIP 保留原 BL31 和 DTB，HIKERNEL.BIN 仍填充到 32MiB。
CRC32=6c18de46，SHA256=652cf47c9026b2f44e8fc26d38c70e095cf2ed9fd5e09163867e40a29412cd2a。
已替换 TF 第一分区的 HIKERNEL.BIN，完整读回一致，FAT 元数据不变。
原文件备份在 `out/hi3798mv200_6.12/tf-debian-root-20261108/HIKERNEL-before-tf-root.BIN`。
该目录还包含根镜像来源清单、内核构建输出、配置脚本和安装校验结果。

所有 TF 挂载已正常卸载，临时自动挂载屏蔽已撤销。eMMC 内核、根系统及保存的启动环境未修改。
当前自动 TF 分支仍使用 bootargs_emmc，故仍会进入 eMMC 根系统。
需先手动将 bootargs 的 root 改为 /dev/mmcblk1p2，加载新 TF 内核并验证；
成功后才将 TF 分支改用独立 bootargs_tf 并保存环境。
