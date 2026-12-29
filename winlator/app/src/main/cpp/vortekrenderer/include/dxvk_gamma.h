#ifndef VORTEK_DXVK_GAMMA_H
#define VORTEK_DXVK_GAMMA_H

#include "vk_context.h"

void dxvkGammaCreate(VkContext* context, VkDevice device, VkPhysicalDevice physicalDevice);
void dxvkGammaDestroy(VkContext* context, VkDevice device);
bool dxvkGammaBind(VkContext* context, VkDevice device, VkWriteDescriptorSet writes[2]);

#endif
