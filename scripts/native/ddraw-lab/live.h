/* Opt-in test protocol. One private mapping, one owner at a time, little endian. */
#ifndef DDraw_LIVE_H
#define DDraw_LIVE_H
#include "packet.h"
enum { LIVE_MAGIC = 0x3145564c, LIVE_TEXTURE_BYTES = 64*1024*1024,
       LIVE_FRAME_BYTES = sizeof(struct tl_header) + sizeof(struct tl_state)*MAX_STATES +
               sizeof(struct tl_draw)*MAX_DRAWS + sizeof(struct tl_vertex)*MAX_VERTICES };
enum { IDLE, REQUEST, WRITING, PUBLISHED, RETURNED, REJECTED, RENDERING };
struct live_entry {
    uint32_t stamp, bytes;
};
struct live_slot {
    int32_t status;
    uint32_t magic, reset, seq, skipped, error, ref, used, length;
    struct live_entry entries[MAX_TEXTURES+1];
    unsigned char commands[LIVE_FRAME_BYTES];
    union {
        unsigned char bgra[1080*600*4]; /* diagnostic protocol only */
        uint32_t software_canvas;       /* production protocol only */
    };
    unsigned char updates[LIVE_TEXTURE_BYTES];
};
_Static_assert(sizeof(struct live_slot) == 36 + 8*(MAX_TEXTURES+1) + LIVE_FRAME_BYTES +
        1080*600*4 + LIVE_TEXTURE_BYTES, "shared slot layout");
#endif
