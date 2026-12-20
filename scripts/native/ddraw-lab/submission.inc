/* Wine 10.10 ddraw/device.c, diagnostic build only. All calls hold wined3d_mutex. */
struct lab_stats lab;

struct lab_slot
{
    UINT size, stride, offset;
    BYTE data[192];
};

struct lab_cache
{
    struct wined3d_streaming_buffer stream;
    struct lab_slot slots[8192];
};

static void lab_free(struct d3d_device *device)
{
    if (!device->lab_cache) return;
    wined3d_streaming_buffer_cleanup(&device->lab_cache->stream);
    free(device->lab_cache);
    device->lab_cache = NULL;
}

static struct lab_cache *lab_create(void)
{
    struct lab_cache *cache = calloc(1, sizeof(*cache));
    if (cache)
        wined3d_streaming_buffer_init(&cache->stream, WINED3D_BIND_VERTEX_BUFFER);
    return cache;
}

/* The hash only selects a candidate. Reuse requires exact bytes, stride and size.
 * No other draw path writes the private stream. Invalidate on discard or rollover. */
static HRESULT lab_upload(struct d3d_device *device, const void *vertices, UINT size,
        UINT stride, UINT *offset, struct wined3d_buffer **buffer)
{
    struct lab_cache *cache;
    struct lab_slot *slot;
    struct wined3d_buffer *old;
    DWORD key[2], hash;
    HRESULT hr;

    ++lab.draws;
    if (lab.mode & LAB_VERTICES && device->hardware_device && !device->recording &&
            size >= 8 && size <= sizeof(slot->data) && stride && !(size % stride))
    {
        if (!device->lab_cache) device->lab_cache = lab_create();
        if ((cache = device->lab_cache))
        {
            memcpy(key, vertices, sizeof(key));
            hash = (key[0] * 2654435761u) ^ (key[1] * 2246822519u);
            slot = &cache->slots[(hash ^ (hash >> 16)) & (ARRAY_SIZE(cache->slots) - 1)];
            if (slot->size == size && slot->stride == stride && !memcmp(vertices, slot->data, size))
            {
                ++lab.reuse;
                *offset = slot->offset;
                *buffer = cache->stream.buffer;
                return D3D_OK;
            }
            old = cache->stream.buffer;
            hr = wined3d_streaming_buffer_upload(device->wined3d_device, &cache->stream,
                    vertices, size, stride, offset);
            if (SUCCEEDED(hr))
            {
                if (!*offset || old != cache->stream.buffer)
                {
                    ++lab.wraps;
                    memset(cache->slots, 0, sizeof(cache->slots));
                }
                slot->size = size;
                slot->stride = stride;
                slot->offset = *offset;
                memcpy(slot->data, vertices, size);
                *buffer = cache->stream.buffer;
                return hr;
            }
            lab_free(device);
        }
    }
    hr = wined3d_streaming_buffer_upload(device->wined3d_device,
            &device->vertex_buffer, vertices, size, stride, offset);
    *buffer = device->vertex_buffer.buffer;
    return hr;
}

#ifndef LAB_CACHE_TEST
static BOOL lab_check_state(struct d3d_device *device)
{
    return (lab.mode & LAB_STATE) && !device->recording && device->state == device->update_state
            && device->hardware_device && device->ddraw->device_last_applied_state == device;
}

static HRESULT lab_submit(struct d3d_device *device, D3DPRIMITIVETYPE type, DWORD fvf,
        const void *vertices, UINT size, UINT stride, UINT *pos)
{
    const struct wined3d_stateblock_state *state = device->stateblock_state;
    struct wined3d_vertex_declaration *decl;
    struct wined3d_buffer *buffer;
    enum wined3d_primitive_type current, wanted;
    UINT patches;
    BOOL check = lab_check_state(device);
    HRESULT hr = lab_upload(device, vertices, size, stride, pos, &buffer);
    if (FAILED(hr)) return hr;

    if (check && state->streams[0].buffer == buffer && !state->streams[0].offset
            && state->streams[0].stride == stride)
        ++lab.stream;
    else if (FAILED(hr = wined3d_stateblock_set_stream_source(device->state, 0, buffer, 0, stride)))
        return hr;

    decl = ddraw_find_decl(device->ddraw, fvf);
    if (check && decl && state->vertex_declaration == decl)
        ++lab.decl;
    else
        wined3d_stateblock_set_vertex_declaration(device->state, decl);

    wanted = wined3d_primitive_type_from_ddraw(type);
    if (check)
        wined3d_device_context_get_primitive_type(device->immediate_context, &current, &patches);
    if (check && current == wanted && !patches)
        ++lab.primitive;
    else
        wined3d_device_context_set_primitive_type(device->immediate_context, wanted, 0);
    return hr;
}
#endif
