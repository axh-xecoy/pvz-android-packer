#define API __declspec(dllimport) __stdcall
typedef unsigned int word;
extern void API ExitProcess(word) __attribute__((noreturn));
extern void *API LoadLibraryA(const char *);
extern void *API GetProcAddress(void *, const char *);
extern void *API GetStdHandle(word);
extern int API WriteFile(void *, const char *, word, word *, void *);
extern word API GetLastError(void);
typedef word(__stdcall *Create)(void *, void **, const void *, void *);
typedef word(__stdcall *Release)(void *);
static void logval(word id, word n) {
    char msg[] = "probe 0 00000000\n";
    msg[6] += id;
    for (int i = 0; i < 8; i++) {
        msg[15 - i] = "0123456789abcdef"[n & 15];
        n >>= 4;
    }
    word written;
    if (!WriteFile(GetStdHandle(-11), msg, sizeof msg - 1, &written, 0) ||
        written != sizeof msg - 1)
        ExitProcess(10);
}

extern int API QueryPerformanceCounter(long long *);
extern int API QueryPerformanceFrequency(long long *);
typedef word(__stdcall *Query)(void *, const void *, void **);
typedef word(__stdcall *Cb)(char *, char *, void *, void *);
typedef word(__stdcall *Enum)(void *, Cb, void *);
static word __stdcall callback(char *desc, char *name, void *caps, void *ctx) {
    (void)desc;
    (void)name;
    (void)caps;
    ++*(word *)ctx;
    return 1;
}
void start(void) {
    const char *libs[] = {"user32.dll", "opengl32.dll", "wined3d.dll", "ddraw.dll"};
    void *lib = 0;
    for (word i = 0; i < 4; i++) {
        lib = LoadLibraryA(libs[i]);
        logval(i, lib ? 0 : GetLastError());
        if (!lib)
            ExitProcess(11 + i);
    }
    Create create = (Create)GetProcAddress(lib, "DirectDrawCreateEx");
    if (!create)
        ExitProcess(15);
    logval(4, 0);
    static const word iid[] = {0x15e65ec0, 0x11d23b9c, 0x60002fb9, 0x5bea9797};
    void *dd = 0;
    word status = create(0, &dd, iid, 0);
    logval(5, status);
    if (status || !dd)
        ExitProcess(16);
    Release release = (Release)(*(void ***)dd)[2];

    static const word iid3[] = {0xf5049e77, 0x11d24861, 0xa00007a4, 0xa82906c9};
    Query query = (Query)(*(void ***)dd)[0];
    void *d3 = 0;
    status = query(dd, iid3, &d3);
    logval(6, status);
    if (status || !d3)
        ExitProcess(17);
    Release add = (Release)(*(void ***)d3)[1], drop = (Release)(*(void ***)d3)[2];
    Enum enumerate = (Enum)(*(void ***)d3)[3];
    word devices = 0;
    logval(7, enumerate(d3, callback, &devices));
    logval(8, devices);
    long long hz, a, b;
    if (!QueryPerformanceFrequency(&hz) || hz <= 0 || hz != (word)hz)
        ExitProcess(18);
    logval(9, (word)hz);
    for (int j = 0; j < 7; j++) {
        for (int i = 0; i < 2; i++) {
            word mode = j & 1 ? 1 - i : i;
            if (!QueryPerformanceCounter(&a))
                ExitProcess(19);
            if (mode) {
                for (int n = 0; n < 32768; n++) {
                    void *v = 0;
                    if (query(dd, iid3, &v) || !v)
                        ExitProcess(20);
                    drop(v);
                }
            } else {
                for (int n = 0; n < 32768; n++) {
                    word r = add(d3);
                    if (drop(d3) + 1 != r)
                        ExitProcess(21);
                }
            }
            if (!QueryPerformanceCounter(&b) || b <= a || b - a != (word)(b - a))
                ExitProcess(22);
            logval(mode, (word)(b - a));
        }
    }
    drop(d3);
    logval(2, release(dd));
    ExitProcess(0);
}
