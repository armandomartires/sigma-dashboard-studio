# Bundled sensor reader

Ax206.Monitor.exe is built from this repository's `monitor/Ax206.Monitor/Program.cs` with the Windows .NET Framework C# compiler. It reads LibreHardwareMonitor 0.9.6, including PSU discovery. The installed .NET Framework supplies System.Management. The LibreHardwareMonitor GUI is not included. A dedicated elevated reader can output sensor JSON to a private named pipe and ends when its owner exits or its pipe disconnects; it accepts no hardware-control commands.

Unmodified libraries are from the official LibreHardwareMonitor v0.9.6 .NET Framework release:
https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/tag/v0.9.6

- LibreHardwareMonitorLib 0.9.6: MPL-2.0. Source: https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/tree/3d331e3370efb858411f19511373eff65a218701
- DiskInfoToolkit 1.1.2: MPL-2.0. Source: https://github.com/Blacktempel/DiskInfoToolkit
- RAMSPDToolkit-NDD 1.4.2: MPL-2.0. Source: https://github.com/Blacktempel/RAMSPDToolkit
- BlackSharp.Core 1.0.7: MPL-2.0. Source: https://github.com/Blacktempel/BlackSharp
- HidSharp 2.6.4: Apache-2.0. Source: https://www.nuget.org/packages/HidSharp/2.6.4 and https://software.seekye.com/hidsharp
- System.* and Microsoft.Bcl.* compatibility assemblies: MIT. Source: https://github.com/dotnet/runtime

License text is preserved in MPL-2.0.txt, HIDSHARP-LICENSE.txt and DOTNET-LICENSE.txt. Source for each MPL library is available at the linked upstream project; no library source changes were made. Original library notices remain embedded in the assemblies.

Build on Windows from the repository root (PowerShell):

```powershell
& "$env:WINDIR/Microsoft.NET/Framework64/v4.0.30319/csc.exe" /nologo /platform:x64 /reference:ax206_dashboard\third_party\librehardwaremonitor\LibreHardwareMonitorLib.dll /out:ax206_dashboard\third_party\librehardwaremonitor\Ax206.Monitor.exe monitor\Ax206.Monitor\Program.cs
```

On an SDK-equipped machine, the net472 project can also be built with dotnet. Library provider access depends on OS permissions and device support. Unsupported temperature/fan measurements are unavailable. Low-level access is explicitly enabled through Data sources; startup does not silently install drivers or elevate Studio.

## PawnIO driver setup

The bundled `PawnIO_setup.exe` is the unmodified, digitally signed official PawnIO 2.2.0 installer from https://github.com/namazso/PawnIO.Setup/releases/tag/2.2.0 (linked by https://pawnio.eu/). SHA256: `1f519a22e47187f70a1379a48ca604981c4fcf694f4e65b734aaa74a9fba3032`. Windows Authenticode status was Valid, publisher `CN=namazso.eu, O=namazso`; the app checks the pinned hash and publisher signature before invoking `-install` with UAC authorization. The unrestricted/unsigned edition is not installed.

PawnIO driver source: https://github.com/namazso/PawnIO. Upstream license text is included as `PAWNIO-LICENSE.txt`; see the upstream README for its additional interface exception and notices. The setup release repository is linked above. No PawnIO source/binary modifications were made. The installed kernel driver remains available to other applications; Studio's privileged reader is a separate per-session process, not a persistent application service.

Official release archive SHA256: 086d9f1b5a99e643edc2cfaaac16051685b551e4c5ac0b32a57c58c0e529c001
