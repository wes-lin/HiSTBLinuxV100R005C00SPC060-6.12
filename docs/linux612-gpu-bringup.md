# Linux 6.12 Mali / Qt bring-up (2026-10-30)

> 2026-11-04归档说明：早期媒体验证源码和配套构建脚本已移至 `scripts/archive/media612/`；本文相关路径已更新，历史验证结论保持原样。

当前为手动加载的实验分支，未接入生产启动服务。SDK Mali-450 r8p0-01rel0 与板端 libMali.so 版本匹配；旧内核播放器启动服务不能直接沿用。

## 镜像与恢复

隔离内核输出：`out/hi3798mv200_6.12/gpu-probe/kernel`，基于已验证的 192 MiB MMZ 配置，增加 PM_DEVFREQ、PM_OPP 和 performance/simple_ondemand governor。DTS 为 `hi3798mv200-media-gpu.dts`，GPU 使用单一 400 MHz / 910 mV OPP；未验证动态调频。

已写入 eMMC p6 的 GPU FIP 位于 `out/hi3798mv200_6.12/gpu-boardtest/fip/hi_kernel.bin`，13180069 字节，SHA256 `502eb0911cb4c7dfa1450f46e1f03eeb517252c37b4116119fa42150efe1b3cb`，精确长度回读匹配。

写入前完整 p6 备份 `gpu-boardtest/kernel-before-gpu.bin`，33554432 字节，SHA256 `ffa2219f985974aa9b974c56a141d078ccfc3beb88aafc2786cf5dc200c7d739`；板端同名文件位于 `/root/histb612-audio-test/`。此前 192 MiB FIP 的 SHA256 为 `3d344ac0a8beea2011f5bd4aa7f8ed5531c3b3dfb0a81dd609e594aae9582b3b`。恢复时使用已校验备份写回 p6 并回读校验，不覆盖 TF 卡。

## 驱动与构建

新增原生 CCF 时钟和 regulator 外置模块，分别位于内核 `drivers/clk/hisilicon/clk-hi3798mv200-gpu.c`、`drivers/regulator/hi3798mv200-gpu-regulator.c`。寄存器操作依据本地 4.4 厂商驱动，PM 配置、共享 IRQ 和供电引用由新 DTS 描述。

SDK r8 驱动适配包括定时器、VM fault、shrinker、DMA fence、OPP/devfreq、IRQ 查询和时钟引用等 6.12 API。构建：

```sh
HISTB_MEDIA_KERNEL_BUILD="$PWD/out/hi3798mv200_6.12/gpu-probe/kernel" \
HISTB_MEDIA_MODULE_OUT="$PWD/out/hi3798mv200_6.12/gpu-probe/driver" \
scripts/kernel612/tests/display-probe.sh gpu
```

输出为 `gpu-probe/driver/utgard/r8p0-01rel0/mali.ko`。先加载 regulator、clock，再加载 Mali。不要混用旧 SDK GPU 时钟/调压驱动。支持模块暂用 `gpu-probe/support` 外置 Kbuild，尚未加入内核 Kconfig。

## 已完成的测试

Mali v2 首次 probe 成功，EGL 1.4 / GLES / Mali-450 MP 识别正常。Pbuffer 像素读回符合预期，三个 window 生命周期清理成功。窗口连续渲染约 5 秒，用户确认颜色连续变化。证据：`gpu-boardtest/egl-first.log`、`window-first.log`、`window-replay.log`。

Qt 5.7.1 EGLFS 场景程序运行 10.458 秒、612 帧，frameSwapped 平均间隔约 16.667 ms、p95 16.826 ms，峰值 RSS 23812 KiB，截图非黑且 GPU 检测通过。结果：`qt-scene-612.json` 及 PNG。该统计不是物理显示帧率测量；用户未注意到场景，要求重播，因此文字、卡片、动画的现场确认仍待完成。完整 Qt 播放器及其视频图层共存尚未验证。

## 解绑重绑问题与修复状态

v2 解绑成功，时钟计数归零；重绑失败。日志的直接原因是 framebuffer 内存校验范围未在解绑时清除，报 `another range is already specified`。配置内存失败路径又在内部和调用者各清理一次，触发 bitmap 重复释放 WARNING。此前将其归为资源枚举失败的判断不准确，以完整内核日志为准：`gpu-boardtest/rebind-kernel.log`。

后续补丁清除 framebuffer 校验范围，删除配置内存函数中的重复清理，释放 bitmap/swap 后清空指针，初始化资源表时恢复模板；devfreq 首次统计前先进入有效 OPP，并拒绝空或不完整频率表。v3 编译通过且已上传，但未运行；v4 包含上述 framebuffer 与重复清理修复，已完成模块编译及 modpost，差异格式检查通过；模块与完整构建日志保存为 `gpu-boardtest/mali-v4.ko` 和 `module-v4-full-build.log`。重绑回归尚未通过，不能将当前版本称为可安全重绑。

修复部署前执行正常 reboot 后，板端持续拒绝 SSH，仍可 ping；无法从网络确认是关机卡住还是启动服务问题。已请求断电重启，恢复后优先重播 Qt，再进行受控回归。音频/视频模块未设自动加载，新 GPU 内核下的 Main10/音频共存回归仍待完成。

窗口测试脚本 `scripts/archive/media612/src/run-gpu-window.sh` 记录并恢复 framebuffer 和原有 framebuffer VT 绑定。TF 自动读写挂载保护保持原状；重新进行媒体试播前仍须设置块设备只读并以 ro,noload 挂载。

## 断电恢复后的 v4 回归

用户断电重启后 SSH 恢复。v4 模块 SHA256 `a8221d65b4bee1d840e0002ef5e816df54b78907fbb443b2789cdaa493ed1201`，板端校验一致，手动加载后 `/dev/mali` 正常、devfreq 为400MHz，未再出现首次频率统计告警。

Qt场景重播完成10.637秒623帧，平均16.6664ms、p95 16.8242ms，GPU识别与非黑截图通过；现场确认仍等待用户回复。证据 `qt-scene-v4-replay.log/json/png`。随后一次sysfs解绑/重绑成功，EGL像素读回及三个窗口生命周期再次通过，未出现之前的重复范围和重复释放告警：`rebind-v4.log`、`egl-after-rebind-v4.log`。一次回归不足以证明完整热插拔稳定性。

另运行完整 `quick-player` 主界面20秒，Mali识别正常，进程退出0，fb/VT恢复。使用全新测试配置和缓存，不改原播放器偏好；未连接播放后端，未验证主界面现场观感。证据 `qt-player-v4-first.log`。`run-gpu-window.sh qt-player` 可重复该隔离试验。

正常reboot前的SSH拒绝连接原因尚无串口证据，不能认定已修复。上述为断电后的恢复结果。

用户已确认 v4 重播的 Qt 文字、卡片和移动动画正常。新GPU内核、Mali保持加载条件下，Main10/AC3原片20秒回归退出0，483个唯一输出索引、960000音频采样帧，软件采样最大偏差44.3ms，清理全0、PCM关闭。证据 `gpu-v4-main10-20s/`。仍有未加载demux模块的 `Get demux function err` 日志；本轮ES送流实际完成，不能据此声称demux功能已移植。

进一步在seek客户端增加显式 `HISTB_QT_OVERLAY=1`，保存HIFB色键、启用黑色色键并保持framebuffer显示；结束或失败时恢复原色键，恢复失败会阻止下一次seek会话。默认独立试播仍隐藏并恢复framebuffer。试验程序另名 `container-overlay-play`，SHA256 `8265e782e4104f55773fecc1607885f214f98d367c06b04714f95b894643f8c5`，保留已验证的container-ui-play。`run-gpu-window.sh qt-overlay` 同时运行黑底Qt文字/移动色块与20秒Main10/AC3，并检查两个进程退出状态；尚未接入生产Qt控制器。

叠加首轮媒体退出0而Qt退出3：旧截图探针只测(5,5)像素，黑底场景因此误判。保留首轮结果 `overlay-v4-first/`，修复scene-probe整图非黑检测后另做复测。复测 `qt-overlay-v4-retest.log` 两进程均退出0；Qt24.907秒1492帧、p95 18.478ms、截图非黑；媒体483个唯一输出索引、960000采样帧、软件时钟采样最大偏差60.3ms、清理全0。结果 `overlay-v4-retest/`。最终PCM关闭、TF ro/noload且块级只读，SSH正常。未见新的内核WARNING；demux缺失日志仍保留。用户叠加现场反馈尚待取得，截图只证明GPU图层；不能替代硬解图层合成确认。
