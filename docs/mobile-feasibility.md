# Mobile dashboard display prototype

The mobile clients pair to the server over TLS. Select a dashboard in Browser
Studio and Push it to the phone. Android embeds CPython and iOS uses Swift.
The server renders the dashboard and manages the assignment. The phone presents
the frames on its own screen. The prototype uses the existing encrypted agent
listener and has no USB permission or operator credentials.

## Android build and install

Use a JDK 17, Gradle 8.10.2, and Android SDK Platform 35 and Build Tools 35.0.0.
Set the project's SDK location via `mobile/android/local.properties` or the
Android SDK environment, then run these commands from the repository root.

```text
gradle -p mobile/android :app:assembleDebug
adb install -r mobile/android/app/build/outputs/apk/debug/app-debug.apk
```

The debug build targets Android 7.0 or later on ARM64 phones and x86-64
emulators. It embeds CPython 3.14 using Chaquopy 17.2.0. [Version compatibility](https://chaquo.com/chaquopy/doc/current/versions.html)

## Pair and show a dashboard

1. Enable the server's [encrypted pairing listener](paired-agents.md#enable-the-encrypted-endpoint).
   The phone must be able to reach the TLS hostname and port in the invitation.
   The hostname or IP must match the certificate. Browser Studio stays local to the server.
2. Create a fresh invitation using the [service manager](paired-agents.md#enroll-an-agent).
   Transfer `invitation.json` privately to the phone, open **Dashboard Display**,
   select **Pair display**, and import the file before it expires. Delete the
   transferred copy after enrollment.
3. In Browser Studio, select a saved dashboard, pick the `mobile-display / screen`
   target for the paired installation, and click **Push**. The phone shows **Live**
   when its view has accepted a frame. The phone reconnects with its stored
   credential after resume. Remove pairing locally and revoke the old agent in
   Studio when retiring the phone.
4. Turn **Always On** on to prevent automatic screen-off while the dashboard view
   is visible. Turning it off restores the normal idle timeout. Pressing the
   power button and leaving the app keep their normal OS behavior. The toggle
   persists across app launches. [Android keep screen on](https://developer.android.com/develop/background-work/background-tasks/awake/screen-on)

## Phone checks

| Check | Expected result |
|---|---|
| Push a dashboard with a changing value, then push a different dashboard | The phone shows the selected dashboard and fresh values. |
| Run for longer than the phone's normal idle timeout with Always On off, then repeat with it on | The phone follows its normal timeout when off. With the app visible and Always On on, the screen stays lit and values keep changing. |
| Leave the app, lock the phone manually, then return | The OS handles lock and backgrounding. The app resumes and waits for fresh server frames. |
| Stop the assignment, drop Wi-Fi, or revoke the phone | The old picture clears when it becomes stale. After Wi-Fi recovers, valid pairing resumes the assignment. Revoked pairing requires a new invitation. |

Studio's **Stop** also stops other active outputs. Use an isolated server for
the Stop check if those dashboards need to remain active.

## Verification

The 2026-11-23 workstation debug build succeeded. `apksigner` verified the
package, and APK inspection confirmed CPython 3.14 for both supported ABIs.
Thirty focused server tests passed, including a TLS integration test that
pairs the client, selects and pushes a saved design from Studio, receives and
acknowledges the frame, reconnects, verifies Stop fencing and checks revocation.
Physical Android display and idle behavior remain pending.

### Android emulator rehearsal

On 2026-11-24, `AX206_S007_API35` passed on Android 15 (API 35, x86-64) using
Windows Hypervisor Platform. Only the isolated server participated. The
app imported an invitation through Files, paired over TLS, and acknowledged
frames. Screenshots matched two different Studio-selected dashboard previews.
The app restored the selected dashboard after a server restart. Stop cleared
the screen and revocation rejected reconnect.

With the emulator's idle timeout set to 12 seconds, **Always On** persisted
across app relaunch and the virtual display remained awake after 18 seconds
while new frames arrived. Turning it off let the display sleep, and waking it
resumed frame delivery.

The original APK exposed an Android sandbox restriction on creating hard
links. The rebuilt APK publishes its private identity and credential files by
atomic rename under an exclusive file lock. A concurrent no-hard-link
storage check, 27 focused server tests and signature verification passed.

The AVD and its SDK are retained below `.ai/tmp/android-toolchain`. From the
repository root in PowerShell, launch the configured AVD with:

```powershell
$androidTools = Join-Path (Get-Location) '.ai/tmp/android-toolchain'
$env:ANDROID_HOME = Join-Path $androidTools 'android-sdk'
$env:ANDROID_USER_HOME = Join-Path $androidTools 'emulator-user'
$env:ANDROID_AVD_HOME = Join-Path $androidTools 'avd'
& (Join-Path $env:ANDROID_HOME 'emulator/emulator.exe') -avd AX206_S007_API35 -port 5560
```

For an isolated TLS server on the Windows host, the Android emulator can use
`10.0.2.2` to reach Windows loopback. The invitation certificate must include the
address used in its endpoint. [Android emulator networking](https://developer.android.com/studio/run/emulator-networking-address)

## iOS prototype

Open `mobile/ios/DashboardDisplay.xcodeproj` with Xcode 15 or later. The
prototype targets iOS and iPadOS 17 or later. Build the **DashboardDisplay**
scheme for a simulator, or select your development team under **Signing &
Capabilities** and run on the iPhone or iPad. Use your own bundle identifier if
the development team needs one. The project has no package dependencies.

To check the simulator build from the repository root on a Mac:

```sh
xcodebuild -project mobile/ios/DashboardDisplay.xcodeproj \
  -scheme DashboardDisplay -destination 'generic/platform=iOS Simulator' \
  -derivedDataPath mobile/ios/DerivedData CODE_SIGNING_ALLOWED=NO build
```

Import the server invitation from Files using **Pair display**, grant Local
Network access if prompted, and use the displayed UUID to select the
`mobile-display / screen` target in Browser Studio. The app accepts HTTPS using
the certificate or CA in the invitation and validates the endpoint hostname.
Keep the invitation private and remove the transferred copy after pairing.
The app stores the resulting server credential in the device's Keychain.
[Local Network permission](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy) · [Apple server trust evaluation](https://developer.apple.com/documentation/foundation/performing-manual-server-trust-authentication)

Use the [phone checks](#phone-checks) on iOS as well. Set a finite **Auto-Lock**
timeout, try **Always On** off and on, and confirm that a live widget continues
changing after that interval with the toggle on. The app releases its idle
timer override when the dashboard view is inactive and waits for fresh frames
when it returns. Test TLS and the Local Network prompt on a physical device.
[Apple idle timer](https://developer.apple.com/documentation/uikit/uiapplication/isidletimerdisabled)

### iOS verification

The portable protocol test passed with Swift 6.2.3 in WSL. It checks enrollment,
output registration, RGB565 colors, frame acknowledgement, Stop fencing and
invalid frame length. The Xcode project, scheme and Info.plist passed structural
checks. Thirty focused server tests also passed, including live TLS transport
from the existing mobile server integration test. Building, signing and running
the iOS app still require Xcode and a device for the physical screen checks.

```sh
swiftc -swift-version 5 mobile/ios/DashboardDisplay/AgentProtocol.swift \
  mobile/ios/tests/AgentProtocolCheck.swift -o /tmp/dashboard-display-check
/tmp/dashboard-display-check
```
