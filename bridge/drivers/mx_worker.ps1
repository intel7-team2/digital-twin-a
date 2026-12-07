$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'
function Reply($data) { [Console]::WriteLine((ConvertTo-Json -InputObject $data -Compress)) }
$opened = $false
try {
    $cfg = ConvertFrom-Json -InputObject ([Console]::ReadLine())
    # Early-bound interop: COM late binding (New-Object -ComObject) passes [ref]$array[0] as a copy of
    # one element, so ReadDeviceBlock would write past it. ActUtlType ships an interop assembly;
    # ActProgType does not, so one is generated once from its type library into a cache folder.
    $cache = Join-Path $env:LOCALAPPDATA 'cellect-bridge'
    $control = Join-Path ${env:ProgramFiles(x86)} 'MELSOFT\ACT\Control'
    if (-not (Test-Path -LiteralPath $control -PathType Container)) { $control = 'C:\MELSEC\Act\Control' }
    if ($cfg.target -eq 'station') {
        $dll = Join-Path $control 'ActUtlTypeLib.dll'; $cls = 'ActUtlTypeLib.ActUtlTypeClass'
    } else {
        $dll = Join-Path $cache 'Interop.ActProgTypeLib.dll'; $cls = 'Interop.ActProgTypeLib.ActProgTypeClass'
        if (-not (Test-Path $dll)) {
            New-Item -ItemType Directory -Force $cache | Out-Null
            Add-Type -TypeDefinition @'
using System; using System.Reflection; using System.Runtime.InteropServices;
public class TlbSink : ITypeLibImporterNotifySink {
    public void ReportEvent(ImporterEventKind k, int c, string m) {}
    public Assembly ResolveRef(object t) { return null; } }
public static class Tlb {
    [DllImport("oleaut32.dll", CharSet=CharSet.Unicode, PreserveSig=false)]
    public static extern void LoadTypeLibEx(string file, int kind, [MarshalAs(UnmanagedType.Interface)] out object lib); }
'@
            $typeLibrary = Join-Path $control 'ActProgType.tlb'
            if (-not (Test-Path -LiteralPath $typeLibrary -PathType Leaf)) { $typeLibrary = Join-Path $control 'ActProgType.dll' }
            $lib = $null; [Tlb]::LoadTypeLibEx($typeLibrary, 2, [ref]$lib)
            $asm = (New-Object Runtime.InteropServices.TypeLibConverter).ConvertTypeLibToAssembly(
                $lib, $dll, 0, (New-Object TlbSink), $null, $null, 'Interop.ActProgTypeLib', $null)
            $asm.Save('Interop.ActProgTypeLib.dll')
        }
    }
    [void][Reflection.Assembly]::LoadFrom($dll)
    $code = @'
using System; using System.Text; using System.Threading; using System.Runtime.InteropServices;
public static class Mx {
    public static CLS mx;
    public static int Open(int arg) { var m = new CLS(); SETUP mx = m; return m.Open(); }
    public static int[] Read(string dev, int n) { var b = new int[n]; int rc = mx.ReadDeviceBlock(dev, n, out b[0]); Check(rc, "Read " + dev); return b; }
    public static int[] ReadRandom(string devs, int n) { var b = new int[n]; int rc = mx.ReadDeviceRandom(devs, n, out b[0]); Check(rc, "ReadRandom"); return b; }
    public static void WriteRandom(string devs, int[] v) { Check(mx.WriteDeviceRandom(devs, v.Length, ref v[0]), "WriteRandom"); }
    public static void Write(string dev, int[] v) { Check(mx.WriteDeviceBlock(dev, v.Length, ref v[0]), "Write " + dev); }
    public static void Set(string dev, int v) { Check(mx.SetDevice(dev, v), "Set " + dev); }
    // 0 RUN, 1 STOP, 2 PAUSE (remote operation). STOP then RUN re-runs the first-scan (SM402) initialisation.
    public static void CpuStatus(int op) { Check(mx.SetCpuStatus(op), "SetCpuStatus " + op); }
    public static void Close() { if (mx != null) mx.Close(); }
    static void Check(int rc, string what) { if (rc != 0) throw new Exception(String.Format("{0}: MX return 0x{1:X8}", what, rc)); }

    // The trial edition shows a modal "This is a Trial version." notice from Open() and waits for OK.
    // A timer presses OK on that one notice, only among this process's own windows.
    delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc p, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr h, EnumProc p, IntPtr l);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll")] static extern IntPtr PostMessage(IntPtr h, uint m, IntPtr w, IntPtr l);
    static Timer timer;
    public static void AckTrialNotice() {
        uint me = (uint)System.Diagnostics.Process.GetCurrentProcess().Id;
        timer = new Timer(_ => EnumWindows((h, l) => {
            uint pid; GetWindowThreadProcessId(h, out pid);
            var title = new StringBuilder(128); GetWindowText(h, title, 128);
            if (pid != me || title.ToString() != "MELSOFT series MX Component") return true;
            bool trial = false; IntPtr ok = IntPtr.Zero;
            EnumChildWindows(h, (c, l2) => {
                var t = new StringBuilder(256); GetWindowText(c, t, 256);
                var k = new StringBuilder(32); GetClassName(c, k, 32);
                if (t.ToString().Contains("Trial version")) trial = true;
                if (k.ToString() == "Button") ok = c;
                return true; }, IntPtr.Zero);
            if (trial && ok != IntPtr.Zero) PostMessage(ok, 0x00F5, IntPtr.Zero, IntPtr.Zero);
            return true; }, IntPtr.Zero), null, 200, 300);
    }
}
'@
    # each control has its own properties: station number (ActUtlType) or simulator unit + CPU (ActProgType)
    if ($cfg.target -eq 'station') { $setup = 'm.ActLogicalStationNumber = arg;'; $arg = [int]$cfg.station }
    else {
        $setup = 'm.ActUnitType = 0x30; m.ActProtocolType = 0x0D; m.ActCpuType = arg;'
        # several GX Simulator2 instances (one per GX Works2 project): pick one (1 = A, 2 = B, ...)
        if ([int]$cfg.simulator -ne 0) { $setup += ' m.ActTargetSimulator = ' + [int]$cfg.simulator + ';' }
        $arg = [int]$cfg.cpu_type
    }
    Add-Type -ReferencedAssemblies $dll -TypeDefinition $code.Replace('CLS', $cls).Replace('SETUP', $setup)
    [Mx]::AckTrialNotice()
    $rc = [Mx]::Open($arg)
    if ($rc -ne 0) { throw ('Open: MX return 0x{0:X8}' -f $rc) }
    $opened = $true
    Reply @{ok=$true}
    while ($null -ne ($line = [Console]::ReadLine())) {
        $r = ConvertFrom-Json -InputObject $line
        try {
            if ($r.op -eq 'rand') {
                $devs = [string[]]@($r.devs)
                Reply @{ok=$true; v=@([Mx]::ReadRandom(($devs -join "`n"), $devs.Length))}
            } elseif ($r.op -eq 'read') {
                Reply @{ok=$true; v=@([Mx]::Read([string]$r.dev, [int]$r.n))}
            } elseif ($r.op -eq 'wrand') {
                [Mx]::WriteRandom(([string[]]@($r.devs) -join "`n"), [int[]]@($r.v)); Reply @{ok=$true}
            } elseif ($r.op -eq 'write') {
                [Mx]::Write([string]$r.dev, [int[]]@($r.v)); Reply @{ok=$true}
            } elseif ($r.op -eq 'set') {
                $devs = @($r.devs); $vals = @($r.v)
                for ($i = 0; $i -lt $devs.Length; $i++) { [Mx]::Set([string]$devs[$i], [int]$vals[$i]) }
                Reply @{ok=$true}
            } elseif ($r.op -eq 'cpu') {
                [Mx]::CpuStatus([int]$r.v); Reply @{ok=$true}
            } else { Reply @{ok=$false; error="unknown op $($r.op)"} }
        } catch { Reply @{ok=$false; error=$_.Exception.Message} }
    }
} catch {
    Reply @{ok=$false; error=$_.Exception.Message}
} finally {
    if ($opened) { [Mx]::Close() }
}
