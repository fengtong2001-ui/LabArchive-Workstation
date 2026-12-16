// MAC-01-build-01 独立文件协调探针（隔离测试，不属于应用源码）。
// 只在传入的临时目录内创建合成文件；不使用系统剪贴板，不触碰用户实验目录。
// 目的：区分「普通读写」与「NSFileCoordinator 写入协调」在同一普通桌面会话中的行为，
// 并记录回调是否进入、错误域/错误码与耗时（超时保护）。
//
// 用法：swiftc -O mac01-coord-probe.swift -o mac01-coord-probe
//       ./mac01-coord-probe <临时目录>
// 退出码：0 = 探针自身执行完毕（不代表业务通过）；2 = 探针自身出错。
import Foundation

let dir = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
let fm = FileManager.default
do {
    try fm.createDirectory(at: dir, withIntermediateDirectories: true)
    let file = dir.appendingPathComponent(UUID().uuidString + ".csv")
    let sample = Data("id,value\n1,2\n".utf8)

    // 1) 普通读写
    try sample.write(to: file, options: .withoutOverwriting)
    let plainOK = try Data(contentsOf: file) == sample
    print("plain-write-read:", plainOK)

    // 2) 主线程同步协调写入（与 mac/OriginalSave.swift replace 相同的选项）
    var err: NSError?
    var called = false
    let t0 = Date()
    NSFileCoordinator(filePresenter: nil).coordinate(writingItemAt: file, options: .forReplacing, error: &err) { url in
        called = true
        try? Data("id,value\n3,4\n".utf8).write(to: url, options: .atomic)
    }
    let syncMS = Int(Date().timeIntervalSince(t0) * 1000)
    print("sync-coordination callback:", called,
          "domain:", err?.domain ?? "none", "code:", err?.code ?? 0,
          "elapsed_ms:", syncMS)
    print("sync-coordination error:", err?.localizedDescription ?? "none")
    print("sync-coordination bytes-after:", (try? Data(contentsOf: file)) == Data("id,value\n3,4\n".utf8))

    // 3) 后台队列 + 5 秒超时保护（检测挂起而不是立刻报错的情形）
    let sem = DispatchSemaphore(value: 0)
    var bgCalled = false
    var bgErr: NSError?
    var bgTimedOut = false
    let t1 = Date()
    DispatchQueue.global().async {
        var e: NSError?
        NSFileCoordinator(filePresenter: nil).coordinate(writingItemAt: file, options: .forReplacing, error: &e) { _ in
            bgCalled = true
        }
        bgErr = e
        sem.signal()
    }
    if sem.wait(timeout: .now() + 5) == .timedOut { bgTimedOut = true }
    let bgMS = Int(Date().timeIntervalSince(t1) * 1000)
    print("bg-coordination callback:", bgCalled, "timed_out:", bgTimedOut,
          "domain:", bgErr?.domain ?? "none", "code:", bgErr?.code ?? 0,
          "elapsed_ms:", bgMS)
    print("bg-coordination error:", bgErr?.localizedDescription ?? "none")

    // 4) 协调读取（写入路径之外的对照）
    var readErr: NSError?
    var readCalled = false
    NSFileCoordinator(filePresenter: nil).coordinate(readingItemAt: file, options: [], error: &readErr) { _ in
        readCalled = true
    }
    print("read-coordination callback:", readCalled,
          "domain:", readErr?.domain ?? "none", "code:", readErr?.code ?? 0)

    try? fm.removeItem(at: file)
    print("probe-finished: true")
    exit(0)
} catch {
    fputs("PROBE ERROR: \(error.localizedDescription)\n", stderr)
    exit(2)
}
