/* Compare Win32 events with a private single-producer/single-consumer mailbox.
 * This is not a general implementation of event handles. No hooks or guest edits. */
#define API __declspec(dllimport) __stdcall
typedef unsigned int word;
typedef word (__stdcall *worker_fn)(void *);
extern void API ExitProcess(word) __attribute__((noreturn));
extern void *API CreateEventA(void *, int, int, const char *);
extern void *API CreateThread(void *, word, worker_fn, void *, word, word *);
extern int API GetExitCodeThread(void *, word *);
extern word API WaitForSingleObject(void *, word);
extern int API SetEvent(void *);
extern int API ResetEvent(void *);
extern int API CloseHandle(void *);
extern int API QueryPerformanceCounter(long long *);
extern int API QueryPerformanceFrequency(long long *);
extern void *API GetStdHandle(word);
extern int API WriteFile(void *, const char *, word, word *, void *);
extern void *API GetModuleHandleA(const char *);
extern void *API GetProcAddress(void *, const char *);
extern word API GetLastError(void);
static int (__stdcall *wait_addr)(volatile void *, void *, word, word);
static void (__stdcall *wake_one)(void *);
static void (__stdcall *wake_all)(void *);

static void require(int ok, word error) {
    if (!ok) ExitProcess(error);
}

typedef struct {
    void *event;
    word state;
    int manual;
} Gate;

static void init(Gate *g, int local, int manual) {
    g->manual = manual;
    g->state = 0;
    g->event = local ? 0 : CreateEventA(0, manual, 0, 0);
    require(local || g->event, 11);
}

static void signal_gate(Gate *g) {
    if (g->event) require(SetEvent(g->event), 12);
    else if (!__atomic_exchange_n(&g->state, 1, __ATOMIC_RELEASE))
        (g->manual ? wake_all : wake_one)(&g->state);
}

static word take(Gate *g, word timeout) {
    if (g->event) return WaitForSingleObject(g->event, timeout);
    word zero = 0;
    for (;;) {
        if (__atomic_load_n(&g->state, __ATOMIC_ACQUIRE) &&
            (g->manual || __atomic_exchange_n(&g->state, 0, __ATOMIC_ACQUIRE))) return 0;
        if (!timeout) return 258;
        // Only the watchdog waits block. Re-check on spurious wakeups.
        if (!wait_addr(&g->state, &zero, sizeof zero, timeout)) {
            require(GetLastError() == 1460, 13);
            return 258;
        }
    }
}

static void destroy(Gate *g) {
    if (g->event) require(CloseHandle(g->event), 14);
}

static void join(void *thread) {
    word code;
    require(thread && WaitForSingleObject(thread, 3000) == 0 &&
            GetExitCodeThread(thread, &code) && code == 0 && CloseHandle(thread), 15);
}

static word __stdcall waiter(void *arg) {
    return take(arg, 3000);
}

static void check(int local) {
    Gate g;
    init(&g, local, 0);
    require(take(&g, 0) == 258 && take(&g, 2) == 258, 16);
    signal_gate(&g);
    signal_gate(&g);
    require(take(&g, 0) == 0 && take(&g, 0) == 258, 17);
    destroy(&g);
    init(&g, local, 1);
    void *a = CreateThread(0, 0, waiter, &g, 0, 0);
    void *b = CreateThread(0, 0, waiter, &g, 0, 0);
    signal_gate(&g);
    join(a);
    join(b);
    require(take(&g, 0) == 0, 18);
    if (g.event) require(ResetEvent(g.event), 19);
    else __atomic_store_n(&g.state, 0, __ATOMIC_RELEASE);
    require(take(&g, 0) == 258, 20);
    destroy(&g);
}

enum { POLLS = 256, LOCAL_POLLS = 262144, TRIPS = 128, WARM = 8 };
typedef struct {
    Gate request, reply;
    volatile word sent, received;
} Mailbox;

static word __stdcall peer(void *arg) {
    Mailbox *m = arg;
    for (word i = 1; i <= TRIPS + WARM; ++i) {
        require(take(&m->request, 3000) == 0 && m->sent == i, 21);
        m->received = i;
        signal_gate(&m->reply);
    }
    return 0;
}

static long long now(void) {
    long long value;
    require(QueryPerformanceCounter(&value), 22);
    return value;
}

static long long measure(word mode) {
    int local = mode & 1;
    long long begin = 0, end;
    if (mode < 2) {
        Gate g;
        init(&g, local, 0);
        require(take(&g, 0) == 258, 23);
        begin = now();
        int count = local ? LOCAL_POLLS : POLLS;
        for (int i = 0; i < count; i++) require(take(&g, 0) == 258, 24);
        end = now();
        destroy(&g);
    } else {
        Mailbox m;
        init(&m.request, local, 0);
        init(&m.reply, local, 0);
        void *thread = CreateThread(0, 0, peer, &m, 0, 0);
        require(thread != 0, 25);
        for (word i = 1; i <= TRIPS + WARM; ++i) {
            if (i == WARM+1) begin = now();
            m.sent = i;
            signal_gate(&m.request);
            require(take(&m.reply, 3000) == 0 && m.received == i, 26);
        }
        end = now();
        join(thread);
        destroy(&m.request);
        destroy(&m.reply);
    }
    return end - begin;
}

void start(void) {
    long long hz;
    void *base = GetModuleHandleA("kernelbase.dll");
    wait_addr = GetProcAddress(base, "WaitOnAddress");
    wake_one = GetProcAddress(base, "WakeByAddressSingle");
    wake_all = GetProcAddress(base, "WakeByAddressAll");
    require(base && wait_addr && wake_one && wake_all, 27);
    require(QueryPerformanceFrequency(&hz) && hz > 0 && hz == (word)hz, 28);
    check(0);
    check(1);
    for (word r = 0; r < 5; ++r) {
        for (word j = 0; j < 4; ++j) {
            word mode = r & 1 ? 3-j : j;
            long long elapsed = measure(mode);
            require(elapsed > 0 && elapsed == (word)elapsed, 29);
            char line[] = "sync 0 0000000000 0000000000\n";
            line[5] += mode;
            word ticks = elapsed, freq = hz, written;
            for (int i = 0; i < 10; ++i) {
                line[16-i] += ticks % 10;
                line[27-i] += freq % 10;
                ticks /= 10;
                freq /= 10;
            }
            require(WriteFile(GetStdHandle(-11), line, sizeof(line)-1, &written, 0) &&
                    written == sizeof(line)-1, 30);
        }
    }
    ExitProcess(0);
}
