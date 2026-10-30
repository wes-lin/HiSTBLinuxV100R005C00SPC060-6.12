/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef ALSA_AIAO_COMPAT_H
#define ALSA_AIAO_COMPAT_H

#include <linux/version.h>
#include <sound/soc.h>

#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 12, 0)
#define AIAO_CODEC snd_soc_component
#define AIAO_PLATFORM snd_soc_component
#define AIAO_REMOVE_RET void
#define aiao_register_codec snd_soc_register_component
#define aiao_unregister_codec snd_soc_unregister_component
#define aiao_add_controls snd_soc_add_component_controls
#define aiao_platform_data snd_soc_component_get_drvdata
#define aiao_platform_card(p) ((p)->card)
#define aiao_runtime_platform(r) snd_soc_rtdcom_lookup((r), "hisi-aiao-pcm")
#else
#define AIAO_CODEC snd_soc_codec
#define AIAO_PLATFORM snd_soc_platform
#define AIAO_REMOVE_RET int
#define aiao_register_codec snd_soc_register_codec
#define aiao_unregister_codec snd_soc_unregister_codec
#define aiao_add_controls snd_soc_add_codec_controls
#define aiao_platform_data snd_soc_platform_get_drvdata
#define aiao_platform_card(p) ((p)->component.card)
#define aiao_runtime_platform(r) ((r)->platform)
#endif

#endif
