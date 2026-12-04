"""Serve only connections opened by the SAME operating-system user.

Any account logged in on the same computer can reach 127.0.0.1:<port>, and myFoam's API runs programs with the
server user's rights. So every incoming loopback connection is mapped to the process that opened it and that
process's user is compared with ours.

Windows: GetExtendedTcpTable (owner PID of the client socket) -> process token user SID. If the token can't be
read (e.g. an elevated process of the same user), the Windows session id must match ours.
Linux: /proc/net/tcp{,6} gives the uid of the client socket. Connections of root are allowed; a connection whose
owner can't be found (e.g. forwarded into WSL from Windows) is allowed — on Linux only a KNOWN other user is
refused. Other platforms: no check.

MYFOAM_PEERCHECK=0 turns the check off (for debugging; set only by whoever starts the server).
"""
from __future__ import annotations

import os
import socket
import sys

WINDOWS = sys.platform == "win32"
ENABLED = os.environ.get("MYFOAM_PEERCHECK", "1") != "0"

# ---------------------------------------------------------------------------
# Windows
# ---------------------------------------------------------------------------
if WINDOWS:
    import ctypes
    from ctypes import wintypes

    _iphlp = ctypes.WinDLL("iphlpapi", use_last_error=True)
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _adv = ctypes.WinDLL("advapi32", use_last_error=True)

    _iphlp.GetExtendedTcpTable.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
                                           wintypes.ULONG, ctypes.c_int, wintypes.ULONG]
    _iphlp.GetExtendedTcpTable.restype = wintypes.DWORD
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _k32.GetCurrentProcess.restype = wintypes.HANDLE
    _k32.ProcessIdToSessionId.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    _adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    _adv.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD)]
    _adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    _k32.LocalFree.argtypes = [ctypes.c_void_p]

    AF_INET, AF_INET6 = 2, 23
    TCP_TABLE_OWNER_PID_CONNECTIONS = 4
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    TOKEN_QUERY = 0x0008
    TOKEN_USER_CLASS = 1

    class _ROW4(ctypes.Structure):
        _fields_ = [("state", wintypes.DWORD), ("laddr", wintypes.DWORD), ("lport", wintypes.DWORD),
                    ("raddr", wintypes.DWORD), ("rport", wintypes.DWORD), ("pid", wintypes.DWORD)]

    class _ROW6(ctypes.Structure):
        _fields_ = [("laddr", ctypes.c_ubyte * 16), ("lscope", wintypes.DWORD), ("lport", wintypes.DWORD),
                    ("raddr", ctypes.c_ubyte * 16), ("rscope", wintypes.DWORD), ("rport", wintypes.DWORD),
                    ("state", wintypes.DWORD), ("pid", wintypes.DWORD)]

    def _table(family, row_t):
        size = wintypes.DWORD(0)
        _iphlp.GetExtendedTcpTable(None, ctypes.byref(size), False, family, TCP_TABLE_OWNER_PID_CONNECTIONS, 0)
        for _ in range(4):
            buf = ctypes.create_string_buffer(size.value + 4096)
            size = wintypes.DWORD(len(buf))
            ret = _iphlp.GetExtendedTcpTable(buf, ctypes.byref(size), False, family, TCP_TABLE_OWNER_PID_CONNECTIONS, 0)
            if ret == 0:
                n = ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0]
                off = ctypes.sizeof(wintypes.DWORD)
                if family == AF_INET6:
                    off = 4  # MIB_TCP6TABLE_OWNER_PID: DWORD count, then rows (alignment 4)
                arr = (row_t * n).from_buffer(buf, off)
                return list(arr)
            if ret != 122:  # ERROR_INSUFFICIENT_BUFFER
                return []
        return []

    def owner_pid(client_port, server_port):
        """PID of the process owning the client end (local port = client_port, remote port = server_port)."""
        cp, sp = socket.htons(client_port), socket.htons(server_port)
        for fam, row_t in ((AF_INET, _ROW4), (AF_INET6, _ROW6)):
            for r in _table(fam, row_t):
                if (r.lport & 0xFFFF) == cp and (r.rport & 0xFFFF) == sp:
                    return int(r.pid)
        return None

    def _sid_of_token(tok):
        need = wintypes.DWORD(0)
        _adv.GetTokenInformation(tok, TOKEN_USER_CLASS, None, 0, ctypes.byref(need))
        if not need.value:
            return None
        buf = ctypes.create_string_buffer(need.value)
        if not _adv.GetTokenInformation(tok, TOKEN_USER_CLASS, buf, need, ctypes.byref(need)):
            return None
        psid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p))[0]   # TOKEN_USER.User.Sid
        s = wintypes.LPWSTR()
        if not _adv.ConvertSidToStringSidW(psid, ctypes.byref(s)):
            return None
        try:
            return s.value
        finally:
            _k32.LocalFree(s)

    def _process_sid(pid):
        if pid == os.getpid():
            h, close = _k32.GetCurrentProcess(), False
        else:
            h, close = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid), True
            if not h:
                return None
        try:
            tok = wintypes.HANDLE()
            if not _adv.OpenProcessToken(h, TOKEN_QUERY, ctypes.byref(tok)):
                return None
            try:
                return _sid_of_token(tok)
            finally:
                _k32.CloseHandle(tok)
        finally:
            if close:
                _k32.CloseHandle(h)

    def _session(pid):
        sid = wintypes.DWORD(0)
        return sid.value if _k32.ProcessIdToSessionId(pid, ctypes.byref(sid)) else None

    _MY_SID = None

    def my_user():
        global _MY_SID
        if _MY_SID is None:
            _MY_SID = _process_sid(os.getpid())
        return _MY_SID

    def user_of_pid(pid):
        return _process_sid(pid)

    def same_user(client_addr, server_port):
        pid = owner_pid(int(client_addr[1]), int(server_port))
        if pid is None:
            return False, "bağlantının sahibi bulunamadı"
        if pid == os.getpid():
            return True, ""
        me = my_user()
        other = user_of_pid(pid)
        if other is not None and me is not None:
            return (other == me), ("" if other == me else "başka bir Windows kullanıcısının bağlantısı")
        # token not readable (e.g. elevated process of the same user): fall back to the logon session
        s_me, s_other = _session(os.getpid()), _session(pid)
        if s_me is not None and s_me == s_other:
            return True, ""
        return False, "bağlantının kullanıcısı doğrulanamadı"

# ---------------------------------------------------------------------------
# Linux
# ---------------------------------------------------------------------------
else:
    def _proc_owner_uid(client_port, server_port):
        for fn in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                with open(fn, encoding="ascii", errors="replace") as f:
                    next(f, None)
                    for line in f:
                        parts = line.split()
                        if len(parts) < 8:
                            continue
                        try:
                            lport = int(parts[1].rsplit(":", 1)[1], 16)
                            rport = int(parts[2].rsplit(":", 1)[1], 16)
                        except (IndexError, ValueError):
                            continue
                        if lport == client_port and rport == server_port:
                            return int(parts[7])
            except OSError:
                continue
        return None

    def same_user(client_addr, server_port):
        if not sys.platform.startswith("linux"):
            return True, ""
        uid = _proc_owner_uid(int(client_addr[1]), int(server_port))
        if uid is None or uid == 0 or uid == os.getuid():
            return True, ""
        return False, "başka bir kullanıcının bağlantısı"


def check(client_addr, server_port):
    """(ok, reason) for an accepted connection; never raises."""
    if not ENABLED:
        return True, ""
    try:
        return same_user(client_addr, server_port)
    except Exception as e:  # noqa — a failing check must not crash the request thread
        return (not WINDOWS), f"kullanıcı denetimi başarısız: {e}"
