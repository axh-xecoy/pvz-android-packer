/* PE32 probe, no CRT: use Wine's DDraw/D3D7 HAL, not D3D9 or Vulkan. */
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <ddraw.h>
#include <d3d.h>

static void print(const char *s) {
    DWORD n = 0, written;
    while (s[n]) ++n;
    WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), s, n, &written, NULL);
}

static void status(const char *step, HRESULT hr) {
    static const char hex[] = "0123456789abcdef";
    char text[] = " 0x00000000\r\n";
    for (unsigned i = 0; i < 8; ++i) text[3+i] = hex[((DWORD)hr >> (28-4*i)) & 15];
    print(step); print(text);
}

#ifdef PACKAGER_PROBE
static HANDLE report;
static void report_line(const char *line) {
    DWORD n = 0, written;
    if (report == INVALID_HANDLE_VALUE) return;
    while (line[n]) ++n;
    WriteFile(report, line, n, &written, NULL);
    FlushFileBuffers(report);
}
#endif

#define TRY(expr) do { hr = (expr); if (FAILED(hr)) { status(#expr, hr); goto done; } } while (0)

void WINAPI smoke_entry(void) {
    IDirectDraw7 *dd = NULL;
    IDirect3D7 *d3d = NULL;
    IDirect3DDevice7 *dev = NULL;
    IDirectDrawSurface7 *target = NULL, *primary = NULL;
    IDirectDrawClipper *clip = NULL;
    DDSURFACEDESC2 desc = {0};
    RECT dest = {0, 0, 320, 240};
    POINT origin = {0, 0};
    HRESULT hr = E_FAIL;
    const D3DTLVERTEX tri[] = {
        {.sx=32,.sy=30,.sz=.5f,.rhw=1,.color=0xffff0000},
        {.sx=290,.sy=42,.sz=.5f,.rhw=1,.color=0xff00ff00},
        {.sx=160,.sy=205,.sz=.5f,.rhw=1,.color=0xff0000ff}
    };
#ifdef PACKAGER_PROBE
    report = CreateFileW(L"ddraw7-report.txt", GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    report_line("DDRAW7_STARTED\n");
#endif
    HWND win = CreateWindowExA(0, "STATIC", "PE32 DDraw7 HAL smoke", WS_OVERLAPPEDWINDOW,
                               8, 8, 336, 279, NULL, NULL, GetModuleHandleA(NULL), NULL);
    if (!win) { status("CreateWindowExA", HRESULT_FROM_WIN32(GetLastError())); goto done; }
    ShowWindow(win, SW_SHOW);
    ClientToScreen(win, &origin);
    OffsetRect(&dest, origin.x, origin.y);
    TRY(DirectDrawCreateEx(NULL, (void **)&dd, &IID_IDirectDraw7, NULL));
    TRY(IDirectDraw7_SetCooperativeLevel(dd, win, DDSCL_NORMAL));
    TRY(IDirectDraw7_QueryInterface(dd, &IID_IDirect3D7, (void **)&d3d));
    desc.dwSize = sizeof(desc);
    desc.dwFlags = DDSD_CAPS;
    desc.ddsCaps.dwCaps = DDSCAPS_PRIMARYSURFACE;
    TRY(IDirectDraw7_CreateSurface(dd, &desc, &primary, NULL));
    TRY(IDirectDraw7_CreateClipper(dd, 0, &clip, NULL));
    TRY(IDirectDrawClipper_SetHWnd(clip, 0, win));
    TRY(IDirectDrawSurface7_SetClipper(primary, clip));
    desc.dwFlags = DDSD_CAPS | DDSD_WIDTH | DDSD_HEIGHT;
    desc.dwWidth = 320;
    desc.dwHeight = 240;
    desc.ddsCaps.dwCaps = DDSCAPS_OFFSCREENPLAIN | DDSCAPS_3DDEVICE | DDSCAPS_VIDEOMEMORY;
    TRY(IDirectDraw7_CreateSurface(dd, &desc, &target, NULL));
    TRY(IDirect3D7_CreateDevice(d3d, &IID_IDirect3DHALDevice, target, &dev));
    TRY(IDirect3DDevice7_SetRenderState(dev, D3DRENDERSTATE_LIGHTING, FALSE));
    TRY(IDirect3DDevice7_SetRenderState(dev, D3DRENDERSTATE_CULLMODE, D3DCULL_NONE));
    for (unsigned f = 0; f < 120; ++f) {
        MSG msg;
        while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) DispatchMessageA(&msg);
        TRY(IDirect3DDevice7_Clear(dev, 0, NULL, D3DCLEAR_TARGET, 0xff181820, 1, 0));
        TRY(IDirect3DDevice7_BeginScene(dev));
        TRY(IDirect3DDevice7_DrawPrimitive(dev, D3DPT_TRIANGLELIST, D3DFVF_TLVERTEX, (void *)tri, 3, 0));
        TRY(IDirect3DDevice7_EndScene(dev));
        TRY(IDirectDrawSurface7_Blt(primary, &dest, target, NULL, DDBLT_WAIT, NULL));
        Sleep(15);
    }
#ifdef PACKAGER_PROBE
    report_line("DDRAW7_HAL_OK\n");
    Sleep(20000); /* Hold the rendered frame for capture. */
#endif
    print("DDRAW7_HAL_OK (verify loaded modules and native draw counters separately)\r\n");
    hr = S_OK;
 done:
#ifdef PACKAGER_PROBE
    if (FAILED(hr)) report_line("DDRAW7_HAL_FAILED\n");
    if (report != INVALID_HANDLE_VALUE) CloseHandle(report);
#endif
    if (dev) IDirect3DDevice7_Release(dev);
    if (target) IDirectDrawSurface7_Release(target);
    if (primary) IDirectDrawSurface7_Release(primary);
    if (clip) IDirectDrawClipper_Release(clip);
    if (d3d) IDirect3D7_Release(d3d);
    if (dd) IDirectDraw7_Release(dd);
    if (win) DestroyWindow(win);
    ExitProcess(FAILED(hr) ? 1 : 0);
}
