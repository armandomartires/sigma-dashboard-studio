import SwiftUI
import UniformTypeIdentifiers
import UIKit

@main
struct DashboardDisplayApp: App {
    var body: some Scene {
        WindowGroup { DashboardView() }
    }
}

@MainActor
private struct DashboardView: View {
    @Environment(\.scenePhase) private var scenePhase
    @AppStorage("always-on") private var alwaysOn = false
    @StateObject private var display = DashboardModel()
    @State private var visible = false
    @State private var importing = false
    @State private var confirming = false

    var body: some View {
        VStack(spacing: 12) {
            HStack {
                if display.credential == nil {
                    Button("Pair display") { importing = true }.disabled(display.pairing)
                } else {
                    Button("Remove pairing", role: .destructive) { confirming = true }.disabled(display.pairing)
                }
                Spacer()
                Toggle("Always On", isOn: $alwaysOn).fixedSize()
            }
            ZStack {
                Color.black
                if let image = display.image {
                    Image(image, scale: 1, label: Text("Server dashboard"))
                        .resizable().interpolation(.high).scaledToFit()
                }
            }
            Text(display.status).multilineTextAlignment(.center)
            if let credential = display.credential {
                Text("Display \(credential.agentID)")
                    .font(.caption2).foregroundStyle(.secondary).textSelection(.enabled)
            }
        }
        .padding()
        .fileImporter(isPresented: $importing, allowedContentTypes: [.json]) { result in
            switch result {
            case .success(let url): display.importInvitation(url)
            case .failure: display.status = "Could not open the invitation file."
            }
        }
        .confirmationDialog("Remove server pairing?", isPresented: $confirming, titleVisibility: .visible) {
            Button("Remove pairing", role: .destructive) { display.forget() }
        } message: {
            Text("Revoke this display in Browser Studio before pairing it again.")
        }
        .onAppear { visible = true; updateActivity() }
        .onDisappear { visible = false; updateActivity() }
        .onChange(of: scenePhase) { _, _ in updateActivity() }
        .onChange(of: alwaysOn) { _, _ in updateIdleTimer() }
        .onChange(of: importing) { _, _ in updateIdleTimer() }
        .onChange(of: confirming) { _, _ in updateIdleTimer() }
        .onChange(of: display.credential?.agentID) { _, _ in updateIdleTimer() }
    }

    private func updateActivity() {
        display.setForeground(visible && scenePhase == .active)
        updateIdleTimer()
    }

    private func updateIdleTimer() {
        UIApplication.shared.isIdleTimerDisabled = visible && scenePhase == .active && alwaysOn
            && !importing && !confirming && display.credential != nil
    }
}

@MainActor
private final class DashboardModel: ObservableObject {
    @Published private(set) var image: CGImage?
    @Published private(set) var credential: Credential?
    @Published private(set) var pairing = false
    @Published var status = "Import a server invitation to pair this display."
    private var foreground = false
    private var stream: Task<Void, Never>?
    private var frameExpiry: Task<Void, Never>?

    func setForeground(_ active: Bool) {
        guard foreground != active else { return }
        foreground = active
        if active {
            guard !pairing else { return }
            do {
                credential = try DisplayKeychain.load()
                if let credential { start(credential) }
            } catch {
                status = error.localizedDescription
            }
        } else {
            stream?.cancel()
            clearFrame()
        }
    }

    func importInvitation(_ url: URL) {
        guard credential == nil, !pairing else { return }
        pairing = true
        status = "Pairing…"
        Task {
            defer { pairing = false }
            do {
                let invitation = try Self.readInvitation(url)
                let preferences = UserDefaults.standard
                let agentID = preferences.string(forKey: "display-agent-id") ?? UUID().uuidString.lowercased()
                preferences.set(agentID, forKey: "display-agent-id")
                let record = Credential(endpoint: invitation.endpoint, caPEM: invitation.ca_pem,
                                        engineID: invitation.engine_id, agentID: agentID,
                                        secret: try DisplayKeychain.newSecret())
                let transport = try TLSAgentTransport(endpoint: record.endpoint, caPEM: record.caPEM)
                let connection = AgentConnection(transport: transport, credential: record)
                // Save first so a lost enrollment response cannot lose an accepted credential.
                try DisplayKeychain.store(record)
                credential = record
                do {
                    try await connection.enroll(invitation, hostname: "iOS dashboard \(agentID.prefix(8))")
                } catch DisplayError.rejected(let code, let reason) where (400..<500).contains(code) {
                    try DisplayKeychain.remove()
                    credential = nil
                    throw DisplayError.rejected(code, reason)
                } catch DisplayError.tls {
                    try DisplayKeychain.remove()
                    credential = nil
                    throw DisplayError.tls
                }
                if foreground { start(record) }
            } catch {
                status = Self.message(error)
                if foreground, let credential, !(error is DisplayError) { start(credential) }
            }
        }
    }

    func forget() {
        do {
            try DisplayKeychain.remove()
            stream?.cancel()
            credential = nil
            clearFrame()
            status = "Import a server invitation to pair this display."
        } catch {
            status = error.localizedDescription
        }
    }

    private func start(_ credential: Credential) {
        let previous = stream
        previous?.cancel()
        stream = Task {
            await previous?.value
            guard !Task.isCancelled else { return }
            await follow(credential)
        }
    }

    private func follow(_ credential: Credential) async {
        status = "Connecting to the server…"
        let connection: AgentConnection
        do {
            connection = AgentConnection(transport: try TLSAgentTransport(endpoint: credential.endpoint,
                                                                          caPEM: credential.caPEM),
                                         credential: credential)
        } catch {
            status = Self.message(error)
            return
        }
        while !Task.isCancelled {
            do {
                let session = try await connection.connect()
                try Task.checkCancellation()
                status = "Waiting for the dashboard assigned in Browser Studio…"
                while !Task.isCancelled {
                    if let frame = try await connection.nextFrame(session: session) {
                        try Task.checkCancellation()
                        let shown = present(frame)
                        let delivered = try await connection.acknowledge(frame, written: shown, session: session)
                        if !delivered {
                            try Task.checkCancellation()
                            clearFrame()
                            status = "Waiting for a fresh dashboard frame…"
                        }
                    }
                    try await Task.sleep(for: .milliseconds(250))
                }
            } catch {
                guard !Task.isCancelled else { return }
                clearFrame()
                status = Self.message(error)
                if let displayError = error as? DisplayError {
                    switch displayError {
                    case .tls, .rejected(_, "agent_unauthorized"): return
                    default: break
                    }
                }
                do { try await Task.sleep(for: .seconds(3)) } catch { return }
            }
        }
    }

    private func present(_ frame: DisplayFrame) -> Bool {
        let width = DisplayFrame.width, height = DisplayFrame.height
        guard let provider = CGDataProvider(data: frame.rgbx() as CFData),
              let rendered = CGImage(width: width, height: height, bitsPerComponent: 8, bitsPerPixel: 32,
                                     bytesPerRow: width * 4, space: CGColorSpaceCreateDeviceRGB(),
                                     bitmapInfo: [.byteOrder32Big, CGBitmapInfo(rawValue: CGImageAlphaInfo.noneSkipLast.rawValue)],
                                     provider: provider, decode: nil, shouldInterpolate: true, intent: .defaultIntent) else {
            return false
        }
        clearFrame()
        image = rendered
        status = "Live"
        frameExpiry = Task {
            do { try await Task.sleep(for: .seconds(5)) } catch { return }
            guard !Task.isCancelled else { return }
            image = nil
            status = "Waiting for a fresh dashboard frame…"
        }
        return true
    }

    private func clearFrame() {
        frameExpiry?.cancel()
        frameExpiry = nil
        image = nil
    }

    private static func readInvitation(_ url: URL) throws -> Invitation {
        let accessible = url.startAccessingSecurityScopedResource()
        defer { if accessible { url.stopAccessingSecurityScopedResource() } }
        let file = try FileHandle(forReadingFrom: url)
        defer { try? file.close() }
        return try Invitation.read(file.read(upToCount: 65_537) ?? Data())
    }

    private static func message(_ error: Error) -> String {
        if let displayError = error as? DisplayError {
            if case .rejected(401, "session_expired") = displayError { return "Reconnecting to the server…" }
            return displayError.localizedDescription
        }
        return "Could not reach the server or open the invitation. Check Wi-Fi and Local Network access."
    }
}
