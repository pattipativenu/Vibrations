"""Phase 0a step 1: can this process open the accelerometer HID device?

Read-only check. It calls IOHIDDeviceOpen on the accelerometer entry (vendor
page 0xFF00, usage 3) and prints the IOReturn code. It does not register
callbacks, does not set any IORegistry property, and reads no samples.

macimu itself refuses to start unless euid == 0 (macimu/__init__.py, start()),
so a macimu run as a normal user says nothing about what the OS allows.
This script tests the OS-level open directly. Run it WITHOUT sudo.
"""
import ctypes
import ctypes.util
import os

iokit = ctypes.cdll.LoadLibrary(ctypes.util.find_library("IOKit"))
cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))

iokit.IOServiceMatching.restype = ctypes.c_void_p
iokit.IOServiceMatching.argtypes = [ctypes.c_char_p]
iokit.IOServiceGetMatchingServices.restype = ctypes.c_int
iokit.IOServiceGetMatchingServices.argtypes = [
    ctypes.c_uint, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)]
iokit.IOIteratorNext.restype = ctypes.c_uint
iokit.IOIteratorNext.argtypes = [ctypes.c_uint]
iokit.IOObjectRelease.argtypes = [ctypes.c_uint]
iokit.IORegistryEntryCreateCFProperty.restype = ctypes.c_void_p
iokit.IORegistryEntryCreateCFProperty.argtypes = [
    ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
iokit.IOHIDDeviceCreate.restype = ctypes.c_void_p
iokit.IOHIDDeviceCreate.argtypes = [ctypes.c_void_p, ctypes.c_uint]
iokit.IOHIDDeviceOpen.restype = ctypes.c_int
iokit.IOHIDDeviceOpen.argtypes = [ctypes.c_void_p, ctypes.c_int]
iokit.IOHIDDeviceClose.restype = ctypes.c_int
iokit.IOHIDDeviceClose.argtypes = [ctypes.c_void_p, ctypes.c_int]
cf.CFStringCreateWithCString.restype = ctypes.c_void_p
cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
cf.CFNumberGetValue.restype = ctypes.c_bool
cf.CFNumberGetValue.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]

CF_UTF8 = 0x08000100
CF_SINT64 = 4


def prop_int(svc, key):
    ref = iokit.IORegistryEntryCreateCFProperty(
        svc, cf.CFStringCreateWithCString(None, key.encode(), CF_UTF8), None, 0)
    if not ref:
        return None
    v = ctypes.c_long()
    cf.CFNumberGetValue(ref, CF_SINT64, ctypes.byref(v))
    return v.value


def main():
    print(f"euid={os.geteuid()}")
    it = ctypes.c_uint()
    iokit.IOServiceGetMatchingServices(
        0, iokit.IOServiceMatching(b"AppleSPUHIDDevice"), ctypes.byref(it))
    found = 0
    while True:
        svc = iokit.IOIteratorNext(it.value)
        if not svc:
            break
        up = prop_int(svc, "PrimaryUsagePage") or 0
        u = prop_int(svc, "PrimaryUsage") or 0
        if (up, u) == (0xFF00, 3):
            found += 1
            hid = iokit.IOHIDDeviceCreate(None, svc)
            if not hid:
                print("accelerometer entry found; IOHIDDeviceCreate returned NULL")
            else:
                kr = iokit.IOHIDDeviceOpen(hid, 0)
                print(f"accelerometer entry found (page 0xFF00 usage 3); "
                      f"IOHIDDeviceOpen -> 0x{kr & 0xFFFFFFFF:08x}"
                      f" ({'OK' if kr == 0 else 'FAILED'})")
                if kr == 0:
                    iokit.IOHIDDeviceClose(hid, 0)
        iokit.IOObjectRelease(svc)
    print(f"accelerometer entries found: {found}")


if __name__ == "__main__":
    main()
