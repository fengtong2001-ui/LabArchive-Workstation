// MAC-02-build-01 独立 AppKit 命名粘贴板探针（隔离测试，不属于应用源码，不修改任何正式源文件）。
//
// 目的：在不经过任何业务代码的前提下，单独确认「系统命名粘贴板」在本机普通桌面会话中的
// 初始化、声明类型、写入返回、可读类型与读回行为，用来与宿主实现 OfficeImageClipboard 区分归因。
//
// 约束：
//   * 全程只创建并使用本探针自建的唯一命名粘贴板 labarchive.mac02.probe.<UUID>；
//   * 绝不创建、读取、写入或清空 NSPasteboard.general（通用剪贴板）；
//   * 只读传入的合成 PNG，不读用户实验目录，不申请任何系统权限；
//   * 退出前对本探针新建的命名板调用 releaseGlobally()，不触碰其他粘贴板。
//
// 用法：swiftc -O mac02-pasteboard-probe.swift -o mac02-pasteboard-probe
//       ./mac02-pasteboard-probe <已知 PNG 路径>
// 退出码：0 = 探针自身执行完毕（不代表业务通过）；2 = 探针自身出错（参数或文件不可读）。
import AppKit
import Foundation
import ImageIO
import UniformTypeIdentifiers
import CryptoKit

func sha256Hex(_ d: Data) -> String {
    SHA256.hash(data: d).map { String(format: "%02x", $0) }.joined()
}

func probeFail(_ message: String) -> Never {
    fputs("PROBE ERROR: " + message + "\n", stderr)
    exit(2)
}

guard CommandLine.arguments.count == 2 else { probeFail("usage: mac02-pasteboard-probe <png>") }
let pngURL = URL(fileURLWithPath: CommandLine.arguments[1])
guard let png = try? Data(contentsOf: pngURL) else { probeFail("cannot read png") }

let prefix = "labarchive.mac02.probe."
let boardName = prefix + UUID().uuidString
print("probe: named-pasteboard-only; NSPasteboard.general 从不创建、读取、写入或清空")

// 1) 初始化
let board = NSPasteboard(name: .init(boardName))
print("init: name_prefix=\(prefix) unique_suffix_len=\(boardName.count - prefix.count)")
print("init: change_count_before=\(board.changeCount) types_before=\(board.types?.count ?? 0)")
print("init: png_bytes=\(png.count)")
print("init: png_sha256=\(sha256Hex(png))")
if let src = CGImageSourceCreateWithData(png as CFData, nil),
   let uti = CGImageSourceGetType(src) as String?,
   let img = CGImageSourceCreateImageAtIndex(src, 0, nil) {
    print("init: png_uti=\(uti) size=\(img.width)x\(img.height)")
} else {
    print("init: png_decode=FAILED")
}

// 2) 声明类型（条目层，不涉及任何板）
let item = NSPasteboardItem()
let declared = item.setData(png, forType: .png)
print("declare: item.setData(forType: public.png) -> \(declared)")
print("declare: item.types=\(item.types.map { $0.rawValue }.sorted())")

// 3) 写入返回
board.clearContents()
let written = board.writeObjects([item])
print("write: board.writeObjects([item]) -> \(written)")
print("write: change_count_after=\(board.changeCount)")

// 4) 可读类型
let readable = (board.types ?? []).map { $0.rawValue }.sorted()
print("readable: board.types=\(readable)")
print("readable: contains_public_png=\(readable.contains("public.png"))")

// 5) 读回
let back = board.data(forType: .png)
print("readback: data(forType: public.png) present=\(back != nil) bytes=\(back?.count ?? -1)")
print("readback: bytes_equal=\(back == png)")
print("readback: sha256=\(back.map { sha256Hex($0) } ?? "none")")
print("readback: string(forType: public.utf8-plain-text)=\(board.string(forType: .string) == nil ? "nil" : "present")")

// 6) 未覆盖声明
print("uncovered: 本探针不覆盖宿主 OfficeImageClipboard、非 PNG 源类型、透明通道、空与无效输入、")
print("uncovered: 内容替换与第二命名板干扰；这些由 mac02-clipboard-harness.swift 覆盖。")
print("uncovered: 本探针不读取也不比较通用剪贴板，因此不对「通用剪贴板是否被改动」作任何断言。")

// 7) 回收本探针新建的命名板
board.releaseGlobally()
print("cleanup: released own named board")
print("probe-finished: true")
exit(0)
