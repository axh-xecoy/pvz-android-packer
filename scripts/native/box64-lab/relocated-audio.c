/* Test-only PE32, run inside a disposable Wine prefix with a known input DLL.
 * Ask Wine's loader to choose another base by reserving the preferred one.
 * No changes to the library or game. */
#include <windows.h>
static DWORD record[8];
void WINAPI audio_entry(void) {
    HANDLE out = CreateFileW(L"C:\\relocated.bin",GENERIC_WRITE,FILE_SHARE_READ,NULL,
                             CREATE_ALWAYS,FILE_ATTRIBUTE_NORMAL,NULL);
    if (out == INVALID_HANDLE_VALUE) ExitProcess(40);
    DWORD n = 0;
    for (unsigned mode=0;mode<3;mode++) {
        void *region = NULL;
        if (mode==2) {
            // Occupy free address ranges below the observed mapping in a disposable
            // probe only. Leave existing mappings and reserved areas untouched.
            MEMORY_BASIC_INFORMATION mbi;
            DWORD start=0x10000, end=0x13db0000;
            while (start<end && VirtualQuery((void*)start,&mbi,sizeof mbi)) {
                DWORD next=(DWORD)mbi.BaseAddress+mbi.RegionSize;
                if(next<=start) break;
                if(next>end) next=end;
                if(mbi.State==MEM_FREE) {
                    DWORD base=(start+65535)&~65535u;
                    if(next>base && VirtualAlloc((void*)base,next-base,MEM_RESERVE,PAGE_NOACCESS))
                        record[6]++;
                }
                start=next;
            }
        }
        if (mode==1) region = VirtualAlloc((void*)0x10000000,0x41000,MEM_RESERVE,PAGE_NOACCESS);
        record[0] = mode;
        record[1] = (DWORD)(ULONG_PTR)region;
        SetLastError(0);
        HMODULE m = LoadLibraryW(L"D:\\PvZ\\bass.dll");
        record[2] = (DWORD)(ULONG_PTR)m;
        record[3] = m ? 0 : GetLastError();
        record[4] = record[5] = 0;
        if(m) {
            DWORD (WINAPI *version)(void) = (void *)GetProcAddress(m,"BASS_GetVersion");
            record[4] = version ? version() : 0;
            record[5] = FreeLibrary(m);
        }
        WriteFile(out,record,sizeof(record),&n,NULL);
        FlushFileBuffers(out);
        if (region) VirtualFree(region,0,MEM_RELEASE);
    }
    CloseHandle(out);
    ExitProcess(0);
}
