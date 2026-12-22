/* Little-endian diagnostic packet. Only 32-bit fields, no guest pointers or pixels. */
#ifndef TL_PACKET_H
#define TL_PACKET_H
#include <stdint.h>
#define TL_MAGIC 0x314c5450u
enum { MAX_DRAWS = 4096, MAX_VERTICES = 65536, MAX_TEXTURES = 1024, MAX_STATES = 256 };
struct tl_state {
    uint32_t blend, src, dst, op, depth, write_z, zfunc, cull;
    uint32_t alpha_test, alpha_func, alpha_ref, specular, fog, key, clip, extra;
    uint32_t addr_u, addr_v, mag, minify, mip, transform;
    uint32_t color_op, color1, color2, alpha_op, alpha1, alpha2;
};
struct tl_draw {
    uint32_t primitive, fvf, count, texture, width, height, state, barrier;
};
struct tl_vertex {
    float x, y, z, rhw;
    uint32_t diffuse, specular;
    float u, v;
};
struct tl_header {
    uint32_t magic, width, height, draws, vertices, states, textures, errors;
};
_Static_assert(sizeof(struct tl_header)==32 && sizeof(struct tl_vertex)==32 &&
        sizeof(struct tl_draw)==32 && sizeof(struct tl_state)==112, "packet layout");
#endif
