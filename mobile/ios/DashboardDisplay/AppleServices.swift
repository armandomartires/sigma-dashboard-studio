import Foundation
import Security

final class TLSAgentTransport: AgentTransport {
    private let endpoint: URL
    private let session: URLSession

    init(endpoint: URL, caPEM: String) throws {
        guard validOrigin(endpoint), let host = endpoint.host else { throw DisplayError.invitation }
        let trust = try ServerTrust(host: host, caPEM: caPEM)
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = 5
        configuration.timeoutIntervalForResource = 15
        configuration.waitsForConnectivity = true
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.httpShouldSetCookies = false
        configuration.tlsMinimumSupportedProtocolVersion = .TLSv12
        self.endpoint = endpoint
        session = URLSession(configuration: configuration, delegate: trust, delegateQueue: nil)
    }

    deinit { session.invalidateAndCancel() }

    func post(_ action: AgentAction, body: Data, session token: String?) async throws -> (status: Int, data: Data) {
        var request = URLRequest(url: endpoint.appendingPathComponent("agent/v1/\(action.rawValue)"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = body
        if let token { request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }

        do {
            let (bytes, response) = try await session.bytes(for: request)
            guard let http = response as? HTTPURLResponse,
                  http.expectedContentLength > 0, http.expectedContentLength <= Int64(action.responseLimit) else {
                bytes.task.cancel()
                throw DisplayError.invalidReply
            }
            var data = Data()
            data.reserveCapacity(Int(http.expectedContentLength))
            for try await byte in bytes {
                guard data.count < action.responseLimit else {
                    bytes.task.cancel()
                    throw DisplayError.invalidReply
                }
                data.append(byte)
            }
            try Task.checkCancellation()
            return (http.statusCode, data)
        } catch let error as URLError where [
            .secureConnectionFailed, .serverCertificateUntrusted, .serverCertificateHasBadDate,
            .serverCertificateHasUnknownRoot, .serverCertificateNotYetValid, .userCancelledAuthentication
        ].contains(error.code) {
            throw DisplayError.tls
        }
    }
}

private final class ServerTrust: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    private let host: String
    private let anchors: [SecCertificate]

    init(host: String, caPEM: String) throws {
        self.host = host.trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
        let begin = "-----BEGIN CERTIFICATE-----"
        let end = "-----END CERTIFICATE-----"
        let components = caPEM.components(separatedBy: begin)
        anchors = try components.dropFirst().map { part in
            guard let range = part.range(of: end),
                  let der = Data(base64Encoded: part[..<range.lowerBound].filter { !$0.isWhitespace }),
                  let certificate = SecCertificateCreateWithData(nil, der as CFData) else {
                throw DisplayError.invitation
            }
            return certificate
        }
        guard !anchors.isEmpty else { throw DisplayError.invitation }
    }

    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        let space = challenge.protectionSpace
        let candidate = space.host.trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
        guard space.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              candidate.caseInsensitiveCompare(host) == .orderedSame,
              let trust = space.serverTrust,
              SecTrustSetPolicies(trust, SecPolicyCreateSSL(true, host as CFString)) == errSecSuccess,
              SecTrustSetAnchorCertificates(trust, anchors as CFArray) == errSecSuccess,
              SecTrustSetAnchorCertificatesOnly(trust, true) == errSecSuccess,
              SecTrustEvaluateWithError(trust, nil) else {
            completionHandler(.cancelAuthenticationChallenge, nil)
            return
        }
        completionHandler(.useCredential, URLCredential(trust: trust))
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

enum DisplayKeychain {
    private static var query: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: Bundle.main.bundleIdentifier ?? "com.sigmarecon.dashboarddisplay",
         kSecAttrAccount as String: "paired-display"]
    }

    static func load() throws -> Credential? {
        var request = query
        request[kSecReturnData as String] = true
        request[kSecMatchLimit as String] = kSecMatchLimitOne
        var item: CFTypeRef?
        let status = SecItemCopyMatching(request as CFDictionary, &item)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess, let data = item as? Data,
              let value = try? JSONDecoder().decode(Credential.self, from: data) else {
            throw DisplayError.keychain
        }
        return value
    }

    static func store(_ credential: Credential) throws {
        var request = query
        request[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        request[kSecValueData as String] = try JSONEncoder().encode(credential)
        guard SecItemAdd(request as CFDictionary, nil) == errSecSuccess else { throw DisplayError.keychain }
    }

    static func remove() throws {
        let status = SecItemDelete(query as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw DisplayError.keychain }
    }

    static func newSecret() throws -> String {
        var data = Data(count: 32)
        let status = data.withUnsafeMutableBytes { (bytes: UnsafeMutableRawBufferPointer) in
            guard let base = bytes.baseAddress else { return errSecParam }
            return SecRandomCopyBytes(kSecRandomDefault, bytes.count, base)
        }
        guard status == errSecSuccess else { throw DisplayError.keychain }
        return data.base64EncodedString().replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
    }
}
