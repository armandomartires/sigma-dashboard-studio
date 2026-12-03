import Foundation

@main
struct AgentProtocolCheck {
    static func main() async throws {
        let endpoint = URL(string: "https://engine.example:8766")!
        let engine = UUID().uuidString.lowercased()
        let agent = UUID().uuidString.lowercased()
        let secret = String(repeating: "a", count: 43)
        let session = String(repeating: "b", count: 43)
        let invitationData = try JSONSerialization.data(withJSONObject: [
            "endpoint": endpoint.absoluteString, "engine_id": engine, "ca_pem": "fixture certificate",
            "invitation": secret, "versions": [1]
        ])
        let invite = try Invitation.read(invitationData)
        precondition(invite.endpoint == endpoint)
        precondition(!validOrigin(URL(string: "http://engine.example:8766")!))
        precondition(!validOrigin(URL(string: "https://engine.example/path")!))
        precondition(!validOrigin(URL(string: "https://credential@engine.example")!))

        let transport = FixtureTransport(agent: agent, engine: engine, session: session)
        let credential = Credential(endpoint: endpoint, caPEM: invite.ca_pem, engineID: engine,
                                    agentID: agent, secret: secret)
        let connection = AgentConnection(transport: transport, credential: credential)
        try await connection.enroll(invite, hostname: "iOS dashboard fixture")
        let token = try await connection.connect()
        precondition(token == session)

        let polled = try await connection.nextFrame(session: token)
        guard let frame = polled else { preconditionFailure("Expected a frame") }
        let rgb = Array(frame.rgbx().prefix(16))
        precondition(rgb == [255, 0, 0, 0, 0, 255, 0, 0, 0, 0, 255, 0, 255, 255, 255, 0])
        let delivered = try await connection.acknowledge(frame, written: true, session: token)
        precondition(delivered)
        let stoppedFrame = try await connection.nextFrame(session: token)
        precondition(stoppedFrame == nil)
        let staleResult = try await connection.acknowledge(frame, written: true, session: token)
        precondition(!staleResult)
        do {
            _ = try await connection.nextFrame(session: token)
            preconditionFailure("Wrong-size frame was accepted")
        } catch DisplayError.invalidReply {}
        precondition(transport.finished)
        print("Swift display contract passed: enrollment, output, RGB565, acknowledgement, Stop fencing and frame limits.")
    }
}

private final class FixtureTransport: AgentTransport {
    private let agent: String
    private let engine: String
    private let token: String
    private let frame = UUID().uuidString.lowercased()
    private var calls: [AgentAction] = [.enroll, .connect, .outputs, .poll, .claim, .result, .poll, .claim, .result, .poll]
    private var polls = 0
    private var claims = 0
    private var results = 0
    var finished: Bool { calls.isEmpty }

    init(agent: String, engine: String, session: String) {
        self.agent = agent
        self.engine = engine
        self.token = session
    }

    func post(_ action: AgentAction, body: Data, session: String?) async throws -> (status: Int, data: Data) {
        precondition(calls.removeFirst() == action)
        let fields = try JSONSerialization.jsonObject(with: body) as! [String: Any]
        precondition(fields["agent_id"] as? String == agent)
        precondition(session == (action == .enroll || action == .connect ? nil : token))
        var reply: [String: Any] = ["agent_id": agent, "version": 1]
        switch action {
        case .enroll:
            precondition(fields["hostname"] as? String == "iOS dashboard fixture")
            precondition(fields["invitation"] as? String == fields["credential"] as? String)
            reply["engine_id"] = engine
        case .connect:
            precondition(fields["features"] as? [String] == ["output"])
            reply.merge(["engine_id": engine, "session": token, "permissions": ["connect", "output"]]) { _, new in new }
        case .outputs:
            let output = (fields["outputs"] as! [[String: Any]])[0]
            precondition(output["driver"] as? String == "mobile-display" && output["device_key"] as? String == "screen")
            precondition(output["width"] as? Int == 480 && output["height"] as? Int == 320)
            precondition(output["pixel_format"] as? String == "rgb565-be")
            reply["advertised"] = true
        case .poll:
            polls += 1
            var pixels = Data([0xf8, 0, 0x07, 0xe0, 0, 0x1f, 0xff, 0xff])
            if polls != 3 { pixels.append(Data(count: 480 * 320 * 2 - pixels.count)) }
            reply["frame"] = ["frame_id": frame, "revision": 12, "pixels": pixels.base64EncodedString()]
        case .claim, .result:
            precondition(fields["frame_id"] as? String == frame && fields["revision"] as? Int == 12)
            if action == .claim {
                claims += 1
                if claims == 2 { return try superseded() }
                reply["claimed"] = true
            } else {
                results += 1
                precondition(fields["written"] as? Bool == true)
                if results == 2 { return try superseded() }
                reply["acknowledged"] = true
            }
        }
        return (200, try JSONSerialization.data(withJSONObject: reply))
    }

    private func superseded() throws -> (Int, Data) {
        (409, try JSONSerialization.data(withJSONObject: ["error": ["code": "superseded_frame"]]))
    }
}
