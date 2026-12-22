/* Same i386 instructions for Box64 on x86-64 Wine, wowbox64 and FEX on ARM64 Wine. */
#define API __declspec(dllimport) __stdcall
typedef unsigned int word;
extern void API ExitProcess(word) __attribute__((noreturn));
extern int API QueryPerformanceCounter(long long *);
extern int API QueryPerformanceFrequency(long long *);
extern void *API GetStdHandle(word);
extern int API WriteFile(void *, const char *, word, word *, void *);
extern word bench(const word *, word, word);
static word values[564] __attribute__((aligned(16)));

static void emit(word mode, word ticks, word hz) {
    char line[] = "cpu 0 0000000000 0000000000\n";
    line[4] += mode;
    for (int i = 0; i < 10; ++i) {
        line[15-i] += ticks % 10;
        line[26-i] += hz % 10;
        ticks /= 10;
        hz /= 10;
    }
    word written;
    if (!WriteFile(GetStdHandle(-11), line, sizeof(line)-1, &written, 0) ||
        written != sizeof(line)-1) ExitProcess(41);
}

void start(void) {
    word seed = 137, count = 0;
    for (unsigned i = 0; i < 563; ++i) {
        seed = 1664525 * seed + 1013904223;
        if (i != 265 && i != 275 && i != 294 && i != 295 && seed >> 31) {
            values[i] = seed;
            ++count;
        }
    }
    long long hz, a, b;
    if (!QueryPerformanceFrequency(&hz) || hz <= 0 || hz != (word)hz) ExitProcess(42);
    for (unsigned r = 0; r < 7; ++r) {
        for (unsigned j = 0; j < 8; ++j) {
            unsigned m = r & 1 ? 7-j : j;
            unsigned n = (m == 4 || m == 5) ? 65536 : (m == 6 ? 16384 : 8192);
            if (!QueryPerformanceCounter(&a)) ExitProcess(43);
            word sum = bench(values, n, m);
            if (!QueryPerformanceCounter(&b) || b <= a || b-a != (word)(b-a)) ExitProcess(44);
            if (sum != n * (m < 5 ? count : 128)) ExitProcess(50 + m);
            emit(m, (word)(b-a), (word)hz);
        }
    }
    ExitProcess(0);
}
