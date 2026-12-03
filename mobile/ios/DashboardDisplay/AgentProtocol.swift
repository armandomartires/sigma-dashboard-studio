import Foundation

enum DisplayError: LocalizedError {
    case invitation, invalidReply, keychain, tls, rejected(Int, String)

    var errorDescription: String? {
        switch self {
        case .invitation: return "Choose a valid HTTPS server invitation."
        case .invalidReply: return "The server returned an invalid display response."
        case .keychain: return "Pairing could not be accessed in Keychain."
        case .tls: return "Server TLS verification failed. Check the invitation certificate and server name."
        case .rejected(_, "invalid_invitation"): return "This invitation expired or was already used."
        case .rejected(_, "agent_unauthorized"): return "Pairing was rejected. Check the display in Browser Studio."
        case .rejected(_, "already_paired"): return "Revoke this display in Browser Studio before pairing again."
        case .rejected: return "The server rejected the display request."
        }
    }
}

struct Invitation: Decodable {
    let endpoint: URL
    let ca_pem: String
    let engine_id: String
    let invitation: String
    let versions: [Int]

    static func read(_ data: Data) throws -> Self {
        guard data.count <= 65_536,
              let parsed = try? JSONDecoder().decode(Self.self, from: data),
              validOrigin(parsed.endpoint), !parsed.ca_pem.isEmpty,
              isCanonicalUUID(parsed.engine_id), isSecret(parsed.invitation), parsed.versions.contains(1) else {
            throw DisplayError.invitation
        }
        return parsed
    }
}

struct Credential: Codable {
    let endpoint: URL
    let caPEM: String
    let engineID: String
    let agentID: String
    let secret: String
}

func validOrigin(_ url: URL) -> Bool {
    guard let parts = URLComponents(url: url, resolvingAgainstBaseURL: false),
          parts.scheme == "https", let host = parts.host, !host.isEmpty,
          parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil,
          parts.path.isEmpty || parts.path == "/" else { return false }
    return parts.port.map { (1...65_535).contains($0) } ?? true
}

private func isCanonicalUUID(_ value: String) -> Bool {
    UUID(uuidString: value)?.uuidString.lowercased() == value
}

private func isSecret(_ value: String) -> Bool {
    value.utf8.count == 43 && value.utf8.allSatisfy {
        (65...90).contains($0) || (97...122).contains($0) || (48...57).contains($0) || $0 == 45 || $0 == 95
    }
}

enum AgentAction: String {
    case enroll, connect, outputs
    case poll = "frame-poll", claim = "frame-claim", result = "frame-result"

    var responseLimit: Int { self == .poll ? 1_500_000 : 8_192 }
}

protocol AgentTransport {
    func post(_ action: AgentAction, body: Data, session: String?) async throws -> (status: Int, data: Data)
}

struct DisplayFrame: Decodable {
    let frame_id: String
    let revision: Int
    let pixels: Data

    static let width = 480
    static let height = 320

    func rgbx() -> Data {
        var buffer = Data(count: Self.width * Self.height * 4)
        buffer.withUnsafeMutableBytes { (destination: UnsafeMutableRawBufferPointer) in
            pixels.withUnsafeBytes { (source: UnsafeRawBufferPointer) in
                for index in 0..<(Self.width * Self.height) {
                    let value = Int(source[2 * index]) << 8 | Int(source[2 * index + 1])
                    let r = value >> 11, g = (value >> 5) & 63, b = value & 31
                    destination[4 * index] = UInt8((r << 3) | (r >> 2))
                    destination[4 * index + 1] = UInt8((g << 2) | (g >> 4))
                    destination[4 * index + 2] = UInt8((b << 3) | (b >> 2))
                }
            }
        }
        return buffer
    }
}

struct AgentConnection {
    let transport: any AgentTransport
    let credential: Credential
    private let driver = "mobile-display"
    private let device = "screen"

    private struct Reply: Decodable {
        struct Failure: Decodable { let code: String }
        let error: Failure?
        let agent_id: String?
        let engine_id: String?
        let version: Int?
        let session: String?
        let permissions: [String]?
        let advertised: Bool?
        let claimed: Bool?
        let acknowledged: Bool?
        let frame: DisplayFrame?
    }

    private func call(_ action: AgentAction, _ fields: [String: Any], session: String? = nil) async throws -> Reply {
        try Task.checkCancellation()
        var body = fields
        body["agent_id"] = credential.agentID
        let encoded = try JSONSerialization.data(withJSONObject: body)
        let (status, data) = try await transport.post(action, body: encoded, session: session)
        guard data.count <= action.responseLimit, let reply = try? JSONDecoder().decode(Reply.self, from: data) else {
            throw DisplayError.invalidReply
        }
        if status != 200 { throw DisplayError.rejected(status, reply.error?.code ?? "invalid_error") }
        guard reply.version == 1, reply.agent_id == credential.agentID else { throw DisplayError.invalidReply }
        if action == .connect || action == .enroll {
            guard reply.engine_id == credential.engineID else { throw DisplayError.invalidReply }
        }
        return reply
    }

    func enroll(_ invitation: Invitation, hostname: String) async throws {
        _ = try await call(.enroll, ["hostname": hostname, "versions": [1],
                                     "credential": credential.secret, "invitation": invitation.invitation])
    }

    func connect() async throws -> String {
        let reply = try await call(.connect, ["credential": credential.secret, "versions": [1], "features": ["output"]])
        guard let session = reply.session, isSecret(session), reply.permissions == ["connect", "output"] else {
            throw DisplayError.invalidReply
        }
        let outputs: [[String: Any]] = [["driver": driver, "device_key": device, "width": DisplayFrame.width,
                                        "height": DisplayFrame.height, "pixel_format": "rgb565-be"]]
        guard try await call(.outputs, ["outputs": outputs], session: session).advertised == true else {
            throw DisplayError.invalidReply
        }
        return session
    }

    func nextFrame(session: String) async throws -> DisplayFrame? {
        let output = ["driver": driver, "device_key": device]
        guard let frame = try await call(.poll, output, session: session).frame else { return nil }
        guard isCanonicalUUID(frame.frame_id), frame.revision >= 0,
              frame.pixels.count == DisplayFrame.width * DisplayFrame.height * 2 else {
            throw DisplayError.invalidReply
        }
        do {
            guard try await call(.claim, claimFields(frame), session: session).claimed == true else {
                throw DisplayError.invalidReply
            }
        } catch DisplayError.rejected(409, "superseded_frame") {
            return nil
        }
        return frame
    }

    func acknowledge(_ frame: DisplayFrame, written: Bool, session: String) async throws -> Bool {
        var fields = claimFields(frame)
        fields["written"] = written
        do {
            guard try await call(.result, fields, session: session).acknowledged == true else {
                throw DisplayError.invalidReply
            }
            return written
        } catch DisplayError.rejected(409, "superseded_frame") {
            return false
        }
    }

    private func claimFields(_ frame: DisplayFrame) -> [String: Any] {
        ["driver": driver, "device_key": device, "frame_id": frame.frame_id, "revision": frame.revision]
    }
}
