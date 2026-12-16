// MAC-02-build-01 命名板残留观察探针（隔离测试，不属于应用源码）。
//
// 目的：仅用于观察「进程在未调用 releaseGlobally() 的情况下退出后，同名命名板是否仍可被
// 另一进程读到内容」。这是对 mac/ArchiveApp.swift 自检成功路径（exit(0) 早于 defer 释放）
// 的行为观察，不修改应用源码、不修改任何断言。
//
// 约束：只使用本探针自建的唯一命名板 labarchive.mac02.residue.<UUID>；
//       绝不创建、读取、写入或清空 NSPasteboard.general。
//
// 用法：
//   ./mac02-residue-probe write <boardName> <png>     # 写入后直接 exit，不释放
//   ./mac02-residue-probe check <boardName> <png>     # 另一进程读同名板并释放
// 退出码：0 = 探针自身执行完毕；2 = 探针自身出错。
import AppKit
import Foundation
import CryptoKit

func sha(_ d: Data) -> String { SHA256.hash(data: d).map { String(format: "%02x", $0) }.joined() }

let args = CommandLine.arguments
guard args.count == 4 else { fputs("usage: mac02-residue-probe write|check <boardName> <png>\n", stderr); exit(2) }
let mode = args[1], name = args[2]
guard name.hasPrefix("labarchive.mac02.residue.") else {
    fputs("PROBE ERROR: refusing board name outside labarchive.mac02.residue.\n", stderr); exit(2)
}
guard let png = try? Data(contentsOf: URL(fileURLWithPath: args[3])) else {
    fputs("PROBE ERROR: cannot read png\n", stderr); exit(2)
}
let board = NSPasteboard(name: .init(name))
switch mode {
case "write":
    let item = NSPasteboardItem()
    _ = item.setData(png, forType: .png)
    board.clearContents()
    let ok = board.writeObjects([item])
    print("residue-write: name_prefix_ok=true write=\(ok) bytes=\(png.count) sha256=\(sha(png)) changeCount=\(board.changeCount)")
    print("residue-write: 本进程不调用 releaseGlobally()，直接退出（复现自检成功路径的释放时机）")
case "check":
    let t = (board.types ?? []).map { $0.rawValue }.sorted()
    let back = board.data(forType: .png)
    print("residue-check: types=\(t)")
    print("residue-check: data_present=\(back != nil) bytes=\(back?.count ?? -1) sha256=\(back.map { sha($0) } ?? "none")")
    print("residue-check: bytes_equal_source=\(back == png) changeCount=\(board.changeCount)")
    board.releaseGlobally()
    print("residue-check: released by this probe")
default:
    fputs("PROBE ERROR: unknown mode\n", stderr); exit(2)
}
print("probe-finished: true")
exit(0)
