#include "alsa_aiao_compat.h"
#include <linux/module.h>
#include <linux/delay.h>
#include <linux/slab.h>
#include <sound/pcm.h>
#include <sound/pcm_params.h>
#include <sound/soc.h>
#include <sound/initval.h>

#include "alsa_aiao_comm.h"

#ifdef CONFIG_ALSA_VOLUMN_SUPPORT
#include "alsa_aiao_volume_func.h"
#endif
#ifdef HI_ALSA_TLV320_SUPPORT 
#include "alsa_i2c.h"

int aiao_codec_init(void)
{
    int ret = 0;

	godbox_aic31_reset();
	init_i2c();
    return ret;
}
void aiao_codec_deinit(void)
{
	remove_i2c();
}
#else
static int aiao_hw_params(struct snd_pcm_substream *substream,
				struct snd_pcm_hw_params *params,
				struct snd_soc_dai *dai)
{
	return 0;
}
#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 12, 0)
static int aiao_mute(struct snd_soc_dai *dai, int mute, int stream)
#else
static int aiao_mute(struct snd_soc_dai *dai, int mute)
#endif
{
	return 0;
}
static int aiao_set_dai_fmt(struct snd_soc_dai *codec_dai,
		unsigned int fmt)
{
	return 0;
}
static int aiao_set_dai_sysclk(struct snd_soc_dai *codec_dai,
		int clk_id, unsigned int freq, int dir)
{
	return 0;
}

static const struct snd_soc_dai_ops aiao_dai_ops = {
	.hw_params	= aiao_hw_params,
#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 12, 0)
    .mute_stream = aiao_mute,
#else
	.digital_mute	= aiao_mute,
#endif
	.set_fmt	= aiao_set_dai_fmt,
	.set_sysclk	= aiao_set_dai_sysclk,
};

static struct snd_soc_dai_driver aiao_dai = {
	.name = "aiao-hifi",
	.playback = {
		.stream_name = "Playback",
		.channels_min = 1,
		.channels_max = 2,
		.rates = AIAO_RATES,
		.formats = AIAO_FORMATS,},
	#ifdef HI_ALSA_AI_SUPPORT      //only support alsa AI to creae capture
	.capture = {
		.stream_name = "Capture",
		.channels_min = 1,
		.channels_max = 2,
		.rates = AIAO_RATES,
		.formats = AIAO_FORMATS,},
	#endif
	.ops = &aiao_dai_ops,
};

static int hicodec_probe(struct AIAO_CODEC *codec)
{
#ifdef CONFIG_ALSA_VOLUMN_SUPPORT
    return hiaudio_volume_register(codec);
#else     
    return 0;
#endif
}
static AIAO_REMOVE_RET hicodec_remove(struct AIAO_CODEC *codec)
{
#ifdef CONFIG_ALSA_VOLUMN_SUPPORT
    hiaudio_volume_unregister();
#endif

#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 12, 0)
    return;
#else
    return 0;
#endif
}
static int hicodec_suspend(struct AIAO_CODEC *codec)
{
	return 0;
}
static int hicodec_resume(struct AIAO_CODEC *codec)
{
	return 0;
}
static int hicodec_set_bias_level(struct AIAO_CODEC *codec,
				 enum snd_soc_bias_level level)
{
	return 0;
}

#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 12, 0)
static const struct snd_soc_component_driver soc_codec_dev_aiao = {
    .name = "hisi-aiao-codec",
#else
static struct snd_soc_codec_driver soc_codec_dev_aiao = {
#endif

	.probe =	hicodec_probe,
	.remove =	hicodec_remove,
	.suspend =	hicodec_suspend,
	.resume =	hicodec_resume,
	.set_bias_level = hicodec_set_bias_level,
};

static int aiao_codec_probe(struct platform_device *pdev)
{
	return aiao_register_codec(&pdev->dev,
			&soc_codec_dev_aiao, &aiao_dai, 1);
}

static AIAO_REMOVE_RET aiao_codec_remove(struct platform_device *pdev)
{
	aiao_unregister_codec(&pdev->dev);
#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 12, 0)
    return;
#else
    return 0;
#endif
}


static struct platform_driver aiao_codec_driver = {
	.driver = {
		.name = "hi-aiao",
		.owner = THIS_MODULE,
	},
	.probe = aiao_codec_probe,
	.remove = aiao_codec_remove,
};

static struct platform_device *aiao_codec_device;

int aiao_codec_init(void)
{
    int ret = 0;

    //register device
    aiao_codec_device = platform_device_alloc("hi-aiao", -1);
    if (!aiao_codec_device) {
        return -ENOMEM;
    }
    ret = platform_device_add(aiao_codec_device);
    if (ret) {
        platform_device_put(aiao_codec_device);
        return ret;
    }

    //register drvier
    ret = platform_driver_register(&aiao_codec_driver);
    if (ret) {
        platform_device_unregister(aiao_codec_device);
        aiao_codec_device = NULL;
    }
    return ret;
}

void aiao_codec_deinit(void)
{
    platform_device_unregister(aiao_codec_device);
    platform_driver_unregister(&aiao_codec_driver);
}
#endif

//module_platform_driver(aiao_codec_driver);
//MODULE_DESCRIPTION("aiao ALSA soc codec driver");
//MODULE_AUTHOR("");
//MODULE_LICENSE("GPL");
