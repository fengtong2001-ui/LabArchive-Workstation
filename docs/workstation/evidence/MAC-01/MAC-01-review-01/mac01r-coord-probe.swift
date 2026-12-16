// MAC-01-review-01 独立文件协调探针（验收员自写；不属于应用源码，不修改任何正式源文件）。
// 与立项日 docs/workstation/evidence/probe.swift.txt 的协调部分同义（同样的
// NSFileCoordinator(filePresenter:nil).coordinate(writingItemAt:options:.forReplacing,error:) 调用），
// 但不包含命名剪贴板部分（MAC-02 不在本卡范围，且本卡不使用任何剪贴板）。
//
// 用法：
//   swiftc -O mac01r-coord-probe.swift -o mac01r-coord-probe
//   ./mac01r-coord-probe <空目录>
// 退出码：0 = 探针自身执行完毕（探针只记录事实，不以回调结果决定退出码）；
//         2 = 探针无法运行（参数或目录问题）。
import Foundation

func ms(_ start: Date) -> Int { Int(Date().timeIntervalSince(start) * 1000) }

let args = CommandLine.arguments
guard args.count >= 2 else {
    fputs("usage: mac01r-coord-probe <empty-dir>\n", stderr)
    exit(2)
}
let dir = URL(fileURLWithPath: args[1], isDirectory: true)
let fm = FileManager.default
do {
    try fm.createDirectory(at: dir, withIntermediateDirectories: true)
} catch {
    fputs("cannot create dir: \(error.localizedDescription)\n", stderr)
    exit(2)
}

// 0) 环境事实：应用临时目录是否遵循 TMPDIR
let envTmp = ProcessInfo.processInfo.environment["TMPDIR"] ?? ""
let appTmp = fm.temporaryDirectory.standardizedFileURL.path
let envTmpPath = envTmp.isEmpty ? "" : URL(fileURLWithPath: envTmp).standardizedFileURL.path
print("app-temporary-directory-equals-TMPDIR:", appTmp == envTmpPath)
print("session-managername-env-present:", ProcessInfo.processInfo.environment["SSH_CONNECTION"] == nil ? "no-ssh" : "ssh")

// 1) 普通读写（不经协调）
let file = dir.appendingPathComponent("probe-" + UUID().uuidString + ".csv")
let sample = Data("id,value\n1,2\n".utf8)
do {
    try sample.write(to: file, options: .withoutOverwriting)
    let back = try Data(contentsOf: file)
    print("plain-write-read:", back == sample)
} catch {
    print("plain-write-read: false", error.localizedDescription)
}

// 2) 主线程同步协调写入（与立项日探针同一调用）
var err1: NSError?
var called1 = false
let t1 = Date()
NSFileCoordinator(filePresenter: nil).coordinate(writingItemAt: file, options: .forReplacing, error: &err1) { _ in
    called1 = true
}
print("sync-coordination: callback=\(called1) domain=\(err1?.domain ?? "no error") code=\(err1?.code ?? 0) elapsed_ms=\(ms(t1)) desc=\(err1?.localizedDescription ?? "")")

// 3) 后台队列 + 5 秒超时保护
let sem = DispatchSemaphore(value: 0)
var called2 = false
var err2: NSError?
var elapsed2 = -1
DispatchQueue.global(qos: .userInitiated).async {
    let t = Date()
    NSFileCoordinator(filePresenter: nil).coordinate(writingItemAt: file, options: .forReplacing, error: &err2) { _ in
        called2 = true
    }
    elapsed2 = ms(t)
    sem.signal()
}
let waited = sem.wait(timeout: .now() + 5)
print("background-coordination: callback=\(called2) timed_out=\(waited == .timedOut) domain=\(err2?.domain ?? "no error") code=\(err2?.code ?? 0) elapsed_ms=\(elapsed2) desc=\(err2?.localizedDescription ?? "")")

// 4) 协调读取
var err3: NSError?
var called3 = false
let t3 = Date()
NSFileCoordinator(filePresenter: nil).coordinate(readingItemAt: file, options: [], error: &err3) { _ in
    called3 = true
}
print("sync-coordination-read: callback=\(called3) domain=\(err3?.domain ?? "no error") code=\(err3?.code ?? 0) elapsed_ms=\(ms(t3)) desc=\(err3?.localizedDescription ?? "")")

// 5) 协调写入期间实际改写文件，确认协调块内可写（覆盖写，不使用 .withoutOverwriting）
var err4: NSError?
var called4 = false
var wroteInside = false
let replacement = Data("id,value\n9,9\n".utf8)
NSFileCoordinator(filePresenter: nil).coordinate(writingItemAt: file, options: .forReplacing, error: &err4) { url in
    called4 = true
    do {
        try replacement.write(to: url, options: .atomic)
        wroteInside = (try? Data(contentsOf: url)) == replacement
    } catch {
        wroteInside = false
    }
}
print("coordination-write-inside: callback=\(called4) wrote=\(wroteInside) domain=\(err4?.domain ?? "no error") code=\(err4?.code ?? 0)")

try? fm.removeItem(at: file)
print("probe-done")
exit(0)
