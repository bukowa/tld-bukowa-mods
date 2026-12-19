using System;
using System.ComponentModel;
using System.Runtime.InteropServices;

// Starts a program on a separate Windows desktop: its windows are never shown and cannot take the focus.
public static class HiddenDesktop
{
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct StartupInfo
    {
        public int Size;
        public string Reserved, Desktop, Title;
        public int X, Y, Width, Height, CharsX, CharsY, Fill, Flags;
        public short ShowWindow, Reserved2Size;
        public IntPtr Reserved2, Input, Output, Error;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct ProcessInfo
    {
        public IntPtr Process, Thread;
        public int ProcessId, ThreadId;
    }

    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr CreateDesktop(string name, IntPtr device, IntPtr mode, int flags, uint access, IntPtr security);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool CreateProcess(string application, string commandLine, IntPtr processSecurity, IntPtr threadSecurity,
        bool inheritHandles, uint flags, IntPtr environment, string directory, ref StartupInfo startup, out ProcessInfo info);

    [DllImport("kernel32.dll")]
    private static extern bool CloseHandle(IntPtr handle);

    public static int Start(string program, string arguments, string directory)
    {
        const uint genericAll = 0x10000000;
        // The handle stays open for as long as this script runs; Windows removes the desktop afterwards.
        if (CreateDesktop("TldModTests", IntPtr.Zero, IntPtr.Zero, 0, genericAll, IntPtr.Zero) == IntPtr.Zero)
            throw new Win32Exception();

        var startup = new StartupInfo { Desktop = "TldModTests" };
        startup.Size = Marshal.SizeOf(typeof(StartupInfo));
        ProcessInfo info;
        if (!CreateProcess(program, "\"" + program + "\" " + arguments, IntPtr.Zero, IntPtr.Zero, false, 0, IntPtr.Zero,
                directory, ref startup, out info))
            throw new Win32Exception();
        CloseHandle(info.Thread);
        CloseHandle(info.Process);
        return info.ProcessId;
    }
}
