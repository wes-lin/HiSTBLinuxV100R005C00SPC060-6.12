# Hi3798MV200 适配 Linux 6.12 移植任务清单

> 2026-11-04归档说明：早期媒体验证源码和配套构建脚本已移至 `scripts/archive/media612/`；本文相关路径已更新，历史验证结论保持原样。

> 更新时间：2026-10-27
> 目标：把 HiSTBLinuxV100R005C00SPC060-6.12 的内核从 Linux 4.4.35 升级到 Linux 6.12，
> 第一阶段先做到 **上电 → fastboot → ATF → Linux 6.12 → initramfs shell**。

---

## 零、当前结论速览

| 项目     | 结论                                                                                                                                                                 |
| -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 目标架构 | **ARM64 / AArch64**（Cortex-A53，厂商 4.4 内核与 rootfs 也都是 64 位）                                                                                               |
| 编译状态 | ✅ `Image` + `dtb` + `uImage` + FIP（`hi_kernel.bin`）全部构建通过                                                                                                   |
| 结构校验 | ✅ 镜像架构、uImage 头、FIP ToC、附加 DTB 位置、initramfs 内容均已逐项校验                                                                                           |
| 上板状态 | ⚠️ **已上板**：fastboot → ATF BL31 → 跳转 BL33 均成功，但首版内核无任何输出；根因已定位为「DTB 落在内核 BSS 内被清零」，已修正打包规则并重新出包，**待重新烧录验证** |
| 关键产物 | `out/hi3798mv200_6.12/hi_kernel.bin`（8,026,933 字节，`39bdc37c…a170f`）                                                                                             |

> 重要：Arm64 内核**不支持** ARM32 的“内核自带附加 DTB 自动发现”。本方案能工作，是因为
> 厂商 fastboot 会解析 uImage 并把尾部 DTB 的地址放进 x0 传给内核（见第四节，已核对源码）。

---

## 一、Git 分支与补丁管理

| 仓库                                  | 分支               | 说明                                            |
| ------------------------------------- | ------------------ | ----------------------------------------------- |
| SDK 仓库                              | `4.4-hi3798mv200`  | 4.4 基线快照（可编译、可烧录），提交 `140ee55b` |
| SDK 仓库                              | `6.12-hi3798mv200` | 6.12 迁移开发分支（当前分支）                   |
| 内核仓库 `source/kernel/linux-6.12.y` | `hi3798mv200-6.12` | 内核改动提交于此（基于 tag `v6.12`）            |
| SDK `patches/6.12/`                   | -                  | 从内核仓库导出的补丁，纳入 SDK git              |

```bash
# 常用命令
git checkout 4.4-hi3798mv200       # 回看 4.4 基线
git checkout 6.12-hi3798mv200      # 6.12 开发

./scripts/kernel612/build/patch.sh status # 内核改动统计
./scripts/kernel612/build/patch.sh gen    # 导出补丁到 patches/6.12/
./scripts/kernel612/build/patch.sh apply  # 在干净 v6.12 上重放补丁
```

### 1.1 需要清理的历史遗留（待处理）

1. 内核仓库当前 HEAD 是早期试验提交
   `53903f4b3 arm: hisi: add Hi3798MV200 (Cortex-A53 AArch32) support`，
   该提交只涉及 `arch/arm/`，与最终 ARM64 方案无关。
2. ARM64 的实际改动目前是**未提交状态**：
   - `arch/arm64/boot/dts/hisilicon/hi3798mv200.dtsi`（新增）
   - `arch/arm64/boot/dts/hisilicon/hi3798mv200.dts`（新增）
   - `arch/arm64/configs/hi3798mv200_defconfig`（新增）
   - `arch/arm64/boot/dts/hisilicon/Makefile`（修改：挂载 dtb）
3. `patches/6.12/0001-arm-hisi-add-Hi3798MV200-Cortex-A53-AArch32-support.patch`
   是旧的 AArch32 方案补丁，应删除并在 ARM64 改动提交后重新执行
   `./scripts/kernel612/build/patch.sh gen` 导出。

> 上述 Git 操作（提交 / 删除补丁）需先经确认再执行。

---

## 二、工具链与主机环境

| 项目         | 路径 / 版本                                                                                              |
| ------------ | -------------------------------------------------------------------------------------------------------- |
| 主机         | Linux（Ubuntu 22.04），4 核                                                                              |
| 交叉工具链   | `tools/linux/toolchains/aarch64-gcc12-linux-gnu/`（gcc 12.2.1）                                          |
| 内核源码     | `source/kernel/linux-6.12.y/`（tag `v6.12`，分支 `hi3798mv200-6.12`）                                    |
| 内核构建目录 | `source/kernel/linux-6.12.y/.build/`（`O=` 外部构建）                                                    |
| SDK 输出目录 | `out/hi3798mv200_6.12/`                                                                                  |
| ATF 源码     | `source/kernel/arm-trusted-firmware/`（厂商旧版，使用 `fip_create`，非 `fiptool`）                       |
| FIP 工具     | `source/kernel/arm-trusted-firmware/tools/fip_create/fip_create`                                         |
| 预编译 BL31  | `out/hi3798mv200/hi3798mv2dmo/obj64/source/kernel/arm-trusted-firmware/build/hi3798mv200/debug/bl31.bin` |

编译入口：`Makefile.6.12`；编译变量：`cfg.mak.6.12`。

```bash
make -f Makefile.6.12 kernel612_info        # 打印工具链/路径/LOADADDR
make -f Makefile.6.12 kernel612_defconfig   # 生成 .config
make -f Makefile.6.12 kernel612             # Image + dtb + uImage
make -f Makefile.6.12 kernel612_fip         # 再打包 FIP → hi_kernel.bin
```

---

## 三、已完成的内核侧改动

### 3.1 设备树（ARM64）

- `arch/arm64/boot/dts/hisilicon/hi3798mv200.dtsi` — SoC 级：
  - 4× `arm,cortex-a53`，`enable-method = "psci"`
  - `psci { compatible = "arm,psci-0.2"; method = "smc"; }`
  - `arm,gic-400` @ `0xf1001000`（GICD/GICC/GICH/GICV 标准 4 段布局）
  - `arm,armv8-timer`（PPI 13/14/11/10，24 MHz）
  - 固定时钟：24 MHz xtal、75 MHz UART
  - PL011 UART0/2/3 @ `0xf8b00000 / 0xf8b02000 / 0xf8b03000`，IRQ 49/51/52
  - `reserved-memory: atf@4400000`（BL31 常驻区，`no-map`）
- `arch/arm64/boot/dts/hisilicon/hi3798mv200.dts` — 板级：
  - `model = "HiSilicon Hi3798MV200"`，`compatible = "hisilicon,hi3798mv200"`
  - `chosen/stdout-path = "serial0:115200n8"`
  - `memory@0` = 2 GiB（与 4.4 厂商 bootargs `mem=2G` 一致）
  - 打开 `&uart0`

> GIC 与 UART 的地址/中断号均已与 4.4 厂商 DTS
> （`source/kernel/linux-4.4.y/arch/arm64/boot/dts/hisilicon/hi3798mv200.dts`）逐项对照。

### 3.2 defconfig（最小启动）

`arch/arm64/configs/hi3798mv200_defconfig` 关键项：

```
CONFIG_ARCH_HISI=y
CONFIG_ARM_PSCI_FW=y
CONFIG_ARM64_VA_BITS_48=y
CONFIG_ARM64_PA_BITS_48=y
CONFIG_ARM64_4K_PAGES=y
CONFIG_ARM_ARCH_TIMER=y
CONFIG_ARM_GIC=y
CONFIG_SERIAL_AMBA_PL011=y
CONFIG_SERIAL_AMBA_PL011_CONSOLE=y
CONFIG_CMDLINE="console=ttyAMA0,115200 earlycon=pl011,0xf8b00000 mem=2G"
CONFIG_CMDLINE_FORCE=y
CONFIG_BLK_DEV_INITRD=y
CONFIG_INITRAMFS_SOURCE="../../../../out/hi3798mv200_6.12/initramfs.cpio.gz"
```

说明：

- `CONFIG_ARM64_PA_BITS_48` 只影响 `PHYS_MASK`；`TCR_EL1.IPS` 由内核启动时按
  `ID_AA64MMFR0_EL1.PARange` 动态取值（`tcr_compute_pa_size`），Cortex-A53 实际按 40 位运行，
  不会因该配置异常。
- 厂商 4.4 用的是 `VA_BITS=39`；6.12 用 48 位 VA 在 A53 上同样合法，页表 4 级。

### 3.3 initramfs（aarch64 busybox）

- 静态链接 busybox 1.26.2（aarch64，已修复 4.4 时代 `stime()` 编译问题）
- 内容：`/init`、`/bin/busybox` 及常用 applet 软链、`/dev/console`、`/dev/null`
- `init` 挂载 proc/sys/devtmpfs/devpts/tmpfs 后执行
  `exec setsid cttyhack /bin/sh`
  （`CONFIG_SETSID=y`、`CONFIG_CTTYHACK=y` 已确认在 busybox 中）
- 构建脚本：`scripts/kernel612/build/initramfs.sh`

---

## 四、启动链（已核对厂商源码，决定了打包格式）

### 4.1 链路

```
BootROM → fastboot.bin → 读取 kernel 分区(14 MiB 起, 32 MiB)
        → 解析 FIP(hi_kernel.bin)
        → BL31 拷贝到 0x04400000 并跳转
        → BL31 跳转 BL33(uImage 的 Image 载荷)，x0 = DTB
        → Linux 6.12
```

### 4.2 fastboot 如何处理 BL33（源码依据）

`source/boot/fastboot/common/load_fip.c`（第 266-282 行）：

```c
if (compare_uuids(&files[index].name_uuid, &uuid_bl33) == 0) {
    image_header_t *hdr = (image_header_t *)(files[index].image_buffer);
    if (image_check_arch(hdr, IH_ARCH_ARM64)) {
        char *fdt = (char *)image_get_image_end(hdr);   /* 64 字节头 + ih_size */
        ret = fdt_check_header(fdt);                    /* 必须紧跟 DTB */
        if (ret) { ... goto error; }
        bl33_ep->pc         = (uint64_t)image_get_data(hdr); /* 跳过 64 字节 uImage 头 */
        bl33_ep->args.arg0  = (uint64_t)((uint32_t)fdt);     /* x0 = DTB 地址 */
        bl33_ep->args.arg1  = (uint64_t)(image_get_ep(hdr)); /* x1 = 0x02000000（内核不校验） */
        bl33_ep->args.arg2  = (uint64_t)(files[index].size - sizeof(image_header_t));
        ...
    } else {
        bl33_ep->pc = (uint64_t)image_get_data(files[index].image_buffer);
        bl33_ep->args.arg0 = 0; //no dtb
    }
}
```

结论：

1. BL33 必须是 **arm64 uImage**，且 **DTB 必须紧跟在 uImage 载荷之后**；
2. fastboot 用 `image_get_image_end()`（= `64 + ih_size`）定位 DTB，并用 `fdt_check_header()` 校验；
3. `ih_size` 必须把 Image 载荷填充到头部 `image_size`（= `_end - _text`，**含 BSS**），DTB 紧接填充之后（不额外填充）；
   只按 4 KiB 对齐是不够的（首版即因此踩进 BSS，见 5.3）；
4. 内核入口是 uImage 载荷起始地址（不是 uImage 文件起始地址），x0 已填好 DTB。

> 这与 4.4 厂商 `hi_kernel.bin` 的布局完全一致（厂商 BL33 尾部同样带 14,350 字节 DTB）。
> 6.12 内核 `arch/arm64/kernel/head.S` 起始的 `ccmp`（伪装成 "MZ"）+ `b primary_entry`，
> 对 fastboot 的直接跳转是安全的。

### 4.3 ATF 侧

`source/kernel/arm-trusted-firmware/plat/hisilicon/hi3798mv200/hisi_bl31_setup.c`
直接使用 fastboot 传入的 `bl33_image_ep_info`（包括 `args.arg0 = DTB`），
BL31 二进制与厂商 4.4 构建产物逐字节一致（已 `cmp` 校验）。

---

## 五、产物与结构校验（2026-10-27）

### 5.1 文件

| 文件                                          | 大小      | SHA256             |
| --------------------------------------------- | --------- | ------------------ |
| `out/hi3798mv200_6.12/hi_kernel.bin`          | 8,026,933 | `39bdc37c…4a170f`  |
| `out/hi3798mv200_6.12/kernel/Image`           | 7,559,680 | `83ab294a…c3d9ce`  |
| `out/hi3798mv200_6.12/kernel/hi3798mv200.dtb` | 2,637     | `cd8446f4…593603b` |
| `out/hi3798mv200_6.12/initramfs.cpio.gz`      | 1,048,486 | `55672b59…4198e6a` |

### 5.2 校验结果

| 项目             | 结果                                                                                           |
| ---------------- | ---------------------------------------------------------------------------------------------- |
| `file Image`     | `Linux kernel ARM64 boot executable Image, little-endian, 4K pages`                            |
| Image 头         | 偏移 0：`ccmp x18,#0,#0xd,pl`（字节即 "MZ…"）；偏移 4：`b primary_entry`；偏移 0x38：`ARM\x64` |
| uImage           | magic `0x27051956`，`arch=22(IH_ARCH_ARM64)`，`os=5`，`load=entry=0x02000000`                  |
| uImage `ih_size` | `0x7A0000`（7,995,392，已填充到 Image 头 `image_size`，**含 BSS**）                            |
| BL33 内 DTB 偏移 | `0x7A0040`（=64+ih_size），`d00dfeed` 校验通过，`totalsize=2,637`                              |
| 内核镜像边界     | `_text=0x02000000`；`_end=0x027A0000`；`image_size = _end-_text = 0x7A0000`                    |
| DTB 物理地址     | `0x027A0040`，在 `_end` 之后 0x40，**不在 BSS 清零范围内**                                     |
| FIP ToC          | `BL31 offset=0x88 size=0x7020`；`BL33 offset=0x70A8 size=0x7A0A8D`（实际 7,998,093）           |
| BL31             | 与厂商 4.4 `bl31.bin` 逐字节相同                                                               |
| initramfs        | 含 `/init`、`/bin/busybox`（aarch64 static）、`/dev/console`、`/dev/null`                      |
| initramfs 嵌入   | `.build/usr/initramfs_inc_data` = 1,048,486 字节，与 cpio.gz 一致                              |

### 5.3 首版「BL31 跳转后无任何输出」的根因与修复

首版打包只把 Image 载荷按 **4 KiB 对齐**（`ih_size = 0x736000`），DTB 因此落在
`0x02736040`。而该版本 Image 文件仅到 `__bss_start = 0x02735A00`，
`_end = 0x027A0000` —— **DTB 正好落在内核 BSS 中间**。

6.12 `arch/arm64/kernel/head.S` 的 `__primary_switch` 在开 MMU 前后会执行
`clear_bss`（从 `__bss_start` 清零到 `init_pg_end`，覆盖整个 BSS），
把 DTB 头 `d00dfeed` 清成 0。随后 `setup_arch()` 用 x0 解析设备树时
`fdt_check_header()` 失败，而此时 `earlycon`/console 尚未注册，
于是表现为**串口完全无输出、直接卡死**（与上板现象一致）。

修复方式（`Makefile.6.12` 的 `kernel612_uimage` 目标，已生效）：

1. 从 Image 头偏移 `0x10` 读取 `image_size`（内核 `_kernel_size_le = _end - _text`，含 BSS）；
2. `truncate` 把 `Image.pad` 补零到该长度再 `mkimage`，使 `ih_size == image_size`；
3. 于是 fastboot 的 `image_get_image_end() = 64 + ih_size` 恰好指向 `_end`，
   DTB 紧随 `_end` 之后（`_end + 0x40`），不会被 BSS 清零。

代价仅是 uImage 多出约 426 KiB 零填充（`0x7A0000 - 0x735A00 = 435,712` 字节），
`hi_kernel.bin` 仍远小于 32 MiB 的 kernel 分区。

---

## 六、烧录与上板验证（下一步）

### 6.1 烧录位置

厂商 eMMC 分区表（`out/hi3798mv200/hi3798mv2dmo/image/emmc_image/emmc_partitions.xml`）：

```xml
<Part Sel="1" PartitionName="kernel" FlashType="emmc" FileSystem="none"
      Start="14M" Length="32M" SelectFile="hi_kernel.bin"/>
```

- 新 `hi_kernel.bin` 约 7.7 MiB，**远小于 32 MiB 分区**；
- bootcmd 固定从 eMMC 扇区 `0x7000`（14 MiB）读取内核；
- 因此**只需烧 kernel 分区**，无需改分区表、无需重刷 rootfs。

### 6.2 HiTool 烧录步骤（Windows）

1. 把 `out/hi3798mv200_6.12/hi_kernel.bin` 复制到 Windows 烧录目录；
2. HiTool → 烧写 eMMC → 选择分区表 XML（沿用厂商 `emmc_partitions.xml`）；
3. 只勾选 **kernel** 行，把 `SelectFile` 指向新的 `hi_kernel.bin`；
4. 其余行（fastboot / bootargs / baseparam / pqparam / logo / rootfs）**全部取消勾选**；
5. 板子断电、按住 recovery 上电进入烧录模式，执行烧写；
6. 烧写完成后断电重启，串口 **115200 8N1** 观察。

> 如果使用的是“整包烧录”，请务必确认 `hi_kernel.bin` 已被新文件替换，避免覆盖回 4.4 内核。
> 刷机前建议先备份原 kernel 分区（4.4 可回退）。

校验：

```bash
sha256sum out/hi3798mv200_6.12/hi_kernel.bin
# 应为 39bdc37c1d5bc9e0b50ce7a795bd04f2a00fbf525aa1cd8e84543164294a170f
```

### 6.3 期望串口输出（顺序）

1. fastboot 打印 FIP ToC / `Get - bl31` / `Get - bl33`；
2. ATF BL31 日志（版本/平台），随后跳转内核；
3. `Booting Linux on physical CPU 0x0000000000`
4. `Linux version 6.12.0 ...`
5. `Memory: ... available`
6. `printk: console [ttyAMA0] enabled`
7. initramfs 解包，执行 `/init`，出现：

```
==============================================
 Hi3798MV200  Linux 6.12 (ARM64) - stage 1
==============================================
...
Dropping to shell. Type 'exit' to panic (expected).
/ #
```

### 6.4 失败时的优先排查点

| 现象                                | 优先检查                                                                                                                                                           |
| ----------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 完全没有输出                        | 烧录分区/文件是否正确；串口 TX/RX/GND 与波特率；fastboot 是否报 `Invalid FDT`                                                                                      |
| fastboot 报 `Invalid FDT at ...`    | uImage 尾部 DTB 是否被破坏；`ih_size` 是否与填充一致                                                                                                               |
| 卡在 ATF 之后无内核输出             | BL33 是否为 arm64 uImage；BL31 是否被覆盖；内核是否被加载到合法地址；**DTB 是否落在 BSS 内被清零**（`uImage` 头 `ih_size` 必须等于 Image 头 `image_size`，见 5.3） |
| 内核早期卡死/无 console             | `earlycon=pl011,0xf8b00000`；UART0 基地址/时钟；`status="okay"`                                                                                                    |
| 定时器异常（时间跳变/卡 calibrate） | ATF 是否设置 `CNTFRQ_EL0`；DTS `clock-frequency=<24000000>` 是否生效                                                                                               |
| `psci: failed to init`              | DTS 的 `arm,psci-0.2` 与 ATF 实现是否匹配                                                                                                                          |
| 进入 shell 前 panic（PID 1 退出）   | busybox 是否缺少 `setsid/cttyhack`（当前已确认包含）                                                                                                               |
| 内存异常                            | `mem=2G` 是否与板卡实际容量一致；`atf@4400000` 保留区是否生效                                                                                                      |

---

## 七、已知风险与待验证项

1. **DTB 传递依赖厂商 fastboot**：换成 U-Boot `booti` 时必须显式传 DTB（arm64 不支持附加 DTB 自动发现）。
2. **UART 时钟**：当前固定 75 MHz（与 4.4 DTS 一致）；若实际 CRG 输出不同，控制台会乱码。
3. **GIC-400 布局**：采用标准 4 段（GICD/GICC/GICH/GICV）；4.4 只映射了前两段，上板需确认中断正常。
4. **定时器**：4.4 还注册了 `hisilicon,timer` 作为 clocksource；6.12 仅用 `armv8-timer`，
   若 ATF 未正确设置 `CNTFRQ_EL0`，靠 DTS 的 `clock-frequency` 仍可维持计时。
5. **PSCI**：SMP/hotplug/复位全部依赖 ATF 的 PSCI 0.2 实现。
6. **PA 位宽**：Cortex-A53 实际 PARange=40 位；`CONFIG_ARM64_PA_BITS_48` 仅影响掩码，
   `TCR.IPS` 由运行期自适应，安全。
7. **CMDLINE_FORCE**：当前强制使用内核内置 cmdline，bootargs 分区中的参数不会生效；
   调试验证阶段如需改参数，需重新编译或改为 `CMDLINE_FROM_BOOTLOADER`。

---

## 八、下一阶段（上板成功之后）

### 阶段二：基础外设

- [ ] CRG 时钟驱动（参考 `drivers/clk/hisilicon/crg-hi3798cv200.c`）
- [ ] eMMC/SD（DW MMC，DTS 节点 + `MMC_DW`）
- [ ] 网络（STMMAC 或海思私有 MAC）
- [ ] 完整 UART / GPIO / pinctrl

### 阶段三：MSP 驱动（49 个模块）

`source/msp/drv/` 下 vfmw/vdec/venc/vpss/vo/hdmi/tde/hifb/demux/frontend/adsp/aiao/cipher/advca/gpu 等，
涉及 V4L2/DRM/ALSA/fbdev 框架迁移，预计 6–12 个月。建议同步向海思 FAE 索取支持 5.x/6.x 的新 SDK。

---

## 九、参考资料

- 4.4 内核与 DTS：`source/kernel/linux-4.4.y/arch/arm64/boot/dts/hisilicon/hi3798mv200.dts`
- 6.12 主线 cv200 DTS：`source/kernel/linux-6.12.y/arch/arm64/boot/dts/hisilicon/hi3798cv200.dtsi`
- 6.12 时钟驱动参考：`drivers/clk/hisilicon/crg-hi3798cv200.c`
- fastboot FIP 解析：`source/boot/fastboot/common/load_fip.c`
- ATF 平台入口：`source/kernel/arm-trusted-firmware/plat/hisilicon/hi3798mv200/hisi_bl31_setup.c`
- 厂商烧录说明：`readme.md`（HiTool eMMC 烧录）

## 2026-10-28 启动卡点修正（待上板）

最新日志 `Yp000000000245381` 来自 head.S 的临时串口标记，说明已执行到
`__primary_switch`，但 FIFO 未轮询，尾部地址可能丢字符，不能直接据此判定 MMU 状态。

发现并修复两处启动问题：

- 原 FIP 入口 `0x020070a8` 未按页对齐，破坏 6.12 的 ADRP 地址计算。
  新增 `scripts/kernel612/build/align-fip.py`，把 BL33 的 ToC 偏移补齐到 2 MiB；
  对当前 fastboot 的 FIP 基址 `0x01ffffc0` 和 64 字节 uImage 头，
  新入口为 `0x02200000`。此规则依赖该加载基址。
- MMU 刚打开时 UART 尚未映射，删除此处直接打印 `W` 的访问；保留
  `early_map_kernel()` 映射 UART 后的 D/E/F 标记。汇编和 C 串口输出均等待 TX FIFO。

Image/DTB 编译和 FIP 打包通过；入口对齐、BSS 填充、DTB magic、32 MiB 分区容量
检查通过。新文件 `out/hi3798mv200_6.12/hi_kernel.bin` 为 9,964,173 字节，
SHA256 `44e7743e6c3bc6bb64e23d42fb69882d5b7da8cb0e237947ba4a73633e2de920`。
旧章节中的入口、文件大小、哈希和“仅 BSS 导致”的结论以本节为准。
尚未上板，不能认定已成功进入 Linux。

## 2026-10-28 上板成功与 1 GiB 内存更正

用户日志确认 stage-1 已进入 initramfs shell，4 个 A53 核心上线，定时器和串口
中断工作。此前设备树声明 2 GiB 且 CONFIG_CMDLINE_FORCE 强制 mem=2G，
因此 free 显示约 2 GiB 只是软件声明，不能作为硬件容量的证据。
用户指出设备应为 1 GiB，现将板级 memory/reg 改为 0x40000000，并把
DTS bootargs、defconfig 和当前构建 .config 的 mem=2G 改为 mem=1G。
本次 Image、DTB 和 FIP 重建通过，1 GiB 配置待上板验证；本文旧章节中的
2 GiB 容量结论不再适用于此板。之前烧录的镜像备份为
out/hi3798mv200_6.12/hi_kernel_stage1_2g_booted.bin，仅用于保留历史版本。

## 2026-10-28 阶段二：eMMC 首次验证镜像（#18，待上板）

- 按用户要求，删除 head.S、pi/map_kernel.c、pi/pi.h 中全部临时 UART
  打点及身份映射，三个文件恢复为内核 HEAD 内容。入口对齐与 BSS 打包修复保留。
- defconfig 显式关闭 ARM64_PTR_AUTH、ARM64_BTI。A53 不支持这些特性，
  关闭合理，但运行时检测允许通用内核在不支持的 CPU 上运行，不能把开启配置
  直接认定为之前卡死的原因。
- 新增 drivers/clk/hisilicon/crg-hi3798mv200.c：仅实现 eMMC 所需的固定源、
  PERI_CRG40 源选择/门控/采样与驱动相位及复位。按 bit19 选择厂商对应速率表，
  保留固件模式，不套用 CV200 的整套 CRG。
- 启用内核已有 MMC_DW_HI3798MV200、MMC_BLOCK；增加 eMMC @0xf9830000、
  SPI35、复位 0xa0 bit4、DLL 0x39c。8-bit SDR，最高 50MHz，legacy/HS
  采样 315°、驱动 180°，与厂商 4.4 设置一致。没有启用 DDR/HS200/HS400。
  本轮依赖 fastboot 已配置的 eMMC pinmux/电气参数，尚未移植 pinctrl。
- 增加 CMDLINE_PARTITION，使用当前 SDK emmc_partitions.xml 布局：
  1M fastboot、1M bootargs、4M baseparam、4M pqparam、4M logo、32M kernel、
  436M rootfs、剩余 others。rootfs 为 mmcblk0p7，46MiB 起；实际板卡布局
  仍需核对。本轮仍运行 initramfs，不切换或自动挂载 eMMC rootfs。
- initramfs 新增 /bin/emmc-check（源 scripts/kernel612/runtime/emmc-check.sh），
  输出日志、内存、分区与 eMMC 身份，并两次读取前 1MiB 到 RAM 后计算 SHA256。
  不向 eMMC 写入。异步探测可能晚于 shell，必要时先执行 sleep 3。

验证：Image/DTB 构建通过，CRG checkpatch 无错误/警告，shell 语法检查通过；
FIP 入口对齐、uImage CRC、BSS 填充、DTB magic、1GiB 内存节点和参数、
32MiB kernel 容量检查通过，内核符号中无临时 UART helper。

烧录文件：out/hi3798mv200_6.12/hi_kernel_20261028_025219.bin
大小 9,899,508 字节，SHA256
b0638438dd01312234609d5e6722940062ee83a793e53b26ae6950926e89635f。
同样内容已更新至 hi_kernel.bin。启动应看到 #18、mem=1G；执行：

```sh
sleep 3
emmc-check
```

若设备存在且读取通过，可在确认分区布局后单独只读检查旧 rootfs：

```sh
mkdir -p /tmp/rootfs
mount -t ext4 -o ro,noload /dev/mmcblk0p7 /tmp/rootfs
ls /tmp/rootfs
umount /tmp/rootfs
```

本次没有硬件访问，eMMC 识别和数据正确性等待上板结果。

## 2026-10-28 #18 eMMC 延迟探测与 reset 修复（#19，待上板）

用户确认 #18 的 1GiB 内存生效，4 核正常。eMMC 未出现；debugfs
`devices_deferred` 显示 `f9830000.mmc dwmmc_hi3798mv200: platform data not available`，
CRG 已绑定。沿 dw_mci_parse_dt() 核对：本驱动没有 parse_dt 回调，该路径
返回 EPROBE_DEFER 的资源获取点为 devm_reset_control_get_optional_exclusive()。

发现公共 drivers/clk/hisilicon/reset.c 使用 devm_kmalloc 创建含 rcdev 的结构，
没有初始化 of_args；6.12 reset_controller_register() 在 of_node 和 of_args
都非空时返回 EINVAL。旧驱动忽略返回码，因而可能出现 CRG 绑定但 reset
provider 未注册的情况。现改为 devm_kzalloc，设置 rcdev.dev，并检查注册返回码。
这是源码确认的缺陷，是否完全解决板上延迟探测等待新镜像确认。

#19 编译/打包通过，reset 补丁 checkpatch 无错误/警告，payload CRC、2MiB
入口对齐、BSS 填充、DTB 和分区容量检查通过。继续保留 mem=1G，不恢复临时打点。
文件 out/hi3798mv200_6.12/hi_kernel_20261028_025928.bin，9,899,508 字节；SHA256
6c3b0ad9cf25eeab7e484970e089581d711c2f3b4e7f237af438e9b219b3eb1a。
仅烧 kernel，进入 shell 后 sleep 3; emmc-check；若仍失败，提供完整 dmesg
及挂载 debugfs 后的 devices_deferred。

## 2026-10-28 eMMC 成功与 rootfs 边界更正（#20，待上板）

用户确认 #19 可识别 8GTF4R（mmcblk0 共 7,634,944 KiB），high-speed
50MHz，内部 IDMAC 工作，前 1MiB 两次读取哈希相同。没有完整容量/长期稳定性验证。
日志中的 set rate 0/400000 警告来自 CRG 源频率设置；DW MMC 内部分频仍得到
400kHz，随后 50MHz 成功，后续另行改进源时钟选择逻辑。

只读挂载 p7 失败：ext4 超级块含 1,896,960 块，而 p7 只有 111,616 块。
4KiB 块下，前者 7,769,948,160 字节，恰好等于 eMMC 总字节数减去 46MiB；
因此当前板上 rootfs 已扩展到设备末尾。configs/hi3798mv200/prebuilts/
emmc_bootargs.txt 也使用 32M(kernel),-(rootfs)。此前沿用烧录 XML 的
436MiB 长度作为运行时 p7 边界不适用于此板，导致文件系统被人为截短。

将 DTS bootargs、defconfig、当前 .config 的 436M(rootfs),-(others)
更正为 -(rootfs)。不移动 p1-p6，也不写分区表或 rootfs；下一次内核解析
命令行时 p7 应为 7,587,840 KiB，无 p8。无需执行 mkfs、fsck 或 resize2fs。
旧章节中 436MiB rootfs 和 p8 的运行时布局以本节为准。

#20 Image/DTB/FIP 重建通过，CRC、入口对齐、BSS、DTB、命令行和分区容量
检查通过，待只读挂载验证。仅烧 kernel：
out/hi3798mv200_6.12/hi_kernel_20261028_030415.bin，9,899,496 字节；SHA256
fdf98660a423bfaf762e9b7d3a21c17570109c6380f6002c77b370728ddc80c5。
启动后 cat /proc/partitions，随后 mount -t ext4 -o ro,noload
/dev/mmcblk0p7 /tmp/rootfs，检查目录及 /sbin/init、/bin/sh。

## 2026-10-28 Debian/systemd 启动集成

用户确认 #20 可以 ro,noload 挂载 p7。板上 rootfs 为 Debian 9 Stretch，
/sbin/init -> /lib/systemd/systemd，/bin/sh -> dash，存在
/lib/aarch64-linux-gnu。fstab 使用 /dev/mmcblk0p7 / ext4 defaults,noatime。

新增纳入 SDK 的 scripts/kernel612/runtime/init，作为打包 /init 的唯一来源，
不再依赖 out 下手工维护的 init。scripts/kernel612/build/initramfs.sh 将此脚本、
emmc-check、/run、/newroot 一起打包，启用 pipefail 并原子替换压缩包。
启动流程：

1. 挂载 proc/sys/dev/devpts/run/tmp，串口留 3 秒，输入 rescue 回车进入调试 shell。
2. 最多等待 15 秒获取 /dev/mmcblk0p7；以 ro 挂载 ext4 到 /newroot。
   此处允许正常日志回放，不再使用只读检查阶段的 noload。
3. 在 chroot 内执行 Debian /bin/sh 检查 /sbin/init，正确解析绝对符号链接，
   同时检查 shell 与动态加载器可用性，验证 dev/proc/sys/run 挂载点存在。
4. 移动 proc/sys/run/dev 到新根，由 PID 1 exec busybox switch_root -c
   /dev/console /newroot /sbin/init。systemd 后续按 fstab 正常 remount 根为读写。

切换前的设备等待、挂载、用户空间预检失败进入 rescue；移动挂载失败会尝试
移回已有挂载。进入 switch_root 删除 initramfs 后或 systemd 执行后发生失败，
不能保证回退，需重启并选择 rescue；此限制不应表述为“任何失败都自动回退”。
不替换 Debian 文件，正常 Debian 启动的日志回放、服务启动可能写入原 rootfs。

defconfig 和当前构建配置新增 cgroup v1（含 memory、cpuset、device、pids、
cpuacct、freezer、CPU 调度/带宽）、UNIX sockets、IPv4/IPv6、packet、
SysV IPC/POSIX mqueue、UTS/IPC/PID/network namespaces、seccomp filter、
文件系统 ACL/xattr、autofs、fanotify 和 binfmt_misc。
启动参数新增 root=/dev/mmcblk0p7 rootfstype=ext4 rootwait ro
systemd.unified_cgroup_hierarchy=0。保持 mem=1G 与 -(rootfs)。
网络协议栈已启用，尚未实现板载以太网驱动。

验证：sh/busybox ash 语法检查通过，CPIO 逐项检查确认 /init、emmc-check
内容与源脚本相同、init 可执行、挂载点和 console 节点存在。
Debian 用户空间在板上，主机不能代替验证 systemd 启动/串口登录。

Debian 启动集成产物：#21，Image/DTB 构建通过且日志无编译 warning/error；
FIP、uImage header/data CRC、BSS 填充、DTB、启动参数、关键 systemd 配置和
32MiB 分区容量检查通过。文件为
out/hi3798mv200_6.12/hi_kernel_20261028_031527.bin，12,193,340 字节，SHA256
c1adfdc63bc932b2d595e0ef3e5a168466a27ab25280ead6e98f0b639c87d368。
仅重刷 kernel，原 rootfs 保留。期望看到 Starting Debian /sbin/init ...，
随后 systemd 启动及 Debian 登录提示；实际登录依赖原 Debian 的串口 getty
服务配置。上板验证未完成，失败时提供完整日志。

## 2026-10-28 Debian 登录成功；以太网移植

用户确认 #21 已进入 Debian 9 systemd 并通过 ttyAMA0 登录 root。
当前失败服务为 hisilicon-modules（明确要求 4.4.35_hi3798mv2x）和 networking。
后者日志明确 Cannot find device eth0；ip link 只有 lo、sit0，表明网卡尚未创建，
不是 DHCP 服务器无响应。原系统接口配置由 /etc/network/interfaces.d 加载。

以太网适配依据：
- 厂商 DTS：MAC 0xf9840000、接口控制 0xf984300c、SPI71、外置 PHY@3、MII。
- 厂商 .config 的 HIGMAC_DESC_4WORD=y：描述符为 16 字节，不能直接使用
  主线 hisilicon,hisi-gmac-v2 的 32 字节描述符规则。
- 厂商 CRG：0xcc 门控 MAC bit1、MAC_IF bit3；复位 MAC bit0、MAC_IF bit2、
  PHY bit5，MV200 的 PHY reset 为 active-high；使用 10/20/50ms 时序。

扩展 drivers/net/ethernet/hisilicon/hix5hd2_gmac.c，增加
hisilicon,hi3798mv200-gmac 匹配、16 字节描述符、动态环指针/深度/内存分配换算。
其他型号仍使用 32 字节步长。MV200 按厂商使用的 CRF_MIN_PACKET[29:28]
检测 v3 TX/SG 命令格式。限制 DMA 为32位；DT 缺少有效 MAC 时优先使用
复位前有效的固件 station 地址，否则沿用随机地址。时钟和可选 reset 资源
正确传播延迟探测；RX 长度在 skb_put 前验证。

新增 GMAC 节点及 CRG 门控；启用 HIX5HD2_GMAC、PHYLIB、REALTEK_PHY、
MICREL_PHY、REGULATOR 和 AT803X_PHY。未移植旧多媒体模块，不更改 Debian
网络配置或自动屏蔽失败服务。

实际板级 PHY 尚未验证。尝试从 Debian 读取 fastboot 的 SC_GEN10/11
(0xf80000a8/ac) 被 /dev/mem 权限策略拒绝，未关闭保护。验证镜像暂采用
厂商 DTS 的 PHY@3/MII 配置，后续根据 MDIO/链路结果校正。

测试：驱动补丁 checkpatch 0 error/0 warning；从真实源码提取 descriptor
布局与 ring 宏的主机 C 检查通过（16/32字节全1024槽偏移、回绕、硬件 word
深度）；编译与上板结果分别记录，静态测试不等于 DMA 收发验证。

以太网验证镜像 #23：Image/DTB/FIP 构建通过，新增 GMAC 与常见 PHY 配置确认
编入；设备树 compatible/phy-mode/PHY reg 确认为 MV200/MII/3。FIP/uImage
CRC、入口对齐、BSS、DTB、1GiB/rootfs 参数和容量检查通过。
文件 out/hi3798mv200_6.12/hi_kernel_20261028_032628.bin，12,456,016 字节；SHA256
c5c98c1f5c16832c078a7cc6db6f7d051da88aeb3ddf40c4ba6458158978155c。
仅烧 kernel，仍保留 Debian 自动启动与 rescue 入口。上板运行 ip link show、
dmesg | grep -iE 'eth|gmac|mdio|phy'，确认接口和 PHY 后再检查 DHCP/地址。
实际网络收发和 PHY 配置待上板确认。

## 2026-10-28 #23 有 eth0 但 PHY ID 为零：#24 定向诊断

用户确认 #23 可创建并 UP eth0，但 NO-CARRIER，PHY 03 的 phy_id=0。
因此不能把 MDIO 03 的软件设备存在视为物理 PHY 已识别，也不能归因于 DHCP。
主线 MDIO 命令编码、结果寄存器偏移及完成判断已与厂商 mdio.h/c 对照一致。

#24 增加只读网络诊断（不是此前 head.S 的临时串口打点）：
- MV200 的第三个 MMIO 资源为 SC_GEN10/11 @0xf80000a8，8字节，仅打印读取值，
  不写 boot 参数。fastboot 在 MV200 上用配置中的 MAC1 字段驱动物理 GMAC0；
  日志另打印对应 PHY 地址、接口编码、GPIO组与位。接口编码 0=MII、1=RGMII、
  4=RMII；GPIO ff 通常表示不用 GPIO 复位。配置仅是固件保存值，仍须结合
  PHY ID 判断，不能自动认定有效。
- 时钟开启、现有复位序列完成后，在 MDIO 总线注册前对32地址只读 PHYSID1/2。
  打印非全0/全ffff的 ID 与总错误数，不自动切换或编造 PHY 地址。
- 不关闭 /dev/mem 保护，保留当前 PHY3/MII 供对照。

#24 编译/打包通过，checkpatch 无错误/警告，FIP/uImage CRC、入口对齐、
BSS、DTB、1GiB/rootfs 参数和诊断资源位置检查通过；待上板读取诊断日志。
文件 out/hi3798mv200_6.12/hi_kernel_20261028_033657.bin，12,456,024字节，SHA256
059bd35cf614e696a7df4bd67af6821b8d38069c803a9db7d3f1fe88971fb952。
仅烧 kernel；进入 Debian 后 dmesg | grep -iE 'PHY boot|MDIO|gmac|ethernet'。

## 2026-10-28 固件配置指向百兆 FEMAC：#26 验证版

用户 #24 日志：SC_GEN10=00ff3f02、SC_GEN11=ffffffff；GMAC 的32地址
无非零有效 PHY ID。按 fastboot eth_cfg_setup.c 解码：MAC0 PHY地址2，接口
bit13=1（RMII）；MAC1 PHY地址ff（未启用），GPIO均ff。
结合厂商 DTS，MAC0 是 f9c30000 的 HIETH/FEMAC，GMAC f9840000 对应
被禁用的 MAC1。因此之前假定此板采用 GMAC/PHY3/MII 缺乏依据，现切换
到固件配置指向的 FEMAC/内部PHY2/RMII，仍须上板确认。

#26 改动：
- 关闭板级 GMAC，ethernet0 alias 指向 FEMAC；启用 f9c30000 port +
  f9c31300 global（SPI72），MDIO f9c31100、PHY2；RMII 按实际固件位解码。
- CRG 增加 FEMAC bus/core 门控 0xd0 bit0/1，MAC reset bit3；内部 PHY
  时钟 0x388 bit0、reset bit4，与厂商 CLK(PERI_CRG52_SF)/phy.c 一致。
- 扩展 MDIO driver 的 MV200 匹配：枚举前开启 LDO（f8a20844 设置bit4/6，
  清bit5/7，保留电压trim）、25MHz时钟、设置 f8a20118 地址低5位为2，
  assert PHY reset 10..1000us、释放后等待20ms。不绕过 /dev/mem 策略。
- 新增 HISILICON_FEPHY 驱动，匹配 v330 ID 0x20669853/mask fffffff0，
  移植厂商 festa_v330.h 的42对扩展寄存器修正序列，处理MDIO写错误并恢复
  power-down；无OTP板级参数时按厂商回退等待 auto-trim，不编造模拟trim值。
- 启用 HISI_FEMAC、MDIO_HISI_FEMAC、HISILICON_FEPHY；保留此前GMAC代码
  供其他板型，但此板无启用节点，不再创建虚假的 GMAC eth0。

验证：最终 Image/DTB 编译通过且无编译warning/error；新增 PHY 与 MDIO
补丁 checkpatch 无错误/警告；v330数组数值与厂商原文件逐项一致，固件寄存器
解码检查通过。FIP/uImage CRC、入口对齐、BSS、DTB、1GiB/rootfs配置、
FEMAC/MDIO/PHY2启用及GMAC关闭检查通过。实际PHY与网络收发待上板。

仅烧 kernel：out/hi3798mv200_6.12/hi_kernel_20261028_034423.bin，
12,522,040字节，#26；SHA256
143463c39537a67b5cb2919637d1573caba5406cf71ff7153f0f13f645faf756。
进入Debian后检查 dmesg | grep -iE 'femac|fephy|mdio|phy|eth0'、ip link、
/sys/class/net/eth0/phydev/phy_id 和 ip -4 addr，确认 PHY ID及carrier再查DHCP。

## 2026-10-28 #26 FEMAC PHY ID仍为零；#28 MDCK时序修正

用户 #26 日志：MDIO初始化执行、PHY2读取ID0并被Generic PHY接管，eth0无carrier。
说明FEMAC软件注册不等于PHY有效；接口关闭后phydev符号链接消失也不能作为地址
信息，后续可查询 /sys/bus/mdio_bus/devices/*/phy_id。

进一步核对厂商 hieth.c:1501、phy.c:380、mdio.h:mdio_reg_reset：
厂商明确要求关闭MAC/MDCK时钟再复位PHY锁存地址，随后开启MAC时钟并等待5ms。
#26错误地在MAC时钟开启状态下复位内部PHY，是确认的移植差异。

#28 修正：先通过CCF enable/disable确保MAC时钟真正关断（处理固件遗留开启状态），
在关断时完成LDO/PHY时钟/地址/复位，然后启用MAC并等待5000..6000us。
移植厂商MDIO初始值：RWCTRL=8000；两个port的PHYADDR=1、ANEG_CTRL=04631ea9、
IRQENA=0。port寄存器属于MAC资源范围，使用有生命周期管理的共享ioremap，
不重复reserve以免MAC随后probe遇到EBUSY。启用前还输出LDO与address-control读回值。

MDIO注册前只读扫描32地址ID，配置地址返回全0/全ffff时报告ENODEV，停止注册
虚假的Generic PHY，不再以eth0存在作为成功证据。该版本未上板，PHY时序修正是否
解决问题待验证；若仍无ID，继续依据读回值和MDIO错误定位供电/时钟/复位。

#28 Image/DTB构建通过，无编译warning/error；MDIO补丁checkpatch无错误/警告。
FIP/uImage CRC、入口对齐、BSS、DTB、1GiB/rootfs、MDIO及共享port资源检查通过。
文件 out/hi3798mv200_6.12/hi_kernel_20261028_035110.bin，12,522,056字节；SHA256
1f1c61f53bdeb78d9ff3fa1e0b0e167a83cac0f56f34094e4fb5b0b0d7fac69b。
仅烧kernel。上板提供完整 dmesg | grep -iE 'femac|fephy|mdio|phy|eth0'，
以及 ip link show；成功标准为有效PHY ID和实际carrier/收发，而不是软件设备注册。

## 2026-10-28 #28无有效PHY；#29提前释放FEMAC总线复位

用户 #28：LDO=00000050、address-control=03000002；扫描仅见ffff:0000和
0000:ffff两种半无效ID，配置PHY2仍无有效ID。未根据这些瞬态结果改地址。
进一步核对 fastboot hisfv300/sys.c 的 hieth_sys_init()：PHY初始化前明确
hieth_reset(0)。4.4 clk-hisi.c 还包含时钟enable时对CLKHW_RESET状态的unreset。
当前独立MDIO路径只启用gate，FEMAC reset留给依赖PHY的MAC probe，缺少总线
提前解复位步骤。

#29在MDIO初始化前临时获取mac reset exclusive handle并deassert，随后put，
避免占用MAC驱动后续独占reset句柄；保持关闭MDCK后锁存PHY地址的顺序。
新增MAC/PHY CRG只读回显(f8a220d0/f8a22388)，用于验证gate/reset位实际状态。
MV200 MDIO读写命令后增加500..600us稳定等待（写侧参考厂商500us等待，读侧
为验证完成位/数据稳定性的保守处理，不能宣称已经证明存在完成位竞争）。
非空ID重复读取，拒绝变化或任一半为0/ffff的响应，不再将半无效值计为有效PHY。

#29编译通过，无编译warning/error，MDIO累计补丁checkpatch无错误/警告；
FIP/uImage CRC、入口对齐、BSS/DTB、1GiB/rootfs、reset绑定和诊断字符串验证通过。
实际PHY与链路待上板，不把源码差异修复当作硬件问题已解决的证据。
文件 out/hi3798mv200_6.12/hi_kernel_20261028_035550.bin，12,522,088字节；SHA256
ac45af53a8172f6874260e40c77c2b6ab17c23ff25e4c595776600a57ce62927。
仅烧kernel；取 dmesg | grep -iE 'femac|fephy|mdio|phy|eth0|CRG'。

## 2026-10-28 #29回板仍失败；停止无基线反复出包

用户 #29 日志确认 CRG d0=3（MAC时钟开、reset bit3清），CRG388=1
（PHY时钟开、reset bit4清），LDO=50、addr-control=03000002。
PHY2仍无有效ID，地址4/17半无效ID重复读取不一致，均被拒绝。
这些读回值不能证明模拟供电/实际MDC/PHY锁存行为正常，不应继续宣称找到唯一根因。
用户明确确认原4.4内核板载网口能正常联网。

本轮不修改PHY地址、不调LDO电压、不生成新的烧录包。已请求原4.4的
hieth/higmac/FEPHY/PHY/link日志、eth0 phydev链接、MDIO各设备phy_id，
用于确认实际驱动、PHY型号/地址与接口模式，之后再定下一项改动。

查阅原始适配补丁：Yang Xiwen 2024-02-28 net-next v6 11/11，
https://lists.openwall.net/netdev/2024/02/28/97
其中将MAC/PHY时钟及reset统一在FEMAC父驱动管理并在初始化后创建MDIO子节点，
说明当前独立MDIO初始化架构尚须评估，不是已验证的替代实现。
另参考同系列移植者自身实验记录（其板为MV300，不能直接套用）：
https://raw.githubusercontent.com/hataketsu/hi3798mv300-mainline/main/docs/ethernet.md
记录boot配置字符串与实际PHY地址可能不一致，进一步支持先取本板4.4基线。
以上外部材料是对照线索，不作为本板根因的已证实结论。

## 2026-10-28 原4.4基线：确认PHY2/v330以及板级trim

用户已切回能联网的4.4并提供日志：FEPHY addr=2，la_am=d、ldo_am=3、
r_tuning=12；hi_eth port0 attached HiSilicon Festa v330，PHY ID 20669853；
链路100Mbps/Full，rx/tx flow control。由此确认此前PHY2/v330选择正确。
尚未取得运行期peripheral寄存器与实际phy-mode，已向用户请求其在4.4下
只读采集 d0/388、LDO/address、MDIO控制/数据、port-mode及DT chiptrim/phy-mode。

核对4.4 hieth/mdio.c:190可见hieth_fix_festa_phy_trim()在of_mdiobus_register()
之前执行，而当前6.12只在识别PHY后的config_init等待auto-trim，缺少本板参数。
这属于新的明确初始化差异，但不能据此宣称已经证明ID为零的根因。
已准备可选PHY节点属性hisilicon,phy-trim的预枚举应用路径（按vendor布局
bits4:0 LD、10:8 LDO、21:16 R tuning，包含字段读回校验与WR_DONE握手），
并让已指定手动trim的PHY config_init跳过无关auto-trim等待。
尚未给设备树填值或生成新FIP，先等待4.4运行状态对比；不会把单块板参数
作为所有MV200的全局默认值。
对象级MDIO/PHY编译通过，相关patch checkpatch无错误/警告。最后可烧录FIP
仍为#29，不能将尚未打包的新对象当作已验证镜像。

## 2026-10-28 原DT校准与模式核对完成：#32

用户4.4运行期设备树：/soc/chiptrim/chiptrim0字节为00 04 6b 12，即
0x00046b12；PHY节点phy-mode为rgmii。按厂商hieth_of_get_phy_trim_params()
解码，LD=(raw>>11)&1f=d、LDO=(raw>>8)&7=3、R=raw&3f=12，和4.4日志一致。
校准packed值为0x0012030d。4.4 hieth_port_init()将所有非MII模式映射为
RMII硬件位；因此当前FEMAC继续使用rmii以设置相同寄存器位，不能把旧树
rgmii字符串原样搬到只识别MII/RMII硬件模式的主线driver。

#32在此板的PHY2节点添加hisilicon,phy-trim=0012030d（仅适用于本机基线，
不作为所有MV200默认）。MDIO初始化后、总线注册和ID扫描前应用3050/3051/3052
掩码字段并验证读回，再置3053 WR_DONE bit0、等待bit1，处理IO/超时错误。
若手动trim失败，仍扫描用于诊断，但禁止把已读到ID的未正确校准PHY注册成功。
PHY config_init继续应用原v330修正序列；显式手动trim时不再等待自动trim。
驱动标记PHY_IS_INTERNAL。未改模拟LDO电压字段。

还调整共享MAC reset顺序：MDIO provider在枚举前完成MAC总线assert/deassert
(200..300us)，MV200 FEMAC probe不再在MDIO/PHY初始化后复位同一共享控制器；
其他SoC的FEMAC reset逻辑保持原样。这是基于依赖关系的初始化顺序修正，
具体硬件效果仍待回板确认。

测试：实际trim helper提取后用主机mock MDIO运行，校验保留位、目标字段、
完成握手、非法参数、IO错误、读回不符、超时路径均通过；raw校准解码检查通过。
最终Image/DTB构建无warning/error，相关MDIO/MAC/PHY checkpatch无错误/警告；
FIP/uImage CRC、入口对齐、BSS、DTB、1GiB/rootfs和精确板级trim检查通过。
无硬件访问，本轮不能认定PHY已恢复。

最终提供#32文件 out/hi3798mv200_6.12/hi_kernel_20261028_041533.bin，
12,522,123字节；SHA256
b2ec4f502abed1c83c15fefa640f55d7ea7752ff175991abdc68766971e59c33。
仅烧kernel；进入Debian后取 dmesg | grep -iE 'femac|fephy|mdio|phy|trim|eth0'。
期望先出现PHY2 board trim applied d/3/12，再出现稳定ID2066:9853。
若失败，读回值/校准握手日志是下一步定位证据，不继续根据软件设备存在推断成功。

补充：4.4外设不能通过read_mem读取（valid_phys_addr_range限制RAM上界），
od还出现从物理0跳读而被STRICT_DEVMEM拒绝的输出，故此前od方式不适合此用途；
不能由这些错误判断目标外设寄存器自身禁止访问。此轮改用运行期DT取得参数。

## 2026-10-28 #32 联网成功；#33 原厂MAC与诊断清理

用户 #32 确认 trim d/3/12成功、PHY2 ID20669853、v330驱动绑定、100Mbps/Full
且eth0 UP/LOWER_UP；随后DHCP得到192.168.5.30/24。基础网络收发成立，尚未
做全速、长时间或丢包压力测试。

用户要求固定MAC并清理临时网络日志，明确选择原厂MAC并提供
7c:52:59:72:c7:d1。#33将其写入当前板级DTS FEMAC节点local-mac-address，
不是SoC通用驱动默认地址；其他设备需使用各自原厂MAC。of_get_ethdev_address()
读取该属性，启动不再走随机地址回退。用户空间如有显式MAC覆盖配置仍以其为准。

清理内容：
- 删除MV200 GMAC路径的SC_GEN10/11读回和全地址MDIO扫描，以及仅用于诊断的
  第三个GMAC资源。
- 删除FEMAC MDIO的MAC/PHY CRG读回资源与日志、LDO/address-control打印、
  校准成功打印、全总线扫描和未使用地址警告。
- 保留配置PHY2的ID重复读取/有效性检查、trim字段读回/完成握手、所有必要
  错误信息，保留正常PHY绑定及Link Up/Down日志。trim失败立即报错退出，
  不再为了诊断扫描其他地址。运行中校准与时钟/复位时序保留。

#33 Image/DTB构建通过，相关网络驱动checkpatch无错误/警告，diff --check通过。
产物校验确认DTS MAC字节精确7c525972c7d1、trim仍为12030d、临时日志字符串
不存在、必要错误字符串保留、诊断CRG资源移除，FIP/uImage CRC、入口对齐、
BSS/DTB、1GiB/rootfs和32MiB分区容量通过。上板与重启MAC稳定性待用户验证。

烧录 out/hi3798mv200_6.12/hi_kernel_20261028_042323.bin（#33），12,522,137字节；
SHA256 e810f3b80770d9418959fdc7fea8b5fe78168621729acad4a2cd2169c8109589。
仅烧kernel。进入Debian运行 cat /sys/class/net/eth0/address，应为原厂地址；
ip -4 addr show dev eth0检查DHCP，MAC变化后IP可能变化。重启后再次读取MAC验证。

## 2026-10-28 MAC来源更正：#35恢复fastboot参数传递

用户指出原MAC不是固化在内核中，要求恢复设备自身配置来源。此前#33虽能
固定本机MAC，但将单设备地址写入板级DTS并不是原有机制，本节取代该方案。

核对厂商源码：fastboot setup_boot_atags()从环境变量ethaddr生成二进制
ATAG 0x726d6d73，同时setup_eth_param()/tags.c可生成参数表tag 0x70000001，
其中ethaddr为ASCII字符串；load_fip.c将CFG_BOOT_PARAMS=0x100放入BL33 x3。
CONFIG_BOOT_PARAMS_MAX_SIZE=0x10000。Linux 6.12原本仅保留x0..x3但不解析这些
厂商标签，因此之前未使用这些值。

#35实现：
- 删除板级local-mac-address=7c525972c7d1，不把设备MAC写入FIP/DTB。
- 新增可选CONFIG_HISTB_BOOT_MAC（依赖ARCH_HISI/OF/NET），本板defconfig启用。
- setup_arch()在setup_machine_fdt后、内存分配器初始化前调用早期捕获函数。
  仅匹配Hi3798MV200 compatible与已知x3=0x100 ABI，early_memremap_ro只读
  映射64KiB参数区，按有界长度解析并保存有效MAC，随后解除映射。
- 支持旧二进制MAC标签和版本00100000的参数表ethaddr；校验CORE/结束标记、
  tag长度、项数量、offset/length、MAC字符串及unicast有效性。仅在完整有效
  标签链解析成功后采用结果；同时存在时优先旧二进制tag，以对应原4.4路径。
- arch_initcall阶段将捕获值写入ethernet0别名目标的运行时mac-address属性，
  由现有of_get_ethdev_address读取。静态DTB不带固定MAC。正常成功不增加日志，
  参数缺失/格式不合法或属性更新失败保留告警；失败时保留驱动原有随机回退。
- 不重刷fastboot，不直接解析eMMC环境区，不修改rootfs或bootargs分区。
  PHY校准/时序和网络诊断清理保持。仅此MAC路径通用化，当前PHY校准仍是本板值。

测试：scripts/tests/kernel612-boot-mac-test.py提取实际parser与内核mac_pton，
在ASan/UBSan下验证20组合法/畸形标签（含不同设备MAC、两种格式、优先级、
截断/溢出/越界/无效地址）及50000随机输入，无越界/未定义行为。
Image/DTB编译通过且无warning/error，新增源文件与相关diff checkpatch通过。
System.map确认MAC安装initcall在OF默认设备创建3s initcall之前，boot_args在
.data段未被BSS清除。FIP CRC、入口对齐、BSS/DTB、1GiB/rootfs和容量检查通过，
静态DTB无mac-address/local-mac-address属性及本机MAC字节，兼容选项确认编入。
尚未上板，不能认定实际固件的ATAGS内容已成功导入。

#35文件 out/hi3798mv200_6.12/hi_kernel_20261028_043209.bin，12,522,099字节；
SHA256 a012e1e75e0e7191aad252a56a5f2530e870678ab63fdee5cc9be562796337c7。
仅烧kernel；进入Debian查看cat /sys/class/net/eth0/address，并检查
运行时/proc/device-tree/soc@f0000000/ethernet@9c30000/mac-address字节。
若fastboot ethaddr确为原厂值，应得到7c:52:59:72:c7:d1；否则以设备实际
ethaddr为准，需核对bootloader配置，不再在镜像中强制写入用户给定MAC。

## 2026-10-28 清理后PHY回归：#37有界就绪等待（待回板）

用户在后续MAC兼容镜像启动后报告eth0不存在，日志为PHY2四次ID均0，FEMAC
connect失败。该日志未提供uname，具体运行版本仍需确认。失败发生于PHY识别，
并非of_get_ethdev_address设置MAC的报错。

对照#32成功日志与清理改动，#32在trim完成后还有串口打印及扫描其他地址产生
的间接延迟；清理后立即读PHY2并单次判错。校准握手完成与ID可读之间可能存在
就绪窗口，属于当前回归假设，尚未被硬件实验确认，不能直接宣称根因已证实。

#37不恢复日志或全地址扫描，改为只对配置PHY2读取两组ID，要求稳定且有效；
用内核read_poll_timeout在500ms窗口内重试暂时的0/ffff/变化值，超时才输出
最终ID。MDIO真实IO错误继续及时返回。保留fastboot ethaddr导入与静态DT无MAC，
不回退到固化地址。实际每轮耗时含MDIO事务与调度，500ms为poll超时窗口而非
硬实时启动耗时保证。

新增scripts/tests/kernel612-phy-ready-test.py，从实际driver提取校验helper、
从内核提取read_poll_timeout宏，使用模拟时间/MDIO测试80ms延迟就绪、全0超时、
短暂半无效响应、持续不稳定ID、IO错误，ASan/UBSan运行通过且只访问PHY2。
原MAC解析器20向量/50000输入测试仍通过。最终Image/DTB编译无warning/error，
相关checkpatch和diff --check通过；FIP/uImage CRC、对齐、BSS/DTB、1GiB/rootfs、
固件MAC选项和无静态MAC、临时诊断日志未恢复检查通过。尚未上板。

#37文件 out/hi3798mv200_6.12/hi_kernel_20261028_043926.bin，12,522,099字节；
SHA256 ee925549bd77e4a943f2261d18a2f9d7c38979566207834cc6e439a768b79de8。
仅烧kernel。提供uname -a及HiSTB/FEMAC/PHY/MDIO日志，并读取eth0/address，
分别验证PHY回归是否修复，以及fastboot MAC导入是否在真实固件上成功。


## 2026-10-28 温度监测和 Debian 旧模块服务兼容（#38，待回板）

原 SSH 欢迎信息从 /proc/msp/pm_cpu 读取 Tsensor，该节点依赖旧 SDK PM
模块，不能直接沿用到 6.12。新增 CONFIG_SENSORS_HI3798MV200=y，设备树
映射 PMC Tsensor f8a23028 和 OTP f8ab0000；按 SDK MV200 mpu_init_temp /
mpu_get_temp 的 0x72 采样配置、八样本平均和 138/793 系数计算温度。
从 OTP 0x258 读取带符号温度校准偏移，命令仅启用读取，不访问 OTP
编程数据、地址或启动寄存器。读取超时会报错，不伪造校准值。驱动仅提供
hwmon temp1_input（毫摄氏度），不接管调频或过温控制；硬件读数尚待验证。

hisilicon-temperature 优先读取 thermal/hwmon，保留旧 /proc 节点回退；
没有有效传感器时显示 N/A。60-welcome 改为调用此 helper。

旧 hisilicon-modules.service 增加 current-kernel.conf drop-in，检查
/lib/modules/%v/kernel/drivers/common/hi_media.ko，当前内核没有配套模块时
跳过。保留加载脚本的精确内核版本检查和 4.4 服务，不强行加载旧模块。
这只是消除不兼容服务启动失败，6.12 的 HDMI/多媒体驱动尚未移植。
Debian systemd v232 支持 %v 和 ConditionPathExists 参数的 specifier 展开：
https://raw.githubusercontent.com/systemd/systemd/v232/src/core/unit-printf.c
https://raw.githubusercontent.com/systemd/systemd/v232/src/core/load-fragment.c

验证：Image/DTB 构建成功；驱动 checkpatch 0 errors/0 warnings；温度转换、
带符号 OTP 偏移、超时/错误和 OTP 读命令白名单 ASan/UBSan 测试通过；
MOTD 缺失、旧节点、hwmon、负温度及非法读数回退通过；PHY 就绪与 MAC
解析测试仍通过。FIP/uImage CRC、入口对齐、BSS padding/追加 DTB、1GiB
及 rootfs 配置检查通过。温度、PHY 回归修复及固件 MAC 仍需实际设备确认。

镜像：out/hi3798mv200_6.12/hi_kernel_20261028_085108.bin，12522207 字节。
SHA256 c3c9a919c9618c4e9a0ad19566ce1fa62d6607e043a1308a02f1de4fbee26833
Debian 配套包：out/hi3798mv200_6.12/debian612-runtime-compat.tar.gz。
SHA256 52e460f7481e7dc5aeb85ae5976ae899bbecf03c7c66b1961f0bf9d8f664ffb5
此包仅包含服务 drop-in、温度 helper 和 60-welcome 三个文件；烧 kernel
不会自动更新 Debian rootfs，需另行将包复制到 Debian /tmp 后执行：

```sh
tar -xzf /tmp/debian612-runtime-compat.tar.gz -C /
systemctl daemon-reload
systemctl reset-failed hisilicon-modules.service
systemctl start hisilicon-modules.service
/usr/local/sbin/hisilicon-temperature
systemctl status hisilicon-modules.service --no-pager
```

使用新镜像重启后重新 SSH 登录检查 Temp；若 N/A，提供
`dmesg | grep -iE 'tsensor|calibration|hwmon'` 及
`grep . /sys/class/hwmon/hwmon*/name /sys/class/hwmon/hwmon*/temp1_input`。

## 2026-10-29 视频硬解链继续移植（本地阶段）

当前基础网络和 HDMI/fbcon 的实际状态以 docs/linux612-multimedia-audit.md
后续上板记录为准；本文件此前“多媒体尚未移植”的阶段描述已过时。
本次按用户选择推进 VFMW/VPSS/VDEC，3 个视频模块加原 9 个公共/显示模块
已完成独立内核下的编译及 modpost。新增真正的 kernel-only WB streaming DMA
后端，接入 VFMW/PMV；不通过 coherent/WB 别名或空缓存实现冒充成功。
故障注入主机测试覆盖缓存选择、同步、DMA-BUF、分配失败及整批导入回滚。

详细改动、复现命令和限制见 docs/linux612-multimedia-audit.md 的
“视频硬解链本地移植”节。构建快照在 out/hi3798mv200_6.12/video-stage2/，
不是烧写或安装包。用户已明确暂不进行设备验证，未刷机、未部署模块、
未重启设备；实际硬解、VPSS 视频输出及播放能力均未确认。

## 2026-10-29 音频链继续移植（本地阶段）

按用户要求继续 ADSP/AIAO/ADEC，独立 -media-audio 内核启用 ALSA/ASoC。
3 个音频模块与原公共/显示/视频链共 15 个模块已通过编译和 modpost，
补齐现代 ASoC 组件注册、PCM buffer/timer 生命周期、真正 WB AIP 分配和
有边界的 MMZ CPU 映射复用。新增故障注入测试通过；具体范围及限制见
 docs/linux612-multimedia-audit.md 的“音频链本地移植”节。

快照：out/hi3798mv200_6.12/audio-stage3/，由
scripts/archive/media612/build/audio-package.sh 生成，不是烧写/安装包。用户此前要求
暂不上板，本轮仍未部署或测试设备；ALSA 实际枚举、HDMI 出声、采样时钟、
输入和压缩音频能力均未确认。原显示与视频快照保留。

### 音频首次上板测试（2026-10-29）

用户恢复测试后，已在 192.168.5.28 备份原内核分区并切换至 media-audio。
15 个模块全部加载，HISI-AIAO 声卡枚举成功；48kHz 双声道 S16_LE PCM
完成 3 秒、10 秒及三次 1 秒播放/排空/关闭测试。HDMI 播放时取消静音，
CTS/N 与参考值一致；实际听感仍待确认。视频仅验证模块加载，未解码码流。
MMZ、显示、网口和系统服务检查正常。独立产物、日志及回退说明在
out/hi3798mv200_6.12/audio-boardtest/，详情见多媒体审计文档最新一节。

2026-10-29 补充：重新播放 10 秒 HDMI PCM 测试音后，用户确认能听到声音；
48kHz 双声道 S16_LE 基础 HDMI 出声已上板通过，其他音频模式仍待验证。

### H264 硬解首次上板通过（2026-10-29）

普通 ES→VFMW→VPSS 路径完成 320×240、25 帧 Baseline 全 I 及 Main I/P/B
码流解码，两组均取出 25/25 帧，各自首帧 76800 个亮度像素与软件解码
逐点一致。停止和释放检查通过，音频/MMZ 回归正常。视频尚未送 HDMI
窗口，未测 HEVC、高清分辨率、长时间压力和音视频同步；单 I 帧专用接口
仍待修复。独立快照、日志和回退说明在 video-boardtest/，此前快照保留。

### 2026-10-29 TF 与真实 H.264 片源

TF/SDIO0 在6.12上识别32GB SDHC，25MHz/4bit/3.3V，只读挂载。用户卡上1920×820 H.264 High原片提取25帧（不转码），硬解取得25个唯一帧索引；VPSS有重复输出，首帧与软件参考有像素差异，尚未确定原因，未验证HDMI视频播放。原Main IPB小分辨率和PCM写入回归通过。测试快照、哈希、只读挂载和自动挂载恢复步骤见 out/hi3798mv200_6.12/tf-boardtest/README.txt 与 docs/linux612-multimedia-audit.md。

### 2026-10-29 HDMI 视频与原片声音

TF卡20秒H.264原片已通过HDMI窗口播放，用户确认画面和原片声音都有。VDEC/VPSS输出显式送入WIN队列，显示到片尾索引500，清理和控制台恢复正常。声音为主机AAC软件解码后板端ALSA播放，未验证板端AAC或音画同步。证据及复现：out/hi3798mv200_6.12/hdmi-boardtest/README.txt。

### 2026-10-29 板端直接播放 TF 容器

20秒H.264/AAC片源已由板端直接从TF卡解复用、硬解视频、软件解码AAC并通过HDMI输出，用户确认画面和声音都有；不再依赖主机预处理。501个唯一视频索引全部送屏、PCM排空及清理通过。音画仍有约120–150ms采样偏差，实验丢帧校正默认关闭。证据及复现：out/hi3798mv200_6.12/container-boardtest/README.txt。

### 2026-10-29 音视频分线程对齐

新隔离工具分离解复用、视频送屏、音频解码/ALSA写入，以有上限AAC队列和首帧后启动声音缩小偏差。两轮均完整保留501个唯一视频索引，无主动丢帧，每秒时钟采样最大偏差38.7ms；SIGTERM中断清理与重新完整播放通过。属于20秒片源的软件采样结果，未证明长片/HDMI物理端到端同步，新的口型听感确认仍待返回。详情：out/hi3798mv200_6.12/sync-boardtest/README.txt。

2026-10-29 同步版本再次按用户要求重播：用户明确确认“画面流畅，声音基本同步”。本轮完整501唯一视频索引、1002输出、主动丢帧0、960512音频采样帧，资源清理全部返回0；1至19秒测量窗口内最大采样偏差38.7ms，20秒尾部/排空阶段采样57.3ms，不应把38.7ms解释为所有阶段或HDMI物理测量上限。此确认补充此前“同步版本现场确认待返回”的记录；长片及其他格式仍未验证。

### 2026-10-29：HEVC Main10 首轮异常中断，尚未通过

新增隔离的 `scripts/archive/media612/src/container-hevc-play.c`，保留已验证同步播放器。板端元数据确认 TF 的 Tiger 片源为 HEVC Main10 1920x1036/24fps，默认 AC3 48kHz 六声道；新工具限定不超过1080p、取前20秒，声音软件解码并下混为48kHz立体声。初始化返回0，日志记录 `AUDIO_START first_display_pts=0`，随后 SSH 中断；没有完整播放、同步或清理结果。后续 TCP22 可连接但 SSH 标识前即关闭，未取到内核日志，不能推断为重启、OOM或某个驱动故障。未修改内核、模块或启动分区。恢复管理连接后须先取故障证据，分离解码/显示/音频测试，再重试组合播放。证据：`out/hi3798mv200_6.12/hevc-boardtest/README.txt`。

2026-10-29 用户断电重启后已恢复 SSH。仅当前启动 journal，无 /sys/fs/pstore；现存日志未定位上一轮异常原因。重新加载六个音视频模块，TF整盘/分区设只读并以ro,noload挂载。H.264基线重播通过：501唯一帧、1002输出、960512音频采样帧、无主动丢帧，清理全0；本轮最大时钟采样偏差58.7ms。

新增 `scripts/archive/media612/src/container-audio-smoke.c`，不初始化视频硬件，单独读取Tiger片源默认AC3六声道，板端软件解码并下混48kHz立体声，四分之一音量。20秒960000采样帧写入和排空通过，退出PCM关闭，可用内存恢复约899MiB、SSH持续可用。该结果表明AC3音频路径在此独立用例中可正常结束，不证明与Main10并行时稳定，也不能据此确定上一轮故障属于视频驱动。日志 recovery-h264.log、ac3-audio-only.log、ac3-active-state.log、reboot-diagnostics.log 位于 hevc-boardtest。Main10完整播放仍未通过。

### 2026-10-29：Main10 分段测试与 CMA 分配失败证据

新增隔离工具 vdec-hevc-smoke.c（仅普通ES解码/VPSS，不接WIN/音频）与 hevc-hdmi-smoke.c（短视频窗口，不接音频）。合成320x240 Main10与TF原片1920x1036 Main10各25帧均返回25个唯一索引，释放与清理全0；这只验证短流返回帧，未验证像素一致性。合成Main10的5秒125帧经WIN播放至索引124，用户重播后明确确认“能看到，画面正常变化”。

将原片前120帧以24fps接入WIN后再次SSH断连，未取得正常退出结果。本轮主机实时保存内核日志 window-tiger-kernel.log：mmz-pool __cma_alloc申请923页失败（-12），128MiB池共32768页仅2733页空闲且呈小块分散。这是全分辨率送屏测试期间的直接内存分配失败证据；尚无panic/调用栈，不能认定其为系统失联的唯一原因。后续须检查分辨率相关缓冲区需求、生命周期及分配失败处理，评估池容量，避免直接反复运行组合播放器。测试未修改内核/模块/启动分区，TF保持只读。工具、流和日志均位于 hevc-boardtest；原片完整Main10播放仍未通过。

### 2026-10-29：缩小窗口未避免分配失败，192MiB独立镜像待上板

用户再次重启后SSH恢复，系统约898MiB可用。仅加载视频模块，尝试854x480虚拟窗口（原1280x720虚拟屏），原片前120帧仍在申请923/991页时CMA失败，mmz-pool仅2801/32768页空闲且碎片化；随后SSH断连，未取得清理结果。缩小窗口未解决问题，停止相同128MiB配置的重复试播。日志 small-window-kernel.log、window-tiger-small.log。

新增独立DT hi3798mv200-media-hevc.dts，仅将mmz_pool由128MiB改为192MiB，其余属性保持不变；原DT与现用128MiB镜像保留。构建cma192/hi_kernel.bin（13178815字节，SHA256 3d344ac0a8beea2011f5bd4aa7f8ed5531c3b3dfb0a81dd609e594aae9582b3b），已验证FIP边界/BL33对齐、uImage双CRC、内核Image一致、BSS填充、追加DTB一致；反编译差异仅媒体池size。该镜像尚未部署或上板通过，增大池仅是容量对照实验，不证明已修复分配失败后的卡死。需恢复板子管理连接后备份当前p6、写入并回读验证，再启动测试。

### 2026-10-29：192MiB媒体池上板，Main10原片音画短测通过

部署独立192MiB DT镜像，仅修改mmz_pool容量，Image与模块不变。写入前备份完整p6到板端和本地kernel-before-cma192.bin（SHA256 9acdf5cf9a71b6f565f63713c1c0477f443e78ee0dcc08770b92c7865d9c32f4）；旧FIP前缀匹配128MiB基线。新FIP写入p6并精确长度回读哈希匹配，重启确认pool范围0x2c000000..0x37ffffff、192MiB，额外默认CMA16MiB仍在。当前启动分区已采用192MiB实验配置。

此前失败的原片120帧全屏WIN用例及重播均完成，用户确认“有正常变化的画面”。随后直接从只读TF容器读取HEVC Main10 1920x1036/24fps，硬解视频，AC3六声道板端软件解码下混48kHz双声道：20秒受限试播记录479个唯一索引0..478、960000音频采样帧、主动丢帧0，退出清理全0，用户确认“画面和声音都有，基本同步”。截止条件为某流到20秒，不应声称完整保留原片精确20秒范围所有视频帧。1<audioSeconds<19的软件时钟采样最大偏差68.3ms，不是HDMI物理端到端测量。

本轮实时内核日志未出现CMA分配失败；播放中总CMA空闲快照75920KiB、退出191112KiB，PCM关闭，无残留通道节点。SIGTERM2秒中断返回timeout124预期，清理全0；中断用例程序FAIL不计为完整播放通过。增大池解决了这些短用例的分配失败，未修复/证明128MiB下错误处理健壮性，也未证明长片、4K/HDR、字幕/跳转、压缩音频硬解或Qt整合。完整证据与回退说明：out/hi3798mv200_6.12/hevc-boardtest/cma192/README.txt。

192MiB配置后H.264回归完成：501唯一视频帧、1002输出、960512音频采样帧、主动丢帧0、软件时钟采样最大偏差38.7ms，退出清理全0。日志cma192/h264-regression.log；最终SSH正常、PCM关闭、TF只读。

### 2026-10-29：Main10/AC3 两分钟连续播放

新增隔离 `scripts/archive/media612/src/container-duration-play.c`，保留已验证播放器，支持20..300秒（默认120）及duration+8秒墙钟上限。按音视频各自DTS截止后再结束输入，避免原先任一流到20秒即截断另一流；B帧重排会产生截止PTS之后少量视频，非精确裁剪。唯一索引表扩至32768，验收阈值与采样区间随时长缩放。先20秒检查482唯一索引、960000音频采样帧、清理全0。

192MiB媒体池上直接TF读取Tiger片源，HEVC Main10 1920x1036/24fps硬解，AC3六声道软件解码下混48kHz立体声：120秒试播完成，2883唯一索引0..2882、5760000音频采样帧，主动丢帧0、清理全0。120个每秒时钟样本范围-60.3..-17.7ms，最大绝对值60.3ms；只代表本次软件PTS/ALSA进度采样，不是物理HDMI同步测量。有效RSS采样固定24800KiB，播放中CMA空闲75920KiB、退出191580KiB（含默认池），未出现新CMA失败；不能据两分钟证明全片稳定或不存在缓慢泄漏。现场听感问题已询问，尚未返回本轮确认。最终PCM关闭、SSH正常、TF整盘/分区只读，ro/noload挂载。

构建、日志、timing-summary.json及复现：out/hi3798mv200_6.12/duration-boardtest/README.txt。板端/本地程序SHA256一致72576a3118fd97734f6a2d46d5723372eb2b87670ef5a454749a4c6497f3ea77。未改变内核或模块，仍为192MiB实验镜像；4K/HDR、字幕、跳转、全片及Qt集成未验证。

本轮120秒现场确认已返回：用户明确表示“画面流畅，声音基本同步”，补充此前待确认记录。

### 2026-10-29：Main10重复播放与中断重启检查

192MiB池上使用container-duration-play连续三轮20秒原片试播，均正常结束、清理全0、PCM关闭。三轮分别返回482/483/483个唯一输出索引，每轮960000音频采样帧，最大软件时钟采样偏差32.7/60.3/52.3ms。索引数是SDK返回输出索引计数，不能解释为每轮源图像数严格一致或证明像素一致性。每轮退出CMA空闲191520/191520/192020KiB，未见逐轮明显下降。

另以SIGTERM在3秒中断120秒任务，timeout124预期，清理全0、无SIGKILL、PCM关闭；即时CMA空闲179244KiB，稍后下一轮开始前189340KiB。中断后再次完整播放20秒通过，483唯一输出索引、960000采样帧，最终空闲192020KiB恢复至此前完整退出水平。即时差异原因未定位，可能涉及延迟回收/共享CMA页占用，不能仅据此宣称无任何泄漏。最终无残留通道proc节点（仅vdec_ctrl），TF整盘及分区仍只读。没有新的现场口型确认，本轮是程序/资源生命周期检查。

新增便捷构建入口scripts/archive/media612/build/duration-build.sh，重新构建哈希仍为72576a3118fd97734f6a2d46d5723372eb2b87670ef5a454749a4c6497f3ea77。日志位于out/hi3798mv200_6.12/cycle-boardtest。当前仍使用192MiB实验启动镜像；全片、4K/HDR和Qt整合尚未完成。

### 2026-10-29：Qt控制协议准备，stdin STOP上板通过

审查Qt PlayerController与runtime/start-media.sh：现有启动路径仍依赖hi_omxvdec/GStreamer，不能直接替换成独立试播程序；协议和图层差异记录在docs/linux612-player-integration.md。container-duration-play.c新增可选HISTB_CONTROL_STDIN环境开关，启用时用poll按行接收STOP，复用原子停止标志和正常线程/资源清理，超长或其他命令报不支持。未启用不读取stdin；stdin EOF不停止播放。未提供完整Qt协议，未替换既有启动脚本/服务。

隔离程序container-control-play上板验证：播放3秒后分两次发送ST和OP\r\n，识别CONTROL STOP，退出1（主动中断语义），各项清理全0，PCM关闭，CMA空闲191984KiB；未触发timeout124或SIGKILL。随后启用stdin控制但重定向/dev/null，完整20秒重播通过并退出0，验证EOF不误停。新程序和日志位于control-boardtest，已验证的原duration/hevc/sync板端程序保留。

同时尝试300秒播放，但主机日志停在129秒、SSH复用连接中断，没有完整结束结果，不能计为5分钟通过。重新密码登录正常，uptime连续、无剩余播放器进程、CMA空闲192020KiB；此轮未捕获新的CMA分配失败，不能推断程序完整播放或异常退出原因。后续长测应将日志/退出码独立保存在板端，避免SSH连接中断导致结果丢失。120秒确认通过记录不受影响。

### 2026-10-29：状态/进度协议与板端持久结果

container-duration-play.c新增可选HISTB_PLAYER_PROTOCOL：将原stdout诊断重定向stderr，以独立stdout回报STATE PLAYING、PRESENTED、POSITION position_ms duration_ms及STATE STOPPED。首帧信息实际可用后才回报开始；时长取容器元数据，受限片段结束不伪报全片EOS。真实失败发ERROR，主动STOP保持中断退出1。仅是Qt后端协议子集，暂停、跳转、字幕、选轨及UI图层尚未接入，现有Qt脚本/服务未替换。

新增scripts/archive/media612/src/run-duration-trial.sh，板端nohup运行，保存播放/协议、前后内核日志、内存/PCM状态及原子发布exit-status。20秒持久试播在启动SSH命令返回后独立完成，退出0；主机取回验证PLAYING/PRESENTED顺序、POSITION单调、片尾>19s、STOPPED及PCM关闭。另stdin STOP在3秒触发，stdout仅含协议、退出1，清理全0、PCM关闭。本轮没有重做5分钟验证。证据out/hi3798mv200_6.12/protocol-boardtest。

### 暂停和跳转试验（2026-10-29）

ALSA播放流新增PAUSE能力；暂停停止周期投递并调用AO Track Pause，恢复使用Track Start且保留ring位置，不走初始START的Flush/首帧重置。命令work使用READ_ONCE快照与WRITE_ONCE投递。仅声明播放流的暂停能力，录音流未启用。

板端当前手动加载 `/root/histb612-audio-test/hi_aiao-pause.ko`，旧模块保存在hi_aiao.before-pause.ko和原hi_aiao.ko。启动镜像未修改、模块未自动安装。模块不可卸载，回退需重启并重新加载旧hi_aiao.ko；192MiB池镜像保持。

`container-duration-play.c`增加PAUSE/PLAY，暂停PCM与WIN，停止后续视频接收和音频写入；暂停时继续处理控制输入。最多允许累计30秒暂停，防止试播无限挂起。正常、STOP和超时退出都先解除PCM暂停，再join线程和释放资源。原始20秒、120秒验证程序仍保留在板端。

`container-seek-play.c`在独立可执行程序中增加SEEK相对秒数（-3600..3600），相对最近一次显示进度计算，精度约1秒。停止并销毁旧会话后重新打开容器，从目标之前关键帧解码，释放目标前的视频输出并跳过目标前音频包，首个新画面后启动声音。新窗口/解码/PCM会话避免混用旧引用；任一CLEAN失败不进入下一会话。当前是受限片段播放器，不能当完整Qt后端使用，靠近文件结尾和缺失时间戳的跳转尚未验证。

验证：暂停约4秒后恢复并完成20秒；两次PAUSED音频快照间隔2秒，hw_ptr=125952、appl_ptr=133632均不变；PAUSED状态STOP正常清理退出。前跳约30秒再后退15秒，回报位置约33秒和22秒；另前跳10秒后暂停/恢复并播完20秒，960000采样帧、最大时钟采样偏差22.3ms、清理全0。未取得本轮现场暂停/跳转观感确认。

构建：`scripts/kernel612/tests/display-probe.sh aiao`，`scripts/archive/media612/build/duration-build.sh`，`scripts/archive/media612/build/seek-build.sh`。
暂停模块SHA256：196b6bc375ab8ac88674a87389699b598e027bc34dd81efddeda6743fd3f99f5。
跳转试播程序SHA256：7d9c53ca34e65cf85c2a35a74d546ed4f6c9fdcc6274c9c0d6ae8650904762de。
证据：pause-boardtest、seek-boardtest。

### 2026-10-30：五分钟持久试播完成，补齐音量控制

板端nohup独立记录的300秒Main10/AC3试播完整完成，exit-status=0，7203个唯一输出索引、14400000音频采样帧，主动丢帧0，清理全0、PCM关闭。本轮使用前述7d9c53ca...的跳转试播程序、196b6bc3...暂停模块及192MiB池。活动采样窗口最大偏差60.3ms，全300个CLOCK样本（含边界）范围-64.3..-26.3ms；均属软件时钟采样，不代表物理HDMI测量。中间CMA空闲快照76176KiB，前后状态及完整内核日志位于seek-boardtest/main10-durable-300s；未捕获新CMA分配失败。未取得本轮5分钟现场口型确认，也不能据此证明全片稳定。此前SSH截断的5分钟试验仍保留为未通过验证。

duration与seek源码增加VOLUME 0..1，使用原子固定点增益在板端软件PCM阶段调节，默认0.25；拒绝NaN、越界与无效字符串，控制帧边界生效。独立container-ui-play验证VOLUME0、恢复0.25、拒绝2/nan，随后SEEK10并完整播放20秒，960000音频采样帧、最大采样偏差41.3ms、清理全0、退出0。未请求本轮静音听感确认。最新UI控制试播程序SHA256 a919734762c3a22450435ff1d490f83ab4f967b0b8200ff6fde08e41593be860，原已验证程序保留。

Qt接入现状：板端Qt5.7.1有linuxfb平台插件，但现有启动器强制Mali/EGLFS，未发现/dev/mali或已部署的软件scenegraph插件；尚未验证Qt Quick软件显示，未修改其服务。STOP/PAUSE/PLAY/SEEK/VOLUME与状态/进度回报只是控制协议子集，尚缺选轨、字幕、变速、完整EOF及图层共存，不能声称Qt播放器已完成移植。当前新音频模块仅手动加载，重启不会自动加载；旧模块和192MiB启动镜像备份保留。最终SSH正常，PCM关闭、无残留通道节点，TF保持块级只读及ro/noload。

### 2026-10-30：Mali GPU 与 Qt Quick 首次运行

GPU 实验内核已写入 p6，完整旧 p6 备份保留。Mali r8p0-01rel0、原生 GPU clock/regulator 及单一 400MHz/910mV OPP 首次加载成功；EGL 像素/窗口生命周期测试通过，用户确认连续 GPU 彩色画面。Qt5.7.1 EGLFS 场景完成约10秒612帧并生成非黑截图，现场文字/动画确认仍待重播。完整 Qt 播放器与视频图层尚未接通。

解绑后的重新绑定暴露 framebuffer 校验范围遗留及错误路径重复清理问题，已继续修复；修复版尚未通过上板回归。正常重启后 SSH 持续拒绝连接，已请求断电重启，尚不能确认启动状态。详情、镜像/备份哈希、构建和证据见 [GPU bring-up 记录](docs/linux612-gpu-bringup.md)。此前192MiB媒体内核不再是当前p6镜像；新GPU内核的音视频回归尚待完成。

断电恢复后Mali v4加载正常，一次解绑/重绑及重绑后EGL生命周期回归通过，用户确认Qt场景文字/卡片/动画正常。新GPU内核下20秒Main10/AC3退出0、483个唯一输出索引、960000音频采样帧、软件采样最大偏差44.3ms、清理全0及PCM关闭。完整播放器主界面隔离运行20秒退出0，旧播放后端尚未接入；继续试验黑色色键的Qt/硬解图层共存。正常reboot前SSH拒绝连接的原因仍未确定，不能声称重启问题已修复。


## 默认 GPU / Wi-Fi 平台构建（2026-11-03）

`make -f Makefile.6.12`、`kernel612` 和 `kernel612_fip` 现统一构建完整平台，
默认 `6.12.0-histb`，使用 `hi3798mv200-media-wifi.dtb`。
厂商 GPU、媒体、xHCI 模块与内核同一次构建，不再由 Debian 镜像只取15个媒体模块。
输出在 `out/hi3798mv200_6.12/platform/bookworm/kernel-candidate/`，
Debian 工程默认读取该位置。`scripts/kernel612/build/platform*.{sh,py}`
持有共同实现，HisiELEC 仅通过包装器选择自己的输出目录与版本。
原 `kernel612_image` 和 `kernel612_raw_fip` 是明确的底层内核单独构建入口。
主 SDK 的传统 `Makefile`/`cfg.mak` 仍属于4.4流程，不隐式混入6.12产物。

RTL8188FU 固件固定上游提交并校验 SHA256，附带许可证。通用镜像不含热点密码。
默认构建当前仍需要已准备的 SDK 媒体探针基础构建（包括 initramfs、BL31 和
媒体模块 Kbuild）；缺少这些前置产物不代表支持从空目录完整重建 SDK。
内核工作树变更同时导出为 `patches/6.12/0003-arm64-hisi-complete-default-USB-and-WiFi-host.patch`，
已验证能从内核基线 `11d53ca7a` 在独立索引中精确复现11个变更/新增源码文件；
现已提交为内核 `15dc41242`，补丁已同步导出。
