#define UNICODE
#include <windows.h>
#include <wchar.h>

// 根据启动器位置找到随包解释器，支持含空格和中文的解压目录。
int WINAPI WinMain(HINSTANCE instance, HINSTANCE previous, LPSTR args, int show) {
    WCHAR dir[MAX_PATH], exe[MAX_PATH];
    WCHAR cmd[] = L"pythonw.exe -E -s main.py";
    DWORD size = GetModuleFileNameW(NULL, dir, MAX_PATH);
    if (size && size < MAX_PATH - 24) {
        WCHAR *slash = wcsrchr(dir, L'\\');
        if (slash) {
            *slash = 0;
            lstrcpyW(exe, dir);
            lstrcatW(exe, L"\\tools\\pythonw.exe");
            STARTUPINFOW si = { sizeof(si) };
            PROCESS_INFORMATION pi = {0};
            if (CreateProcessW(exe, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
                CloseHandle(pi.hThread);
                CloseHandle(pi.hProcess);
                return 0;
            }
        }
    }
    MessageBoxW(NULL, L"Please extract the entire ZIP to a short path and run again.", L"Xianyu Monitor", MB_ICONERROR);
    return 1;
}
