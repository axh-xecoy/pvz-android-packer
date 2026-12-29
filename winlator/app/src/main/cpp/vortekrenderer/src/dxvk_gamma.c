#include "dxvk_gamma.h"
#include "vulkan_helper.h"
#include <android/log.h>

// Per logical device. The request thread owns the list until it has joined.
typedef struct DxvkGamma {
    VkDevice device;
    VkImage image;
    VkDeviceMemory memory;
    VkImageView view;
    struct DxvkGamma* next;
} DxvkGamma;

void dxvkGammaDestroy(VkContext* context, VkDevice device) {
    DxvkGamma** link = &context->dxvkGamma;
    while (*link) {
        DxvkGamma* g = *link;
        if (device && g->device != device) {
            link = &g->next;
            continue;
        }
        *link = g->next;
        if (g->view)
            vulkanWrapper.vkDestroyImageView(g->device, g->view, NULL);
        if (g->image)
            vulkanWrapper.vkDestroyImage(g->device, g->image, NULL);
        if (g->memory)
            vulkanWrapper.vkFreeMemory(g->device, g->memory, NULL);
        free(g);
    }
}

#define CHECK_G(call)                                                                                        \
    do {                                                                                                     \
        VkResult res = vulkanWrapper.call;                                                                   \
        if (res != VK_SUCCESS) {                                                                             \
            __android_log_print(ANDROID_LOG_ERROR, "Vortek", "DXVK gamma init failed: %s (%d)", #call, res); \
            goto done;                                                                                       \
        }                                                                                                    \
    } while (0)

// Initialize once before any guest submission. Waiting on the queue during
// descriptor updates could block on a semaphore the guest hasn't signaled yet.
void dxvkGammaCreate(VkContext* context, VkDevice dev, VkPhysicalDevice phy) {
    DxvkGamma* g = calloc(1, sizeof(*g));
    if (!g)
        return;
    g->device = dev;
    g->next = context->dxvkGamma;
    context->dxvkGamma = g;
    VkQueue q;
    VkCommandPool pool = VK_NULL_HANDLE;
    VkCommandBuffer cb;

    VkImageCreateInfo info = {.sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,
                              .imageType = VK_IMAGE_TYPE_1D,
                              .format = VK_FORMAT_R16G16B16A16_UNORM,
                              .extent = {1, 1, 1},
                              .mipLevels = 1,
                              .arrayLayers = 1,
                              .samples = VK_SAMPLE_COUNT_1_BIT,
                              .tiling = VK_IMAGE_TILING_OPTIMAL,
                              .usage = VK_IMAGE_USAGE_SAMPLED_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT};
    CHECK_G(vkCreateImage(dev, &info, NULL, &g->image));
    VkMemoryRequirements req;
    VkPhysicalDeviceMemoryProperties mp;
    vulkanWrapper.vkGetImageMemoryRequirements(dev, g->image, &req);
    vulkanWrapper.vkGetPhysicalDeviceMemoryProperties(phy, &mp);
    unsigned i;
    for (i = 0; i < mp.memoryTypeCount; i++)
        if ((req.memoryTypeBits & (1u << i)) &&
            (mp.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT))
            break;
    if (i == mp.memoryTypeCount) {
        for (i = 0; i < mp.memoryTypeCount; i++)
            if (req.memoryTypeBits & (1u << i))
                break;
        if (i == mp.memoryTypeCount)
            goto done;
    }
    VkMemoryAllocateInfo ai = {
        .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, .allocationSize = req.size, .memoryTypeIndex = i};
    CHECK_G(vkAllocateMemory(dev, &ai, NULL, &g->memory));
    CHECK_G(vkBindImageMemory(dev, g->image, g->memory, 0));
    VkCommandPoolCreateInfo pc = {.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,
                                  .queueFamilyIndex = context->graphicsQueueIndex};
    CHECK_G(vkCreateCommandPool(dev, &pc, NULL, &pool));
    VkCommandBufferAllocateInfo ci = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
                                      .commandPool = pool,
                                      .commandBufferCount = 1};
    CHECK_G(vkAllocateCommandBuffers(dev, &ci, &cb));
    VkCommandBufferBeginInfo bi = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,
                                   .flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};
    CHECK_G(vkBeginCommandBuffer(cb, &bi));
    VkImageMemoryBarrier b = {.sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER,
                              .dstAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT,
                              .oldLayout = VK_IMAGE_LAYOUT_UNDEFINED,
                              .newLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,
                              .srcQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                              .dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED,
                              .image = g->image,
                              .subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1}};
    vulkanWrapper.vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT,
                                       0, 0, NULL, 0, NULL, 1, &b);
    VkClearColorValue zero = {0};
    vulkanWrapper.vkCmdClearColorImage(cb, g->image, b.newLayout, &zero, 1, &b.subresourceRange);
    b.oldLayout = b.newLayout;
    b.newLayout = VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL;
    b.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
    b.dstAccessMask = VK_ACCESS_SHADER_READ_BIT;
    vulkanWrapper.vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_TRANSFER_BIT,
                                       VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT, 0, 0, NULL, 0, NULL, 1, &b);
    CHECK_G(vkEndCommandBuffer(cb));
    VkSubmitInfo si = {
        .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &cb};
    vulkanWrapper.vkGetDeviceQueue(dev, context->graphicsQueueIndex, 0, &q);
    CHECK_G(vkQueueSubmit(q, 1, &si, VK_NULL_HANDLE));
    CHECK_G(vkQueueWaitIdle(q));
    VkImageViewCreateInfo vi = {.sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,
                                .image = g->image,
                                .viewType = VK_IMAGE_VIEW_TYPE_1D,
                                .format = info.format,
                                .subresourceRange = b.subresourceRange};
    CHECK_G(vkCreateImageView(dev, &vi, NULL, &g->view));

done:
    if (pool)
        vulkanWrapper.vkDestroyCommandPool(dev, pool, NULL);
    if (!g->view)
        dxvkGammaDestroy(context, dev);
}

// Only DXVK's two-binding swapchain blit with a missing 1D gamma view.
// Leave real gamma ramps, unrelated descriptor layouts and samplers intact.
bool dxvkGammaBind(VkContext* context, VkDevice device, VkWriteDescriptorSet writes[2]) {
    const VkWriteDescriptorSet *src = &writes[0], *gamma = &writes[1];
    if (src->dstSet != gamma->dstSet || src->dstBinding != 0 || gamma->dstBinding != 1 ||
        src->dstArrayElement || gamma->dstArrayElement || src->descriptorCount != 1 ||
        gamma->descriptorCount != 1 || src->descriptorType != VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER ||
        gamma->descriptorType != src->descriptorType || !src->pImageInfo || !src->pImageInfo->imageView ||
        !gamma->pImageInfo || !gamma->pImageInfo->sampler || gamma->pImageInfo->imageView ||
        gamma->pImageInfo->imageLayout != VK_IMAGE_LAYOUT_UNDEFINED)
        return true;

    for (DxvkGamma* g = context->dxvkGamma; g; g = g->next) {
        if (g->device != device)
            continue;
        // The serializer allocated this writable copy in the request memory pool.
        VkDescriptorImageInfo* info = (VkDescriptorImageInfo*)gamma->pImageInfo;
        info->imageView = g->view;
        info->imageLayout = VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL;
        return true;
    }
    return false;
}
