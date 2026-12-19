# Hi3798MV200 Logo 连续交接实验

默认仍在 `cleanup_before_linux()` 关闭显示图层，以免 Linux 复用 Logo 显存后
花屏。仅当要启动的内核 DT 明确声明下列条件，才允许 G0 继续显示：

- `/chosen/hisilicon,boot-logo-handoff = "restore-v1"`；
- `/reserved-memory` 使用 2 个地址单元、2 个大小单元和空 `ranges`；
- `boot-logo@3c000000` 的范围恰为 `[0x3c000000, 0x40000000)`，带 `no-map`，
  不带 `reusable` 或 `status`；
- G0 当前及工作寄存器一致，已开启，逐行读取，未翻转、未压缩，使用物理地址；
- 当前、工作和非零备用显存地址及完整图像范围均在保留区内。

条件不满足时沿用关图层保护。保留 G0 时，其余视频、图形图层仍会正常关闭，
必要时等待帧边界生效。`histb_logo_handoff=off` 环境变量可强制使用黑屏路径。
不改 HDMI 时序、不改显存地址或像素格式，不改启动参数。

`arch/arm/lib/bootm.c` 与 `common/load_fip.c` 在最终清理前验证实际内核 DT；
每次先清除旧状态，避免失败启动或随后启动普通镜像继承保留标记。普通 EmuELEC
或无标记 Debian 镜像仍会关图层。与 Debian 已验证的 `restore-v1` 内核配合时，
内核会发现 G0 已开启，无需再次开启。

## 构建和测试

从 SDK 根目录执行：

```sh
source ./env.sh
make -C source/boot SDK_DIR="$PWD" \
  O="$PWD/out/hi3798mv200_6.12/fastboot-logo-handoff" prepare
make -C source/boot SDK_DIR="$PWD" \
  O="$PWD/out/hi3798mv200_6.12/fastboot-logo-handoff" \
  LIBSPRODUCT="$PWD/out/hi3798mv200/hi3798mv2dmo/obj/source/boot/product/libproduct.a" \
  -o product -j4 fastboot
python3 scripts/tests/fastboot-logo-handoff-test.py
```

测试使用实际 libfdt 解析、实际交接/关图层代码和模拟 MMIO，覆盖真实逐行 Logo
寄存器、缺少标记/保留区、越界、压缩/翻转/隔行、待提交地址、默认关图层和
其他图层关闭。TF dispatch、SD 大块读测试也应通过。

## 上板验证

备份原 bootloader 分区并校验；确认新镜像适配同一板卡且小于分区后写入并
完整读回核对。内核和启动参数应保持原 SHA-256。重启后检查屏幕及内核最早
的 G0 控制寄存器日志：旧路径为 `4c008368`，连续保留路径应为 `cc008368`，
即内核接管前 `surface_en` 已保持为 1。

设备端备份及恢复脚本放在独立实验目录，不纳入源码。需要回退时恢复原
bootloader；已验证的 Debian 内核仍可从旧 bootloader 启动并早期恢复 Logo。

## 2026-11-12 实机结果

已在同一台 Debian 12 设备写入并完整读回验证。bootloader 分区 SHA-256 为
`d47f83c7173f86636a5e3b808080af9a2a51277c0d5bbee8154bf6be9e91a3af`。
内核及启动参数保持之前的校验值。原 bootloader 完整备份及恢复脚本均已保留。

内核最早的图层日志变为：

```text
[0.020586] histb-boot-logo: G0 ctrl=cc008368 work=cc008368 addr=3ed5d000 stride=7680 height=1080
```

这表明 Linux 接管前 G0 已保持开启。用户确认“Logo 持续显示，短黑消失了”。
设备正常进入系统，systemd 无失败服务。对无实验标记的旧内核仍保留原黑屏路径，
不能直接将旧 EmuELEC/其他未保留显存的内核视为可连续交接。
