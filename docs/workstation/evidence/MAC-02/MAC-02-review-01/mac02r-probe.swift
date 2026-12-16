// MAC-02-review-01 独立 AppKit 命名板探针（验收员自写，不经过任何业务代码）。
// 只使用 NSPasteboard(name:)，全程不创建、不读取、不写入、不清空通用剪贴板。
// 用法:
//   mac02r-probe probe <板名> <png路径>          写入并回读，结束时释放本板
//   mac02r-probe write-norelease <板名> <png路径>  写入后不释放直接退出（释放时机观察）
//   mac02r-probe check <板名> <png路径>           只读检查（不写入、不释放）
//   mac02r-probe release <板名>                   只释放本板
import AppKit
import CryptoKit
import Foundation
import ImageIO

func sha(_ data: Data) -> String {
    SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
}

func describe(_ image: CGImage) -> String {
    let alpha: String
    switch image.alphaInfo {
    case .none: alpha = "none"
    case .first: alpha = "first"
    case .last: alpha = "last"
    case .premultipliedFirst: alpha = "premultipliedFirst"
    case .premultipliedLast: alpha = "premultipliedLast"
    case .noneSkipLast: alpha = "noneSkipLast"
    case .noneSkipFirst: alpha = "noneSkipFirst"
    case .alphaOnly: alpha = "alphaOnly"
    default: alpha = "other(\(image.alphaInfo.rawValue))"
    }
    let provider = image.dataProvider
    let raw = provider?.data as Data?
    return "w=\(image.width) h=\(image.height) bpc=\(image.bitsPerComponent) bpp=\(image.bitsPerPixel) rowBytes=\(image.bytesPerRow) alpha=\(alpha) rawBytes=\(raw?.count ?? -1) rawSha=\(raw.map(sha) ?? "nil")"
}

func decode(_ data: Data) -> CGImage? {
    guard let src = CGImageSourceCreateWithData(data as CFData, nil),
          let image = CGImageSourceCreateImageAtIndex(src, 0, nil) else { return nil }
    return image
}

let args = CommandLine.arguments
guard args.count >= 2 else {
    fputs("usage: mac02r-probe <probe|write-norelease|check|release> <board> [png]\n", stderr)
    exit(64)
}
let mode = args[1]
guard args.count >= 3 else { fputs("缺少板名\n", stderr); exit(64) }
let name = args[2]
let board = NSPasteboard(name: .init(name))

print("mode=\(mode)")
print("board-name=\(name)")
print("board-is-general=\(board.name.rawValue == NSPasteboard.Name.general.rawValue)")

switch mode {
case "probe", "write-norelease":
    guard args.count >= 4 else { fputs("缺少 png 路径\n", stderr); exit(64) }
    let path = args[3]
    guard let source = FileManager.default.contents(atPath: path) else {
        fputs("无法读取源文件\n", stderr); exit(66)
    }
    print("source-bytes=\(source.count) source-sha256=\(sha(source))")
    print("init-changeCount=\(board.changeCount) init-types=\(board.types?.map { $0.rawValue }.sorted() ?? [])")
    let item = NSPasteboardItem()
    let setOK = item.setData(source, forType: .png)
    print("item-setData=\(setOK) item-declared-types=\(item.types.map { $0.rawValue }.sorted())")
    board.clearContents()
    let wrote = board.writeObjects([item])
    print("board-writeObjects=\(wrote) changeCount-after-write=\(board.changeCount)")
    let readable = board.types?.map { $0.rawValue }.sorted() ?? []
    print("readable-types=\(readable)")
    let back = board.data(forType: .png)
    print("readback-bytes=\(back?.count ?? -1) readback-sha256=\(back.map(sha) ?? "nil")")
    print("readback-equals-source=\(back == source)")
    print("string-forType-nil=\(board.string(forType: .string) == nil)")
    if let back {
        if let img = decode(back) {
            print("readback-decode=\(describe(img))")
        } else {
            print("readback-decode=FAILED")
        }
    }
    if let img = decode(source) {
        print("source-decode=\(describe(img))")
    }
    if mode == "probe" {
        board.releaseGlobally()
        print("released=yes")
    } else {
        print("released=no（按调用要求不释放）")
    }
    exit(0)

case "check":
    guard args.count >= 4 else { fputs("缺少 png 路径\n", stderr); exit(64) }
    let path = args[3]
    let source = FileManager.default.contents(atPath: path) ?? Data()
    print("source-bytes=\(source.count) source-sha256=\(sha(source))")
    print("changeCount=\(board.changeCount)")
    let readable = board.types?.map { $0.rawValue }.sorted() ?? []
    print("readable-types=\(readable)")
    let back = board.data(forType: .png)
    print("readback-bytes=\(back?.count ?? -1) readback-sha256=\(back.map(sha) ?? "nil")")
    print("readback-equals-source=\(back == source)")
    exit(0)

case "release":
    print("changeCount-before-release=\(board.changeCount)")
    board.releaseGlobally()
    print("released=yes")
    exit(0)

default:
    fputs("未知模式\n", stderr)
    exit(64)
}
