# Hi3798MV200 适配 Linux 6.12 移植任务清单

> 创建时间：2026-10-27
> 目标：从 Linux 4.4.35 → Linux 6.12，先实现最小启动（shell），再逐步恢复完整功能

---

## 零、Git 分支与补丁管理 ✅ 已完成

| 仓库                                  | 分支               | 说明                                            |
| ------------------------------------- | ------------------ | ----------------------------------------------- |
| SDK 仓库                              | `4.4-hi3798mv200`  | 4.4 基线快照（可编译、可烧录），提交 `140ee55b` |
| SDK 仓库                              | `6.12-hi3798mv200` | 6.12 迁移开发分支（从 4.4 基线分出）            |
| 内核仓库 `source/kernel/linux-6.12.y` | `hi3798mv200-6.12` | 内核改动提交于此（基于 tag `v6.12`）            |
| SDK `patches/6.12/`                   | -                  | 自动导出的内核补丁（纳入 SDK git）              |

**为什么内核不进 SDK 仓库：** 内核源码 ~1.5GB，且 4.4/6.12 两套树会拖慢 git；采用"内核仓库提交 + 补丁导出"方式管理，详见 `patches/README.md`。

```bash
# 常用命令
git checkout 4.4-hi3798mv200       # 回看 4.4 基线
git checkout 6.12-hi3798mv200      # 6.12 开发

./scripts/kernel612-patch.sh status # 内核改动统计
./scripts/kernel612-patch.sh gen    # 导出补丁到 patches/6.12/
./scripts/kernel612-patch.sh apply  # 在干净 v6.12 上重放补丁
```

> 注意：当前仓库仅本地提交，未 push 到远端。

---

## 一、环境准备 ✅ 已完成

| 项目        | 路径/版本                                                        | 状态 |
| ----------- | ---------------------------------------------------------------- | ---- |
| 6.12 工具链 | `tools/linux/toolchains/arm-gcc12-linux-gnueabihf/` (gcc 12.2.1) | ✅   |
| 6.12 源码   | `source/kernel/linux-6.12.y/` (tag v6.12, shallow clone)         | ✅   |
| 编译框架    | `cfg.mak.6.12` + `Makefile.6.12`                                 | ✅   |
| 输出目录    | `out/hi3798mv200_6.12/`                                          | ✅   |

**编译命令：**

```bash
make -f Makefile.6.12 kernel612_defconfig
make -f Makefile.6.12 kernel612 -j4
```

---

## 二、内核主线对 hi3798mv200 的支持现状

### 6.12 主线已有（可复用）

- `arch/arm/mach-hisi/`：海思平台基础代码（DT_MACHINE_START 框架）
- `drivers/clk/hisilicon/crg-hi3798cv200.c`：hi3798cv200 时钟/复位（同族可参考）
- `drivers/clk/hisilicon/clk.c/h`：通用时钟框架
- `arch/arm/configs/hisi_defconfig`：基础配置模板

### 6.12 主线**没有**（需自己写）

| 模块          | 4.4 位置                                     | 6.12 是否需要          | 工作量 |
| ------------- | -------------------------------------------- | ---------------------- | ------ |
| DTS/DTSI      | `arch/arm/boot/dts/hi3798mv200.dts` (874 行) | ✅ 必须重写            | ⭐⭐⭐ |
| mach 平台代码 | `arch/arm/mach-hi3798mv2x/` (537 行)         | ✅ 移植到 mach-hisi    | ⭐⭐   |
| CRG 时钟驱动  | 内嵌于 mach 代码                             | ✅ 需独立驱动          | ⭐⭐⭐ |
| SMP 启动      | `platsmp.c` `hotplug.c` `headsmp.S`          | ✅ 需适配 6.12 API     | ⭐⭐   |
| GIC 中断      | 主线 arm-gic 已支持                          | ✅ 配置即可            | ⭐     |
| pinctrl       | 主线无 hi3798                                | ✅ 需新写              | ⭐⭐⭐ |
| 看门狗复位    | 内嵌于 core.c                                | ✅ 适配到 reset 子系统 | ⭐     |

### MSP 驱动（49 个模块）

全部位于 `source/msp/drv/`，**第二阶段**才考虑，第一阶段不涉及。

---

## 三、第一阶段：最小启动到 Shell（当前阶段）

### 3.1 内核配置（defconfig）

**文件：** `source/kernel/linux-6.12.y/arch/arm/configs/hi3798mv200_defconfig`

**最小必需项：**

```
CONFIG_ARCH_HISI=y
CONFIG_ARCH_MULTI_V7=y
CONFIG_CPU_V7=y
CONFIG_ARM_GIC=y
CONFIG_ARM_TIMER_SP804=y
CONFIG_COMMON_CLK=y
CONFIG_COMMON_CLK_HI3798CV200=y     # 复用 cv200 时钟驱动
CONFIG_SERIAL_AMBA_PL011=y          # hi3798mv200 使用 PL011 UART
CONFIG_SERIAL_AMBA_PL011_CONSOLE=y
CONFIG_HZ_100=y
CONFIG_VMSPLIT_2G=y                 # 海思内存布局
CONFIG_HIGHMEM=y
CONFIG_DEVTMPFS=y
CONFIG_DEVTMPFS_MOUNT=y
CONFIG_BLK_DEV_INITRD=y             # 第一阶段用 initramfs
CONFIG_TMPFS=y
CONFIG_PROC_FS=y
CONFIG_SYSFS=y
# 以下可选，看是否启用
CONFIG_MMC=y                        # SD/eMMC
CONFIG_MMC_DW=y                     # DesignWare MMC(若使用)
CONFIG_NET=y
CONFIG_STMMAC_ETH=y                 # 海思常用以太网
```

### 3.2 设备树移植（DTS）

**源文件：** `source/kernel/linux-4.4.y/arch/arm/boot/dts/hi3798mv200.dts`
**目标位置：**

- `source/kernel/linux-6.12.y/arch/arm/boot/dts/hisilicon/hi3798mv200.dtsi`（SoC 级）
- `source/kernel/linux-6.12.y/arch/arm/boot/dts/hisilicon/hi3798mv200.dts`（板级）

**移植要点：**

1. **拆分 dtsi/dts**：把 SoC 固有部分（CPU/GIC/时钟/UART/外设寄存器）拆到 `.dtsi`，板级差异留在 `.dts`
2. **更新 compatible 字段**：从 `"hi3798mv200-series"` 改为 `"hisilicon,hi3798mv200"`
3. **时钟绑定**：4.4 用私有 clock 描述，6.12 必须改用 `crg-hi3798cv200.c` 风格的 clock-controller 节点
4. **GIC 绑定**：更新为标准 `arm,gic-400` 或 `arm,cortex-a7-gic`
5. **去掉私有属性**：海思私有属性（`hisi,*`）需要逐个评估是否还有对应驱动

### 3.3 mach 平台代码移植

**目标：** 在 6.12 的 `arch/arm/mach-hisi/` 下新增支持，或新建 `mach-hi3798mv200/`

**方案 A（推荐）：扩展 mach-hisi**

```
arch/arm/mach-hisi/
├── Kconfig                 # 添加 ARCH_HI3798MV200
├── Makefile                # 添加 obj-$(CONFIG_ARCH_HI3798MV200) += hi3798mv200.o
├── hisilicon.c             # 现有（hi3620）
├── hi3798mv200.c           # 新增：DT_MACHINE_START + 最小初始化
├── platsmp-hi3798mv200.c   # 新增：SMP 启动
└── headsmp-hi3798mv200.S   # 新增：从核启动汇编
```

**Kconfig 添加：**

```kconfig
config ARCH_HI3798MV200
    bool "Hisilicon Hi3798MV200 family"
    depends on ARCH_MULTI_V7
    select ARM_GIC
    select ARM_TIMER_SP804
    select COMMON_CLK
    select COMMON_CLK_HI3798CV200
    select HAVE_ARM_SCU if SMP
    select HAVE_ARM_TWD if SMP
    help
      Support for Hisilicon Hi3798MV200 SoC family
```

**核心逻辑（对照 4.4 core.c）：**

- `hi3798mv2x_dt_board_compat` → 改 `"hisilicon,hi3798mv200"`
- `hi3798mv2x_init_early` → L1 prefetch 配置（保留，可选）
- `hi3798mv2x_restart` → 看门狗复位（保留，改用 syscon/reboot 框架）
- `hi3798mv2x_map_io` → **大部分可以去掉**（6.12 ioremap 已足够）
- `hi3798mv2x_reserve` → memblock 保留（看是否需要）

**SMP 移植要点（对照 4.4 platsmp.c）：**

- `pen_release` 全局变量 → 改用 `pen_release` 保留在 head.S 的 `secondary_startup`
- `set_scu_boot_addr` → 6.12 已无 SCU 概念，改用 PSCI 或保留私有 boot 寄存器
- `slave_cores_power_up` → 保留，但需用 `ioremap` 而非 `IO_ADDRESS`
- **关键问题：** 6.12 默认推荐 **PSCI** 启动从核。需确认海思 boot 是否支持 PSCI：
  - 若 boot 支持 PSCI → 用 `enable-method = "psci"`，几乎不需要写 SMP 代码
  - 若 boot 不支持 → 必须移植私有 platsmp

### 3.4 时钟驱动（CRG）

**参考：** `drivers/clk/hisilicon/crg-hi3798cv200.c`

hi3798mv200 与 cv200 的 CRG 寄存器布局类似但**不完全相同**，需对照海思 datasheet 调整：

- PLL 频率表
- 各外设时钟分频系数
- 复位位定义

**建议：** 直接复制 `crg-hi3798cv200.c` 为 `crg-hi3798mv200.c`，按 4.4 内核中 `mach-hi3798mv2x/include/mach/hi3798mv200_crg.h`（如有）的寄存器定义调整。

### 3.5 UART 串口（console）

**好消息：** hi3798mv200 使用标准 ARM PL011 UART，6.12 主线 `drivers/tty/serial/amba-pl011.c` 直接支持。

**DTS 配置：**

```dts
uart0: serial@f8b00000 {
    compatible = "arm,pl011", "arm,primecell";
    reg = <0xf8b00000 0x1000>;
    interrupts = <GIC_SPI 38 IRQ_TYPE_LEVEL_HIGH>;
    clocks = <&crg HI3798MV200_UART0_CLK>;
    clock-names = "uartclk";
};
```

**bootargs：** `console=ttyAMA0,115200 earlyprintk`

### 3.6 存储（eMMC/SD）

hi3798mv200 通常使用 **Synopsys DesignWare MMC** 控制器，6.12 主线 `drivers/mmc/host/dw_mmc.c` 支持。

**DTS 配置：**

```dts
mmc0: mmc@f9820000 {
    compatible = "hisilicon,hi3798mv200-dw-mshc", "snps,dw-mshc";
    reg = <0xf9820000 0x1000>;
    interrupts = <GIC_SPI 50 IRQ_TYPE_LEVEL_HIGH>;
    clocks = <&crg HI3798MV200_MMC0_CLK>;
    clock-names = "biu", "ciu";
    fifo-depth = <0x100>;
    bus-width = <8>;
    cap-mmc-highspeed;
    cap-sd-highspeed;
};
```

### 3.7 网络（Ethernet）

hi3798mv200 常用 **Synopsys DesignWare MAC (STMMAC)** 或海思私有 ETH。

**若是 STMMAC：** 6.12 主线 `drivers/net/ethernet/stmicro/stmmac/` 直接支持。
**若是海思私有：** 需要移植 4.4 的 `drivers/net/ethernet/hisilicon/` 下的驱动。

### 3.8 中断（GIC）

6.12 主线 `drivers/irqchip/irq-gic.c` 已支持 ARM GIC-400，只需在 DTS 中正确描述：

```dts
gic: interrupt-controller@f8401000 {
    compatible = "arm,gic-400";
    reg = <0xf8401000 0x1000>,    /* Distributor */
          <0xf8402000 0x2000>;    /* CPU interface */
    interrupt-controller;
    #interrupt-cells = <3>;
};
```

---

## 四、第二阶段：MSP 驱动适配（暂不启动）

涉及 49 个模块，预计工作量 **6-12 个月**（含调试）：

- vfmw/vdec/venc/vpss/vo/hdmi：视频编解码+显示，V4L2/DRM 框架大改
- tde/hifb：2D 加速+帧缓冲，fbdev→DRM/KMS 迁移
- demux/frontend/adsp/aiao：音视频输入输出
- cipher/advca/klad：安全相关，TEE 接口需匹配 OP-TEE 版本
- gpu：Mali GPU，需要海思提供新内核版本的 GPU DDK

**强烈建议：** 与海思 FAE 联系，索取**支持 5.x/6.x 内核的新 SDK**（如果存在），可省去 90% 工作量。

---

## 五、当前进度

- [x] 环境准备（工具链、源码、框架）
- [ ] 编写 hi3798mv200_defconfig
- [ ] 移植 DTS/DTSI
- [ ] 移植 mach 平台代码（Kconfig/Makefile/DT_MACHINE_START）
- [ ] 移植/适配 CRG 时钟驱动
- [ ] 移植 SMP 启动代码（或改用 PSCI）
- [ ] 首次编译通过（zImage + dtb）
- [ ] 烧录到开发板，启动到 shell
- [ ] 添加 eMMC/SD 支持
- [ ] 添加网络支持
- [ ] （后续）MSP 驱动逐个迁移

---

## 六、风险与挑战

1. **PSCI vs 私有 SMP**：若 boot 不支持 PSCI，SMP 移植工作量翻倍
2. **CRG 时钟**：hi3798mv200 时钟树复杂，寄存器文档不全时易出错
3. **DDR 初始化**：6.12 不再支持 mach 代码中直接初始化 DDR，必须由 boot 完成（一般已由 fastboot 做好）
4. **DTS 绑定验证**：6.12 的 dtc 会做严格的 schema 校验，海思私有属性可能被拒
5. **编译器警告**：gcc 12 比 gcc 4.9 严格得多，老代码可能有大量 `-Werror` 报错

---

## 七、参考资料

- 4.4 内核源码：`source/kernel/linux-4.4.y/`
- 6.12 内核源码：`source/kernel/linux-6.12.y/`
- hi3798cv200 时钟驱动参考：`drivers/clk/hisilicon/crg-hi3798cv200.c`
- 主线 mach-hisi 参考：`arch/arm/mach-hisi/hisilicon.c`
- 海思 SDK 文档：`readme.md`（在 SDK 根目录）
