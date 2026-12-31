// One isolated WebAssembly instance per phone preview. No system I/O.
// Discard the instance (including all libjpeg allocations) on success or error.
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <jpeglib.h>

char *getenv(const char *key) { return NULL; }
static void fail(j_common_ptr c) { __builtin_trap(); }
static void reset(j_common_ptr c) { c->err->num_warnings = 0; }
static void message(j_common_ptr c, int level) {
    if (level < 0 && ++c->err->num_warnings > 10) fail(c);
}

uint32_t *decode(unsigned char *input, size_t length, unsigned width, unsigned height) {
    struct jpeg_decompress_struct c = {0};
    struct jpeg_error_mgr err = {0};
    c.err = &err;
    err.error_exit = fail;
    err.reset_error_mgr = reset;
    err.emit_message = message;
    jpeg_create_decompress(&c);
    jpeg_mem_src(&c, input, length);
    if (jpeg_read_header(&c, TRUE) != JPEG_HEADER_OK || c.data_precision != 8)
        return NULL;
    // Scale at the inverse DCT, before allocating pixels. Limit the smallest
    // scale too, in case an unusually large image cannot fit even at 1/8.
    c.out_color_space = JCS_EXT_RGBA;
    c.scale_denom = 8;
    for (c.scale_num = 8; c.scale_num > 1; --c.scale_num) {
        jpeg_calc_output_dimensions(&c);
        if (c.output_width <= width && c.output_height <= height) break;
    }
    jpeg_calc_output_dimensions(&c);
    if (c.output_width > 2048 || c.output_height > 2048) return NULL;
    if (!jpeg_start_decompress(&c) || c.output_components != 4 ||
        c.output_width > 2048 || c.output_height > 2048) return NULL;
    uint32_t *pixels = malloc((2 + c.output_width * c.output_height) * sizeof(uint32_t));
    if (!pixels) return NULL;
    pixels[0] = c.output_width;
    pixels[1] = c.output_height;
    while (c.output_scanline < c.output_height) {
        JSAMPROW row = (unsigned char *)(pixels + 2 + c.output_scanline * c.output_width);
        if (jpeg_read_scanlines(&c, &row, 1) != 1) return NULL;
    }
    if (!jpeg_finish_decompress(&c)) return NULL;
    jpeg_destroy_decompress(&c);
    return pixels;
}
