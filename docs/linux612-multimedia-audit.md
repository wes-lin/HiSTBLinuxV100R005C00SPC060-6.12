# Hi3798MV200 多媒体 6.12 适配初查

> 2026-11-04归档说明：早期媒体验证源码和配套构建脚本已移至 `scripts/archive/media612/`；本文相关路径已更新，历史验证结论保持原样。

范围：本地源码/配置静态检查，尚未进行全量模块试编译或硬件验证；不表示所有源码和固件已确认完整。

## 当前硬件分支

cfg.mak：hi3798mv200 / arm64，SMMU=y，PQ v4.0，HDMI 2.0。
vo/Makefile 选择 vdp_v4_0 + hal/98mv200；hdmi/Makefile 选择 hdmi_2_0、
hal/ctrl/hisiv100、hal/phy/hisiv100、product/hisiv100、osal/hisiv200。
显示 HAL、HDMI、HIFB、TDE 和 PQ 有 C 源码，不能据此断言完整硬解链没有二进制依赖。

## 分阶段适配范围

| 阶段 | 模块/位置 | 需要处理 |
| --- | --- | --- |
| 公共基础 | source/common/drv: hi_media、hi_common | 字符设备、模块函数注册、proc、文件读写、时间、寄存器/缓存接口；先让基础模块编译和装载 |
| 内存基础 | source/common/drv/mmz: hi_mmz | 私有 ION client/handle、CMA heap、DMA-BUF、缓存同步、用户 mmap、私有 hisi SMMU；最主要结构性障碍 |
| 显示参数 | source/msp/drv/pdm: hi_pdm | 原厂显示参数和启动保留内存交接、与新 ATAGS/DT 启动路径的兼容 |
| 显示输出 | source/msp/drv/vo: hi_vou；pq: hi_pq | VDP/PQ 初始化、显示时序、图层、硬件中断、时钟复位及 SMMU；适配 MV200 分支 |
| HDMI 发射 | source/msp/drv/hdmi: hi_hdmi | OSAL、寄存器访问、CRG、HPD/EDID/DDC、模式切换；HDCP/CEC 单独验证 |
| 图形终端 | source/msp/drv/hifb: hi_fb；tde: hi_tde | fbdev 注册/mmap、图形层内存、TDE blit/中断；启用 FB 和 fbcon，验证 fb0 再接 getty |
| 视频播放 | hi_vfmw、hi_vdec、hi_vpss、hi_sync | 解码内存/固件、视频处理和显示队列、音画同步；逐模块核验所选芯片版本 |
| 音频播放 | hi_adsp、hi_aiao、hi_adec | DSP 固件、音频 DMA/中断、HDMI 音频时钟及旧用户态接口 |
| 按需扩展 | demux/pvr/tuner、venc/aenc、jpeg/jpge/png、mali 等 | 不作为首次 HDMI 文本输出的完成条件；按具体用途另行适配 |

依赖不能仅按 ELF depends 判断：HI_DRV_MODULE_GetFunction 动态取得其他模块的函数表。
例如 HIFB 查询 PDM/DISP/PQ/TDE，显示模块查询 HDMI。现有加载脚本中的 required
表示旧系统加载策略，不等于每项都是最小无 HDCP 显示链的不可裁剪依赖；cipher/OTP
是否可裁剪需检查 HDCP 和初始化路径后决定。

## 已确认的接口障碍

- common/file/drv_file_ext.c 使用 get_fs/set_fs(KERNEL_DS)+vfs_read/vfs_write：
  6.12 应使用 kernel_read/kernel_write 并重新检查 seek/错误处理。
- common/proc/drv_proc_ext.c 用 file_operations 和 PDE_DATA：6.12 proc_create 接收
  proc_ops，数据访问用 pde_data。注意普通字符设备仍使用 file_operations。
- common/himedia/himedia.c 用 class_create(THIS_MODULE, name)：本地 6.12 只有 name 参数。
- common/stat、common/log、VO/PQ OSAL 使用 do_gettimeofday；需按用途选择 real/monotonic
  ktime 接口，不能对计时和墙钟简单采用同一种替换。
- HIFB/VO/HDMI 使用 ioremap_nocache：需适配本地 ARM64 映射接口并检查访问宽度/资源归属。
- mmz/drv_media_mem.h 包含 linux/ion.h；drv_media_mem.c 包含
  linux/hisilicon/hisi-iommu.h 并调用 ion_alloc、ion_phys、ion_map_iommu、
  hisi_ion_client_create、hisi_get_cma_heap。私有实现位于 linux-4.4.y.patch 中，
  当前 6.12 不包含这些兼容实现，不能仅改头文件或打开通用 IOMMU 配置。
- 当前 6.12 配置 FB、CMA、DMABUF_HEAPS 均未启用。需要先确定连续物理内存与
  SMMU 方案，再决定配置和 reserved-memory，不能把原固件 Reserve Memory 列表照抄。
- 所有 ioctl 结构体、地址宽度、DMA mask、mmap 和缓存一致性需要运行验证；保留旧
  用户态库需要保持 ABI。不得复用旧 kernel .ko，也不能只通过关闭版本校验加载。

## 建议推进顺序

1. 建立独立的 6.12 Kbuild/兼容层，试编译 hi_media + hi_common，记录真实错误。
2. 选定 MMZ 的连续内存/CMA 与 SMMU 路线，先验证分配、映射、缓存同步和释放。
3. 接 PDM/PQ/VOU/HDMI 的最小显示链，先普通模式和图形层，暂不扩大 HDCP/CEC 范围。
4. HIFB/TDE 注册 fb0，验证图案、模式和中断，再启用 fbcon/HDMI 登录终端。
5. 保持 ioctl ABI 后验证旧用户态，再单独推进视频硬解和 HDMI 音频。

本轮仅增加检查记录，没有修改多媒体驱动、内核配置或设备上的服务。


## 第一轮实际试编译（2026-10-28）

复现命令：`scripts/kernel612/tests/media-probe.sh`。
使用现有 6.12 .config 的副本，仅在 out/hi3798mv200_6.12/media-probe/kernel
启用 MODULES，执行 olddefconfig/modules_prepare。现用 .build 配置及镜像未修改。
使用原 cfg.mak 的 MV200/ARM64 SDK 宏及 common/drv/Makefile 对象清单、GCC12
交叉编译，以 make -k 收集多个对象的真实错误。对象和日志均位于独立目录，
未将旧内核头文件混入 6.12，也未修改或降级检查来掩盖接口错误。

结果：make 退出 2，hi_media/hi_common/hi_mmz 均未生成 .ko。错误日志不代表
独立问题数量，部分为一个接口变化引起的连锁诊断。本轮尚未试编译上层显示模块。

主要实际错误：

- himedia_base.c：linux/bootmem.h 已不存在。
- himedia.c：proc_create 参数类型不符，class_create 参数数目不符。
- MMZ：linux/ion.h、linux/hisilicon/hisi-iommu.h、linux/hisilicon/tee_smmu.h 缺失。
- drv_sys_ext_k.c：linux/hikapi.h 缺失（旧海思内核扩展）。
- hi_kernel_adapt.h：DEFINE_SEMAPHORE 在 6.12 需要两个参数，旧封装只传一个。
- proc/file：mm_segment_t、get_fs、set_fs、KERNEL_DS、PDE_DATA 不再可用；
  proc_ops、vfs_unlink 调用也需要适配。
- log/stat：timeval/do_gettimeofday、sched_clock 声明问题。
- userproc：strlcpy 未声明；另有 SDK -Werror 导致的缺少原型、编译日期等诊断。

完整日志：out/hi3798mv200_6.12/media-probe/compile.log；
提取错误：同目录 errors.txt；配置准备：prepare.log。
modules_prepare 不会生成完整内核的 Module.symvers；即使后续对象编译通过，
仍需构建启用模块的完整内核并完成 modpost/符号校验，才能称为可部署模块。

下一步优先修 hi_media/hi_common 的基础接口；MMZ 需要明确迁移或重写私有
ION/SMMU 后端，不能通过复制缺失头文件来认定完成适配。


## 公共层第一批适配（2026-10-28）

已修改源码，而非仅追加缺失头文件。6.12 分支使用 proc_ops/pde_data、
class_create(name)、bus dev_groups 及 const 回调签名；公共信号量指定初值 1。
hi_drv_compat.h 统一 proc 成员映射，普通字符设备仍保持 file_operations。
保留旧版本分支，未对原 4.4 进行完整回归构建。

文件读写改用 kernel_read/kernel_write；stat 用 kern_path/vfs_getattr；
删除文件使用父目录 lookup、挂载写引用、父 inode 锁、带 mnt_idmap 的 vfs_unlink。
检查每条错误路径的引用/锁释放；不再使用旧实现的 trylock 后无条件 unlock。
proc 回显同样移除 set_fs。日志及 ISR 耗时使用 monotonic ktime，补齐
sched_clock 声明；系统寄存器映射在 6.12 使用 ioremap。

补充内部函数声明，不关闭 -Werror 或通过编译器选项屏蔽类型检查。
现代内核 VERSION_STRING 保留 SDK 版本并移除 __DATE__/__TIME__，用户态及旧版
内核保留原格式；用户态 hi_debug.h 预处理检查通过。
保留 SDK 文件原有字符编码和 CRLF，diff 检查使用 core.whitespace=cr-at-eol。

验证结果：

- hi_media 两个源文件均通过编译，并链接生成 hi_media.o；这不是最终可加载 .ko。
- hi_common 的 16 个对象通过编译，仅 sys/drv_sys_ext_k.c 被 hikapi.h 阻塞。
- MMZ 五个源文件仍被 ION/tee_smmu/hisi-iommu 阻塞，尚未修改其后端。
- 开启 HI_STAT_ISR_SUPPORTED 的额外编译通过，覆盖默认配置不启用的 ISR 计时分支。
- scripts/tests/kernel612-common-compat-test.py 提取实际现代文件接口函数，
  对权限、文件偏移、stat、删除失败路径及挂载/锁/引用平衡做模拟检查，ASan/UBSan 通过。
- 未完成 modpost/模块加载；没有生成供设备烧写的新镜像，也未部署到 Debian。

剩余六个失败源文件：MMZ 五个加 SYS 一个。不能把旧 hikapi.h 简单复制进来：
其 get_mem_size 实现依赖旧内核 ddrsize、CMA 专用统计，必须随新的内存方案
实现真实查询。当前阶段不返回假值，也不把 ION/SMMU 操作变成空实现。
下一阶段需要处理 SYS 内存查询和 MMZ 后端，之后才能推进显示驱动和最终符号验证。


## SYS 内存查询适配和 MMZ 后端边界（2026-10-28）

6.12 的 SYS 不再包含 hikapi.h，也不伪造 get_mem_size。DDR 容量从可用
memory 节点的全部 reg 范围求和，保留旧 API 的“物理 DDR / MiB”语义，
不使用扣除内核及保留区后的 MemTotal。检查 reg 数目、地址转换、求和和
32 位 MiB 溢出；空/不可解析的内存描述返回错误。

新增 HI_DRV_MMZ_GetPoolSize，返回已初始化、已注册的物理 MMZ 池容量之和，
跳过 IOVA 池，单位为 MiB。初始化前返回 -ENODEV，SYS 不修改调用者输出。
它属于 MMZ 模块的新内部导出，SYS 对 MMZ 的依赖由此明确；不是新内存分配器。
MMZ 尚未可构建，因此此导出的实际加载/运行验证仍待后端适配。

hi_common 的 17 个源对象全部通过编译，并生成 hi_common.o；hi_media.o 保持
可构建。当前失败源文件缩减为 MMZ 的五个，仍无法生成整组可部署 .ko。
没有更新现用内核配置、镜像或 Debian。保留 4.4 的 hikapi 查询路径。

新增 scripts/tests/kernel612-memory-config-test.py，提取真实 SYS 查询和池统计
函数，使用模拟 DT/池测试 1GiB、多范围、多节点、禁用节点、地址转换错误、
未初始化、物理池/IOVA 区分、MiB 单位和溢出，ASan/UBSan 通过。
公共文件接口测试仍通过。完整 4.4 回归与硬件验证尚未执行。

进一步检查确认 MMZ 不能只替换 ion_alloc：

| 位置 | 当前机制 | 后端迁移必须覆盖 |
| --- | --- | --- |
| drv_media_mem.c: hil_mmb_alloc/free | ion_alloc/phys/free | 连续内存的真正归属、32 位物理地址约束、对齐与释放生命周期 |
| 同文件: _map2kern/get_pages | 私有 ION sg_table + vmap | 页面获取、缓存属性约束、映射引用与缓存同步 |
| 同文件: CMA/SMMU 转换 | ion_map_iommu 和专用域 | 同一缓冲区的物理/IOVA 区分与映射引用，需支持具体硬件域 |
| drv_mmz_userdev.c | ion_share_dma_buf_fd、直接 mmap 回调、do_mmap_pgoff | 6.12 DMA-BUF 导出/mmap、用户地址锁、VMA 退出与进程退出清理 |
| drv_tzsmmu.c | tee_smmu/安全内存接口 | 独立确认安全世界协议；不将安全请求按普通内存成功处理 |

现有 CONFIG_CMA=n，也没有已接入的海思多媒体 SMMU 域；不能通过普通 kmalloc
或仅打开通用 IOMMU 选项来满足以上契约。下一步需实现并验证实际 DMA/CMA
分配后端，再接旧 MMZ 的 ioctl 和内核 API；本轮没有添加假 ION 句柄或空 SMMU 操作。


## 非安全连续 DMA 后端基础实现（2026-10-28）

新增 source/common/drv/mmz/modern/mmz_dma.[ch]，这是独立、尚未接入旧 MMZ 的
存储后端。没有伪造 ion_client/ion_handle，也没有把 SMMU 或安全内存请求当作成功。
当前只实现分配/释放、CPU coherent 映射以及用户 VMA 生命周期，尚无 DMA-BUF
导出、旧 ioctl 桥接或平台设备/保留内存初始化。不要部署此对象代替 hi_mmz.ko。

分配使用实际设备的 dma_alloc_attrs(DMA_ATTR_FORCE_CONTIGUOUS)，从实际 SG 表
验证物理连续性、容量和对齐，分别保存 phys_addr_t 和 dma_addr_t；物理地址与
DMA 地址均校验 32 位范围，物理零按旧 ABI 判为无效。每条失败路径释放 SG、
DMA 内存和设备引用；分配成功后清零再允许映射。

mmap 使用 dma_mmap_attrs，缓存属性由同一 DMA 分配保持一致，禁止可执行映射
并清除 VM_MAYEXEC，检查共享映射及页偏移/长度。VMA 的 open/close 保持 kref，
使调用者释放引用后，映射和 fork 出来的映射仍持有内存，最后一个引用才释放。
不将旧 API 的 cached 请求悄悄转成 coherent 请求；这部分语义仍需单独桥接。
DMA 设备必须有有效 mask 且调用者维持驱动处于活动状态，get_device 本身不能
阻止驱动解绑。此阶段没有新增设备树、预留池或大块分配保证。

复现编译：scripts/kernel612/tests/media-probe.sh mmz/modern/mmz_dma.o。
ARM64/GCC12 编译成功，checkpatch 为 0 errors / 0 warnings；目标专用日志位于
media-probe/dma-compile.log，不覆盖原模块的失败记录。
新增 scripts/tests/kernel612-mmz-dma-test.py，编译实际后端及头文件，模拟 DMA/VMA
接口并注入失败。覆盖非法大小/对齐、内存/SG 分配失败、非连续和长度异常、
物理/DMA 地址越界、两类地址不相等、清零、mmap 权限/边界/失败、fork/关闭及
最后一个映射释放内存，ASan/UBSan 通过。未进行真实 DMA 或硬件验证。

接入顺序：为 MMZ 创建真实 DMA 设备及明确的 CMA/保留池；将物理 hil_mmb 分配、
映射和释放改接此后端；完成 DMA-BUF 导出和旧 mmap/ioctl 生命周期；之后才能
分开推进普通 SMMU 与 TEE 安全内存。旧 MMZ 五个源文件仍存在编译阻塞。


## 持续推进：物理 MMZ 已接入并生成基础模块（2026-10-28）

用户要求持续推进，不再每批改动结束就停下。当前工作目标是先形成可回板验证的
普通 HDMI/fbcon 链路；硬解、GPU、音频、TEE/HDCP/SMMU 仍是后续阶段。

modern/ 新增 mmz_dmabuf.c、mmz_core.c、mmz_kapi.c、mmz_user.c。显式设置
HISTB_MMZ_PHYSICAL=y 时，common/drv/Makefile 选择现代 MMZ 对象，要求 SMMU=n、
TEE=n 和 Linux 6.12；普通 4.4 的对象清单保持原样。

- 实际 DMA/CMA 分配、物理范围核验、32 位地址约束、coherent CPU/VMA 映射。
- DMA-BUF 每次导入使用独立 SG 表，正确释放导入映射及真实分配引用。
- pool 必须是 DT 指定的 shared-dma-pool/reusable CMA 区；拒绝 DMA fallback
  落到池外的分配。引用保持供应驱动模块；禁止 sysfs unbind。
- 物理 MMZ 内核 API、64/32 位旧 ioctl、会话所有权、fork/VMA 生命周期、
  分配及映射后 copy_to_user 失败回滚、延迟回收均已接入。
- cached/WB 映射、SMMU 和受保护内存明确返回不支持；不伪造安全地址。
  物理阶段 TDE 选择原本已有的 uncached 命令池策略，避免把 WB 请求冒充 coherent。
- HIFB 的 DMA-BUF 导出和 mmap 接入实际 MMZ 后端；旧 FBIOGET_DMABUF ABI 在
  驱动 ioctl 内实现，不依赖 4.4 私有 fb_ops 成员。导出 FD 在 copy_to_user
  成功后才安装，错误路径不会遗留 FD。

独立内核配置启用 MODULES、CMA/DMA_CMA、SYNC_FILE（选择 DMA_SHARED_BUFFER）、
FB/VT/fbcon、FB_HISTB_EXTERNAL（选择 CFB/I/O helpers），版本后缀 -media-physical。
SDK PQ 预生成 ARM64 汇编含 _mcount 调用，正在启用内核官方 FUNCTION_TRACER
以提供对应 ABI，不通过空内存/SMMU 实现掩盖未完成的功能。

已生成并完整 modpost 通过的模块：hi_media、hi_mmz、hi_common、hi_pdm、
hi_hdmi、hi_tde。新一轮 FTRACE 内核完成后仍需按最终配置重编显示模块。
PQ/VOU/HIFB 正在适配。显示探测脚本仅将旧代码的 missing-prototypes、
enum-conversion、old-style-declaration 保留为 warning；其他错误（含内核接口、
指针类型、函数指针、栈帧等）仍作为 error，不能将显示模块描述为无警告构建。

新增 hi3798mv200-media.dts：独立 128MiB 动态 CMA 池，范围限定在已知 1GiB
DDR 中；增加旧 SDK virt-device 的真实 SPI 映射，来自 4.4 MV200 DTS：
HDMI 88、VDP 90、TDE/GFX2D 91、HDMI CEC 147。普通 hi3798mv200.dts 不改变。
验证 DT 已编译过一次，后续新增 IRQ 节点后需重新编译。

早期固件导入现增加 SDK 版本/芯片 trim 的类型化 getter，严格校验整个 ATAGS
链再提交，只导入元数据，不引入未保护的 PDM 物理启动缓冲区。缺失时返回
ENODATA。SYS/HDMI 改为使用真实 getter，MAC 导入解析器继续通过测试。
PDM 在 HI_MEDIA_COLD_BOOT 阶段显式使用已有默认显示参数，没有启动保留缓冲区，
不读取或释放可能已经被 6.12 页分配器重用的旧物理区域。

已运行 ASan/UBSan 测试：mmz-dma、mmz-dmabuf、mmz-core、mmz-ioctl、
boot-info（含 50000 fuzz）、原 boot-mac（20向量+50000 fuzz），以及先前的
内存查询/文件接口测试。新增 scripts/archive/media612/src/mmz-smoke.c 已交叉编译为
静态 ARM64 程序，尚未上板，测试仅分配 16KiB RAM，覆盖映射/查询/fork/
FREE 和关闭 fd 后映射仍存活，最后 munmap；不写存储或外围寄存器。

复现入口：
- HISTB_PROBE_BUILD_KERNEL=1 scripts/kernel612/tests/media-probe.sh physical
- scripts/kernel612/tests/display-probe.sh pdm|pq|hdmi|vo|tde|hifb

当前实际构建/日志：out/hi3798mv200_6.12/media-probe/。不要把这些实验模块
装入普通启动内核目录，也不要用旧 4.4 加载服务强行加载。最终镜像及安装包
尚未打包，普通 hi_kernel.bin 没有被本阶段构建覆盖。

### 独立测试包（2026-10-28）

最终配置关闭 FUNCTION_TRACER，启用 HISTB_MCOUNT_COMPAT，为 SDK 预生成的
标量汇编提供不跟踪的 `_mcount` 入口。物理模式 TDE 关闭缓存刷新策略，MMZ
仅提供一致性 DMA 映射。9 个模块已完成严格 modpost：hi_media、hi_mmz、
hi_common、hi_pdm、hi_pq、hi_hdmi、hi_vou、hi_tde、hi_fb。

独立镜像和安装包位于 out/hi3798mv200_6.12/media-stage1/，其中 README.txt
包含分阶段上板命令，SHA256SUMS 包含校验值。普通 hi_kernel.bin 未覆盖。
已校验 FIP 对齐、uImage CRC、BSS 填充、DTB 位置和分区大小；MMZ/DMA-BUF/
ioctl/初始化回滚/boot-info 六组主机测试通过。尚未验证板上 MMZ 和可见 HDMI。
安装路径使用 kernel/drivers/histb612，避免触发旧 4.4 多媒体加载服务。

### 上板验证（192.168.5.28，2026-10-28）

已在板上确认 eMMC p6 为 32 MiB kernel 分区，p7 为 Debian rootfs，
备份原 p6 至 media-stage1/original-kernel-partition-192.168.5.28.bin。
写入 media-stage1/hi_kernel.bin 后回读前 12,915,922 字节的 SHA-256
与镜像一致，重启运行 6.12.0-media-physical-00001-g53903f4b3588-dirty。

第一轮 `mmz-smoke` 在 REMAP 返回 EINVAL：6.12 在新 VMA 中预置了
vma_dummy_vm_ops；MMZ 后端误把任意非空 vm_ops 判为冲突。现只拒绝
DMA 映射过程中被其他后端改写的 vm_ops，并保留 VMA 生命周期引用。
修复后板上 16 KiB 分配、零初始化、读写、物理地址查询、fork 共享映射、
FREE/close 后映射存活全部通过，物理地址 0x30008000。

第一轮 VOU 加载失败，原因是 6.12 OF 平台设备不再在 platform resource
表中提供此虚拟设备的 IRQ。`hi_get_irq_byname` 现通过
platform_get_irq_byname 查询。修复后 9 个模块全部加载成功，/proc/fb
显示 fb0/fb1，/dev/fb0 可读取，VOU/TDE 中断计数增长，`systemctl --failed`
为 0，eth0 carrier 为 1。HDMI 尚未接显示器，实际画面仍待验证。
现场修复已更新入 media-stage1/media-modules.tar.gz，SHA256SUMS 已重算；
设备上的 hi_mmz.ko 与 hi_common.ko 均已与更新后的包逐字节哈希一致。

温度驱动上板读取 /sys/class/hwmon/hwmon0/temp1_input 为约 62°C。
现场发现旧 rootfs 尚未安装温度登录提示脚本；现已上传
/usr/local/sbin/hisilicon-temperature 和更新的 /etc/update-motd.d/60-welcome，
现场执行提示显示约 63°C。两个文件已同步加入 media-modules.tar.gz。

### HDMI 接屏实测（2026-10-28）

用户接入 HDMI 屏幕后，设备经历一次重启，初始屏幕为花屏，当时只有
hi_media/hi_mmz/hi_common 基础模块加载，/proc/fb 为空。通过 SSH 手动执行
histb612-load-display display，9 个模块全部加载；/proc/hisi/msp/hdmi0
报告 HotPlug=YES、Rsen=YES、RunStatus=OPEN START，fbcon 注册 160x45，
用户确认屏幕显示正常文字控制台。disp1 报 720p60/1280x720，HDMI
硬件状态页同时报 1920x1080 时序；当前画面正常，模式关系留待后续梳理。
模块尚未设置自动启动，下一次重启需再次执行手动加载脚本。

### 显示模块开机加载复测（2026-10-28）

新增 scripts/archive/media612/src/histb612-display.service，条件限定匹配内核的
hi_fb.ko 存在，ExecStart 调用已验证的 histb612-load-display display。
板上手动启动服务成功，启用后重启：SSH 恢复、服务 active、/proc/fb
列出 fb0/fb1、温度约 58°C、systemctl --failed 为 0；用户再次确认
HDMI 文字控制台正常显示。服务文件已纳入 media-modules.tar.gz。

### 真实 bootargs 与 HDMI 控制台（2026-10-28）

设备 eMMC p2 环境中 bootargs/bootargs_emmc 已带 console=ttyAMA0,115200
和 console=tty0；旧 6.12 的 CONFIG_CMDLINE_FORCE 覆盖了它。已改为
CMDLINE_FROM_BOOTLOADER，并在 setup_arch 的早期 HiSTB ATAGS 读取处
严格解析 ATAG_CMDLINE（有效结束标签、边界和 NUL 检查），用 fastboot 传入
的字符串覆盖 DT 回退命令行，额外追加 Debian 9 所需的 cgroup-v1 参数。
原 bootargs 分区未写入。解析器通过 ASan/UBSan 50000 个畸形输入测试。

上板后 /proc/cmdline 显示环境中的 `(boot)` 分区名、mem=1G、mmz 等参数；
启动日志记录 `HiSTB: using fastboot ATAG command line`。/proc/consoles
同时列出 tty0 和 ttyAMA0，显示服务 active、fb0/fb1 存在、systemd
失败单元为 0。`mmz=` 与 `vmalloc=` 是旧环境遗留，6.12 报告未知但
Debian 已正常启动。media-stage1/hi_kernel.bin 已换成此上板版本，
SHA256SUMS 已同步。显示模块仍约在启动后 10 秒加载，因此早期花屏
和模块接管前的 HDMI 日志显示需要另做早期显示驱动方案。

### 早期显示接管优化（2026-10-28）

内建 initramfs 的串口救援等待从 3 秒缩短到 1 秒；只读挂载 Debian、
验证 /sbin/init 后直接从对应内核模块目录依次 insmod 9 个已上板验证模块。
仅目录存在时启用，失败时记录模块并继续进入 Debian，原 systemd 服务
作为重试。/dev、/proc、/sys 均已在加载前挂载，无需额外写 rootfs。

上板重启后 fbcon 接管从旧日志的 10.394 秒提前到 2.834 秒；hi_media
2.249 秒、hi_common 2.284 秒、hi_pq 2.323 秒、hi_hdmi 2.364 秒、
hi_vou 2.695 秒、hi_tde 2.717 秒、hi_fb 2.855 秒加载成功。Debian 启动、
原 ATAG bootargs、显示服务、MMZ 冒烟测试、网口 carrier 和温度读取正常，
失败 systemd 单元为 0。media-stage1/hi_kernel.bin 已更新为此版本。

### HDMI 全屏控制台（2026-10-28）

用户反馈只有屏幕下部留白。现场读取显示 HDMI 硬件时序 1920x1080，
DISP1 默认 720p60/1280x720，HIFB 图层输出也为 1280x720。手动通过
/proc/hisi/msp/disp1 设置 `fmt 1080p60` 后，HIFB GP0 输出变为
1920x1080，用户确认画面全屏且文字清晰。仅在 HI_MEDIA_PHYSICAL
测试分支把 PDM 的 DISPLAY1 默认格式设为 1080p60，保留 1280x720
虚拟画布和显存占用；旧 4.4 配置不变。更新 hi_pdm.ko 后板上重启，
DISP1 自动 1080p60、GP0 输出 1920x1080，HDMI HotPlug=YES、
服务 active、systemd 无失败单元。更换仅支持 720p 的显示器时需改回
默认格式或增加 EDID 驱动的动态模式选择。

### 视频硬解链本地移植（2026-10-29，未上板）

用户选择优先推进 VDEC/VPSS，随后明确暂时不做设备验证。本节只记录本地
源码、构建和主机故障注入结果；不代表已解码或显示真实视频。

新增试编译入口：`scripts/kernel612/tests/display-probe.sh vfmw|vpss|vdec`。
VFMW 选择 MV200 v5.0 的 AArch64 汇编，重新映射原 product/make_stb 相对
对象路径，所有对象保持在独立 M= 目录；不向厂商源目录写入 .o。
发现 common 输出目录还保留旧工作区 -2 的路径，已重建为当前 -6.12
目录的源码链接和 Kbuild，并重新构建公共模块。今后使用 probe 脚本时会
按当前 SDK_DIR 生成这些路径，不依赖旧工作区。

适配结果：

- VDEC v2.0：内核缓冲区转储使用 kernel_write，4.4 由局部旧接口包装保留；
  定时器使用 timer_setup，关闭设备时先 timer_shutdown_sync 再释放通道；
  等待队列、寄存器映射、日历时间、sched_clock 声明和 MIN/MAX 冲突已处理。
- 元数据 DMA-BUF：使用 iosys_map 和 dma_buf_vmap_unlocked/vunmap_unlocked，
  检查 ERR_PTR、实际缓冲区大小、offset/length 和非 iomem CPU 映射；保留
  CPU access/引用的成对生命周期，拒绝小于帧元数据结构的外部区域。
  外部帧缓冲先暂存，整批成功后一次提交；分配或映射失败释放本批映射，
  不清理此前已经注册的缓冲区，也不以空映射继续返回成功。
- VPSS v4.0/MV200：修复 `ifdef CFG_HI_SMMU_SUPPORT` 将 n 视为启用的问题，
  为关闭 SMMU 的真实物理分支补齐条件；现代文件接口、UTC 日历时间和
  monotonic 耗时计时、ioremap 已适配。SCHED_RR/99 通过内核导出的
  sched_setattr_nocheck 保留，线程创建/设置失败会清理已创建的线程。
  HI_MEDIA_PHYSICAL 下拒绝 secure 配置；VDEC/VPSS 原专用物理池提示显式
  改用当前 DT 的默认池，不把任意未知池名在 MMZ 后端静默接纳。
- VFMW OSAL：proc_ops/pde_data、stdarg、文件读写、ioremap、调度、字符串和
  变参打印接口已适配；使用符合旧函数表签名的包装，不屏蔽函数指针类型检查。
  针对预生成汇编在编译时断言关键 OSAL 槽偏移 288/320/424。
  只读 hisi_boot_cmdline 导出复制最终内核命令行，保持旧 strlcpy 的长度语义，
  不直接导出 saved_command_line 可写指针。调试物理地址转换只借用已经映射
  的 MMZ CPU 地址，不用 phys_to_virt 给 coherent 内存建立 WB 别名。

缓存内存是本阶段的结构性改动，不能只让旧 MapCache 返回 coherent 地址：

1. 新增 mmz_stream.[ch]，用 dma_alloc_pages/dma_free_pages 分配真正的
   连续 WB 页；区分 phys/DMA 地址，检查 32 位范围、对齐和整个 CMA 池归属，
   分配后清零。独立于原 coherent 显示分配，供应模块和设备引用保持到释放。
2. 新增内核接口 HI_DRV_MMZ_AllocCached；VFMW 的 IsCached 请求和 VDEC PMV
   在分配时选择 WB。MapCache 只接受 WB 分配，普通 Map 只接受 coherent
   分配，拒绝两种 CPU 缓存属性交叉使用。WB 不开放给用户 mmap 或 DMA-BUF
   导出，原 coherent 用户 ioctl/mmap/导出路径保持。
3. legacy flush 按 SDK 的 clean+invalidate 语义，先执行
   dma_sync_single_for_device，再 dma_sync_single_for_cpu，避免先 invalidate
   丢弃 CPU 脏数据。调用者必须排除同步时 CPU/设备并发访问；这不是一套新的
   显式 fence/所有权协议，实际硬件队列中的调用时序仍待核验。
4. flush 用独立 irq-safe rwlock 保护查找和 DMA 同步；删除列表时取得写锁，
   等待同步读者结束后才释放存储。缓存回调不获取可睡眠的 pool mutex，
   也不会在中断上下文成为最后一个 kref 后执行可能睡眠的释放。
   校验物理/虚拟地址对应和范围，拒绝池外同步。

独立 media DT 增加原 MV200 DTS 中的 vpss0 SPI93、vdec_vdh SPI95、
vdec_scd SPI104；未配置安全中断、SMMU 或第二解码引擎。普通板级 DT 不变。
独立 Image 与 DTB 构建通过，12 个模块（原显示 9 个加 VFMW/VPSS/VDEC）
均通过完整 modpost；公共现代 MMZ 无编译 warning/error，新增 stream 及修改的
现代 DMA/core/kapi 文件 checkpatch 为 0 errors/0 warnings。旧视频源码仍有
missing-prototypes、enum-conversion 等 warning，不能描述为无警告构建。

主机 ASan/UBSan 验证：

- coherent/WB DMA 的分配失败、地址范围、对齐、清零、WB 用户映射拒绝和释放；
- MMZ 池归属、映射类型拒绝、延迟回收、provider 引用及不获取 pool mutex 的同步；
- DMA-BUF 导出与旧 64/32 位 ioctl 回归；WB 导出明确拒绝；
- 实际 VFMW/PMV 分配桥接的缓存选择、失败输出清零和 MapCache 失败回滚；
- VDEC 元数据导入和外部帧缓冲整批提交/回滚；
- 视频文件接口（含 O_RDONLY=0 的旧判断错误）、偏移/错误返回、命令行截断；
- 原 cold display 初始化、内存查询、boot-info/boot-cmdline 测试回归。

构建快照：`out/hi3798mv200_6.12/video-stage2/`，由
`scripts/archive/media612/build/video-package.sh` 生成。包含 raw Image、DTB、12 个 .ko、
配置、System.map、导出表、日志、validation.txt 和 SHA256SUMS。打包时再次
校验所有模块 vermagic，以及全部强未定义符号在内核/模块导出表中的存在。
这是本地构建快照，不是安装包；raw Image 不是可烧写 FIP。旧 stage1 镜像、
模块包和设备均未更新。当前 release 与旧显示实验相同，但 VFMW 需要新内核
导出，后续部署前应分配新的 release 并重新构建匹配安装包。

尚需推进：硬件上的 DMA/cache 队列时序及中断、固件初始化/通道生命周期、
真实码流解码和 VPSS 输出、SYNC/显示队列衔接、旧用户态 ABI，以及 128MiB
池的分辨率/并发容量。按用户要求这些硬件验证暂缓，不宣称已经实现视频播放。

### 音频链本地移植（2026-10-29，未上板）

用户要求音频也继续，沿用“暂时不验证设备”的约束。本轮没有连接、刷写、
部署或重启设备；下述结果是源码适配、完整构建和主机测试，不是实际出声验证。

构建入口扩展到 `scripts/kernel612/tests/display-probe.sh adsp|aiao|adec`。
`scripts/kernel612/tests/media-probe.sh audio` 生成独立 `-media-audio` 配置，
启用 SOUND/SND/PCM/TIMER/ASoC 和 hrtimer，保留物理 MMZ、fbcon、原有启动参数
导入路径及 mcount 兼容。本次内核 release 为
`6.12.0-media-audio-00001-g53903f4b3588-dirty`，与旧显示实验区分。

实际选择的是 ADSP v1.1 的 ARM64 软件 AO 引擎：MV200 不选择该 SDK 中其他
芯片的外部 DSP 分支，也不链接仅 ARM32 启用的外部 ASRC/AVC 库。编译时
断言原汇编嵌入的 OSAL timer 槽 168/176/192；最终 hi_adsp.o 的反汇编检查
未发现 FP/SIMD 寄存器或 FPCR/FPSR 操作数，因此没有为此标量引擎添加空的
NEON 上下文接口。若以后更换汇编/外部库，需要重新进行此检查。

主要修改：

- ADSP OSAL 使用 monotonic 微秒时间，去掉旧静态 sched_clock 回绕状态；
  使用 timer_setup 的类型正确适配回调，检查 timer ID，关闭时使用
  timer_shutdown_sync 阻止回调再次 rearm。保留原汇编回调的零 data 参数。
  变参日志通过 va_format 真正转发参数，线程名称按 `%s` 传递。
- AIAO/AI/ADEC 使用适合 6.12 的时间、信号量、ioremap 和 uaccess 头文件，
  删除无用的 asm/setup.h，去掉无效的标量 const 返回限定。静音定时器通过
  from_timer 找回 card。修正 IRQ 状态函数误调用自身导致的无限递归，以及
  调试文件名 snprintf 的输入输出缓冲区重叠。
- 软件 PCM/SPDIF/HDMI AIP 缓冲区在分配时选择真正的 WB streaming DMA；
  硬件输出/共享寄存器继续使用 coherent MMZ。分配或 MapCache 任一步失败，
  释放此前成功的资源，不把 coherent 映射冒充 WB。
- 音频软件引擎原先根据物理地址直接 ioremap_wc，会给 WB RAM 建立不同属性
  的别名。HI_MEDIA_PHYSICAL 下改为复用已经存在的 MMZ CPU 映射，并检查
  完整请求范围；未知 RAM 和越界请求失败。仅非 RAM 寄存器使用 ioremap，
  对借用的 MMZ 指针不执行 iounmap。借用期间调用者仍须保持原 allocation/map
  有效。MMZ CPU/物理地址查询改为 irq-safe 读锁，不获取 pool mutex；映射计数
  和 retired 状态使用 READ_ONCE/WRITE_ONCE，仍由原拥有者管理释放。
- ALSA 保留真实播放路径，将旧 codec/platform API 转为 snd_soc_component；
  DAI link 使用组件数组，PCM 回调使用符合 6.12 签名的包装。明确 CPU DAI 名称，
  去掉常驻 probe/remove 的 init/exit section 标注。PCM staging 使用 managed
  vmalloc buffer 和标准 ALSA mmap，SDK track 拥有单独的硬件/软件环形缓冲区。
- PCM prepare/hw_free/close 先 drain 已排队的 START，再清运行状态并取消
  hrtimer，之后才释放/重配 runtime buffer。四级 ALSA 注册错误回滚设备和
  driver，mixer controls 注册失败释放状态；正常退出先注销 card，再注销组件，
  DMA 组件注销完成后才释放私有状态。

不再依赖旧 4.4 的 `audio_options_string` 全局符号：6.12 通过只读
hisi_boot_cmdline getter 解析最终命令行的 `audio=` 完整 token，有边界检查。
显式参数优先；物理实验没有该参数时默认 `noadac,nospdif`，只启用 HDMI，
以便首次测试不依赖尚未移植的外部模拟功放 GPIO 模块。旧 4.4 分支保留原
符号及行为。没有修改 fastboot 环境、bootargs 分区或 rootfs。模拟 DAC、
SPDIF、ALSA capture、压缩透传等不属于本次已验证的运行能力。

独立 media DT 增加原 MV200 的 AIAO SPI84。原有显示/视频中断保留，普通
板级 DT 不变。新的 Image、DTB、3 个公共模块、9 个显示/视频模块及 3 个
音频模块，共 15 个 .ko，均完成正常构建和严格 modpost。新公共 MMZ 构建
无 warning/error；旧音频 SDK 仍有 missing-prototypes/enum-conversion 等
warning，未扩大关闭错误检查的范围。4.4 完整回归构建尚未执行。

新增主机 ASan/UBSan 测试：

- kernel612-audio-compat-test.py：实际 timer 适配、关闭后 rearm 拒绝、无效 ID、
  monotonic 时间与 32 位毫秒回绕、audio= token 边界、真实 IRQ 转发，以及
  RAM 映射复用/越界拒绝/MMIO 映射和解除。
- kernel612-audio-registration-test.py：实际四级 ALSA device/driver 注册，
  12 个失败注入点、mixer 控件注册回滚和 card 优先退出顺序。
- kernel612-audio-quiesce-test.py：实际 quiesce 函数先完成待执行 START，再
  停止 timer，避免关闭后重新启动 callback。
- kernel612-audio-buffer-test.py：真实 AIP 分配函数的 6 个分配/映射失败点、
  单独 PCM 与可选透传缓冲区的释放。
- MMZ core 回归覆盖新增借用映射的完整范围、在已持有 pool mutex 时仍可查询，
  以及 retired 但仍持有 mapping 时的有效物理地址查询。

`scripts/tests/kernel612-adsp-assembly-test.py` 检查实际 ARM64 对象；没有在
主机执行硬件驱动或用测试桩声称真实中断、音频时钟、DMA 和声音已经正常。

构建快照在 `out/hi3798mv200_6.12/audio-stage3/`，由
`scripts/archive/media612/build/audio-package.sh` 生成。包含 raw Image/DTB、15 个 .ko、
配置、System.map、导出表、构建日志、SIMD 检查、validation.txt 和 SHA256SUMS。
打包检查全部模块 vermagic 和强未定义符号的导出来源。它不是可烧写 FIP 或
rootfs 安装包；没有启用新的音频自启动服务。旧 media-stage1 和 video-stage2
快照保留。video 打包入口增加 release 检查，避免把当前 audio build 覆盖到
旧 video-stage2 目录。

ADEC 的 CFG_HI_MCE_SUPPORT 仍为 n：本次 hi_adec 是 SDK 的解码控制接口，
不代表加入可替代所有用户态 codec 库的内核音频解码器。后续需要实际设备
验证 ALSA 枚举、PCM mmap/写入、HDMI 采样率/声道与 AV 时序、声音和退出/重载，
再扩展模拟输出、输入及压缩格式；这些上板工作按用户要求暂缓。
### 音频首次上板测试（2026-10-29）

用户恢复上板测试后，通过 SSH 连接 192.168.5.28。将当前 p6 全部
32 MiB 备份到板端 `/root/histb612-audio-test/kernel-before-audio.bin`
及本地 `out/hi3798mv200_6.12/audio-boardtest/`，两份 SHA256 一致：
`763f3a9bde358608c24aa8f76c18e9f0f1c540ce6c7ce320d9333db7f55ec7eb`。

独立 audio-boardtest 镜像使用 audio-stage3 对应的 Image/DTB，复用已验证
BL31，并校验 FIP BL33 2 MiB 对齐、uImage 头和数据 CRC、BSS 填充、DTB
位置以及 32 MiB 分区容量。写入 p6 后回读 13,178,158 字节 SHA256 与
本地一致：`8a1eccdda95aed685920bd921026aca54fa899ed81f6de5f8f95cd5582dfb833`。
未修改 bootargs、bootloader 或其他原始分区；新模块安装到独立 release 目录。

重启进入 `6.12.0-media-audio-00001-g53903f4b3588-dirty`，原九个显示模块
在 initramfs 内加载，fbcon 正常接管。修正显示加载脚本只接受旧 release
的问题，允许已知 audio release；保留其他内核拒绝策略。安装匹配的
modules.builtin/modules.order 并运行 depmod，消除缺失内建模块表的诊断。
旧 release 的模块和内核备份保留。

手动加载 hi_adsp、hi_aiao、hi_adec 后，ALSA 枚举 HISI-AIAO 声卡和
`00-00: Playback aiao-hifi-0 : playback 1`。新增
`scripts/archive/media612/src/pcm-smoke.c`，使用 SDK 内的 alsa-lib 1.0.28 静态链接，
直接打开 hw:0,0，避免依赖板端 ALSA 配置及插件。播放 440 Hz、峰值
1024/32768 的低幅度测试音，S16_LE、双声道、48 kHz，period=1024、
buffer=8192 frames。3 秒（144000 frames）、10 秒（480000 frames），
及连续三次各 1 秒的打开/配置/播放/排空/关闭全部成功，没有自动 xrun
恢复掩盖错误。该程序使用固定版本库的私有 hw opener，不是通用播放器。

10 秒播放期间 ALSA 状态 RUNNING，观测 hw_ptr=92160、appl_ptr=100352；
HDMI 报告 L-PCM、48 kHz、2_CH、16 位、AudioInfoEnable=YES、
AudioMute=NO、AoDrvEnable=YES，硬件 CTS=148500、N=6144，与参考值一致。
AIAO SPI84（GIC hwirq116）观测到中断计数。现场是否实际听到声音仍待
用户确认，以上不能替代听感验证。

随后 hi_vfmw、hi_vpss、hi_vdec 也加载成功，共 15 模块驻留；尚未提交
视频码流，不能据此声称硬解通过。MMZ 冒烟测试在音频前后均通过，结束后
PCM closed、网口 carrier=1、温度约 51°C、systemd failed units=0。
日志仍有厂商 bootloader 以非零 x1-x3 启动的早期协议 WARNING，未出现
本轮音频引入的 Oops/Call trace。测试日志与回退说明见 audio-boardtest。
音频及视频模块本轮手动加载，未增加自启动服务。


### HDMI 出声现场确认（2026-10-29）

按用户要求重新播放 10 秒 440 Hz 测试音，48kHz、双声道 S16_LE，
程序成功写入并排空 480000 frames，退出码为 0。用户明确确认“能听到声音”。
至此，本轮 HDMI PCM 基础出声通过程序检查及现场听感确认；其他采样率、
长时间稳定性、输入、模拟输出、压缩直通和音视频同步仍未验证。

### VDEC/VPSS 首次实际解码（2026-10-29）

192.168.5.28 上完成普通 ES 路径的真实 H.264 硬件解码和 VPSS 输出验证。
独立测试 `scripts/archive/media612/src/vdec-iframe-smoke.c --stream` 在完整 HI_SYS_Init
后分配 D1/H264 通道、1 MiB ES 缓冲，建立 master VPSS 端口，输出 NV21。
使用 testsrc2 生成 320×240、25fps 的 25 帧码流，分别测试 Baseline 全 I
帧和 Main I/P/B（bframes=2、ref=3）。两种码流均取出并释放 25/25 帧，
输出索引 0..24。Main 复测的 ChanStop、DisablePort、DestroyPort、
ChanBufferDeInit、FreeChan、VDEC_DeInit、HI_SYS_DeInit 全部返回 0。

首帧按实际 Y stride 从有效 MMZ 映射导出 PGM，查询映射剩余长度后再读取。
两种码流各自首帧的 76800 个亮度像素均与 FFmpeg 软件解码完全相同，
最大绝对差为 0；本轮未比较色度平面，也未将视频帧送入 HDMI 窗口。
这验证普通 H264 ES→VFMW→VPSS 的基础链，未覆盖 1080p/4K、HEVC、
长时间压力、音视频同步或完整播放器。旧单 I 帧专用接口虽然提交返回 0，
仍未取到帧，其问题保留，不能将普通 ES 成功计为该接口通过。

本轮运行中修正：

- MV200 AArch64 汇编的 MEM_AllocMemBlock 在物理实验模式下使用
  MEM_CMA_CMA，避免预编译 MMU 模式要求不存在的 IOVA；Kbuild 在 include
  厂商 Makefile 后补 asflags-y/subdir-asflags-y，确保宏实际进入汇编。
  C 编译期检查 MEM_DESC_S 的大小和字段偏移以及 MEM_CMA_CMA=0。
- 解码器复位后显式设置 SMMU_SCR.glb_bypass 位，避免没有页表时触发写入
  翻译错误；保留故障中断资源。实验 DT 加入原版对应的 mmu_vdh SPI149。
  首次故障诊断曾误将 Demux 的缺失提示视为阻塞；实际 Demux 对 ES 可选，
  硬解初始化的失败点是内存模式及缺失的故障中断。
- MMZ legacy REMAP 允许具备 CAP_SYS_RAWIO 的调用者映射仍有效的驱动
  分配块。其他用户会话的分配仍拒绝访问，FREE 的所有者检查不变，
  DMA-BUF 的 WB 导出禁令及缓存别名限制不变；并非任意物理内存映射。
  此兼容路径使日志、统计及 VDEC 用户数据共享缓冲能够正常映射。
- HI_DRV_MMZ_Alloc/AllocCached 按旧接口返回请求长度；内部 DMA backing
  继续使用页对齐长度管理。否则固件把请求 0x30420、返回 0x31000 的帧
  缓冲当作不匹配。ASan/UBSan 实测两种分配的逻辑长度/实际分配长度，
  以及特权映射、其他会话隔离、边界、退休块和引用释放路径。
- 板端原 libhi_msp 的 VDEC 是 SMMU 版本。测试脚本
  scripts/archive/media612/build/vdec-smoke-build.sh 将三个 VDEC API 源文件以物理模式
  编译进独立测试程序，复用其余原 SDK 动态库；未覆盖板端全局库或播放器。
  使用 SDK 旧 ARM64 工具链以兼容 Debian 9。厂商 API 仍有未使用参数警告。
- Makefile.6.12 在生成 uImage.tmp 前创建 KERNEL_OUT，以支持全新的独立目录。

完整实验快照在 `out/hi3798mv200_6.12/video-boardtest/`，15 个模块与板端
逐个 SHA256 匹配。内核 release 仍为 media-audio；原始 Image 未变，DTB
新增中断，FIP 为 13178178 字节，写入 p6 回读 SHA256：
`ce02d5d3f1509a0e6816faa4eb69f294bfcebc162d22996925c13e13d887a7a5`。
原 32 MiB 内核分区备份及旧 release 模块保留，回退说明随快照保存。

解码后 MMZ 冒烟、1 秒 HDMI PCM 回归通过，15 个模块仍加载，声卡和显示
正常，网口 carrier=1，温度约 56°C，systemd failed units=0。VFMW 引用数
在客户端退出后回到 0；最终启动日志没有 SMMU 写错误、Oops 或 Call trace。
本轮未启用音频/视频自动加载，重启后仍需手动加载新增模块。

### 2026-10-29：TF 读卡和真实片源硬解

在当前 6.12 媒体内核上补齐 TF/SDIO0（f9820000，SPI34，CRG0x9c，采样 DLL0x3a4），新增 SD 时钟输出和可选系统控制器 LDO 3.3V bypass 初始化。板级限定 25MHz、4bit、no-1-8-v；不涉及 UHS。依据本地 4.4 DT、时钟表和 MMC 驱动移植。新 FIP 写入 eMMC p6 前已验证 uImage CRC、Image/BSS padding、DTB 和32MiB边界；写后精确长度读回 SHA256 一致。旧 p6 保留于板上 kernel-before-tf.bin，原媒体快照未覆盖。

上板识别 SD32G、29.1GiB（mmcblk1），p1 为 ext4，UUID 5e0d38b8-3882-4723-b6e2-81a5d48ac16c。为防止旧自动挂载服务读写，给 removable-media@ 和 removable-media-scan 添加 90-histb612-tf-test.conf 条件 drop-in；测试结束仍保留，只允许手动只读挂载。磁盘和分区均 blockdev --setro，挂载 /mnt/tf612 使用 ro,noload，禁止 ext4 日志回放；未运行 fsck 或改动卡中文件。后续恢复原自动挂载行为应删除这两个独立 drop-in 再 daemon-reload。启动仍有已有的 0/400kHz clk_set_rate 警告，最终实际协商25MHz、4bit、3.3V，文件读取通过哈希核对。

发现用户视频，包括 qt-audio-test-20s.mkv：H.264 High、1920×820、25fps、20.08秒、两条AAC LC 48kHz立体声音轨。将该7.2MB文件复制到测试目录并核对卡和本地SHA256一致，随后仅 stream-copy 提取25个视频包为 Annex B，没有重新编码。测试程序扩展显式尺寸/帧数参数，使用 FULLHD 分配，检查并统计唯一帧索引，支持原生尺寸首帧亮度导出。

真实片源 VDEC→VFMW→VPSS 返回25/25唯一帧索引0..24，1920×820 NV21；实际返回49帧，存在重复索引。全部停止/销毁/释放返回0。原320×240 Main IPB回归25/25唯一帧，PCM 1秒写入/排空回归通过。首帧1574400字节亮度与FFmpeg参考并非逐像素一致，453633像素有差异、平均绝对误差0.704817073、最大125；原因尚未确认。曾将VPSS最大帧率设为25，得到零输出，已撤回并保留失败日志。后续应核对逐行判定、去隔行和帧率处理，不能把这些候选项当作已证实原因。

当前只证明读卡和真实高分辨率H.264硬解输出；视频尚未送入HDMI窗口，实际AAC音轨、音画同步、HEVC/10bit/4K和长时间播放未验证。完整证据与回滚说明：out/hi3798mv200_6.12/tf-boardtest/README.txt。

### 2026-10-29：HDMI 视频与原片声音现场通过

新增 `scripts/archive/media612/src/vdec-hdmi-play.c` 和 `pcm-file-play.c`，完成 TF 卡20秒 H.264 High 原片的 HDMI 视频窗口测试，以及原片第一条音轨的 PCM 输出。用户先反馈黑屏/文字，随后明确确认“有画面了”；加入原片声音重播后再次确认“画面和原片声音都有”。此次没有修改内核、模块或刷机，TF继续只读。

视频路径为物理模式 SDK VDEC API → VFMW → VPSS → 显式 WIN QueueFrame → 已开启的1080p60 HDMI。逻辑窗口1280×720、LetterBox，输入1920×820、固定25fps。端口 SetSource 只安装释放/属性回调，不主动取帧，因此首轮仅绑定时无输出；补上用户态 ReceiveFrame/QueueFrame 后，显示帧索引和送帧/回收计数持续增长。成功入队的引用交给窗口ISR释放，失败入队仍由客户端释放。GetPlayInfo 不填写 newest_playframeinfo，最终进度检查改用 GetLatestFrameInfo，避免用未填写字段误判。

最终视频单测完整输入6711769字节 ES，EOS；送入1002个 VPSS 输出（存在重复），每秒采样21次不同显示索引，最后索引500、队列排空。停止/解绑/销毁窗口与源通道全部返回0，恢复fb显示。原片AAC先在主机解码为48kHz/双声道/S16_LE PCM；板端ALSA按四分之一音量写入并排空960000帧，20秒，返回0。视频与音频进程并发启动，用户确认同时有画面和原片声音，但不代表时间戳同步通过，也不代表板端AAC/ADEC已验证。

构建入口 `scripts/archive/media612/build/vdec-smoke-build.sh` 同时生成视频试播工具；`scripts/archive/media612/build/pcm-file-build.sh` 使用已隔离构建的alsa-lib1.0.28静态库和GCC12生成PCM文件工具。完整日志、失败轮次说明、准备文件和复现方法保存在 `out/hi3798mv200_6.12/hdmi-boardtest/README.txt`。收尾检查：无残留win/vdec/vpss通道proc节点，PCM关闭、fb显示ON、无失败systemd单元，TF仍ro/norecovery。VDEC打开时已有缺少demux回调日志仍在，ES路径不使用demux。

仍未完成：直接从TF容器实时解复用播放、板端AAC/ADEC、音画同步、HEVC/10bit/4K、长时间压力测试；此前首帧亮度与软件参考差异也仍待查。

### 2026-10-29：直接 TF 容器播放、板端 AAC 软件解码

新增 `scripts/archive/media612/src/container-hdmi-play.c` 与 `scripts/archive/media612/build/container-build.sh`。最终单进程直接打开 `/mnt/tf612/qt-audio-test-20s.mkv`，板端 libavformat57 解复用、H.264 Annex B 转换后送物理 VDEC/VFMW/VPSS/WIN；原包PTS以毫秒送解码器。AAC通过板端libavcodec57软件解码、libavresample3转换为S16、ALSA播放48kHz立体声，音量四分之一。不再需要主机预先提取视频或解码声音；这不代表海思ADEC压缩AAC已验证。

沿用板端Debian9 FFmpeg3.2.18运行库，开发头文件从对应ARM64 dev包隔离提取；链接用的运行库只读复制到本地，未更换板端全局库、旧Qt播放器、内核或模块。依赖URL/哈希保存在 container-boardtest/dependency-provenance.txt，FFmpeg3.2旧API弃用警告仍在。工具限定H264/25fps/不超过1080p、AAC48kHz双声道、25秒试播，不是完整通用播放器。

最终默认关闭实验丢帧校正。play-full-frames.log：501个唯一视频索引0..500全部送入窗口、1002个VPSS输出（含重复）、主动丢帧0、960512音频采样帧写入并排空，显示推进到片尾500。用户明确确认“画面和声音都有”。退出后文字层恢复、PCM关闭、无残留win/vdec/vpss通道proc节点或失败systemd单元，TF保持ro/noload、磁盘与分区只读。

同步尚未完成：显示PTS减ALSA实际播放进度的每秒采样约-120至-150ms。增加音频缓冲、先缓存AAC等待首帧都未解决，已撤回。以音频时钟和窗口排队延迟丢弃过晚输出的50ms阈值实验降低部分采样偏差，但一轮只送入402/501个唯一源图像；20ms阈值更差，丢630/1002输出且采样偏差达294.7ms。默认保留完整帧，仅通过 `HISTB_AV_SYNC_DROP=1` 显式启用50ms丢帧实验，不应声称音画已同步。详细各轮日志和timing-summary.json保留；每秒软件采样不是硬件端到端同步测量。

最终工具哈希 ed0754ba4c7711d50a823873f28cc9e67abda99b24b08de29ef3382da2673aee，与板端一致。完整结果及复现：`out/hi3798mv200_6.12/container-boardtest/README.txt`。仍需继续音画同步、旧播放器整合、ADEC/HEVC/10bit/4K及长时间测试。

### 2026-10-29：音视频分线程、无丢帧启动对齐

新增隔离试播工具 `scripts/archive/media612/src/container-sync-play.c` 与构建入口 `scripts/archive/media612/build/sync-build.sh`。主线程只做TF容器解复用及视频ES投递；独立视频线程接收VPSS帧并送WIN；独立音频线程从有容量上限的128包AAC引用队列中取包，完成板端AAC软件解码、重采样和ALSA写入。等窗口确有当前图像后才启动声音。没有使用丢帧或人为PTS偏移。原串行工具、内核和模块均保留。

队列由mutex保护，停止/失败标志使用原子访问；音频写入计数和snd_pcm_delay快照有独立mutex。先停止并join线程，再解绑/销毁窗口、停止解码器及释放缓冲区；未成功入队的VPSS引用由线程释放，成功入队则交WIN回收。AAC包引用、resampler、AVFrame、codec及PCM也均在音频线程join后释放。

逐步验证：仅分离视频线程时，501个唯一图像均送屏，时钟采样最大滞后117.3ms；分离音频并加队列/首帧启动后，完整两轮分别取得501唯一索引0..500、1002 VPSS输出（含重复）、主动丢帧0、960512音频采样帧。dual-thread.log在1至19秒间采样范围-9.3至+38.7ms；restart-full.log范围0至+38.7ms。原串行默认最大采样滞后149.3ms，因此本次改善没有依赖之前损失源图像的丢帧实验。

额外在2秒发送SIGTERM验证停止：全部清理返回0，无SIGKILL，timeout返回124属于预期中断，不能把该次程序FAIL标签记为完整播放通过。中断后PCM关闭、fb显示ON、无残留通道proc节点，再次完整播放通过。最终TF保持只读、无失败systemd单元、PCM关闭、控制台恢复，板端/本地可执行文件哈希一致：7d912a54cf5cef7f6cc4e91ad1a1f4e2b68ebadc5176acf7004b5f614a0e18a5。

证据与复现保存在 `out/hi3798mv200_6.12/sync-boardtest/README.txt` 和 timing-summary.json。软件每秒采样不能证明HDMI物理端到端延迟、最坏抖动或长片稳定性；新同步版本的口型听感问题已询问，尚未收到该版本现场确认。此前串行直接TF版的画面/声音已由用户确认。仍限25fps H264/不超过1080p、AAC48kHz双声道20秒片源，不代表ADEC AAC、HEVC/10bit/4K、字幕、跳转、长时间播放或既有Qt播放器整合已完成。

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

### 2026-10-30 GPU / Qt 试验

新增 Mali r8/6.12 适配、原生 clock/regulator 及实验 GPU DTS。当前 p6 为启用 PM_DEVFREQ/PM_OPP 的 GPU FIP，保留192MiB MMZ。EGL pbuffer/window通过，用户确认连续彩色窗口；Qt5.7.1 EGLFS场景约10秒612帧、截图非黑，现场Qt图形确认待重播。解绑后重绑失败，直接报framebuffer验证范围已注册，并触发错误路径重复释放；修复版v4编译/modpost通过，尚未上板。正常reboot后SSH拒绝连接、ping可达，已请求断电重启。详见 [GPU记录](linux612-gpu-bringup.md)。新内核音视频共存、完整Qt播放器、重绑和重启稳定性均不能计为通过。
