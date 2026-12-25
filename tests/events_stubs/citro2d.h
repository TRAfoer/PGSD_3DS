#pragma once
#include <stdbool.h>
#include <stdint.h>
static inline uint32_t C2D_Color32(uint8_t r,uint8_t g,uint8_t b,uint8_t a) {
    return (uint32_t)r|((uint32_t)g<<8)|((uint32_t)b<<16)|((uint32_t)a<<24);
}
static inline bool C2D_DrawRectSolid(float x,float y,float z,float width,float height,uint32_t colour) {
    (void)x;(void)y;(void)z;(void)width;(void)height;(void)colour;return true;
}
