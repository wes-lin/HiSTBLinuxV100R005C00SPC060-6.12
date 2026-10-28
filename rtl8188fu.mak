# Optional standalone RTL8188FU build against the configured SDK 4.4 kernel.
# Usage: source ./env.sh && make rtl8188fu -j8
# Also usable as: make -f rtl8188fu.mak -j8
RTL8188FU_SDK_DIR := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
ifeq ($(SDK_DIR),)
SDK_DIR := $(RTL8188FU_SDK_DIR)
include $(SDK_DIR)/base.mak
.DEFAULT_GOAL := rtl8188fu
endif

RTL8188FU_SOURCE := $(SDK_DIR)/source/component/wifi/drv/usb_rtl8188fu/rtl8188FU_linux_v4.3.23.6_20964.20170110
RTL8188FU_BUILD_DIR ?= $(HI_OUT_DIR)/obj64/optional/rtl8188fu
RTL8188FU_BUILD_ABS := $(abspath $(RTL8188FU_BUILD_DIR))
RTL8188FU_CROSS := $(SDK_DIR)/tools/linux/toolchains/$(HI_KERNEL_TOOLCHAINS_NAME)/bin/$(HI_KERNEL_TOOLCHAINS_NAME)-

.PHONY: rtl8188fu rtl8188fu-check rtl8188fu-prepare
rtl8188fu: rtl8188fu-prepare
	+$(MAKE) -C "$(LINUX_DIR)" M="$(RTL8188FU_BUILD_ABS)" \
		ARCH=arm64 CROSS_COMPILE="$(RTL8188FU_CROSS)" \
		CFG_HI_EXPORT_FLAG=y CFG_HI_CPU_ARCH=arm64 \
		HI_KERNEL_TOOLCHAINS_NAME="$(HI_KERNEL_TOOLCHAINS_NAME)" \
		COMPONENT_DIR="$(COMPONENT_DIR)" RTL_8188FU_SRC="$(RTL8188FU_BUILD_ABS)" modules
	@test -s "$(RTL8188FU_BUILD_ABS)/rtl8188fu.ko"
	@echo "RTL8188FU module: $(RTL8188FU_BUILD_ABS)/rtl8188fu.ko"

rtl8188fu-check:
	@test "$(CFG_HI_CHIP_TYPE):$(CFG_HI_CPU_ARCH)" = hi3798mv200:arm64 || \
		{ echo "rtl8188fu: this target requires the Hi3798MV200 ARM64 configuration" >&2; exit 1; }
	@test "$$(cat "$(LINUX_DIR)/include/config/kernel.release")" = 4.4.35_hi3798mv2x || \
		{ echo "rtl8188fu: build the SDK 4.4 kernel first" >&2; exit 1; }
	@grep -Eq '^CONFIG_CFG80211=[my]$$' "$(LINUX_DIR)/.config" || \
		{ echo "rtl8188fu: the kernel requires CONFIG_CFG80211" >&2; exit 1; }
	@test -s "$(LINUX_DIR)/Module.symvers"
	@test -x "$(RTL8188FU_CROSS)gcc"
	@test -f "$(RTL8188FU_SOURCE)/Makefile"
	@case "$(RTL8188FU_BUILD_ABS)/" in \
		"$(SDK_DIR)/source/"*|"$(LINUX_DIR)/"*) \
			echo "rtl8188fu: select a build directory outside the source and kernel trees" >&2; exit 1 ;; \
	esac

rtl8188fu-prepare: rtl8188fu-check
	@mkdir -p "$(RTL8188FU_BUILD_ABS)"
	@cp -a "$(RTL8188FU_SOURCE)/." "$(RTL8188FU_BUILD_ABS)/"
