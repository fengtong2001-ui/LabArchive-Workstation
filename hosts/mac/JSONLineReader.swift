import Foundation
import Darwin

/// Incremental LF-delimited reader for the Python bridge pipe.
/// It retains bytes after a frame boundary, scans each appended byte once, and
/// applies the size cap to one frame rather than to the aggregate pipe buffer.
final class JSONLineReader {
    static let defaultChunkSize = 16 * 1024
    static let defaultMaximumLineBytes = 32 * 1024 * 1024

    private let handle: FileHandle
    private let chunkSize: Int
    private let maximumLineBytes: Int
    private var buffer = Data()
    private var scanOffset = 0
    private var discardingOversizedLine = false
    private(set) var readOperationCount = 0
    private(set) var bytesReadCount = 0
    private(set) var bytesScannedCount = 0

    init(handle: FileHandle, chunkSize: Int = JSONLineReader.defaultChunkSize,
         maximumLineBytes: Int = JSONLineReader.defaultMaximumLineBytes) {
        self.handle = handle
        self.chunkSize = max(1, chunkSize)
        self.maximumLineBytes = maximumLineBytes
    }

    func reset() {
        buffer.removeAll(keepingCapacity: false)
        scanOffset = 0
        discardingOversizedLine = false
        readOperationCount = 0
        bytesReadCount = 0
        bytesScannedCount = 0
    }

    private func drainOversizedLineUntilNewline() {
        discardingOversizedLine = true
        while true {
            if let lf = buffer.firstIndex(of: 0x0A) {
                let frameEnd = buffer.index(after: lf)
                buffer.removeSubrange(buffer.startIndex..<frameEnd)
                scanOffset = 0
                discardingOversizedLine = false
                return
            }
            buffer.removeAll(keepingCapacity: true)
            scanOffset = 0
            readOperationCount += 1
            var bytes = [UInt8](repeating: 0, count: chunkSize)
            let readCount = bytes.withUnsafeMutableBufferPointer { buf -> Int in
                guard let baseAddress = buf.baseAddress else { return 0 }
                return Darwin.read(handle.fileDescriptor, baseAddress, chunkSize)
            }
            if readCount < 0 {
                if errno == EINTR { continue }
                discardingOversizedLine = false
                return
            }
            if readCount == 0 {
                discardingOversizedLine = false
                return
            }
            bytesReadCount += readCount
            buffer.append(contentsOf: bytes.prefix(readCount))
        }
    }

    func readLine() throws -> Data {
        if discardingOversizedLine {
            drainOversizedLineUntilNewline()
        }
        while true {
            if scanOffset < buffer.count {
                let start = buffer.index(buffer.startIndex, offsetBy: scanOffset)
                bytesScannedCount += buffer.count - scanOffset
                if let lf = buffer[start..<buffer.endIndex].firstIndex(of: 0x0A) {
                    let lineLength = buffer.distance(from: buffer.startIndex, to: lf)
                    let frameEnd = buffer.index(after: lf)
                    guard lineLength <= maximumLineBytes else {
                        buffer.removeSubrange(buffer.startIndex..<frameEnd)
                        scanOffset = 0
                        throw NSError(domain: "LabArchiveJSONLines", code: 413,
                                      userInfo: [NSLocalizedDescriptionKey:
                                        "JSON Lines frame exceeds \(maximumLineBytes) byte limit"])
                    }
                    let frame = Data(buffer[..<lf])
                    buffer.removeSubrange(buffer.startIndex..<frameEnd)
                    scanOffset = 0
                    return frame
                }
                scanOffset = buffer.count
            }

            guard buffer.count <= maximumLineBytes else {
                drainOversizedLineUntilNewline()
                throw NSError(domain: "LabArchiveJSONLines", code: 413,
                              userInfo: [NSLocalizedDescriptionKey:
                                "JSON Lines frame exceeds \(maximumLineBytes) byte limit"])
            }

            readOperationCount += 1
            var bytes = [UInt8](repeating: 0, count: chunkSize)
            let readCount = bytes.withUnsafeMutableBufferPointer { buffer -> Int in
                guard let baseAddress = buffer.baseAddress else { return 0 }
                return Darwin.read(handle.fileDescriptor, baseAddress, chunkSize)
            }
            if readCount < 0 {
                if errno == EINTR { continue }
                throw NSError(domain: NSPOSIXErrorDomain, code: Int(errno),
                              userInfo: [NSLocalizedDescriptionKey: "Failed to read JSON Lines pipe"])
            }
            guard readCount > 0 else {
                let message = buffer.isEmpty ? "Python service reached EOF before a response frame" :
                    "Python service ended with an incomplete JSON Lines frame"
                throw NSError(domain: "LabArchiveJSONLines", code: 410,
                              userInfo: [NSLocalizedDescriptionKey: message])
            }
            bytesReadCount += readCount
            buffer.append(contentsOf: bytes.prefix(readCount))
        }
    }
}
