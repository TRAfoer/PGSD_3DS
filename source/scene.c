#include "scene.h"

#include <citro3d.h>
#include <math.h>
#include "scene_shader.h"

/* +Y is up, +Z points toward the player. One world unit at the cup centres
 * projects to one horizontal pixel. The tabletop supports all three cups. */
typedef struct { float x, y, z; } Point;
typedef struct { Point p, rgb; } Vertex;
typedef struct { unsigned body, lip, inside, foot; } Glaze;

static const Glaze cream  = {0xf9e5bb, 0xfff8e5, 0xb48b69, 0xffefce};
static const Glaze mint   = {0x52debd, 0xbaffea, 0x25786e, 0x91f7d9};
static const Glaze salmon = {0xff887a, 0xffd1b7, 0xac4a52, 0xffb399};
static const Glaze grey   = {0xa4afc5, 0xdae0ea, 0x606a84, 0xc1ccdd};

/* The first part of the buffer changes per frame. Room geometry is immutable. */
enum { SIDES = 28, CAPACITY = 4352, ROOM_CAPACITY = 20480 };
static struct {
    Vertex *vertices;
    unsigned count, limit, backdrop_count, room_count;
    bool overflow;
    Point circle[SIDES + 1];
    float light[SIDES];
    DVLB_s *binary;
    shaderProgram_s shader;
    int camera_id;
    C3D_Mtx camera;
    C3D_AttrInfo attributes;
    C3D_BufInfo buffer;
} scene;

static void build_room(void);

static void camera_init(void)
{
    /* Tilt the projected image for the portrait framebuffer. The horizon is
     * above the table. Near/W keeps the scene behind HUD depth at z=0. */
    const float f = 560, s = 0.28f, c = 0.96f;
    scene.camera.r[0] = FVec4_New(0, f*c/120, -f*s/120, -44*f/120);
    scene.camera.r[1] = FVec4_New(-f/200, 0, 0, 0);
    scene.camera.r[2] = FVec4_New(0, 0, 0, -96);
    scene.camera.r[3] = FVec4_New(0, -s, -c, f);
}

static CupAnchor project(Point centre)
{
    C3D_FVec v = Mtx_MultiplyFVec4(&scene.camera, FVec4_New(centre.x, centre.y, centre.z, 1));
    return (CupAnchor){200 - 200*v.y/v.w, 120 - 120*v.x/v.w};
}

bool scene_init(void)
{
    scene.overflow = false;
    scene.binary = DVLB_ParseFile((u32 *)scene_shader, sizeof scene_shader);
    if (!scene.binary) return false;
    if (R_FAILED(shaderProgramInit(&scene.shader)) ||
        R_FAILED(shaderProgramSetVsh(&scene.shader, &scene.binary->DVLE[0]))) goto fail;
    scene.camera_id = shaderInstanceGetUniformLocation(scene.shader.vertexShader, "camera");
    scene.vertices = linearAlloc((CAPACITY + ROOM_CAPACITY) * sizeof(Vertex));
    if (!scene.vertices || scene.camera_id < 0) goto fail;
    AttrInfo_Init(&scene.attributes);
    AttrInfo_AddLoader(&scene.attributes, 0, GPU_FLOAT, 3);
    AttrInfo_AddLoader(&scene.attributes, 1, GPU_FLOAT, 3);
    BufInfo_Init(&scene.buffer);
    if (BufInfo_Add(&scene.buffer, scene.vertices, sizeof(Vertex), 2, 0x10) < 0) goto fail;
    camera_init();
    for (int i = 0; i < SIDES; ++i) {
        float a = C3D_Angle((float)i / SIDES);
        scene.circle[i] = (Point){cosf(a), 0, sinf(a)};
        /* A fixed diffuse key from the left. Each facet has one flat tone. */
        scene.light[i] = 0.83f + 0.17f*cosf(a + (float)M_PI/SIDES - 2.4f);
    }
    scene.circle[SIDES] = scene.circle[0];
    scene.count = CAPACITY;
    scene.limit = CAPACITY + ROOM_CAPACITY;
    build_room();
    if (scene.overflow) goto fail;
    scene.room_count = scene.count - CAPACITY;
    scene.limit = CAPACITY;
    return true;
fail:
    scene_close();
    return false;
}

void scene_close(void)
{
    if (scene.vertices) linearFree(scene.vertices);
    if (scene.shader.vertexShader) shaderProgramFree(&scene.shader);
    if (scene.binary) DVLB_Free(scene.binary);
    scene.vertices = NULL;
    scene.binary = NULL;
    scene.shader = (shaderProgram_s){0};
}

static Point colour(unsigned rgb, float light)
{
    float k = light / 255.0f;
    return (Point){(rgb >> 16)*k, ((rgb >> 8) & 255)*k, (rgb & 255)*k};
}

static void triangle(Point a, Point b, Point c, Point rgb)
{
    if (scene.count + 3 > scene.limit) {
        scene.overflow = true;
        return;
    }
    scene.vertices[scene.count++] = (Vertex){a, rgb};
    scene.vertices[scene.count++] = (Vertex){b, rgb};
    scene.vertices[scene.count++] = (Vertex){c, rgb};
}

static void quad(Point a, Point b, Point c, Point d, Point rgb)
{
    triangle(a, b, c, rgb);
    triangle(a, c, d, rgb);
}

static void table(void)
{
    /* Back edge projects to y=104, front bevel to y=224. */
    const Point l = {-246,-28,75}, r = {246,-28,75};
    const Point a = {-246,-30,75}, b = {246,-30,75};
    quad(l, r, (Point){246,-28,-345}, (Point){-246,-28,-345}, colour(0x354568, 1));
    quad(l, r, b, a, colour(0x53678d, 1));
    quad(a, b, (Point){246,-49,75}, (Point){-246,-49,75}, colour(0x1a2542, 1));
}

static Point rim(Point p, int index, float y, float radius)
{
    Point v = scene.circle[index];
    return (Point){p.x + radius*v.x, p.y + y, p.z + radius*v.z};
}

static void disk(Point p, float radius, unsigned rgb)
{
    Point shade = colour(rgb, 1);
    for (int i = 0; i < SIDES; ++i)
        triangle(p, rim(p,i,0,radius), rim(p,i+1,0,radius), shade);
}

/* Join two rings around a common axis, including horizontal annuli. */
static void band(Point p, float y0, float r0, float y1, float r1, unsigned rgb)
{
    for (int i = 0; i < SIDES; ++i)
        quad(rim(p,i,y0,r0), rim(p,i+1,y0,r0), rim(p,i+1,y1,r1), rim(p,i,y1,r1),
             colour(rgb, y0 == y1 ? 1 : scene.light[i]));
}

static void cup(Point p, const Glaze *glaze, bool selected)
{
    disk((Point){p.x+3, -27.5f, p.z+3}, 32, 0x202c49);
    if (selected) {
        Point plate = {p.x, -27, p.z};
        band(plate, 0,37, 2,38, 0xe6a747);
        disk((Point){p.x,-25,p.z}, 38, 0xffd572);
        disk((Point){p.x,-24.5f,p.z}, 33, 0x9b632e);
    }
    band(p, -27,23, -24,24, glaze->foot);
    band(p, -24,24,  24,31, glaze->body);
    band(p,  24,31,  27,32, glaze->lip);
    band(p,  27,32,  27,28, glaze->lip);
    band(p,  27,28,  22,27, glaze->inside);
    disk((Point){p.x,p.y+22,p.z}, 27, glaze->inside);
}

static void submit(void)
{
    C3D_BindProgram(&scene.shader);
    C3D_SetAttrInfo(&scene.attributes);
    C3D_SetBufInfo(&scene.buffer);
    C3D_FVUnifMtx4x4(GPU_VERTEX_SHADER, scene.camera_id, &scene.camera);
    C3D_CullFace(GPU_CULL_NONE);
    C3D_DepthTest(true, GPU_GEQUAL, GPU_WRITE_ALL);
    for (int i = 0; i < 6; ++i) C3D_TexEnvInit(C3D_GetTexEnv(i));
    C3D_TexEnvSrc(C3D_GetTexEnv(0), C3D_Both, GPU_PRIMARY_COLOR, 0, 0);
}

void scene_draw(const Round *r, unsigned phase_ms, unsigned time_ms, CupAnchor anchors[3])
{
    /* The close-up uses the same window, walls and furniture as the walkable
     * room, with 270 close-up units to the metre and the origin at the cups. */
    camera_init();
    scene.camera.r[0].w -= (0.96f * 270 + 0.28f * 54) * 560 / 120;
    scene.camera.r[3].w += 0.28f * 270 - 0.96f * 54;
    for (int i = 0; i < 4; ++i) scene.camera.r[i].w /= 270;
    submit();
    C3D_DrawArrays(GPU_TRIANGLES, CAPACITY, scene.backdrop_count);
    camera_init();
    scene.count = 0;
    table();
    bool open = r->phase == ROUND_REVEAL || r->phase == ROUND_RESULT || r->phase == ROUND_OVER;
    float travel = 0;
    if (r->phase == ROUND_REVEAL) {
        float t = (float)r->reveal_ms / ROUND_REVEAL_MS;
        travel = 17 * (1 - cosf(C3D_Angle(t)));
    }
    // Briefly gather the cups without tying their motion to any secret value.
    float spacing = 106;
    if (r->phase == ROUND_PICK && phase_ms < 350)
        spacing -= 10 * (1 - cosf(C3D_Angle(phase_ms / 350.0f)));
    for (int i = 0; i < 3; ++i) {
        bool selected = r->phase == ROUND_PICK && i == r->focus;
        Point centre = {(i - 1) * spacing, 0, 0};
        const Glaze *glaze = &cream;
        if (selected) {
            float rise = fminf(1, phase_ms / 140.0f);
            centre.y = 3 + rise * (3 + sinf(C3D_Angle((time_ms % 1600) / 1600.0f)));
        } else if (open) {
            glaze = i == r->pick ? &mint : i == r->cpu_pick ? &salmon : &grey;
            centre.z = i == r->pick ? travel : i == r->cpu_pick ? -travel : 0;
        }
        anchors[i] = project(centre);
        cup(centre, glaze, selected);
    }
    C3D_FVUnifMtx4x4(GPU_VERTEX_SHADER, scene.camera_id, &scene.camera);
    C3D_DrawArrays(GPU_TRIANGLES, 0, scene.count);
}

/* Architectural pieces use a shared palette and flat vertex colours. */
enum {
    PLUM = 0x332338, WOOD = 0x754150, DARK = 0x261e32, PANEL = 0x492c42,
    RED = 0xad4e59, GOLD = 0xe9a75a, LIGHT = 0xffdc8a, WHITE = 0xfff3c1,
    GREEN = 0x23666c, JADE = 0x49b2a0, INDIGO = 0x253657
};

static void wall(float x, float y, float z, float width, float height, unsigned rgb)
{
    float a = x - width/2, b = x + width/2;
    quad((Point){a,y,z},(Point){b,y,z},(Point){b,y+height,z},(Point){a,y+height,z},
         colour(rgb,1));
}

static void slab(float x, float y, float z, float width, float depth, unsigned rgb)
{
    float a = x - width/2, b = x + width/2, l = z - depth/2, r = z + depth/2;
    quad((Point){a,y,l}, (Point){b,y,l}, (Point){b,y,r}, (Point){a,y,r}, colour(rgb,1));
}

/* x and z are the centre of the footprint. y is the base. */
static void block(float x, float y, float z, float w, float h, float d, unsigned rgb)
{
    float a = x - w/2, b = x + w/2, l = z - d/2, r = z + d/2, t = y + h;
    Point p = {a,y,l}, q = {b,y,l}, u = {a,y,r}, v = {b,y,r};
    Point P = {a,t,l}, Q = {b,t,l}, U = {a,t,r}, V = {b,t,r};
    quad(P,Q,V,U, colour(rgb,1));
    quad(p,q,v,u, colour(rgb,0.51f));
    quad(p,q,Q,P, colour(rgb,0.70f));
    quad(u,v,V,U, colour(rgb,0.87f));
    quad(p,u,U,P, colour(rgb,0.65f));
    quad(q,v,V,Q, colour(rgb,0.76f));
}

/* Low-poly frustum with an optional lid. */
static void vessel(float x, float y, float z, float foot, float top, float height,
                   unsigned rgb, unsigned lid)
{
    Point p = {x,y,z}, centre = {x, y+height, z};
    for (int i = 0; i < SIDES; i += 4) {
        Point a = rim(p,i,height,top), b = rim(p,i+4,height,top);
        quad(rim(p,i,0,foot),rim(p,i+4,0,foot),b,a,colour(rgb,scene.light[i+1]));
        if (lid) triangle(centre,a,b,colour(lid,1));
    }
}

static void lamp(float x, float z, float y)
{
    block(x,y+0.30f,z,0.028f,3.60f-y,0.028f,DARK);
    vessel(x,y+0.30f,z,0.080f,0.075f,0.11f,GOLD,GOLD);
    vessel(x,y,z,0.32f,0.115f,0.32f,GREEN,GOLD);
    vessel(x,y-0.04f,z,0.33f,0.33f,0.05f,GOLD,0);
    disk((Point){x,y-0.044f,z},0.30f,LIGHT);
    vessel(x,y-0.14f,z,0.06f,0.12f,0.10f,WHITE,0);
    disk((Point){x,y-0.14f,z},0.062f,WHITE);
}

static void plant(float x, float z)
{
    vessel(x,0,z,0.23f,0.30f,0.47f,RED,DARK);
    vessel(x,0.42f,z,0.32f,0.32f,0.04f,GOLD,0);
    Point root = {x,0.44f,z};
    for (int i=0; i<SIDES; i+=2) {
        float h = 0.50f + 0.10f * ((i*5)%7);
        Point tip = rim(root,i,h,0.57f-0.34f*h);
        Point l = rim(root,(i+25)%28,h*0.64f,0.22f);
        Point r = rim(root,(i+3)%28,h*0.67f,0.22f);
        quad(root,l,tip,r,colour(i%4 ? JADE : GREEN,scene.light[i]));
    }
}

static void shelves(float x)
{
    const unsigned glass[] = {0x7ed3bb,0xb65d61,0xe5a864,0x4c929a,0xb6628e};
    block(x,0,-5.16f,2.82f,3.3f,0.42f,DARK);
    for (int i=-1; i<=1; i+=2)
        block(x+1.39f*i,0,-5.02f,0.15f,3.48f,0.39f,WOOD);
    block(x,3.28f,-5.02f,2.95f,0.16f,0.44f,GOLD);
    for (int row=0; row<3; ++row) {
        float y = 1.05f + 0.72f*row;
        block(x,y-0.10f,-4.98f,2.70f,0.10f,0.42f,WOOD);
        wall(x,y-0.08f,-4.762f,2.70f,0.03f,GOLD);
        for (int i=0; i<9; ++i) {
            float bx = x + (i-4)*0.285f;
            float h = 0.20f + ((5*i+row*2)%7)*0.036f;
            unsigned c = glass[(i+2*row)%5];
            block(bx,y,-4.85f,0.16f,h,0.14f,c);
            block(bx,y+h,-4.85f,0.07f,0.12f,0.07f,c);
            wall(bx,y+0.06f,-4.775f,0.14f,0.075f,LIGHT);
        }
    }
    for (int i=-1;i<=1;i+=2) {
        block(x+i*0.66f,0.04f,-4.88f,1.27f,0.84f,0.14f,WOOD);
        wall(x+i*0.66f,0.12f,-4.80f,1.12f,0.66f,PANEL);
        wall(x+i*0.21f,0.62f,-4.79f,0.11f,0.06f,GOLD);
    }
}

/* A recessed night window with a fanlight, a distant skyline and a moon. */
static void window(void)
{
    wall(0,0.83f,-5.36f,3.76f,2.71f,INDIGO);
    wall(0,0.85f,-5.34f,3.76f,0.94f,0x475c88);
    wall(0,0.85f,-5.31f,3.76f,0.58f,0x9f6481);
    for (int i=0; i<23; ++i) {
        float x = ((i*11)%23 - 11) * 0.144f;
        wall(x,1.63f+((i*7)%13)*0.13f,-5.30f,0.028f,0.036f,WHITE);
    }
    for (int i=0; i<SIDES; ++i) {
        Point a = scene.circle[i], b = scene.circle[i+1];
        triangle((Point){0.58f,2.38f,-5.28f},
                 (Point){0.58f+0.32f*a.x,2.38f+0.32f*a.z,-5.28f},
                 (Point){0.58f+0.32f*b.x,2.38f+0.32f*b.z,-5.28f},colour(LIGHT,1));
    }
    for (int i=0; i<16; ++i) {
        float x = (i-7.5f)*0.23f;
        float h = 0.20f + ((i*5)%9)*0.085f;
        wall(x,0.87f,-5.24f,0.236f,h,0x192439);
        for (int j=0; j<3; ++j)
            if (0.17f+j*0.18f<h) wall(x,0.96f+j*0.18f,-5.22f,0.09f,0.06f,GOLD);
    }
    for (int i=-2; i<=2; ++i)
        block(i*0.94f,0.80f,-5.17f,0.09f,2.84f,0.07f,WOOD);
    block(0,0.78f,-5.22f,3.91f,0.14f,0.39f,GOLD);
    block(0,1.83f,-5.16f,3.80f,0.07f,0.10f,WOOD);
    block(0,3.48f,-5.19f,3.91f,0.16f,0.17f,WOOD);
    for (int j=0; j<14; ++j) {
        Point a=scene.circle[j], b=scene.circle[j+1];
        Point l={a.x*1.84f,1.89f+a.z*1.56f,-5.08f};
        Point r={b.x*1.84f,1.89f+b.z*1.56f,-5.08f};
        quad(l,r,(Point){r.x,3.52f,r.z},(Point){l.x,3.52f,l.z},colour(PANEL,1));
        quad(l,r,(Point){r.x,r.y-0.055f,r.z},(Point){l.x,l.y-0.055f,l.z},colour(GOLD,1));
    }
}

static void architecture(void)
{
    slab(0,3.9f,-0.4f,11.2f,10.0f,DARK);
    wall(0,0,-5.4f,11.2f,3.90f,PANEL);
    wall(0,0,4.6f,11.2f,3.90f,PANEL);
    for (int i=0; i<14; ++i)
        for (int j=0; j<13; ++j)
            slab((i-6.5f)*0.80f,0,(j-6)*0.8f-0.4f,0.80f,0.80f,
                 (i+j)%2 ? 0x3b2a40 : 0x453349);
    for (int i=-2; i<=2; ++i)
        block(0,3.68f,i*2.0f-0.4f,11.20f,0.22f,0.18f,WOOD);
    window();
    /* Rear double doors with inset brass trim. */
    wall(0,0,4.54f,2.4f,3.05f,DARK);
    wall(0,2.87f,4.50f,2.35f,0.09f,GOLD);
    for (int i=-1;i<=1;i+=2) {
        float x = i*5.60f;
        quad((Point){x,0,-5.4f},(Point){x,0,4.6f},(Point){x,3.9f,4.6f},
             (Point){x,3.9f,-5.4f},colour(PLUM,1));
        block(i*5.54f,1.07f,-0.4f,0.12f,0.10f,10.0f,GOLD);
        block(i*5.50f,3.42f,-0.4f,0.20f,0.19f,10.0f,WOOD);
        for (int j=-2;j<=2;++j) {
            block(i*5.51f,0,j*2.0f-0.4f,0.18f,3.75f,0.12f,WOOD);
            block(i*5.49f,1.42f,j*2.0f+0.53f,0.04f,1.65f,1.37f,GOLD);
            block(i*5.44f,1.49f,j*2.0f+0.53f,0.04f,1.51f,1.23f,GREEN);
            block(i*5.39f,1.59f,j*2.0f+0.53f,0.05f,1.31f,1.00f,INDIGO);
        }
        wall(i*0.54f,0,4.50f,1.04f,2.80f,WOOD);
        wall(i*0.54f,0.34f,4.47f,0.80f,2.26f,GOLD);
        wall(i*0.54f,0.41f,4.44f,0.68f,2.13f,GREEN);
        block(i*0.15f,1.02f,4.37f,0.08f,0.34f,0.10f,GOLD);
        wall(i*3.51f,1.19f,4.52f,2.70f,1.71f,WOOD);
        wall(i*3.51f,1.29f,4.47f,2.50f,1.50f,INDIGO);
        for (int j=0; j<5; ++j)
            wall(i*(2.60f+0.44f*j),1.51f,4.44f,0.34f,0.34f+(j*5%3)*0.27f,
                 j%2 ? GOLD : JADE);
        plant(i*1.68f,3.95f);
        plant(i*4.90f,-1.25f);
        /* Booth seating along the side walls. */
        block(i*5.15f,0,2.39f,0.83f,0.40f,4.00f,DARK);
        block(i*5.39f,0.39f,2.39f,0.29f,0.70f,4.00f,RED);
        for (int j=0; j<4; ++j)
            block(i*5.09f,0.40f,0.89f+j,0.72f,0.15f,0.975f,RED);
        /* A projecting divider separates each matching side alcove. */
        block(i*2.16f,0,-4.38f,0.18f,3.86f,2.04f,WOOD);
        block(i*2.16f,0,-3.45f,0.26f,3.9f,0.30f,GREEN);
        block(i*2.16f,0,-3.45f,0.32f,0.19f,0.32f,GOLD);
        block(i*2.16f,3.18f,-3.45f,0.32f,0.17f,0.32f,GOLD);
        block(i*2.16f,3.35f,-3.45f,0.40f,0.19f,0.40f,WOOD);
        shelves(i*3.81f);
        lamp(i*3.65f,-2.20f,2.73f);
        lamp(i*2.98f,2.92f,2.60f);
        lamp(i*1.44f,-0.71f,2.52f);
    }
}

static void stations(void)
{
    /* Open book and stacked volumes on the workshop counter. */
    block(-3.65f,0,-2.20f,2.17f,0.85f,0.89f,GREEN);
    block(-3.65f,0.06f,-2.20f,2.21f,0.08f,0.93f,GOLD);
    block(-3.65f,0.85f,-2.20f,2.28f,0.06f,0.96f,GOLD);
    block(-3.65f,0.91f,-2.20f,2.36f,0.09f,1.00f,WOOD);
    for (int i=-1; i<=1; ++i) {
        wall(-3.65f+i*0.65f,0.23f,-1.746f,0.55f,0.52f,DARK);
        wall(-3.65f+i*0.65f,0.29f,-1.728f,0.44f,0.40f,JADE);
    }
    for (int i=-1; i<=1; i+=2) {
        block(-3.65f+i*0.20f,1.00f,-2.18f,0.40f,0.055f,0.55f,INDIGO);
        block(-3.65f+i*0.19f,1.06f,-2.18f,0.36f,0.04f,0.51f,WHITE);
        for (int j=0; j<4; ++j)
            block(-3.65f+i*0.84f,1.00f+0.08f*j,-2.18f+0.03f*(j%2),
                  0.34f,0.08f,0.46f,j%2 ? RED : GREEN);
    }
    /* A stepped brass pedestal for the parcel. */
    Point base = {3.65f,0,-2.2f};
    band(base,0,0.71f,0.14f,0.61f,GOLD);
    band(base,0.14f,0.61f,0.78f,0.45f,RED);
    band(base,0.78f,0.45f,0.89f,0.73f,GOLD);
    band(base,0.89f,0.73f,0.94f,0.73f,DARK);
    disk((Point){base.x,0.94f,base.z},0.73f,INDIGO);
}

static void build_room(void)
{
    architecture();
    stations();
    /* Carpet medallion under the game table. */
    Point p = {0,0,-0.2f};
    disk((Point){0,0.012f,p.z},2.42f,RED);
    disk((Point){0,0.022f,p.z},2.32f,GOLD);
    disk((Point){0,0.032f,p.z},2.28f,0x7a364d);
    scene.backdrop_count = scene.count - CAPACITY;
    band(p,0.04f,0.81f,0.19f,0.47f,GOLD);
    band(p,0.19f,0.47f,0.69f,0.38f,GREEN);
    band(p,0.69f,0.38f,0.76f,1.24f,WOOD);
    band(p,0.76f,1.24f,0.86f,1.30f,WOOD);
    band(p,0.86f,1.30f,0.90f,1.30f,GOLD);
    disk((Point){0,0.90f,p.z},1.30f,0x354568);
    band(p,0.91f,1.19f,0.91f,1.21f,GOLD);
    for (int i=-1; i<=1; ++i) {
        Point c = {i*0.54f,0.90f,-0.08f};
        disk((Point){c.x,0.912f,c.z},0.215f,0x1d2842);
        disk((Point){c.x,0.921f,c.z},0.188f,LIGHT);
        band(c,0.025f,0.10f,0.29f,0.154f,cream.body);
        band(c,0.29f,0.154f,0.29f,0.128f,cream.lip);
        band(c,0.29f,0.128f,0.25f,0.123f,cream.inside);
        disk((Point){c.x,1.15f,c.z},0.123f,0x7c4950);
    }
}

/* A rotating faceted crystal, matching the point economy on the lower LCD. */
static void crystal(float x, float y, float z, float phase)
{
    const unsigned facet[] = {LIGHT, GOLD, 0xff9d52, 0xeda534, WHITE, LIGHT};
    Point a = {x,y+0.33f,z}, b = {x,y-0.29f,z};
    for (int i=0; i<6; ++i) {
        float l = phase+C3D_Angle(i/6.0f), r = phase+C3D_Angle((i+1)/6.0f);
        Point p = {x+0.22f*cosf(l),y,z+0.22f*sinf(l)};
        Point q = {x+0.22f*cosf(r),y,z+0.22f*sinf(r)};
        triangle(p,q,a,colour(facet[i],1));
        triangle(p,q,b,colour(facet[i],0.75f));
    }
}

static void parcel(float bob)
{
    float x=3.65f, y=1.09f+bob, z=-2.20f;
    block(x,y,z,0.60f,0.48f,0.60f,RED);
    block(x,y+0.45f,z,0.66f,0.115f,0.66f,0xff8777);
    block(x,y-0.012f,z,0.105f,0.60f,0.68f,LIGHT);
    block(x,y-0.012f,z,0.68f,0.60f,0.105f,LIGHT);
    for (int i=-1; i<=1; i+=2)
        block(x+i*0.096f,y+0.578f,z,0.15f,0.11f,0.12f,GOLD);
}

void scene_lounge(const Walker *w, Spot target, bool gift_taken, unsigned time_ms)
{
    /* Rotate into the portrait framebuffer while applying an 84 degree FOV.
     * Clip-space -near / distance uses reversed depth as in the table view. */
    float cy = cosf(w->yaw), sy = sinf(w->yaw);
    float cp = cosf(w->pitch), sp = sinf(w->pitch);
    float ahead = w->z*cy - w->x*sy, side = w->x*cy + w->z*sy;
    const float f = 221, eye = 1.60f;
    scene.camera.r[0] = FVec4_New(-sp*sy*f/120,cp*f/120,sp*cy*f/120,
                                   (-cp*eye-sp*ahead)*f/120);
    scene.camera.r[1] = FVec4_New(-cy*f/200,0,-sy*f/200,side*f/200);
    scene.camera.r[2] = FVec4_New(0,0,0,-0.10f);
    scene.camera.r[3] = FVec4_New(cp*sy,sp,-cp*cy,cp*ahead-sp*eye);
    float phase = C3D_Angle((time_ms % 2900)/2900.0f);
    float bob = 0.054f*sinf(phase);
    scene.count = 0;
    crystal(-3.65f,1.59f+bob,-2.20f,phase);
    if (!gift_taken) parcel(bob);
    if (target == SPOT_TABLE)
        band((Point){0,0,-0.2f},0.91f,1.14f,0.91f,1.18f,LIGHT);
    else if (target == SPOT_UPGRADE)
        wall(-3.65f,0.86f,-1.71f,2.27f,0.04f,LIGHT);
    else if (target == SPOT_GIFT)
        band((Point){3.65f,0,-2.20f},0.95f,0.61f,0.95f,0.70f,LIGHT);
    submit();
    C3D_DrawArrays(GPU_TRIANGLES,CAPACITY,scene.room_count);
    C3D_DrawArrays(GPU_TRIANGLES,0,scene.count);
}
