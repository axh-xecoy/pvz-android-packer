/* gcc -std=c11 -Wall -Wextra -Werror scripts/native/test-bgra-stream.c -o test-bgra */
#include <assert.h>
#include <stdbool.h>
#include <string.h>
#include <stdint.h>
#define GL_ARRAY_BUFFER 1
#define GL_STREAM_DRAW 2
#define GL_MAP_WRITE_BIT 4
#define GL_MAP_UNSYNCHRONIZED_BIT 8
static unsigned char store[512 * 1024];
static size_t capacity, high, allocations, maps, updates;
static bool failMap, failUnmap;

static void glBufferData(int target, size_t bytes, const void *data, int usage) {
    assert(target == GL_ARRAY_BUFFER && usage == GL_STREAM_DRAW && !data);
    assert(bytes <= sizeof(store));
    capacity = bytes;
    high = 0;
    allocations++;
}
static void *glMapBufferRange(int target, size_t offset, size_t bytes, int flags) {
    maps++;
    assert(target == GL_ARRAY_BUFFER && flags == (GL_MAP_WRITE_BIT | GL_MAP_UNSYNCHRONIZED_BIT));
    assert(offset >= high && offset + bytes <= capacity);
    high = offset + bytes;
    return failMap ? NULL : store + offset;
}
static bool glUnmapBuffer(int target) {
    assert(target == GL_ARRAY_BUFFER);
    return !failUnmap;
}
static void glBufferSubData(int target, size_t offset, size_t bytes, const void *src) {
    updates++;
    assert(target == GL_ARRAY_BUFFER && offset + bytes <= capacity);
    memcpy(store + offset, src, bytes);
}
#include "../../winlator/app/src/main/cpp/gladiorenderer/include/bgra_stream.h"

static uint32_t end;
static void draw(size_t offset, bool stream) {
    unsigned char colors[128];
    memset(colors, (offset / 128 + allocations) % 255 + 1, sizeof(colors));
    reserveBgra(&end, stream, offset, sizeof(colors));
    writeBgra(&end, stream, offset, sizeof(colors), colors, false);
    assert(!memcmp(colors, store + offset, sizeof(colors)));
}
int main(void) {
    for (size_t i = 0; i < BGRA_STREAM_SIZE; i += 128) draw(i, true);
    assert(end == BGRA_STREAM_SIZE && allocations == 1);
    draw(0, true);
    draw(512, true);
    draw(576, true); /* partially overlaps */
    assert(allocations == 3);
    draw(576, true);
    assert(allocations == 4);
    draw(32, false);
    assert(!end && capacity == 160);
    draw(320, true);
    assert(allocations == 6 && end == 448);
    failMap = true;
    draw(448, true);
    assert(!end && allocations == 7);
    failMap = false;
    failUnmap = true;
    draw(640, true);
    assert(!end && allocations == 9);
    failUnmap = false;
    draw(768, true);
    assert(end == 896 && allocations == 10);
    unsigned char vertices[128] = {0};
    for (int i = 0; i < 4; ++i) {
        vertices[32*i] = (unsigned char)i; /* unrelated position */
        vertices[32*i+16] = 0x63;
        vertices[32*i+22] = 0xa4;
    }
    assert(isSolidBgraField(vertices+16, 32, 4));
    assert(isSolidBgraField(vertices+20, 32, 4));
    vertices[119] = 1; /* last vertex, alpha in the second color only */
    assert(isSolidBgraField(vertices+16, 32, 4));
    assert(!isSolidBgraField(vertices+20, 32, 4));
    vertices[48] = 0;
    assert(!isSolidBgraField(vertices+16, 32, 4));
    size_t previousMaps = maps, previousUpdates = updates;
    for (size_t i = 0; i < 256; i += 128) {
        reserveBgra(&end, true, i, sizeof(vertices));
        writeBgra(&end, true, i, sizeof(vertices), vertices, true);
        assert(end == i + sizeof(vertices) && !memcmp(vertices, store+i, sizeof(vertices)));
    }
    assert(maps == previousMaps && updates == previousUpdates + 2 && allocations == 11);
}
