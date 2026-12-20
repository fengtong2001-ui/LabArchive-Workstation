import Foundation
import Dispatch

final class ResultBox {
    private let lock = NSLock()
    private var storedFrame: Data?
    private var storedError: Error?
    func store(frame: Data?, error: Error?) {
        lock.lock()
        storedFrame = frame
        storedError = error
        lock.unlock()
    }
    func read() -> (Data?, Error?) {
        lock.lock()
        defer { lock.unlock() }
        return (storedFrame, storedError)
    }
}

func fail(_ message: String) -> NSError {
    NSError(domain: "LineReaderHarness", code: 1,
            userInfo: [NSLocalizedDescriptionKey: message])
}

func require(_ condition: @autoclosure () -> Bool, _ message: String) throws {
    if !condition() { throw fail(message) }
}

func writeChunks(_ data: Data, handle: FileHandle, chunkSize: Int) throws {
    var offset = 0
    while offset < data.count {
        let end = min(offset + chunkSize, data.count)
        try handle.write(contentsOf: data[offset..<end])
        offset = end
    }
    try handle.close()
}

func startWriter(_ data: Data, pipe: Pipe, chunkSize: Int) -> DispatchGroup {
    let group = DispatchGroup()
    group.enter()
    DispatchQueue.global().async {
        defer { group.leave() }
        try? writeChunks(data, handle: pipe.fileHandleForWriting, chunkSize: chunkSize)
    }
    return group
}

func legacyByteReadLine(_ handle: FileHandle) throws -> (Data, Int) {
    var line = Data()
    var readCalls = 0
    while true {
        guard let byte = try handle.read(upToCount: 1), !byte.isEmpty else {
            throw fail("legacy pipe reached EOF before LF")
        }
        readCalls += 1
        if byte[0] == 0x0A { return (line, readCalls) }
        line.append(byte)
    }
}

func testShortFrame() throws -> Double {
    let pipe = Pipe()
    let reader = JSONLineReader(handle: pipe.fileHandleForReading)
    let done = DispatchSemaphore(value: 0)
    let box = ResultBox()
    DispatchQueue.global().async {
        do { box.store(frame: try reader.readLine(), error: nil) }
        catch { box.store(frame: nil, error: error) }
        done.signal()
    }
    let started = DispatchTime.now().uptimeNanoseconds
    try pipe.fileHandleForWriting.write(contentsOf: Data("short-frame\n".utf8))
    let waitResult = done.wait(timeout: .now() + .milliseconds(700))
    let latencyMs = Double(DispatchTime.now().uptimeNanoseconds - started) / 1_000_000
    if waitResult == .timedOut {
        // Unblock a reader that incorrectly waits for an entire chunk before returning.
        try? pipe.fileHandleForWriting.close()
        _ = done.wait(timeout: .now() + .seconds(2))
    }
    let read = box.read()
    try require(waitResult == .success, "short frame did not return while the writer kept the pipe open")
    try require(read.1 == nil && read.0 == Data("short-frame".utf8), "short frame content mismatch")
    try? pipe.fileHandleForWriting.close()
    return latencyMs
}

func testBoundariesAndStickyFrames() throws -> [String] {
    let content = Data("alpha\nbeta-crosses-chunks\n\ngamma\n".utf8)
    let pipe = Pipe()
    let writer = startWriter(content, pipe: pipe, chunkSize: 3)
    let reader = JSONLineReader(handle: pipe.fileHandleForReading, chunkSize: 4)
    var lines: [String] = []
    for _ in 0..<4 { lines.append(String(decoding: try reader.readLine(), as: UTF8.self)) }
    _ = writer.wait(timeout: .now() + .seconds(2))
    try require(lines == ["alpha", "beta-crosses-chunks", "", "gamma"], "cross-chunk framing failed")

    let stickyPipe = Pipe()
    try stickyPipe.fileHandleForWriting.write(contentsOf: Data("one\ntwo\nthree\n".utf8))
    try stickyPipe.fileHandleForWriting.close()
    let stickyReader = JSONLineReader(handle: stickyPipe.fileHandleForReading, chunkSize: 128)
    let sticky = try (0..<3).map { _ in String(decoding: try stickyReader.readLine(), as: UTF8.self) }
    try require(sticky == ["one", "two", "three"], "coalesced frames lost or repeated buffered suffix")
    return lines + sticky
}

func testEOF() throws -> [Int] {
    let emptyPipe = Pipe()
    try emptyPipe.fileHandleForWriting.close()
    let emptyReader = JSONLineReader(handle: emptyPipe.fileHandleForReading)
    var emptyCode = 0
    do { _ = try emptyReader.readLine() } catch { emptyCode = (error as NSError).code }

    let partialPipe = Pipe()
    try partialPipe.fileHandleForWriting.write(contentsOf: Data("partial".utf8))
    try partialPipe.fileHandleForWriting.close()
    let partialReader = JSONLineReader(handle: partialPipe.fileHandleForReading)
    var partialCode = 0
    do { _ = try partialReader.readLine() } catch { partialCode = (error as NSError).code }
    try require(emptyCode == 410 && partialCode == 410, "EOF/incomplete-frame behavior mismatch")
    return [emptyCode, partialCode]
}

func testMaximumLineSize() throws -> [Int] {
    let maximum = JSONLineReader.defaultMaximumLineBytes
    let exactPipe = Pipe()
    var exact = Data(repeating: 0x61, count: maximum)
    exact.append(0x0A)
    let exactWriter = startWriter(exact, pipe: exactPipe, chunkSize: 64 * 1024)
    let exactReader = JSONLineReader(handle: exactPipe.fileHandleForReading)
    let exactFrame = try exactReader.readLine()
    _ = exactWriter.wait(timeout: .now() + .seconds(5))
    try require(exactFrame.count == maximum, "exactly 32 MiB frame was rejected")

    let overPipe = Pipe()
    var over = Data(repeating: 0x62, count: maximum + 1)
    over.append(0x0A)
    let overWriter = startWriter(over, pipe: overPipe, chunkSize: 64 * 1024)
    let overReader = JSONLineReader(handle: overPipe.fileHandleForReading)
    var overCode = 0
    do { _ = try overReader.readLine() } catch { overCode = (error as NSError).code }
    _ = overWriter.wait(timeout: .now() + .seconds(5))
    try require(overCode == 413, "line longer than 32 MiB did not return frame-limit error")
    return [maximum, exactFrame.count, maximum + 1, overCode]
}

func testReset() throws -> Bool {
    let firstPipe = Pipe()
    try firstPipe.fileHandleForWriting.write(contentsOf: Data("old\n".utf8))
    try firstPipe.fileHandleForWriting.close()
    let firstReader = JSONLineReader(handle: firstPipe.fileHandleForReading)
    let first = try firstReader.readLine()
    firstReader.reset()

    let secondPipe = Pipe()
    try secondPipe.fileHandleForWriting.write(contentsOf: Data("new-process\n".utf8))
    try secondPipe.fileHandleForWriting.close()
    let secondReader = JSONLineReader(handle: secondPipe.fileHandleForReading)
    let second = try secondReader.readLine()
    try require(first == Data("old".utf8) && second == Data("new-process".utf8),
                "reader state leaked into a new process reader")
    return true
}

func testPerformanceComparison() throws -> [String: Any] {
    let payloadBytes = 1024 * 1024
    var payload = Data(repeating: 0x78, count: payloadBytes)
    payload.append(0x0A)

    let oldPipe = Pipe()
    let oldWriter = startWriter(payload, pipe: oldPipe, chunkSize: 64 * 1024)
    let oldStart = DispatchTime.now().uptimeNanoseconds
    let old = try legacyByteReadLine(oldPipe.fileHandleForReading)
    let oldMs = Double(DispatchTime.now().uptimeNanoseconds - oldStart) / 1_000_000
    _ = oldWriter.wait(timeout: .now() + .seconds(5))

    let newPipe = Pipe()
    let newWriter = startWriter(payload, pipe: newPipe, chunkSize: 64 * 1024)
    let reader = JSONLineReader(handle: newPipe.fileHandleForReading)
    let newStart = DispatchTime.now().uptimeNanoseconds
    let newFrame = try reader.readLine()
    let newMs = Double(DispatchTime.now().uptimeNanoseconds - newStart) / 1_000_000
    _ = newWriter.wait(timeout: .now() + .seconds(5))
    try require(old.0 == newFrame && newFrame.count == payloadBytes, "old/new readers returned different frames")
    try require(reader.bytesScannedCount <= payloadBytes + 1, "large line bytes were rescanned")
    return ["payloadBytes": payloadBytes, "legacyReadCalls": old.1,
            "chunkedReadCalls": reader.readOperationCount,
            "chunkedBytesScanned": reader.bytesScannedCount,
            "legacyMs": oldMs, "chunkedMs": newMs,
            "condition": "same 1 MiB LF-terminated payload, 64 KiB writer chunks, local pipe"]
}

@main
enum LineReaderHarness {
    static func main() throws {
        let shortMs = try testShortFrame()
        let frames = try testBoundariesAndStickyFrames()
        let eof = try testEOF()
        let limits = try testMaximumLineSize()
        let reset = try testReset()
        let performance = try testPerformanceComparison()
        let result: [String: Any] = ["result": "PASS", "shortFrameMs": shortMs,
                                    "frames": frames, "eofCodes": eof,
                                    "lineLimit": limits, "processReset": reset,
                                    "performance": performance]
        let encoded = try JSONSerialization.data(withJSONObject: result,
                                                 options: [.prettyPrinted, .sortedKeys])
        print(String(data: encoded, encoding: .utf8)!)
    }
}
