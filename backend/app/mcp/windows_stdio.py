"""Keep the Windows SDK stdin pipe idle while scientific DLLs initialize."""
from contextlib import contextmanager
import io
import sys
from time import sleep


@contextmanager
def native_stdin():
    if sys.platform != "win32":
        yield
        return

    import ctypes
    from ctypes import wintypes
    import msvcrt

    original = sys.stdin
    handle = msvcrt.get_osfhandle(original.fileno())
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetFileType.argtypes = [wintypes.HANDLE]
    kernel.GetFileType.restype = wintypes.DWORD
    if kernel.GetFileType(handle) != 3:  # FILE_TYPE_PIPE
        yield
        return

    peek = kernel.PeekNamedPipe
    dword_pointer = ctypes.POINTER(wintypes.DWORD)
    peek.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, dword_pointer, dword_pointer, dword_pointer]
    peek.restype = wintypes.BOOL

    class ReadyReader(io.RawIOBase):
        def readable(self):
            return True

        def readinto(self, buffer):
            # In the SDK's read thread, wait for bytes without a pending ReadFile on stdin.
            # A pending Windows pipe read can stall native extension initialization.
            available = wintypes.DWORD()
            while True:
                if not peek(handle, None, 0, None, ctypes.byref(available), None):
                    code = ctypes.get_last_error()
                    if code in {109, 232, 233}:  # Closed peer
                        return 0
                    raise ctypes.WinError(code)
                if available.value:
                    count = min(available.value, len(buffer))
                    view = memoryview(buffer)[:count]
                    return original.buffer.raw.readinto(view)
                sleep(0.005)

    with io.TextIOWrapper(io.BufferedReader(ReadyReader()), encoding="utf-8") as wrapper:
        sys.stdin = wrapper
        try:
            yield
        finally:
            sys.stdin = original

