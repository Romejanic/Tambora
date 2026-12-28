// Wine/Windows smoke test: loads tambora.dll, checks exports, tries tbCreate (an error code is fine without a GPU driver).
#include <stdio.h>
#include <windows.h>
#include "../include/tambora.h"
int main(int argc, char** argv) {
    HMODULE m = LoadLibraryA(argc > 1 ? argv[1] : "tambora.dll"); if (!m) { printf("LOAD FAILED %lu\n", GetLastError()); return 1; }
    tbResult (*create)(const tbCreateInfo*, tbContext**) = (void*)GetProcAddress(m, "tbCreate"); const char* (*err)(void) = (void*)GetProcAddress(m, "tbLastError");
    if (!create || !err) { printf("EXPORTS MISSING\n"); return 1; }
    tbCreateInfo ci = {sizeof ci, 0, 0, -1, 0}; tbContext* c = 0; tbResult r = create(&ci, &c); printf("OK load; tbCreate -> %d: %s\n", (int)r, r ? err() : "created"); return 0;
}
