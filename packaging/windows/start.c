/* SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright (C) 2026 Christian Wolf
 * Startprogramm fuer Windows. Mit TRAGBAR packt es sich beim ersten Mal neben sich selbst aus. */
#include <windows.h>
#include <setupapi.h>
#include <shellapi.h>
#include <shlobj.h>
#include <wchar.h>

#define TITEL L"wuff's v2x probe"
#define LANG 1200
static wchar_t base[LANG], prog[LANG];

static int fail(const wchar_t *what)
{
    wchar_t t[LANG + 300];
    _snwprintf(t, LANG + 299, L"%ls\n\nWindows: %lu", what, GetLastError());
    t[LANG + 299] = 0;
    MessageBoxW(NULL, t, TITEL, MB_ICONERROR);
    return 1;
}

static int is(const wchar_t *p) { return GetFileAttributesW(p) != INVALID_FILE_ATTRIBUTES; }

#ifdef TRAGBAR
static wchar_t fresh[LANG];

static void dirs(wchar_t *p)
{
    for (wchar_t *c = p + wcslen(fresh) + 1; *c; c++)
        if (*c == L'\\') { *c = 0; CreateDirectoryW(p, NULL); *c = L'\\'; }
}

static UINT CALLBACK each(PVOID ctx, UINT note, UINT_PTR a, UINT_PTR b)
{
    (void)ctx; (void)b;
    if (note == SPFILENOTIFY_FILEINCABINET) {
        FILE_IN_CABINET_INFO_W *f = (FILE_IN_CABINET_INFO_W *)a;
        if (wcsstr(f->NameInCabinet, L"..") || wcschr(f->NameInCabinet, L':')) return FILEOP_ABORT;
        if (_snwprintf(f->FullTargetName, MAX_PATH - 1, L"%ls\\%ls", fresh, f->NameInCabinet) < 0) { SetLastError(ERROR_FILENAME_EXCED_RANGE); return FILEOP_ABORT; }
        for (wchar_t *c = f->FullTargetName; *c; c++) if (*c == L'/') *c = L'\\';
        dirs(f->FullTargetName);
        MSG m;
        while (PeekMessageW(&m, NULL, 0, 0, PM_REMOVE)) DispatchMessageW(&m);
        return FILEOP_DOIT;
    }
    if (note == SPFILENOTIFY_FILEEXTRACTED) return ((FILEPATHS_W *)a)->Win32Error;
    return NO_ERROR;
}

static void drop(const wchar_t *dir)
{
    wchar_t two[LANG + 2] = {0};
    wcsncpy(two, dir, LANG - 1);
    SHFILEOPSTRUCTW o = {0};
    o.wFunc = FO_DELETE; o.pFrom = two; o.fFlags = FOF_NO_UI;
    SHFileOperationW(&o);
}

static int unpack(void)
{
    wchar_t cab[LANG], old[LANG];
    HRSRC r = FindResourceW(NULL, MAKEINTRESOURCEW(100), (LPCWSTR)RT_RCDATA);
    if (!r) return fail(L"Diese Datei ist beschädigt. / This file is damaged. / Ce fichier est endommagé.");
    _snwprintf(cab, LANG, L"%ls\\programm.cab", base);
    _snwprintf(fresh, LANG, L"%ls\\neu", base);
    HANDLE f = CreateFileW(cab, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, NULL);
    DWORD n = 0, size = SizeofResource(NULL, r);
    if (f == INVALID_HANDLE_VALUE || !WriteFile(f, LockResource(LoadResource(NULL, r)), size, &n, NULL) || n != size)
        return fail(cab);
    CloseHandle(f);
    int w = GetSystemMetrics(SM_CXSCREEN), h = GetSystemMetrics(SM_CYSCREEN);
    HWND win = CreateWindowExW(WS_EX_TOPMOST | WS_EX_TOOLWINDOW, L"STATIC",
        L"\nwuff's v2x probe\n\nWird einmalig vorbereitet …\nPreparing for first use …\nPréparation initiale …",
        WS_POPUP | WS_BORDER | WS_VISIBLE | SS_CENTER, (w - 360) / 2, (h - 150) / 2, 360, 150, NULL, NULL, NULL, NULL);
    SendMessageW(win, WM_SETFONT, (WPARAM)GetStockObject(DEFAULT_GUI_FONT), TRUE);
    UpdateWindow(win);
    if (is(fresh)) drop(fresh);
    CreateDirectoryW(fresh, NULL);
    BOOL ok = SetupIterateCabinetW(cab, 0, each, NULL);
    if (ok && !is(prog)) ok = MoveFileW(fresh, prog);
    DWORD err = GetLastError();
    DeleteFileW(cab);
    DestroyWindow(win);
    if (!ok) { SetLastError(err); return fail(L"Auspacken nicht möglich. / Unpacking failed. / Extraction impossible."); }
    /* fruehere Fassungen aus dem eigenen Ordner entfernen */
    WIN32_FIND_DATAW d;
    _snwprintf(old, LANG, L"%ls\\programm-*", base);
    HANDLE s = FindFirstFileW(old, &d);
    if (s != INVALID_HANDLE_VALUE) {
        do {
            _snwprintf(old, LANG, L"%ls\\%ls", base, d.cFileName);
            if ((d.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) && _wcsicmp(old, prog)) drop(old);
        } while (FindNextFileW(s, &d));
        FindClose(s);
    }
    return 0;
}
#endif

int WINAPI wWinMain(HINSTANCE i, HINSTANCE p, PWSTR args, int show)
{
    (void)i; (void)p; (void)show;
    wchar_t py[LANG], cmd[LANG * 3];
    DWORD n = GetModuleFileNameW(NULL, base, LANG);
    if (!n || n >= LANG) return fail(L"Pfad");
    *wcsrchr(base, L'\\') = 0;
#ifdef TRAGBAR
    wcsncat(base, L"\\v2x-probe-daten", LANG - wcslen(base) - 1);
    CreateDirectoryW(base, NULL);
    wchar_t test[LANG];
    _snwprintf(test, LANG, L"%ls\\.schreibtest", base);
    HANDLE t = CreateFileW(test, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_FLAG_DELETE_ON_CLOSE, NULL);
    if (t == INVALID_HANDLE_VALUE)
        return fail(L"In diesen Ordner darf nicht geschrieben werden. Bitte die Datei woanders hin kopieren.\n"
                    L"This folder is read-only. Please copy the file somewhere else.\n"
                    L"Ce dossier est protégé en écriture. Veuillez copier le fichier ailleurs.");
    CloseHandle(t);
    _snwprintf(prog, LANG, L"%ls\\programm-" FASSUNG, base);
    if (!is(prog) && unpack()) return 1;
    SetEnvironmentVariableW(L"V2X_DATEN", base);
#else
    _snwprintf(prog, LANG, L"%ls\\python", base);
#endif
    SetEnvironmentVariableW(L"PYTHONHOME", NULL);
    SetEnvironmentVariableW(L"PYTHONPATH", NULL);
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");
    SetEnvironmentVariableW(L"PYTHONDONTWRITEBYTECODE", L"1");
    SetEnvironmentVariableW(L"PYTHONUTF8", L"1");
    BOOL con = args && *args && AttachConsole(ATTACH_PARENT_PROCESS);     /* mit Angaben aus der Eingabeaufforderung */
    _snwprintf(py, LANG, L"%ls\\%ls", prog, con ? L"python.exe" : L"pythonw.exe");
    if (!is(py)) return fail(py);
    _snwprintf(cmd, LANG * 3, L"\"%ls\" -m v2xprobe %ls", py, args ? args : L"");
    STARTUPINFOW si = { .cb = sizeof si };
    PROCESS_INFORMATION pi;
    if (!CreateProcessW(py, cmd, NULL, NULL, con, 0, NULL, NULL, &si, &pi)) return fail(py);
    DWORD code = 0;
    if (con) { WaitForSingleObject(pi.hProcess, INFINITE); GetExitCodeProcess(pi.hProcess, &code); }
    return (int)code;
}
