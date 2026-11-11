# Hi3798MV200 启动 Logo 退出

`source/boot/fastboot/arch/arm/cpu/hi3798mv2x/cpu.c` 在
`cleanup_before_linux()` 关闭开启的视频和图形图层，并提交 regup。
此入口覆盖普通 bootm 和 load_fip 的 64 位内核启动；仅 Hi3798MV200 生效。
寄存器地址、步长、数量及位定义来自 SDK 的
`source/msp/drv/vo/vdp_v4_0/hal/98mv200/inc/` 下
`vdp_reg.h`、`vdp_define.h` 和 `vdp_ip_define.h`。

不关闭 HDMI 或显示通道时序，不清除或释放 Logo 内存。若关闭了图层，
等待 100ms 让帧边界更新生效，再执行关中断、关缓存和内核跳转。
预期画面为 Logo → 背景色（通常黑色）→ 内核 HDMI 控制台。

构建（SDK 根目录）：

```sh
source ./env.sh
make -C source/boot SDK_DIR="$PWD" \
  O="$PWD/out/hi3798mv200_6.12/fastboot-logo-blank" prepare
make -C source/boot SDK_DIR="$PWD" \
  O="$PWD/out/hi3798mv200_6.12/fastboot-logo-blank" \
  LIBSPRODUCT="$PWD/out/hi3798mv200/hi3798mv2dmo/obj/source/boot/product/libproduct.a" \
  -o product -j4 fastboot
```

复用现有产品库；生成的镜像同时包含当前工作区已有 fastboot 修改。
测试镜像为输出目录中的 `fastboot/fastboot-burn.bin`。

上板待验证：冷启动时确认 Logo 正常显示，串口出现
`Boot logo layers disabled before Linux`，然后过渡至背景色，再显示内核日志。
应分别检查 eMMC 和 TF 启动，以及 HDMI 在内核接管时是否重新出现花屏。
若仅内核接管阶段花屏，仍需排查内核驱动开启图层和初始化显存的顺序。
本修改不包含烧写操作。
