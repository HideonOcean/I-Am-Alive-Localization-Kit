// IAA_Hide0n0cean_CHS -- Chinese localization plugin for IAmAlive_game.exe
//
// ROOT CAUSE (§99/§100)
//   The pickup HUD receives the localized text as wchar_t*, then narrows it
//   with 0x1093BD90 before dispatching the Scaleform event "UpdatePickups".
//   0x1093BD90 converts each character through 0x1093B32E:
//
//       1093B32E  mov  eax, 0x100
//       1093B333  cmp  word ptr [esp+4], ax
//       1093B338  jae  0x1093B340      ; codepoint >= 0x100 ...
//       1093B33A  movzx eax, word ptr [esp+4]
//       1093B33F  ret                  ; ... else the codepoint itself
//       1093B340  push 0x7f
//       1093B342  pop  eax
//       1093B343  ret                  ; -> 0x7F (DEL, invisible)
//
//   So every CJK character reaches the SWF as 0x7F. "A已B获C" renders "ABC",
//   which is exactly what was observed, and it also explains why swapping
//   fonts or umd data never changed anything: the text dies before rendering.
//
//   3DM's exe keeps that same function (0x10C5DBEE) but the HUD call site
//   (0x10CA2905) points at 0x10C6C907 instead -- a WideCharToMultiByte(CP_UTF8)
//   variant, paired with 0x10C6C898 MultiByteToWideChar(CP_UTF8) on the SWF
//   side. CJK therefore survives the round trip as UTF-8 bytes.
//
// FIX: mirror that pairing.
//   0x1093BD90  wchar* -> char*   : CP_UTF8 when any codepoint >= 0x100
//   0x1093BD21  char*  -> wchar*  : CP_UTF8 when the input is valid UTF-8
//
// SAFETY
//   - The result buffer comes from the GAME'S OWN scratch allocator
//     (0x1093BB06 for char, 0x1093BB12 for wchar), so pool, size class and
//     lifetime match the original routine exactly. Nothing we return can
//     confuse the caller's free/reset logic.
//   - ASCII is byte-identical either way; Latin-1 / GBK input fails the strict
//     UTF-8 check and falls back to the original function untouched.
//   - Output is length-checked against the allocator's block size (0x400 for
//     char, 0x800 for wchar) before writing, and every failure path returns
//     the original routine's result.
//
// TARGET LOCATION (v2)
//   Addresses are found at run time, never assumed. Each target has an L1
//   signature (exact bytes, only rel32/call displacements wildcarded) and an
//   L2 signature (the same prologue relaxed for frame/data drift). L1 is tried
//   first because it is the strictest; L2 only runs when L1 finds nothing.
//   Either layer must land on EXACTLY ONE site -- a second match means the
//   pattern is too loose and the target is treated as not found, because
//   hooking the wrong function crashes the game while failing to hook only
//   costs a feature.
//
//   This follows the layered-lookup discipline used by SR_GAME_CHINESE
//   (Documents/SR4/SR4R_I18N_TECH_SPEC.md §6.6-6.9): relax only after strict
//   fails, and demand a unique hit at every layer.
//
// INDEPENDENT DEGRADATION (v2)
//   Nothing is installed unless every required part resolves. The plugin has
//   exactly one meaningful function -- surviving the UTF-8 round trip -- and it
//   needs all four pieces (two converters + two allocators). A partial install
//   would convert text using a pool the caller cannot free, so instead of
//   installing some hooks we install none and leave the game byte-identical to
//   its original behaviour.
//
// BUILD FINGERPRINT (v2)
//   When a lookup fails, the log records TimeDateStamp / EntryPoint /
//   SizeOfImage plus the observed module base. Those three PE fields are
//   readable from memory on any build, so one run on an updated game gives us
//   everything needed to add its signature without asking for the binary.
#include <windows.h>
#include "MinHook.h"

#define GAME_BASE   0x10900000u
#define CHAR_LIMIT  0x3FF           // what the original routine caps at
#define WIDE_LIMIT  0x3FF

typedef wchar_t* (__cdecl *a2w_fn)(const char* s);
typedef char*    (__cdecl *w2a_fn)(const wchar_t* w);
typedef char*    (__cdecl *alloc_char_fn)(void);
typedef wchar_t* (__cdecl *alloc_wide_fn)(int bytes);

static a2w_fn        g_origA2W   = NULL;
static w2a_fn        g_origW2A   = NULL;
static alloc_char_fn g_allocChar = NULL;
static alloc_wide_fn g_allocWide = NULL;

static volatile LONG g_a2w_hits = 0;
static volatile LONG g_w2a_hits = 0;
static volatile LONG g_fallbacks = 0;
static volatile LONG g_truncations = 0;

/* ------------------------------------------------------- signature tables */

// "??" wildcards one byte. Only call/jump displacements are wildcarded in L1,
// so the semantic bytes still pin the function down.
//
//   W2A  wchar_t* -> char*   null-guard prologue, then strlen + pool bump
//   A2W  char*    -> wchar_t*  same shape, mirror registers
//   ALLOC_CHAR  0-arg scratch bump   (~0x400 byte block)
//   ALLOC_WIDE  1-arg scratch bump   (~0x800 byte block)
typedef struct {
    const char* name;
    const char* text;
    unsigned    want;      // required: without it the whole plugin stays off
} SigSpec;

#define L1_W2A   "53 8B 5C 24 08 85 DB 75 04 33 C0 5B C3 56 57 E8 ?? ?? ?? ?? 8B F8 33 F6 0F B7 04 73"
#define L2_W2A   "53 8B 5C 24 08 85 DB 75 04 33 C0 5B C3"
#define L1_A2W   "56 8B 74 24 08 85 F6 75 04 33 C0 5E C3 56 E8 ?? ?? ?? ?? 40 50 E8"
#define L2_A2W   "56 8B 74 24 08 85 F6 75 04 33 C0 5E C3"
#define L1_ALC   "6A 00 6A 00 E8 ?? ?? ?? ?? 59 59 C3"
#define L2_ALC   "6A 00 6A 00 E8"
#define L1_ALW   "FF 74 24 04 6A 00 E8 ?? ?? ?? ?? 59 59 C3"
#define L2_ALW   "FF 74 24 04 6A 00 E8"

/* ---------------------------------------------------------------- logging */

static void log_path(wchar_t* path)
{
    DWORD n = GetModuleFileNameW(NULL, path, MAX_PATH);
    if (!n) { path[0] = 0; return; }
    while (n > 0 && path[n] != L'\\') n--;
    if (n + 22 >= MAX_PATH) { path[0] = 0; return; }
    lstrcpynW(path + n + 1, L"IAA_Hide0n0cean_CHS.log", MAX_PATH - n - 1);
}

static void write_raw(const char* s, int truncate)
{
    HANDLE h; DWORD w; wchar_t path[MAX_PATH];
    log_path(path);
    if (!path[0]) return;
    h = CreateFileW(path, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE,
                    NULL, truncate ? CREATE_ALWAYS : OPEN_ALWAYS,
                    FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) return;
    if (truncate) WriteFile(h, "\xEF\xBB\xBF", 3, &w, NULL);
    WriteFile(h, s, (DWORD)lstrlenA(s), &w, NULL);
    WriteFile(h, "\r\n", 2, &w, NULL);
    CloseHandle(h);
}

/* ---------------------------------------------------------------- helpers */

static int has_codepoint_over_ff(const wchar_t* w)
{
    int i;
    for (i = 0; i < WIDE_LIMIT && w[i]; i++)
        if ((unsigned)w[i] >= 0x100) return 1;
    return 0;
}

static int is_strict_utf8(const char* s)
{
    const unsigned char* p = (const unsigned char*)s;
    int n = 0;
    while (*p && n < CHAR_LIMIT) {
        unsigned c = *p;
        int extra, k;
        if (c < 0x80) { p++; n++; continue; }
        else if ((c & 0xE0) == 0xC0) { extra = 1; if (c < 0xC2) return 0; }
        else if ((c & 0xF0) == 0xE0) { extra = 2; }
        else if ((c & 0xF8) == 0xF0) { extra = 3; if (c > 0xF4) return 0; }
        else return 0;
        for (k = 1; k <= extra; k++)
            if ((p[k] & 0xC0) != 0x80) return 0;
        p += extra + 1;
        n += extra + 1;
    }
    return n > 0;
}

/* ------------------------------------------------------- AOB layer lookup */

static int hexval(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    return -1;
}

// Compile "48 8B ?? C3" into pat[]/msk[]. Returns pattern length, or 0 on a
// malformed string. Wildcarded bytes get pat 0 / msk 0.
static int aob_parse(const char* text, unsigned char* pat, unsigned char* msk)
{
    int len = 0;
    const char* p = text;
    while (*p) {
        while (*p == ' ') p++;
        if (!*p) break;
        if (len >= 64) return 0;
        if (p[0] == '?' && p[1] == '?') {
            pat[len] = 0; msk[len] = 0; len++; p += 2;
        } else {
            int hi = hexval(p[0]), lo = hexval(p[1]);
            if (hi < 0 || lo < 0) return 0;
            pat[len] = (unsigned char)((hi << 4) | lo);
            msk[len] = 1; len++; p += 2;
        }
    }
    return len;
}

// Locate the .text range of the main module.
static int text_range(unsigned char** outBegin, unsigned char** outEnd,
                      unsigned* outBase)
{
    HMODULE mod = GetModuleHandleW(L"IAmAlive_game.exe");
    IMAGE_DOS_HEADER* dos;
    IMAGE_NT_HEADERS* nt;
    IMAGE_SECTION_HEADER* sec;
    int i;

    if (!mod) return 0;
    dos = (IMAGE_DOS_HEADER*)mod;
    if (dos->e_magic != IMAGE_DOS_SIGNATURE) return 0;
    nt = (IMAGE_NT_HEADERS*)((unsigned char*)mod + dos->e_lfanew);
    if (nt->Signature != IMAGE_NT_SIGNATURE) return 0;
    if (nt->FileHeader.SizeOfOptionalHeader == 0) return 0;

    sec = IMAGE_FIRST_SECTION(nt);
    for (i = 0; i < nt->FileHeader.NumberOfSections; i++) {
        if (memcmp(sec[i].Name, ".text", 5) == 0 && sec[i].SizeOfRawData) {
            *outBegin = (unsigned char*)mod + sec[i].VirtualAddress;
            *outEnd   = *outBegin + sec[i].SizeOfRawData;
            if (outBase) *outBase = nt->OptionalHeader.ImageBase;
            return 1;
        }
    }
    return 0;
}

// Count matches, remembering only the first. Stops at 2 because the only
// question that matters is "is it unique".
static unsigned char* aob_scan(const unsigned char* pat, const unsigned char* msk,
                               int len, unsigned char* begin, unsigned char* end,
                               int* outHits)
{
    unsigned char* first = NULL;
    int hits = 0;
    unsigned char* p;

    for (p = begin; p + len <= end; p++) {
        int i, ok = 1;
        for (i = 0; i < len; i++) {
            if (msk[i] && p[i] != pat[i]) { ok = 0; break; }
        }
        if (!ok) continue;
        if (!first) first = p;
        if (++hits >= 2) break;
    }
    *outHits = hits;
    return first;
}

// Try one signature. Returns 1 and fills outAddr on a unique hit.
static int aob_try(const char* name, const char* layer, const char* text,
                   unsigned char* tb, unsigned char* te, UINT_PTR* outAddr)
{
    unsigned char pat[64], msk[64];
    int len, hits = 0;
    unsigned char* hit;
    char buf[200];

    len = aob_parse(text, pat, msk);
    if (len <= 0) {
        wsprintfA(buf, "# aob %s/%s: malformed pattern", name, layer);
        write_raw(buf, 0);
        return 0;
    }
    hit = aob_scan(pat, msk, len, tb, te, &hits);
    if (hits == 0) {
        wsprintfA(buf, "# aob %s/%s: no match (%d bytes)", name, layer, len);
        write_raw(buf, 0);
        return 0;
    }
    if (hits > 1) {
        wsprintfA(buf, "# aob %s/%s: %d matches, ambiguous -- skipped",
                  name, layer, hits);
        write_raw(buf, 0);
        return 0;
    }
    *outAddr = (UINT_PTR)hit;
    wsprintfA(buf, "# aob %s/%s: unique hit 0x%08X",
              name, layer, (unsigned)*outAddr);
    write_raw(buf, 0);
    return 1;
}

// L1 then L2, strictest first.
static int aob_locate(const char* name, const char* l1, const char* l2,
                      unsigned char* tb, unsigned char* te, UINT_PTR* outAddr)
{
    if (aob_try(name, "L1", l1, tb, te, outAddr)) return 1;
    if (aob_try(name, "L2", l2, tb, te, outAddr)) return 1;
    return 0;
}

/* --------------------------------------------------------- build identity */

// Every PE field here is readable from the loaded image on any build, so a
// user hitting an unknown build can paste one line back without shipping the
// executable.
static void log_build_id(void)
{
    HMODULE mod = GetModuleHandleW(L"IAmAlive_game.exe");
    IMAGE_DOS_HEADER* dos;
    IMAGE_NT_HEADERS* nt;
    char buf[260];

    if (!mod) { write_raw("# NEWBUILD: module not found", 0); return; }
    dos = (IMAGE_DOS_HEADER*)mod;
    nt = (IMAGE_NT_HEADERS*)((unsigned char*)mod + dos->e_lfanew);

    wsprintfA(buf, "# NEWBUILD module=0x%08X TimeDateStamp=0x%08X "
                   "EntryPoint=0x%08X SizeOfImage=0x%08X SizeOfCode=0x%08X",
              (unsigned)(UINT_PTR)mod,
              (unsigned)nt->FileHeader.TimeDateStamp,
              (unsigned)nt->OptionalHeader.AddressOfEntryPoint,
              (unsigned)nt->OptionalHeader.SizeOfImage,
              (unsigned)nt->OptionalHeader.SizeOfCode);
    write_raw(buf, 0);
}

/* ----------------------------------------------------------------- hooks */

static char* __cdecl HookW2A(const wchar_t* w)
{
    int n;
    char* out;

    if (!w) return g_origW2A(w);

    // At or below 0xFF both schemes narrow identically -- leave it alone.
    if (!has_codepoint_over_ff(w)) {
        InterlockedIncrement(&g_fallbacks);
        return g_origW2A(w);
    }

    n = WideCharToMultiByte(CP_UTF8, 0, w, -1, NULL, 0, NULL, NULL);
    if (n <= 1) {
        InterlockedIncrement(&g_fallbacks);
        return g_origW2A(w);
    }
    if (n > CHAR_LIMIT) {            // would overflow the pool block
        InterlockedIncrement(&g_truncations);
        n = CHAR_LIMIT;
    }

    out = g_allocChar();             // same allocator, same 0x400 block
    if (!out) {
        InterlockedIncrement(&g_fallbacks);
        return g_origW2A(w);
    }
    if (!WideCharToMultiByte(CP_UTF8, 0, w, -1, out, n, NULL, NULL)) {
        InterlockedIncrement(&g_fallbacks);
        return g_origW2A(w);
    }
    InterlockedIncrement(&g_w2a_hits);
    return out;
}

static wchar_t* __cdecl HookA2W(const char* s)
{
    int n;
    wchar_t* out;

    if (!s) return g_origA2W(s);
    if (!is_strict_utf8(s)) {
        InterlockedIncrement(&g_fallbacks);
        return g_origA2W(s);
    }

    n = MultiByteToWideChar(CP_UTF8, 0, s, -1, NULL, 0);
    if (n <= 1) {
        InterlockedIncrement(&g_fallbacks);
        return g_origA2W(s);
    }
    if (n > WIDE_LIMIT) {
        InterlockedIncrement(&g_truncations);
        n = WIDE_LIMIT;
    }

    out = g_allocWide(n * 2);
    if (!out) {
        InterlockedIncrement(&g_fallbacks);
        return g_origA2W(s);
    }
    if (!MultiByteToWideChar(CP_UTF8, 0, s, -1, out, n)) {
        InterlockedIncrement(&g_fallbacks);
        return g_origA2W(s);
    }
    InterlockedIncrement(&g_a2w_hits);
    return out;
}

/* ------------------------------------------------------------------ init */

static DWORD WINAPI Reporter(LPVOID p)
{
    char buf[200];
    LONG a = -1, b = -1, f = -1, t = -1;
    (void)p;
    for (;;) {
        Sleep(4000);
        if (g_a2w_hits != a || g_w2a_hits != b ||
            g_fallbacks != f || g_truncations != t) {
            a = g_a2w_hits; b = g_w2a_hits; f = g_fallbacks; t = g_truncations;
            wsprintfA(buf, "utf8: w2a=%ld a2w=%ld fallback=%ld trunc=%ld",
                      b, a, f, t);
            write_raw(buf, 0);
        }
    }
    return 0;
}

static DWORD WINAPI Init(LPVOID p)
{
    unsigned char* tb = NULL;
    unsigned char* te = NULL;
    unsigned base = 0;
    UINT_PTR w2a = 0, a2w = 0, alc = 0, alw = 0;
    int haveW2A, haveA2W, haveAlc, haveAlw;
    MH_STATUS st;
    char buf[240];
    (void)p;
    Sleep(1200);

    write_raw("# IAA_Hide0n0cean_CHS v2", 1);

    if (!text_range(&tb, &te, &base)) {
        write_raw("# cannot read .text of IAmAlive_game.exe -- doing nothing", 0);
        log_build_id();
        return 0;
    }
    wsprintfA(buf, "# .text 0x%08X..0x%08X  ImageBase 0x%08X",
              (unsigned)(UINT_PTR)tb, (unsigned)(UINT_PTR)te, base);
    write_raw(buf, 0);

    /* ---- locate every target before touching anything ---- */
    haveW2A = aob_locate("W2A ", L1_W2A, L2_W2A, tb, te, &w2a);
    haveA2W = aob_locate("A2W ", L1_A2W, L2_A2W, tb, te, &a2w);
    haveAlc = aob_locate("ALC ", L1_ALC, L2_ALC, tb, te, &alc);
    haveAlw = aob_locate("ALW ", L1_ALW, L2_ALW, tb, te, &alw);

    // All four or nothing. A partial install would hand the caller a buffer
    // from a pool it cannot manage, so degrading means staying fully original.
    if (!haveW2A || !haveA2W || !haveAlc || !haveAlw) {
        wsprintfA(buf, "# incomplete: W2A=%d A2W=%d ALC=%d ALW=%d -- "
                       "no hooks installed, game runs unmodified",
                  haveW2A, haveA2W, haveAlc, haveAlw);
        write_raw(buf, 0);
        log_build_id();
        return 0;
    }
    write_raw("# all four targets located", 0);

    g_allocChar = (alloc_char_fn)alc;
    g_allocWide = (alloc_wide_fn)alw;

    st = MH_Initialize();
    wsprintfA(buf, "# MH_Initialize=%d", (int)st); write_raw(buf, 0);
    if (st != MH_OK) { log_build_id(); return 0; }

    st = MH_CreateHook((LPVOID)w2a, (LPVOID)HookW2A, (LPVOID*)&g_origW2A);
    wsprintfA(buf, "# create W2A =%d tramp=0x%08X", (int)st,
              (unsigned)(UINT_PTR)g_origW2A);
    write_raw(buf, 0);
    if (st != MH_OK) { log_build_id(); return 0; }

    st = MH_CreateHook((LPVOID)a2w, (LPVOID)HookA2W, (LPVOID*)&g_origA2W);
    wsprintfA(buf, "# create A2W =%d tramp=0x%08X", (int)st,
              (unsigned)(UINT_PTR)g_origA2W);
    write_raw(buf, 0);
    if (st != MH_OK) { log_build_id(); return 0; }

    st = MH_EnableHook(MH_ALL_HOOKS);
    wsprintfA(buf, "# enable=%d", (int)st); write_raw(buf, 0);
    if (st != MH_OK) { log_build_id(); return 0; }

    write_raw("# active: UTF-8 round trip restored for CJK", 0);
    CreateThread(NULL, 0, Reporter, NULL, 0, NULL);
    return 0;
}

BOOL APIENTRY DllMain(HMODULE m, DWORD reason, LPVOID r)
{
    (void)r;
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(m);
        CreateThread(NULL, 0, Init, NULL, 0, NULL);
    }
    return TRUE;
}