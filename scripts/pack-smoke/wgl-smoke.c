/* PE32 WGL smoke: exact in-game pixel readback plus an observable color triangle. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <GL/gl.h>

static HANDLE result;
static void say(const char *str) {
    if (result == INVALID_HANDLE_VALUE || !str) return;
    DWORD n = 0, written;
    while (str[n]) ++n;
    WriteFile(result, str, n, &written, NULL);
    FlushFileBuffers(result);
}

void WINAPI smoke_entry(void) {
    result = CreateFileW(L"wgl-report.txt", GENERIC_WRITE, FILE_SHARE_READ, 0, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, 0);
    say("WGL_STARTED\n");
    HWND window = CreateWindowExA(0, "STATIC", "WGL triangle acceptance probe", WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                                 20, 32, 640, 480, 0, 0, GetModuleHandleA(0), 0);
    if (!window) { say("CreateWindow failed\n"); ExitProcess(1); }
    HDC dc = GetDC(window);
    PIXELFORMATDESCRIPTOR pfd = {0};
    pfd.nSize = sizeof(pfd);
    pfd.nVersion = 1;
    pfd.dwFlags = PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER;
    pfd.iPixelType = PFD_TYPE_RGBA;
    pfd.cColorBits = 24;
    pfd.iLayerType = PFD_MAIN_PLANE;
    int fmt = ChoosePixelFormat(dc, &pfd);
    if (!fmt || !SetPixelFormat(dc, fmt, &pfd)) { say("SetPixelFormat failed\n"); ExitProcess(1); }
    HGLRC ctx = wglCreateContext(dc);
    if (!ctx || !wglMakeCurrent(dc, ctx)) { say("wglMakeCurrent failed\n"); ExitProcess(1); }
    say("GL_VENDOR="); say((const char*)glGetString(GL_VENDOR)); say("\nGL_RENDERER=");
    say((const char*)glGetString(GL_RENDERER)); say("\n");
    RECT rc;
    GetClientRect(window, &rc);
    int w = rc.right, h = rc.bottom;
    glViewport(0, 0, w, h);
    glDisable(GL_DITHER);
    for (unsigned frame = 0; frame < 2200; ++frame) {
        MSG msg;
        while (PeekMessageA(&msg, 0, 0, 0, PM_REMOVE)) DispatchMessageA(&msg);
        glClearColor(0.0f, 0.0f, 1.0f, 1.0f);
        glClear(GL_COLOR_BUFFER_BIT);
        glBegin(GL_TRIANGLES);
        glColor3ub(255, 64, 0);
        glVertex2f(-0.8f, -0.7f);
        glVertex2f(0.8f, -0.7f);
        glVertex2f(0.0f, 0.8f);
        glEnd();
        if (frame == 4) {
            GLubyte center[4] = {0}, corner[4] = {0};
            glReadPixels(w / 2, h / 2, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, center);
            glReadPixels(1, 1, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, corner);
            if (glGetError() != GL_NO_ERROR || center[0] < 240 || center[1] < 50 || center[1] > 80 || center[2] > 15
                || corner[0] > 15 || corner[1] > 15 || corner[2] < 240) {
                say("WGL_PIXEL_CHECK_FAILED\n"); ExitProcess(1);
            }
        }
        if (!SwapBuffers(dc)) { say("SwapBuffers failed\n"); ExitProcess(1); }
        if (frame == 4) say("WGL_PIXEL_AND_SWAP_OK\n");
        Sleep(16);
    }
    ExitProcess(0);
}
