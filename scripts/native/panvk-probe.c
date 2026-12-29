/* Run outside the app process under the packaged glibc loader. */
#include <vulkan/vulkan_core.h>
#include <linux/dma-buf.h>
#include <errno.h>
#include <sys/mman.h>
#include <unistd.h>
#include <sys/ioctl.h>
extern int printf(const char *, ...);
extern int fflush(void *);
extern int *__errno_location(void); /* Link to guest glibc rather than Android's __errno. */

#define V(call)                                                                                    \
    do {                                                                                           \
        VkResult r = (call);                                                                       \
        if (r != VK_SUCCESS) {                                                                     \
            printf("FAIL %s %d\n", #call, r);                                                      \
            return 1;                                                                              \
        }                                                                                          \
    } while (0)
static const uint32_t vertex[] =
#include "vert.inc"
    ;
static const uint32_t fragment[] =
#include "frag.inc"
    ;

enum { SIDE = 128, BYTES = SIDE * SIDE * 4 };

static int sync_read(int fd, uint64_t flags) {
    struct dma_buf_sync sync = {.flags = flags | DMA_BUF_SYNC_READ};
    for (int attempt = 0; attempt < 4; ++attempt) {
        if (!ioctl(fd, DMA_BUF_IOCTL_SYNC, &sync))
            return 0;
        int error = *__errno_location();
        if (error != EINTR && error != EAGAIN)
            break;
    }
    return -1;
}

/* This is a one-shot subprocess. Any failure exits immediately, including a
 * failed queue submission. Only tear down the device on the successful path. */
static int check_pixels(int fd) {
    const uint8_t *rgba = mmap(NULL, BYTES, PROT_READ, MAP_SHARED, fd, 0);
    if (rgba == MAP_FAILED)
        return 11;
    if (sync_read(fd, DMA_BUF_SYNC_START))
        return 12;
    int status = 0;
    for (unsigned y = 0; y < SIDE && !status; y++) {
        for (unsigned x = 0; x < SIDE; x++) {
            const uint8_t *p = rgba + 4 * (y * SIDE + x);
            if (p[0] != (x < 43 ? 255 : 0) || p[1] != (y < 79 ? 255 : 0) ||
                p[2] != (x > y ? 255 : 0) || p[3] != 255) {
                printf("bad RGBA at %u,%u: %u %u %u %u\n", x, y, p[0], p[1], p[2], p[3]);
                status = 5;
                break;
            }
        }
    }
    if (sync_read(fd, DMA_BUF_SYNC_END))
        status = 13;
    munmap((void *)rgba, BYTES);
    return status;
}

int main(void) {
    VkApplicationInfo ai = {.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO,
                            .pApplicationName = "pvzcheck",
                            .apiVersion = VK_MAKE_VERSION(1, 3, 0)};
    VkInstanceCreateInfo ci = {.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,
                               .pApplicationInfo = &ai};
    VkInstance i;
    V(vkCreateInstance(&ci, 0, &i));
    uint32_t n = 1;
    VkPhysicalDevice p;
    V(vkEnumeratePhysicalDevices(i, &n, &p));
    if (n != 1)
        return 2;
    VkPhysicalDeviceProperties prop;
    vkGetPhysicalDeviceProperties(p, &prop);
    printf("Device %s api %d.%d vendor %x\n", prop.deviceName, VK_VERSION_MAJOR(prop.apiVersion),
           VK_VERSION_MINOR(prop.apiVersion), prop.vendorID);
    fflush(0);
    if (prop.vendorID != 0x13b5 || prop.apiVersion < VK_MAKE_VERSION(1, 3, 0))
        return 6;
    VkQueueFamilyProperties qfs[32];
    n = 32;
    vkGetPhysicalDeviceQueueFamilyProperties(p, &n, qfs);
    uint32_t qi = 0;
    while (qi < n && !(qfs[qi].queueFlags & VK_QUEUE_GRAPHICS_BIT))
        qi++;
    if (qi == n)
        return 3;
    float priority = 1;
    VkDeviceQueueCreateInfo qc = {.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
                                  .queueFamilyIndex = qi,
                                  .queueCount = 1,
                                  .pQueuePriorities = &priority};
    const char *extensions[] = {VK_KHR_EXTERNAL_MEMORY_FD_EXTENSION_NAME,
                                VK_EXT_EXTERNAL_MEMORY_DMA_BUF_EXTENSION_NAME};
    VkDeviceCreateInfo dc = {.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,
                             .enabledExtensionCount = 2,
                             .ppEnabledExtensionNames = extensions,
                             .queueCreateInfoCount = 1,
                             .pQueueCreateInfos = &qc};
    VkDevice d;
    V(vkCreateDevice(p, &dc, 0, &d));
    VkQueue q;
    vkGetDeviceQueue(d, qi, 0, &q);
    const VkExternalMemoryHandleTypeFlagBits type = VK_EXTERNAL_MEMORY_HANDLE_TYPE_DMA_BUF_BIT_EXT;
    VkExternalMemoryBufferCreateInfo ext = {
        .sType = VK_STRUCTURE_TYPE_EXTERNAL_MEMORY_BUFFER_CREATE_INFO, .handleTypes = type};
    VkBufferCreateInfo bc = {.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,
                             .pNext = &ext,
                             .size = BYTES,
                             .usage = VK_BUFFER_USAGE_TRANSFER_DST_BIT};
    VkBuffer b;
    V(vkCreateBuffer(d, &bc, 0, &b));
    VkMemoryRequirements req;
    vkGetBufferMemoryRequirements(d, b, &req);
    VkPhysicalDeviceMemoryProperties props;
    vkGetPhysicalDeviceMemoryProperties(p, &props);
    uint32_t mi = 0;
    const VkMemoryPropertyFlags host =
        VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    for (; mi < props.memoryTypeCount; mi++)
        if ((req.memoryTypeBits & (1u << mi)) &&
            (props.memoryTypes[mi].propertyFlags & host) == host)
            break;
    if (mi == props.memoryTypeCount)
        return 4;
    VkExportMemoryAllocateInfo export = {.sType = VK_STRUCTURE_TYPE_EXPORT_MEMORY_ALLOCATE_INFO,
                                         .handleTypes = type};
    VkMemoryAllocateInfo ma = {.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
                               .pNext = &export,
                               .allocationSize = req.size,
                               .memoryTypeIndex = mi};
    VkDeviceMemory mem;
    V(vkAllocateMemory(d, &ma, 0, &mem));
    V(vkBindBufferMemory(d, b, mem, 0));
    PFN_vkGetMemoryFdKHR get_fd = (PFN_vkGetMemoryFdKHR)vkGetDeviceProcAddr(d, "vkGetMemoryFdKHR");
    if (!get_fd)
        return 10;
    VkMemoryGetFdInfoKHR fd_info = {
        .sType = VK_STRUCTURE_TYPE_MEMORY_GET_FD_INFO_KHR, .memory = mem, .handleType = type};
    int fd;
    V(get_fd(d, &fd_info, &fd));

    const VkFormat format = VK_FORMAT_R8G8B8A8_UNORM;
    const VkImageSubresourceRange range = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
    VkImageCreateInfo image_info = {.sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,
                                    .imageType = VK_IMAGE_TYPE_2D,
                                    .format = format,
                                    .extent = {SIDE, SIDE, 1},
                                    .mipLevels = 1,
                                    .arrayLayers = 1,
                                    .samples = VK_SAMPLE_COUNT_1_BIT,
                                    .tiling = VK_IMAGE_TILING_OPTIMAL,
                                    .usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT |
                                             VK_IMAGE_USAGE_TRANSFER_SRC_BIT};
    VkImage image;
    V(vkCreateImage(d, &image_info, NULL, &image));
    vkGetImageMemoryRequirements(d, image, &req);
    if (!req.memoryTypeBits)
        return 4;
    VkMemoryAllocateInfo alloc = {.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
                                  .allocationSize = req.size,
                                  .memoryTypeIndex = __builtin_ctz(req.memoryTypeBits)};
    VkDeviceMemory backing;
    V(vkAllocateMemory(d, &alloc, NULL, &backing));
    V(vkBindImageMemory(d, image, backing, 0));
    VkImageViewCreateInfo vi = {.sType = VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,
                                .image = image,
                                .viewType = VK_IMAGE_VIEW_TYPE_2D,
                                .format = format,
                                .subresourceRange = range};
    VkImageView view;
    V(vkCreateImageView(d, &vi, NULL, &view));
    VkAttachmentDescription color = {.format = format,
                                     .samples = VK_SAMPLE_COUNT_1_BIT,
                                     .loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR,
                                     .storeOp = VK_ATTACHMENT_STORE_OP_STORE,
                                     .finalLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL};
    VkAttachmentReference ref = {0, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL};
    VkSubpassDescription sub = {.pipelineBindPoint = VK_PIPELINE_BIND_POINT_GRAPHICS,
                                .colorAttachmentCount = 1,
                                .pColorAttachments = &ref};
    VkSubpassDependency dep = {.srcSubpass = 0,
                               .dstSubpass = VK_SUBPASS_EXTERNAL,
                               .srcStageMask = VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT,
                               .dstStageMask = VK_PIPELINE_STAGE_TRANSFER_BIT,
                               .srcAccessMask = VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT,
                               .dstAccessMask = VK_ACCESS_TRANSFER_READ_BIT};
    VkRenderPassCreateInfo ri = {.sType = VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO,
                                 .attachmentCount = 1,
                                 .pAttachments = &color,
                                 .subpassCount = 1,
                                 .pSubpasses = &sub,
                                 .dependencyCount = 1,
                                 .pDependencies = &dep};
    VkRenderPass pass;
    V(vkCreateRenderPass(d, &ri, NULL, &pass));
    VkFramebufferCreateInfo fi = {.sType = VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO,
                                  .renderPass = pass,
                                  .attachmentCount = 1,
                                  .pAttachments = &view,
                                  .width = SIDE,
                                  .height = SIDE,
                                  .layers = 1};
    VkFramebuffer fb;
    V(vkCreateFramebuffer(d, &fi, NULL, &fb));

    VkPipelineShaderStageCreateInfo stages[2] = {
        {.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
         .stage = VK_SHADER_STAGE_VERTEX_BIT,
         .pName = "main"},
        {.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
         .stage = VK_SHADER_STAGE_FRAGMENT_BIT,
         .pName = "main"}};
    for (int j = 0; j < 2; ++j) {
        VkShaderModuleCreateInfo shader = {.sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
                                           .codeSize = j ? sizeof(fragment) : sizeof(vertex),
                                           .pCode = j ? fragment : vertex};
        V(vkCreateShaderModule(d, &shader, NULL, &stages[j].module));
    }
    VkPipelineLayoutCreateInfo li = {.sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
    VkPipelineLayout layout;
    V(vkCreatePipelineLayout(d, &li, NULL, &layout));
    VkPipelineVertexInputStateCreateInfo input = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO};
    VkPipelineInputAssemblyStateCreateInfo assembly = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,
        .topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST};
    VkViewport viewport = {0, 0, SIDE, SIDE, 0, 1};
    VkRect2D rect = {{0, 0}, {SIDE, SIDE}};
    VkPipelineViewportStateCreateInfo vp = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO,
        .viewportCount = 1,
        .pViewports = &viewport,
        .scissorCount = 1,
        .pScissors = &rect};
    VkPipelineRasterizationStateCreateInfo raster = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO, .lineWidth = 1};
    VkPipelineMultisampleStateCreateInfo samples = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,
        .rasterizationSamples = VK_SAMPLE_COUNT_1_BIT};
    VkPipelineColorBlendAttachmentState write = {.colorWriteMask = 0xf};
    VkPipelineColorBlendStateCreateInfo blend = {
        .sType = VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO,
        .attachmentCount = 1,
        .pAttachments = &write};
    VkGraphicsPipelineCreateInfo pi = {.sType = VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO,
                                       .stageCount = 2,
                                       .pStages = stages,
                                       .pVertexInputState = &input,
                                       .pInputAssemblyState = &assembly,
                                       .pViewportState = &vp,
                                       .pRasterizationState = &raster,
                                       .pMultisampleState = &samples,
                                       .pColorBlendState = &blend,
                                       .layout = layout,
                                       .renderPass = pass};
    VkPipeline pipeline;
    V(vkCreateGraphicsPipelines(d, VK_NULL_HANDLE, 1, &pi, NULL, &pipeline));
    VkCommandPoolCreateInfo pc = {.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,
                                  .queueFamilyIndex = qi};
    VkCommandPool pool;
    V(vkCreateCommandPool(d, &pc, 0, &pool));
    VkCommandBufferAllocateInfo ca = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
                                      .commandPool = pool,
                                      .commandBufferCount = 1};
    VkCommandBuffer cmd;
    V(vkAllocateCommandBuffers(d, &ca, &cmd));
    VkCommandBufferBeginInfo begin = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
    V(vkBeginCommandBuffer(cmd, &begin));
    VkClearValue clear = {0};
    VkRenderPassBeginInfo render = {.sType = VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO,
                                    .renderPass = pass,
                                    .framebuffer = fb,
                                    .renderArea = rect,
                                    .clearValueCount = 1,
                                    .pClearValues = &clear};
    vkCmdBeginRenderPass(cmd, &render, VK_SUBPASS_CONTENTS_INLINE);
    vkCmdBindPipeline(cmd, VK_PIPELINE_BIND_POINT_GRAPHICS, pipeline);
    vkCmdDraw(cmd, 3, 1, 0, 0);
    vkCmdEndRenderPass(cmd);
    VkBufferImageCopy copy = {.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1},
                              .imageExtent = {SIDE, SIDE, 1}};
    vkCmdCopyImageToBuffer(cmd, image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, b, 1, &copy);
    VkMemoryBarrier mb = {.sType = VK_STRUCTURE_TYPE_MEMORY_BARRIER,
                          .srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT,
                          .dstAccessMask = VK_ACCESS_HOST_READ_BIT};
    vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_HOST_BIT, 0, 1, &mb,
                         0, 0, 0, 0);
    V(vkEndCommandBuffer(cmd));
    VkSubmitInfo si = {
        .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &cmd};
    V(vkQueueSubmit(q, 1, &si, 0));
    V(vkQueueWaitIdle(q));
    int status = check_pixels(fd);
    close(fd);
    vkDestroyCommandPool(d, pool, 0);
    vkDestroyPipeline(d, pipeline, NULL);
    vkDestroyPipelineLayout(d, layout, NULL);
    for (int j = 0; j < 2; ++j)
        vkDestroyShaderModule(d, stages[j].module, NULL);
    vkDestroyFramebuffer(d, fb, NULL);
    vkDestroyRenderPass(d, pass, NULL);
    vkDestroyImageView(d, view, NULL);
    vkDestroyImage(d, image, NULL);
    vkFreeMemory(d, backing, NULL);
    vkDestroyBuffer(d, b, 0);
    vkFreeMemory(d, mem, 0);
    vkDestroyDevice(d, 0);
    vkDestroyInstance(i, 0);
    if (!status)
        printf("PASS: 128x128 RGBA draw and DMA-BUF readback\n");
    return status;
}
extern void __libc_start_main(void *, int, char **, void *, void *, void *, void *);
void begin_c(long *s) { __libc_start_main(main, *s, (char **)(s + 1), 0, 0, 0, s); }
__asm__(".global _start\n_start: mov x0, sp\nb begin_c\n");
