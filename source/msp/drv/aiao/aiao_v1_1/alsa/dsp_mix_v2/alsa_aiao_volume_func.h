#include "alsa_aiao_compat.h"
/*******************************************************************************
 *              Copyright 2004 - 2014, Hisilicon Tech. Co., Ltd.
 *                           ALL RIGHTS RESERVED
 * FileName: alsa_aiao_volume_func.h
 * Description: alsa aiao volume func
 *
 * History:
 * Version   Date         Author     DefectNum    Description
 * main\1    
 ********************************************************************************/
#ifndef __ALSA_AIAO_VOLUNE_FUNC_H__
#define __ALSA_AIAO_VOLUNE_FUNC_H__

#ifdef __cplusplus
 #if __cplusplus
extern "C" {
 #endif
#endif /* __cplusplus */



int hiaudio_volume_register(struct AIAO_CODEC *codec);
void hiaudio_volume_unregister(void);




#ifdef __cplusplus
 #if __cplusplus
}
 #endif
#endif /* __cplusplus */

#endif 
